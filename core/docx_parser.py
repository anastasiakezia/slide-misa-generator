"""Parse Teks Misa (.docx) and Warta Paroki (.docx) including embedded notasi angka images."""

import base64
import io
import re
from typing import Any, Dict, List, Optional, Tuple

from docx import Document
from PIL import Image

from core.doc_reader import extract_doc_items, extract_doc_paragraphs_and_images, is_docx_zip
from core.text_splitter import clean_liturgical_text

BLIP_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
EMBED_ATTR = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
W_TXBX = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}txbxContent"
W_P = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"
W_T = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"


def _extract_textbox_lines(doc: Document) -> List[str]:
    """Extract text lines inside Word shapes/textboxes (common on Booklet cover pages)."""
    lines: List[str] = []
    for txbx in doc.element.body.iter(W_TXBX):
        for p in txbx.iter(W_P):
            txt = "".join(t.text or "" for t in p.iter(W_T))
            txt = re.sub(r"[ \t]+", " ", txt.replace("\xa0", " ")).strip()
            if txt:
                lines.append(txt)
    return lines


def _extract_paragraph_images(paragraph, doc: Document) -> List[Tuple[str, int, int]]:
    """Return list of (data_uri, width, height) for images embedded in a paragraph."""
    results: List[Tuple[str, int, int]] = []
    for blip in paragraph._element.iter(BLIP_NS):
        r_id = blip.get(EMBED_ATTR)
        if not r_id or r_id not in doc.part.rels:
            continue
        try:
            rel = doc.part.rels[r_id]
            if rel.is_external:
                continue
            blob = rel.target_part.blob
            with Image.open(io.BytesIO(blob)) as im:
                w, h = im.size
                out = io.BytesIO()
                im.convert("RGBA").save(out, format="PNG")
                b64 = base64.b64encode(out.getvalue()).decode("ascii")
                results.append((f"data:image/png;base64,{b64}", w, h))
        except Exception:
            continue
    return results


def _is_notasi_image(w: int, h: int) -> bool:
    """Distinguish horizontal music notation strips from small header icons or cover portraits."""
    return w >= 220 and h >= 45 and (w / max(1, h)) >= 1.4


def _is_any_content_image(w: int, h: int) -> bool:
    """Accept larger images (including tall notasi pages like Doa Terpujilah Allah)."""
    return w >= 180 and h >= 80


def _format_speaker_line(txt: str) -> str:
    """Normalize 'I  Text' or 'U  Text' into 'I\\tText' for gold speaker styling."""
    m = re.match(r"^([LIU])\s*[\t.:]?\s+(.+)$", txt)
    if m:
        return f"{m.group(1).upper()}\t{clean_liturgical_text(m.group(2))}"
    return clean_liturgical_text(txt)


def _extract_code_in_parens(text: str) -> str:
    """Extract song code inside parentheses, e.g. 'Nyanyian Pembuka (PS. 442/448)' -> 'PS. 442/448'."""
    matches = re.findall(r"\(([^)]+)\)", text)
    for m in matches:
        low = m.strip().lower()
        if low in ("berdiri", "duduk", "berlutut", "hening sejenak"):
            continue
        return m.strip()
    return ""


def _strip_posture_notes(text: str) -> str:
    """Remove posture directions like (berdiri), (duduk), (berlutut)."""
    return re.sub(r"\(\s*(?:berdiri|duduk|berlutut|hening sejenak)\s*\)", "", text, flags=re.IGNORECASE).strip()


def _strip_speaker_prefix(text: str) -> str:
    return re.sub(r"^[LIU]\s*[\t.:]?\s+", "", text).strip()


