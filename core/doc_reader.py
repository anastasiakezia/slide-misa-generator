"""Pure-Python reader for legacy Microsoft Word 97-2003 (.doc) and RTF files.

Works identically on Windows and Linux/Vercel serverless without LibreOffice or MS Word.
Extracts ordered paragraphs (via OLE2 WordDocument FIB + Clx Piece Table) and
embedded PNG/JPEG images (such as Mazmur / Alleluya notasi angka).
"""

import base64
import io
import re
import struct
from typing import Any, Dict, List, Tuple

import olefile
from PIL import Image


def is_docx_zip(file_bytes: bytes) -> bool:
    return file_bytes[:4] == b"PK\x03\x04"


def _strip_word_fields(raw_text: str) -> str:
    """Resolve Word binary field sequences: \\x13 instr \\x14 display \\x15 -> display."""
    out: List[str] = []
    depth = 0
    in_display: List[bool] = []
    for ch in raw_text:
        code = ord(ch)
        if code == 0x13:
            depth += 1
            in_display.append(False)
        elif code == 0x14:
            if in_display:
                in_display[-1] = True
        elif code == 0x15:
            if depth > 0:
                depth -= 1
                in_display.pop()
        else:
            if depth == 0 or (in_display and all(in_display)):
                out.append(ch)
    return "".join(out)


def _extract_embedded_images(blobs: List[bytes]) -> List[Tuple[str, int, int]]:
    """Scan OLE streams for embedded PNG and JPEG images and return (data_uri, w, h)."""
    results: List[Tuple[str, int, int]] = []
    seen_hashes = set()

    for blob in blobs:
        if not blob:
            continue
        # 1. Scan PNG signatures
        pos = 0
        while True:
            idx = blob.find(b"\x89PNG\r\n\x1a\n", pos)
            if idx == -1:
                break
            end = blob.find(b"IEND", idx + 8)
            if end == -1:
                break
            chunk = blob[idx : end + 8]
            pos = end + 8
            if len(chunk) < 100 or len(chunk) > 8_000_000:
                continue
            h_key = hash(chunk[:256]) ^ len(chunk)
            if h_key in seen_hashes:
                continue
            try:
                with Image.open(io.BytesIO(chunk)) as im:
                    w, h = im.size
                    if w >= 120 and h >= 40:
                        out = io.BytesIO()
                        im.convert("RGBA").save(out, format="PNG")
                        b64 = base64.b64encode(out.getvalue()).decode("ascii")
                        results.append((f"data:image/png;base64,{b64}", w, h))
                        seen_hashes.add(h_key)
            except Exception:
                pass

        # 2. Scan JPEG signatures (SOI \xff\xd8\xff ... EOI \xff\xd9)
        pos = 0
        while True:
            idx = blob.find(b"\xff\xd8\xff", pos)
            if idx == -1:
                break
            # Search for matching EOI within reasonable 4MB window
            end = blob.find(b"\xff\xd9", idx + 16, min(len(blob), idx + 4_000_000))
            if end == -1:
                pos = idx + 3
                continue
            chunk = blob[idx : end + 2]
            pos = end + 2
            if len(chunk) < 400:
                continue
            h_key = hash(chunk[:256]) ^ len(chunk)
            if h_key in seen_hashes:
                continue
            try:
                with Image.open(io.BytesIO(chunk)) as im:
                    w, h = im.size
                    if w >= 120 and h >= 40:
                        out = io.BytesIO()
                        im.convert("RGBA").save(out, format="PNG")
                        b64 = base64.b64encode(out.getvalue()).decode("ascii")
                        results.append((f"data:image/png;base64,{b64}", w, h))
                        seen_hashes.add(h_key)
            except Exception:
                pass

    return results


