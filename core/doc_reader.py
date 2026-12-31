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


def _decode_image_chunk(chunk: bytes) -> Tuple[str, int, int] | None:
    try:
        with Image.open(io.BytesIO(chunk)) as im:
            w, h = im.size
            if w >= 120 and h >= 40:
                out = io.BytesIO()
                im.convert("RGBA").save(out, format="PNG")
                b64 = base64.b64encode(out.getvalue()).decode("ascii")
                return (f"data:image/png;base64,{b64}", w, h)
    except Exception:
        return None
    return None


def _decode_image_near(blob: bytes, offset_hint: int) -> Tuple[str, int, int] | None:
    """Decode a PNG or JPEG starting within 128 bytes of an OfficeArt FBSE foDelay offset."""
    if not blob or offset_hint < 0 or offset_hint >= len(blob):
        return None
    win_end = min(len(blob), offset_hint + 128)
    png_idx = blob.find(b"\x89PNG\r\n\x1a\n", offset_hint, win_end)
    if png_idx != -1:
        end = blob.find(b"IEND", png_idx + 8)
        if end != -1 and 100 <= (end + 8 - png_idx) <= 8_000_000:
            return _decode_image_chunk(blob[png_idx : end + 8])
    jpg_idx = blob.find(b"\xff\xd8\xff", offset_hint, win_end)
    if jpg_idx != -1:
        end = blob.find(b"\xff\xd9", jpg_idx + 16, min(len(blob), jpg_idx + 4_000_000))
        if end != -1 and (end + 2 - jpg_idx) >= 400:
            return _decode_image_chunk(blob[jpg_idx : end + 2])
    return None


def _extract_positioned_images(
    word_stream: bytes, table_stream: bytes, data_stream: bytes
) -> List[Tuple[int, str, int, int]]:
    """Map OfficeArt drawn pictures to exact document character positions (cp, data_uri, w, h)."""
    if len(word_stream) < 0x01E2 or not table_stream:
        return []
    fc_spa, lcb_spa = struct.unpack_from("<II", word_stream, 0x01DA)
    if lcb_spa < 34 or fc_spa + lcb_spa > len(table_stream):
        return []

    spa_data = table_stream[fc_spa : fc_spa + lcb_spa]
    n_spa = (lcb_spa - 4) // 30
    if n_spa <= 0:
        return []
    cps = struct.unpack_from(f"<{n_spa + 1}I", spa_data, 0)
    spid_to_cp: Dict[int, int] = {}
    for i in range(n_spa):
        spid = struct.unpack_from("<I", spa_data, 4 * (n_spa + 1) + i * 26)[0]
        spid_to_cp[spid] = cps[i]

    spid_to_pib: Dict[int, int] = {}
    bstore_offsets: List[int] = []

    def _walk_art(buf: bytes, start: int, end: int) -> Tuple[int | None, int | None]:
        p = start
        cur_spid: int | None = None
        cur_pib: int | None = None
        while p + 8 <= end:
            ver_inst, rtype, rlen = struct.unpack_from("<HHI", buf, p)
            ver = ver_inst & 0x0F
            inst = ver_inst >> 4
            body_start = p + 8
            body_end = min(end, body_start + rlen)
            if rtype == 0xF007 and rlen >= 36:  # FBSE (BStore entry)
                fo_delay = struct.unpack_from("<I", buf, body_start + 28)[0]
                bstore_offsets.append(fo_delay)
            elif rtype == 0xF004:  # SpContainer
                sp, pb = _walk_art(buf, body_start, body_end)
                if sp is not None and pb is not None:
                    spid_to_pib[sp] = pb
            elif ver == 0x0F:
                _walk_art(buf, body_start, body_end)
            elif rtype == 0xF00A and rlen >= 8:  # Sp
                cur_spid = struct.unpack_from("<I", buf, body_start)[0]
            elif rtype == 0xF00B:  # Opt
                for j in range(inst):
                    off = body_start + j * 6
                    if off + 6 <= body_end:
                        pid_raw, val = struct.unpack_from("<HI", buf, off)
                        if (pid_raw & 0x3FFF) == 0x0104:  # pib (1-based blip index)
                            cur_pib = val
            p = body_end
        return cur_spid, cur_pib

    for sig in (b"\x0f\x00\x00\xf0", b"\x0f\x00\x02\xf0"):
        pos = 0
        while True:
            idx = table_stream.find(sig, pos)
            if idx == -1 or idx + 8 > len(table_stream):
                break
            rlen = struct.unpack_from("<I", table_stream, idx + 4)[0]
            if 0 < rlen and idx + 8 + rlen <= len(table_stream):
                _walk_art(table_stream, idx + 8, idx + 8 + rlen)
                pos = idx + 8 + rlen
            else:
                pos = idx + 4

    positioned: List[Tuple[int, str, int, int]] = []
    for spid, pib in spid_to_pib.items():
        cp = spid_to_cp.get(spid)
        if cp is None or not (1 <= pib <= len(bstore_offsets)):
            continue
        fo = bstore_offsets[pib - 1]
        decoded = _decode_image_near(word_stream, fo) or _decode_image_near(data_stream, fo)
        if decoded:
            uri, w, h = decoded
            positioned.append((cp, uri, w, h))

    positioned.sort(key=lambda x: x[0])
    return positioned