def parse_teks_misa_docx(file_bytes: bytes) -> Dict[str, Any]:
    """Parse a Teks Misa (.docx or legacy .doc) into structured liturgical sections."""
    items: List[Dict[str, Any]] = []
    cover_lines: List[str] = []
    doc_fallback_notasi: List[str] = []
    doc_fallback_any_imgs: List[str] = []

    if is_docx_zip(file_bytes):
        doc = Document(io.BytesIO(file_bytes))
        cover_lines = _extract_textbox_lines(doc)

        for p in doc.paragraphs:
            txt = re.sub(r"[ \t]+", " ", p.text.replace("\xa0", " ")).strip()
            imgs = _extract_paragraph_images(p, doc)
            notasi_imgs = [uri for (uri, w, h) in imgs if _is_notasi_image(w, h)]
            any_imgs = [uri for (uri, w, h) in imgs if _is_any_content_image(w, h)]
            if txt or any_imgs:
                items.append({"text": txt, "images": notasi_imgs, "any_images": any_imgs})

        for tbl in doc.tables:
            for row in tbl.rows:
                row_texts = []
                row_imgs = []
                row_any_imgs = []
                for cell in row.cells:
                    for p in cell.paragraphs:
                        t = re.sub(r"[ \t]+", " ", p.text.replace("\xa0", " ")).strip()
                        if t:
                            row_texts.append(t)
                        imgs = _extract_paragraph_images(p, doc)
                        row_imgs.extend([uri for (uri, w, h) in imgs if _is_notasi_image(w, h)])
                        row_any_imgs.extend([uri for (uri, w, h) in imgs if _is_any_content_image(w, h)])
                if row_texts or row_any_imgs:
                    joined = " ".join(dict.fromkeys(row_texts))
                    items.append({"text": joined, "images": row_imgs, "any_images": row_any_imgs})
    else:
        doc_items, imgs = extract_doc_items(file_bytes)
        for dit in doc_items:
            p_imgs = dit["images"]
            notasi_imgs = [uri for (uri, w, h) in p_imgs if _is_notasi_image(w, h)]
            items.append({"text": dit["text"], "images": notasi_imgs, "any_images": []})
        doc_fallback_notasi = [uri for (uri, w, h) in imgs if _is_notasi_image(w, h)]
        doc_fallback_any_imgs = [uri for (uri, w, h) in imgs if _is_any_content_image(w, h)]

    data: Dict[str, Any] = {
        "judul_misa": "",
        "tanggal": "",
        "is_booklet": False,
        "daftar_lagu": {
            "PEMBUKA": "",
            "TUHAN KASIHANILAH": "",
            "KEMULIAAN": "",
            "PERSEMBAHAN": "",
            "KUDUS": "",
            "BAPA KAMI": "",
            "ANAK DOMBA ALLAH": "",
            "KOMUNI": "",
            "PENUTUP": "",
        },
        "has_kemuliaan": False,
        "has_berkat_pengutusan": False,
        "bacaan_1": {"subtitle": "", "body": ""},
        "mazmur": {"refren_image": "", "refren_label": "", "ayat": []},
        "bacaan_2": {"subtitle": "", "body": ""},
        "bait_pengantar_injil": {"ulangan_image": "", "ulangan_label": "", "ayat": []},
        "bacaan_injil": {"subtitle": "", "body": ""},
        "anamnesis_code": "2B",
        "antifon_komuni": "",
        "ritus_khusus": [],
    }

    # Check cover textboxes (Booklet format) for title & date
    if cover_lines:
        title_parts = []
        for cl in cover_lines:
            if re.search(r"\b\d{1,2}\s+(januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|desember)\s+\d{4}\b", cl, re.IGNORECASE):
                data["tanggal"] = cl
            elif cl.lower() != "perayaan ekaristi":
                title_parts.append(cl)
        if title_parts:
            data["judul_misa"] = " — ".join(title_parts[:2])
            data["is_booklet"] = True

    state = "HEADER"
    bacaan_count = 0
    b1_lines: List[str] = []
    b2_lines: List[str] = []
    injil_lines: List[str] = []
    antifon_lines: List[str] = []
    doa_pujian_lines: List[str] = []
    tantum_ergo_lines: List[str] = []
    doa_penutup_lines: List[str] = []
    terpujilah_imgs: List[str] = []
    terpujilah_lines: List[str] = []
    has_pujian_sakramen = False
    has_berkat_sakramen = False

    # Pass 0: Detect Booklet 2-column song tables (works for both .doc adjacent cell lines & .docx table rows)
    TABLE_SONG_LABELS = [
        (r"^(?:nyanyian\s+|lagu\s+)?pembuka$", "PEMBUKA"),
        (r"^tuhan\s+kasihanilah(?:\s+kami)?$", "TUHAN KASIHANILAH"),
        (r"^kemuliaan$", "KEMULIAAN"),
        (r"^(?:nyanyian\s+|lagu\s+|persiapan\s+)?persembahan$", "PERSEMBAHAN"),
        (r"^kudus$", "KUDUS"),
        (r"^bapa\s+kami$", "BAPA KAMI"),
        (r"^anak\s+domba\s+allah$", "ANAK DOMBA ALLAH"),
        (r"^(?:nyanyian\s+|lagu\s+)?komuni$", "KOMUNI"),
        (r"^(?:nyanyian\s+|lagu\s+)?penutup$", "PENUTUP"),
    ]

    def _looks_like_song_val(val: str) -> bool:
        v = _strip_posture_notes(val).strip()
        if not v or len(v) > 36:
            return False
        vl = v.lower()
        if any(vl.startswith(bad) for bad in ("tanda salib", "seruan tobat", "doa ", "liturgi", "ritus", "prefasi", "antifon", "berkat", "homili", "syahadat", "i ", "u ", "l ")):
            return False
        # Matches PS. 637, MB. 123, Konvenas, L. Putut, Rawaseneng, etc.
        if re.search(r"\b(?:PS|MB|KJ)\.?\s*\d+", v, re.IGNORECASE):
            return True
        if len(v.split()) <= 3 and not v.endswith("."):
            return True
        return False

    for idx_i, it in enumerate(items):
        t_clean = _strip_posture_notes(it["text"]).strip()
        if not t_clean:
            continue
        matched_role = None
        same_line_val = ""
        for pat, role in TABLE_SONG_LABELS:
            if re.match(pat, t_clean, re.IGNORECASE):
                matched_role = role
                break
            # Check same-line table row: e.g. "Pembuka PS. 637" or "Bapa Kami Konvenas"
            m_row = re.match(pat[:-1] + r"\s*[:\t ]\s*(.+)$", t_clean, re.IGNORECASE)
            if m_row:
                cand = m_row.group(1).strip()
                if cand and "(" not in cand and _looks_like_song_val(cand):
                    matched_role = role
                    same_line_val = cand
                    break
        if matched_role:
            if same_line_val and not data["daftar_lagu"][matched_role]:
                data["daftar_lagu"][matched_role] = same_line_val
            elif not same_line_val and idx_i + 1 < len(items):
                nxt = _strip_posture_notes(items[idx_i + 1]["text"]).strip()
                if _looks_like_song_val(nxt) and not data["daftar_lagu"][matched_role]:
                    # Make sure next line isn't itself another song label
                    if not any(re.match(p, nxt, re.IGNORECASE) for p, _ in TABLE_SONG_LABELS):
                        data["daftar_lagu"][matched_role] = nxt

    for item in items:
        txt = item["text"]
        low = txt.lower()
        imgs = item["images"]
        any_imgs = item.get("any_images", [])

        # Skip church letterhead lines, dashed page dividers, and leaked page footers
        if any(k in low for k in ("gereja santo yusup", "jl. k.h", "jawa tengah", "mertoyudan@kas.id")):
            continue
        if txt and (re.search(r"[-–—_=]{5,}", txt) or ("| tahun" in low) or ("perayaan ekaristi" in low and "tahun" in low)):
            continue

        # Capture title & date in header
        if state == "HEADER":
            if not data["judul_misa"] and ("perayaan ekaristi" in low or "hari minggu" in low or "hari raya" in low):
                data["judul_misa"] = txt
                continue
            if not data["tanggal"] and re.search(r"(minggu|sabtu|senin|selasa|rabu|kamis|jumat),?\s+\d+", low):
                data["tanggal"] = txt
                continue

        # Extract song numbers anywhere they appear (without overwriting official song-table entries)
        if "nyanyian pembuka" in low or "lagu pembuka" in low:
            code = _extract_code_in_parens(txt)
            if code and not data["daftar_lagu"]["PEMBUKA"]:
                data["daftar_lagu"]["PEMBUKA"] = code
        elif "tuhan kasihanilah" in low and "(" in txt:
            code = _extract_code_in_parens(txt)
            if code and not data["daftar_lagu"]["TUHAN KASIHANILAH"]:
                data["daftar_lagu"]["TUHAN KASIHANILAH"] = code
        elif "kemuliaan" in low:
            data["has_kemuliaan"] = True
            code = _extract_code_in_parens(txt)
            if code and not data["daftar_lagu"]["KEMULIAAN"]:
                data["daftar_lagu"]["KEMULIAAN"] = code
        elif re.search(r"\bkudus\b", low) and "(" in txt:
            code = _extract_code_in_parens(txt)
            if code and not data["daftar_lagu"]["KUDUS"]:
                data["daftar_lagu"]["KUDUS"] = code
        elif "bapa kami" in low and "(" in txt:
            code = _extract_code_in_parens(txt)
            if code and not data["daftar_lagu"]["BAPA KAMI"]:
                data["daftar_lagu"]["BAPA KAMI"] = code
        elif "anak domba allah" in low and "(" in txt:
            code = _extract_code_in_parens(txt)
            if code and not data["daftar_lagu"]["ANAK DOMBA ALLAH"]:
                data["daftar_lagu"]["ANAK DOMBA ALLAH"] = code
        elif re.match(r"^komuni\b", low) and "(" in txt:
            code = _extract_code_in_parens(txt)
            if code and not data["daftar_lagu"]["KOMUNI"]:
                data["daftar_lagu"]["KOMUNI"] = code
        elif "nyanyian penutup" in low or "lagu penutup" in low:
            code = _extract_code_in_parens(txt)
            if code and not data["daftar_lagu"]["PENUTUP"]:
                data["daftar_lagu"]["PENUTUP"] = code

        if "berkat dan pengutusan" in low:
            data["has_berkat_pengutusan"] = True

        # Detect Anamnesis code e.g. "Anamnesis (1A)", "Anamnesis 2(B)", or "Anamnesis 2B"
        if "anamnesis" in low:
            m = re.search(r"\b([1-3])\s*\(?([AB])\)?\b", txt, flags=re.IGNORECASE)
            if m:
                data["anamnesis_code"] = (m.group(1) + m.group(2)).upper()

        # Section state transitions
        if re.search(r"^(?:l\s+)?(?:pembacaan|bacaan)\s+dari\b", low) or re.match(r"^bacaan\s*(i|1|ii|2)\b", low):
            bacaan_count += 1
            subtitle = _strip_speaker_prefix(txt)
            if bacaan_count == 1:
                state = "BACAAN_1"
                data["bacaan_1"]["subtitle"] = subtitle
            else:
                state = "BACAAN_2"
                data["bacaan_2"]["subtitle"] = subtitle
            continue

        if "mazmur tanggapan" in low:
            state = "MAZMUR"
            if imgs and not data["mazmur"]["refren_image"]:
                data["mazmur"]["refren_image"] = imgs[0]
            continue

        if "bait pengantar injil" in low:
            state = "BAIT_INJIL"
            if imgs and not data["bait_pengantar_injil"]["ulangan_image"]:
                data["bait_pengantar_injil"]["ulangan_image"] = imgs[0]
            continue

        if "bacaan injil" in low or re.search(r"inilah injil\b", low):
            state = "INJIL"
            m = re.split(r"[–—\-:]", txt, maxsplit=1)
            if len(m) > 1 and m[1].strip():
                data["bacaan_injil"]["subtitle"] = m[1].strip()
            else:
                data["bacaan_injil"]["subtitle"] = txt
            continue

        if re.match(r"^homili\b", low) or re.match(r"^syahadat\b", low) or re.match(r"^doa umat\b", low):
            state = "OTHER"
            continue

        if "antifon komuni" in low:
            state = "ANTIFON_KOMUNI"
            continue

        if "doa sesudah komuni" in low or "doa ardas" in low or "ritus penutup" in low:
            state = "OTHER"
            continue

        # Booklet special rites (e.g. Pujian Sakramen Mahakudus / Adorasi Jumat Pertama)
        if "pujian sakramen mahakudus" in low:
            has_pujian_sakramen = True
            data["is_booklet"] = True
            state = "PUJIAN_SAKRAMEN"
            continue

        if state in ("PUJIAN_SAKRAMEN", "LAGU_PENGANTAR", "DOA_PUJIAN", "TANTUM_ERGO", "DOA_PENUTUP", "DOA_TERPUJILAH", "OTHER"):
            if "lagu pengantar" in low:
                state = "LAGU_PENGANTAR"
                continue
            if low.startswith("doa pujian"):
                state = "DOA_PUJIAN"
                continue
            if low.startswith("tantum ergo"):
                code = _extract_code_in_parens(txt)
                if code:
                    ps_m = re.search(r"(PS\.?\s*\d+|MB\.?\s*\d+)", code, re.IGNORECASE)
                    data["daftar_lagu"]["TANTUM ERGO"] = ps_m.group(1) if ps_m else code
                state = "TANTUM_ERGO"
                continue
            if low.startswith("doa penutup"):
                state = "DOA_PENUTUP"
                continue
            if "berkat sakramen mahakudus" in low:
                has_berkat_sakramen = True
                state = "OTHER"
                continue
            if "doa terpujilah allah" in low:
                state = "DOA_TERPUJILAH"
                if any_imgs:
                    terpujilah_imgs.extend(any_imgs)
                continue

        # Collect content per state
        if state == "BACAAN_1":
            if "demikianlah sabda tuhan" in low or "syukur kepada allah" in low:
                state = "OTHER"
                continue
            if txt:
                b1_lines.append(_strip_speaker_prefix(txt))

        elif state == "MAZMUR":
            if imgs and not data["mazmur"]["refren_image"]:
                data["mazmur"]["refren_image"] = imgs[0]
            if not txt:
                continue
            if low.startswith("refren") or low.startswith("ulangan"):
                data["mazmur"]["refren_label"] = txt
                continue
            if re.match(r"^ayat\s*:?$", low):
                continue
            cleaned_v = clean_liturgical_text(txt)
            if cleaned_v:
                data["mazmur"]["ayat"].append(cleaned_v)

        elif state == "BACAAN_2":
            if "demikianlah sabda tuhan" in low or "syukur kepada allah" in low:
                state = "OTHER"
                continue
            if txt:
                b2_lines.append(_strip_speaker_prefix(txt))

        elif state == "BAIT_INJIL":
            if imgs and not data["bait_pengantar_injil"]["ulangan_image"]:
                data["bait_pengantar_injil"]["ulangan_image"] = imgs[0]
            if not txt:
                continue
            if low.startswith("ulangan") or low.startswith("refren"):
                data["bait_pengantar_injil"]["ulangan_label"] = txt
                continue
            if re.match(r"^ayat\s*:?$", low):
                continue
            cleaned_v = clean_liturgical_text(txt)
            if cleaned_v:
                data["bait_pengantar_injil"]["ayat"].append(cleaned_v)

        elif state == "INJIL":
            if "demikianlah sabda tuhan" in low or "terpujilah kristus" in low:
                state = "OTHER"
                continue
            if txt:
                injil_lines.append(_strip_speaker_prefix(txt))

        elif state == "ANTIFON_KOMUNI":
            if txt:
                antifon_lines.append(_strip_speaker_prefix(txt))

        elif state == "LAGU_PENGANTAR":
            if txt:
                ps_m = re.search(r"(PS\.?\s*\d+|MB\.?\s*\d+)", txt, re.IGNORECASE)
                if ps_m:
                    data["daftar_lagu"]["ADORASI"] = ps_m.group(1)

        elif state == "DOA_PUJIAN":
            if not txt or "(waktu hening)" in low:
                continue
            doa_pujian_lines.append(_format_speaker_line(txt))

        elif state == "TANTUM_ERGO":
            if not txt or low.startswith("selama dikidungkan") or "(waktu hening)" in low:
                continue
            tantum_ergo_lines.append(clean_liturgical_text(txt.lstrip("•·-– ")))

        elif state == "DOA_PENUTUP":
            if not txt:
                continue
            if "marilah kita berdoa" in low:
                state = "OTHER"
                continue
            doa_penutup_lines.append(_format_speaker_line(txt))

        elif state == "DOA_TERPUJILAH":
            # Stop immediately when Nyanyian Penutup or the song table begins
            if any(k in low for k in ("nyanyian penutup", "lagu penutup", "nyanyian", "pembuka", "ritus penutup")):
                state = "OTHER"
                continue
            if any_imgs:
                terpujilah_imgs.extend(any_imgs)
            elif txt and not re.match(r"^\(berlutut\)$", low):
                terpujilah_lines.append(_format_speaker_line(txt))

    # Fallback only if a legacy .doc had no OfficeArt position anchors for Mazmur/Alleluya
    if doc_fallback_notasi:
        if not data["mazmur"]["refren_image"]:
            data["mazmur"]["refren_image"] = doc_fallback_notasi[0]
        if len(doc_fallback_notasi) >= 2 and not data["bait_pengantar_injil"]["ulangan_image"]:
            for cand in doc_fallback_notasi:
                if cand != data["mazmur"]["refren_image"]:
                    data["bait_pengantar_injil"]["ulangan_image"] = cand
                    break

    # Build ritus_khusus list for Booklet special rites
    if has_pujian_sakramen:
        data["ritus_khusus"].append({"kind": "cue", "title": "PUJIAN SAKRAMEN MAHAKUDUS", "body": ""})
    if doa_pujian_lines:
        data["ritus_khusus"].append({"kind": "dialogue", "title": "DOA PUJIAN", "lines": doa_pujian_lines})
    if tantum_ergo_lines:
        data["ritus_khusus"].append({"kind": "song", "title": "TANTUM ERGO", "stanzas": tantum_ergo_lines})
    if doa_penutup_lines:
        data["ritus_khusus"].append({"kind": "dialogue_lower", "title": "DOA PENUTUP", "lines": doa_penutup_lines})
    if has_berkat_sakramen:
        data["ritus_khusus"].append({"kind": "cue", "title": "BERKAT SAKRAMEN MAHAKUDUS", "body": ""})
    if terpujilah_imgs:
        data["ritus_khusus"].append({
            "kind": "notasi",
            "title": "DOA TERPUJILAH ALLAH",
            "images": terpujilah_imgs,
            "lines": [],
        })
    elif has_berkat_sakramen or terpujilah_lines:
        data["ritus_khusus"].append({"kind": "cue", "title": "DOA TERPUJILAH ALLAH", "body": ""})

    # For Bacaan 1, Bacaan 2, Injil: often the 1st short line is the italic theme summary
    # (e.g. "Aku bersukaria di dalam Tuhan."). If there are >= 2 lines and line 1 is short (< 140 chars)
    # while line 2 is the actual reading, skip the theme summary just like the sample PPT!
    def _finalize_reading(lines: List[str]) -> str:
        if len(lines) >= 2 and len(lines[0]) < 150 and len(lines[1]) > 140:
            lines = lines[1:]
        return clean_liturgical_text(" ".join(lines))

    data["bacaan_1"]["body"] = _finalize_reading(b1_lines)
    data["bacaan_2"]["body"] = _finalize_reading(b2_lines)
    data["bacaan_injil"]["body"] = _finalize_reading(injil_lines)
    data["antifon_komuni"] = clean_liturgical_text(" ".join(antifon_lines))

    return data