def _extract_piece_table_text(word_stream: bytes, table_stream: bytes) -> str:
    """Extract ordered main-body document text from Word 97-2003 Clx Piece Table (excluding headers/footers)."""
    if len(word_stream) < 0x1AA:
        return ""
    # FIB offset 0x004C: ccpText = exact character count of main document body (before footnotes/headers/footers)
    ccp_text = struct.unpack_from("<I", word_stream, 0x004C)[0]
    fc_clx, lcb_clx = struct.unpack_from("<II", word_stream, 0x01A2)
    if lcb_clx == 0 or fc_clx + lcb_clx > len(table_stream):
        return ""

    clx = table_stream[fc_clx : fc_clx + lcb_clx]
    pos = 0
    while pos < len(clx):
        clxt = clx[pos]
        pos += 1
        if clxt == 0x01:  # Prc (property modifier) - skip
            if pos + 2 > len(clx):
                break
            cb_grpprl = struct.unpack_from("<H", clx, pos)[0]
            pos += 2 + cb_grpprl
        elif clxt == 0x02:  # Pcdt (piece table!)
            if pos + 4 > len(clx):
                break
            lcb = struct.unpack_from("<I", clx, pos)[0]
            pos += 4
            plcpcd = clx[pos : pos + lcb]
            if lcb < 16 or (lcb - 4) % 12 != 0:
                break
            n = (lcb - 4) // 12
            cps = struct.unpack_from(f"<{n + 1}I", plcpcd, 0)
            pcd_base = 4 * (n + 1)
            pieces: List[str] = []
            total_chars = 0
            for i in range(n):
                cp_start = cps[i]
                cp_end = cps[i + 1]
                if ccp_text > 0 and cp_start >= ccp_text:
                    break
                if ccp_text > 0 and cp_end > ccp_text:
                    cp_end = ccp_text
                char_count = cp_end - cp_start
                if char_count <= 0:
                    continue
                pcd = plcpcd[pcd_base + i * 8 : pcd_base + (i + 1) * 8]
                fc_raw = struct.unpack_from("<I", pcd, 2)[0]
                is_compressed = bool(fc_raw & 0x40000000)
                fc = fc_raw & 0x3FFFFFFF
                if is_compressed:
                    offset = fc // 2
                    raw = word_stream[offset : offset + char_count]
                    pieces.append(raw.decode("cp1252", errors="ignore"))
                else:
                    offset = fc
                    raw = word_stream[offset : offset + char_count * 2]
                    pieces.append(raw.decode("utf-16-le", errors="ignore"))
                total_chars += char_count
            return "".join(pieces)
        else:
            break
    return ""


def _parse_rtf_paragraphs(file_bytes: bytes) -> List[str]:
    """Basic RTF text extractor for .doc files saved in RTF format."""
    text = file_bytes.decode("latin-1", errors="ignore")
    # Replace \par and \line with newlines
    text = re.sub(r"\\(?:par|line)\b\s?", "\n", text)
    # Remove RTF metadata/binary groups like {\fonttbl ...}, {\colortbl ...}, {\pict ...}, {\*\...}
    text = re.sub(r"\{\\\*[^}]*\}", "", text)
    text = re.sub(r"\{\\(?:fonttbl|colortbl|stylesheet|info|pict|object|header|footer|listtable|listoverridetable)\b[^}]*\}", "", text)
    # Decode hex escapes \'xx
    text = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes.fromhex(m.group(1)).decode("cp1252", errors="ignore"), text)
    # Remove remaining control words and braces
    text = re.sub(r"\\[a-zA-Z]+-?\d*\s?", "", text)
    text = text.replace("{", "").replace("}", "")
    return [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n") if ln.strip()]


def extract_doc_paragraphs_and_images(file_bytes: bytes) -> Tuple[List[str], List[Tuple[str, int, int]]]:
    """Return (paragraphs, images) from a legacy .doc (OLE2) or RTF file."""
    # Check RTF masquerading as .doc
    if file_bytes.lstrip()[:5] == b"{\\rtf":
        return _parse_rtf_paragraphs(file_bytes), []

    if not olefile.isOleFile(io.BytesIO(file_bytes)):
        raise ValueError("Format file tidak dikenali sebagai Word (.doc/.docx). Pastikan file tidak rusak atau bukan PDF.")

    with olefile.OleFileIO(io.BytesIO(file_bytes)) as ole:
        if not ole.exists("WordDocument"):
            raise ValueError("Stream WordDocument tidak ditemukan di dalam file .doc.")
        word_stream = ole.openstream("WordDocument").read()

        flags = struct.unpack_from("<H", word_stream, 0x000A)[0] if len(word_stream) >= 0x000C else 0
        table_name = "1Table" if (flags & 0x0200) else "0Table"
        table_stream = ole.openstream(table_name).read() if ole.exists(table_name) else b""
        data_stream = ole.openstream("Data").read() if ole.exists("Data") else b""

    raw_text = _extract_piece_table_text(word_stream, table_stream)
    if not raw_text:
        # Fallback: decode printable text from WordDocument stream
        raw_text = word_stream.decode("utf-16-le", errors="ignore")

    cleaned = _strip_word_fields(raw_text)
    # Normalize Word paragraph/cell/line breaks
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n").replace("\x0b", "\n").replace("\x0c", "\n").replace("\x07", "\n")
    # Remove non-printable control chars except \n and \t
    cleaned = re.sub(r"[\x00-\x08\x0e-\x1f\x7f]", "", cleaned)

    paragraphs: List[str] = []
    for ln in cleaned.split("\n"):
        s = re.sub(r"[ \t]+", " ", ln.replace("\xa0", " ")).strip()
        if s:
            paragraphs.append(s)

    images = _extract_embedded_images([data_stream, word_stream])
    return paragraphs, images