def _extract_embedded_images(blobs: List[bytes]) -> List[Tuple[str, int, int]]:
    """Scan OLE streams for embedded PNG and JPEG images ordered by byte offset."""
    results: List[Tuple[str, int, int]] = []
    seen_hashes = set()

    for blob in blobs:
        if not blob:
            continue
        found: List[Tuple[int, str, int, int]] = []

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
            dec = _decode_image_chunk(chunk)
            if dec:
                found.append((idx, dec[0], dec[1], dec[2]))
                seen_hashes.add(h_key)

        # 2. Scan JPEG signatures (SOI \xff\xd8\xff ... EOI \xff\xd9)
        pos = 0
        while True:
            idx = blob.find(b"\xff\xd8\xff", pos)
            if idx == -1:
                break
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
            dec = _decode_image_chunk(chunk)
            if dec:
                found.append((idx, dec[0], dec[1], dec[2]))
                seen_hashes.add(h_key)

        found.sort(key=lambda x: x[0])
        results.extend((uri, w, h) for (_, uri, w, h) in found)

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


def extract_doc_items(file_bytes: bytes) -> Tuple[List[Dict[str, Any]], List[Tuple[str, int, int]]]:
    """Return (items, fallback_images) from a legacy .doc (OLE2) or RTF file.

    Each item is {"text": str, "images": List[(data_uri, w, h)]} with images anchored
    at their exact paragraph position via PlcSpaMom + OfficeArt DggInfo when available.
    """
    if file_bytes.lstrip()[:5] == b"{\\rtf":
        paras = _parse_rtf_paragraphs(file_bytes)
        return ([{"text": p, "images": []} for p in paras], [])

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
    positioned = _extract_positioned_images(word_stream, table_stream, data_stream)
    fallback_images = _extract_embedded_images([data_stream, word_stream])

    if not raw_text:
        raw_text = word_stream.decode("utf-16-le", errors="ignore")
        positioned = []

    # Split raw_text into paragraph spans while preserving exact CP ranges for image anchoring
    items: List[Dict[str, Any]] = []
    pos_idx = 0
    n_pos = len(positioned)
    start = 0
    sep_chars = {"\r", "\n", "\x0b", "\x0c", "\x07"}
    raw_len = len(raw_text)

    for i, ch in enumerate(raw_text):
        if ch in sep_chars or i == raw_len - 1:
            end = i if ch in sep_chars else i + 1
            seg = raw_text[start:end]
            # Collect any positioned images whose CP falls in [start, end]
            seg_imgs: List[Tuple[str, int, int]] = []
            while pos_idx < n_pos and positioned[pos_idx][0] <= end:
                _, uri, w, h = positioned[pos_idx]
                seg_imgs.append((uri, w, h))
                pos_idx += 1

            cleaned = _strip_word_fields(seg)
            cleaned = re.sub(r"[\x00-\x08\x0e-\x1f\x7f]", "", cleaned)
            s = re.sub(r"[ \t]+", " ", cleaned.replace("\xa0", " ")).strip()
            if s or seg_imgs:
                items.append({"text": s, "images": seg_imgs})
            start = i + 1

    # Any trailing positioned images beyond raw_len
    if pos_idx < n_pos:
        tail_imgs = [(uri, w, h) for (_, uri, w, h) in positioned[pos_idx:]]
        items.append({"text": "", "images": tail_imgs})

    return items, fallback_images


def extract_doc_paragraphs_and_images(file_bytes: bytes) -> Tuple[List[str], List[Tuple[str, int, int]]]:
    """Return (paragraphs, images) from a legacy .doc (OLE2) or RTF file."""
    items, fallback_images = extract_doc_items(file_bytes)
    paragraphs = [it["text"] for it in items if it["text"]]
    return paragraphs, fallback_images