def _try_parse_petugas_table(txt: str, is_jawa: bool) -> Optional[Dict[str, str]]:
    """Convert 'Petugas tata laksana ...' sentence into a clean 2-column table block."""
    low = txt.lower()
    if "petugas tata laksana" not in low and "tata laksana" not in low:
        return None
    parts = re.split(r"petugas\s+tata\s+laksana\s*:?\s*", txt, maxsplit=1, flags=re.IGNORECASE)
    if len(parts) < 2:
        return None
    header_info = parts[0].strip().rstrip(".")
    schedule_str = parts[1].strip().rstrip(".")
    raw_entries = [e.strip() for e in schedule_str.split(",") if e.strip()]
    if len(raw_entries) < 2:
        return None

    rows: List[str] = []
    if header_info:
        rows.append(header_info)
    last_day = ""
    for entry in raw_entries:
        # Match patterns like "Sabtu KTM", "Minggu pk 06.00 Lingkungan Mangunan", "pk 08.00 lingkungan Pandansari Utara"
        m = re.match(
            r"^(?:(Sabtu|Minggu|Senin|Selasa|Rabu|Kamis|Jumat)\s+)?((?:pk\.?|jam)\s*\d{1,2}[.:]\d{2})?\s*(.+)$",
            entry,
            flags=re.IGNORECASE,
        )
        if m:
            day = (m.group(1) or "").strip()
            time_str = (m.group(2) or "").strip()
            who = (m.group(3) or "").strip()
            if day:
                last_day = day.capitalize()
            if not day and time_str and last_day:
                label = f"{last_day} {time_str}"
            elif day and time_str:
                label = f"{day.capitalize()} {time_str}"
            elif day:
                label = day.capitalize()
            else:
                label = time_str or "Petugas"
            # Remove leading 'Lingkungan' so it displays concisely (e.g. 'Mangunan', 'Pandansari Utara')
            who = re.sub(r"^\s*lingkungan\s+", "", who, flags=re.IGNORECASE).strip()
            rows.append(f"{label}\t{who}")
        else:
            rows.append(entry)

    if len(rows) <= 1:
        return None
    return {
        "kind": "kolekte",
        "title": "Petugas Tata Laksana",
        "body": "\n".join(rows),
    }


def _parse_warta_session_lines(title: str, lines: List[str]) -> List[Dict[str, str]]:
    """Convert raw lines of one Warta/Pawartos session into structured announcement blocks."""
    blocks: List[Dict[str, str]] = []
    is_jawa = "pawartos" in title.lower()
    section_title = "PAWARTOS PAROKI" if is_jawa else "WARTA PAROKI"

    # First slide: Section header
    blocks.append({"kind": "header", "title": section_title, "body": ""})

    in_marriage = False
    marriage_sub = ""
    in_kolekte = False
    kolekte_groups: List[Dict[str, Any]] = []
    current_kgroup: Optional[Dict[str, Any]] = None
    in_gladi = False
    gladi_lines: List[str] = []

    def _flush_gladi():
        nonlocal in_gladi, gladi_lines
        if gladi_lines:
            blocks.append({"kind": "text", "title": "", "body": "\n".join(gladi_lines)})
            gladi_lines = []
        in_gladi = False

    for raw in lines:
        txt = re.sub(r"[ \t]+", " ", raw.replace("\xa0", " ")).strip()
        if not txt:
            continue
        low = txt.lower()

        # Kolekte section start
        if low.startswith("kolekte dan sumbangan") or low.startswith("kolekte lan sumbangan"):
            _flush_gladi()
            in_marriage = False
            in_kolekte = True
            continue

        if in_kolekte:
            # Check if this is a numeric Rp line or a sub-heading (e.g. "Misa Sabtu 5 Desember...")
            has_rp = bool(re.search(r"\brp\.?\s*[\d.,]+", low))
            if not has_rp:
                current_kgroup = {"heading": txt, "rows": []}
                kolekte_groups.append(current_kgroup)
            else:
                m = re.split(r"\s*:?\s*(?=Rp\b)", txt, maxsplit=1, flags=re.IGNORECASE)
                if len(m) == 2:
                    label = m[0].strip().rstrip(":").strip()
                    val = re.sub(r"\s+", " ", m[1]).strip()
                    row_str = f"{label}\t{val}"
                else:
                    label = txt
                    row_str = txt

                # Detect standalone kolekte/sumbangan sources (e.g. "Kolekte Sabtu Imam...", "Sumbangan peduli...")
                # so they do NOT get lumped under a previous Mass heading like "Kolekte Jumat Pertama"
                lbl_low = label.lower()
                is_sub_item = bool(
                    re.match(r"^kolekte\s*(i|ii|1|2|iii|3)\b", lbl_low)
                    or "cetak teks" in lbl_low
                    or lbl_low.startswith("parkir")
                )
                if current_kgroup is not None and not is_sub_item and current_kgroup["rows"]:
                    # Start a clean standalone slide without a redundant sub-header
                    if current_kgroup["heading"] != "":
                        current_kgroup = {"heading": "", "rows": []}
                        kolekte_groups.append(current_kgroup)
                elif current_kgroup is None:
                    current_kgroup = {"heading": "", "rows": []}
                    kolekte_groups.append(current_kgroup)

                current_kgroup["rows"].append(row_str)
            continue

        # Marriage section detection
        if any(k in low for k in ("pengumuman perkawinan", "pawartos manten")):
            _flush_gladi()
            in_marriage = True
            marriage_sub = txt
            continue

        if in_marriage:
            # Sub-headings like "Pengumuman yang pertama :" / "Pawartos kaping sepisan :"
            if re.match(r"^(?:pengumuman|pawartos)\s+(?:ingkang\s+|yang\s+)?kaping|^(?:pengumuman|pawartos)\s+yang\s+", low):
                marriage_sub = txt
                continue
            # Closing marriage obligation note
            if any(k in low for k in ("halangan perkawinan", "alangan panampining", "romo paroki")):
                # Attach to last marriage slide if exists
                if blocks and blocks[-1]["kind"] == "marriage":
                    blocks[-1]["body"] = blocks[-1]["body"] + "\n\n" + txt
                else:
                    blocks.append({"kind": "text", "title": "", "body": txt})
                in_marriage = False
                marriage_sub = ""
                continue
            # Check if still a marriage couple entry (contains "dengan" or "kaliyan")
            if " dengan " in low or " kaliyan " in low:
                header = marriage_sub.rstrip(":").strip() if marriage_sub else ("Pawartos Manten" if is_jawa else "Pengumuman Perkawinan")
                blocks.append({"kind": "marriage", "title": header, "body": txt})
                continue
            else:
                in_marriage = False
                marriage_sub = ""

        # Group "Jadwal Gladi Bersih" multi-line block together
        if low.startswith("jadwal gladi"):
            in_gladi = True
            gladi_lines = [txt]
            continue
        if in_gladi:
            if len(gladi_lines) < 5:
                gladi_lines.append(txt)
                if "dimohon untuk hadir" in low or "supados rawuh" in low:
                    _flush_gladi()
                continue
            else:
                _flush_gladi()

        # Convert Petugas Tata Laksana into a clean 2-column table
        petugas_blk = _try_parse_petugas_table(txt, is_jawa)
        if petugas_blk:
            blocks.append(petugas_blk)
            continue

        blocks.append({"kind": "text", "title": "", "body": txt})

    _flush_gladi()

    # Append Kolekte slides: 1 slide per distinct Kolekte source so sources never mix
    k_title = "Kolekte lan Sumbangan" if is_jawa else "Kolekte dan Sumbangan"
    for grp in kolekte_groups:
        if not grp["rows"]:
            continue
        entry_lines = ([grp["heading"]] if grp["heading"] else []) + grp["rows"]
        blocks.append({"kind": "kolekte", "title": k_title, "body": "\n".join(entry_lines)})

    return blocks


def parse_warta_paroki_docx(file_bytes: bytes) -> List[Dict[str, Any]]:
    """Parse a Warta Paroki (.docx or legacy .doc) containing one or more Mass sessions."""
    if is_docx_zip(file_bytes):
        doc = Document(io.BytesIO(file_bytes))
        raw_paragraphs = [re.sub(r"[ \t]+", " ", p.text.replace("\xa0", " ")).strip() for p in doc.paragraphs]
    else:
        raw_paragraphs, _ = extract_doc_paragraphs_and_images(file_bytes)

    sessions: List[Dict[str, Any]] = []
    current_title: Optional[str] = None
    current_lines: List[str] = []

    for txt in raw_paragraphs:
        if not txt:
            continue
        low = txt.lower()
        # Skip church letterhead
        if any(k in low for k in ("gereja santo yusup", "jl. k.h", "jawa tengah", "mertoyudan@kas.id")):
            continue
        if re.match(r"^(?:warta|pawartos)\s+paroki\b", low):
            if current_title is not None:
                sessions.append({
                    "id": f"session_{len(sessions)}",
                    "title": current_title,
                    "blocks": _parse_warta_session_lines(current_title, current_lines),
                })
            current_title = txt
            current_lines = []
        else:
            if current_title is None:
                current_title = "WARTA PAROKI"
            current_lines.append(txt)

    if current_title is not None:
        sessions.append({
            "id": f"session_{len(sessions)}",
            "title": current_title,
            "blocks": _parse_warta_session_lines(current_title, current_lines),
        })

    return sessions
