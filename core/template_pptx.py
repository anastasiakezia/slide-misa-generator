"""Inspect and clone slides from a user-uploaded Canva/PowerPoint (.pptx) template."""

import copy
import io
from pathlib import Path
from typing import Any, Dict, List, Optional

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn

BLIP_TAG = qn("a:blip")
EMBED_ATTR = qn("r:embed")


def _slide_text_summary(slide) -> str:
    texts = []
    for sh in slide.shapes:
        if sh.has_text_frame:
            t = " ".join(sh.text_frame.text.split()).strip()
            if t:
                texts.append(t)
    joined = " | ".join(texts)
    return joined[:70] + ("…" if len(joined) > 70 else "")


def _is_green_slide(slide) -> bool:
    """Detect if a slide is a plain green chroma-key separator slide."""
    has_text = any(sh.has_text_frame and sh.text_frame.text.strip() for sh in slide.shapes)
    if has_text:
        return False
    if len(slide.shapes) == 0:
        try:
            rgb = slide.background.fill.fore_color.rgb
            if rgb and rgb[1] > 180 and rgb[0] < 90 and rgb[2] < 90:
                return True
        except Exception:
            pass
    return False


def inspect_template_pptx(pptx_path: Path) -> Dict[str, Any]:
    """Return slide list and smart auto-mapping for an uploaded .pptx template."""
    prs = Presentation(str(pptx_path))
    slides_info: List[Dict[str, Any]] = []

    auto_map: Dict[str, Optional[int]] = {
        "full_ribbon": None,
        "full_plain": None,
        "right_ribbon": None,
        "right_plain": None,
        "lower_ribbon": None,
        "lower_plain": None,
        "qris": None,
        "green": None,
    }

    for idx, slide in enumerate(prs.slides):
        summary = _slide_text_summary(slide)
        low = summary.lower()
        is_green = _is_green_slide(slide)
        pic_count = sum(1 for sh in slide.shapes if sh.shape_type == 13)  # MSO_SHAPE_TYPE.PICTURE
        slides_info.append({
            "index": idx,
            "label": f"Slide {idx + 1}" + (f" — {summary}" if summary else (" — (Green / Kosong)" if is_green else (f" — (Gambar ×{pic_count})" if pic_count else " — (Grafis / Tanpa Teks)"))),
            "is_green": is_green,
        })

        # Smart heuristic auto-mapping from slide content
        if is_green and auto_map["green"] is None:
            auto_map["green"] = idx
        elif (any(k in low for k in ("qris", "kolekte 1", "kolekte 2")) or (not summary and pic_count >= 2)) and auto_map["qris"] is None:
            auto_map["qris"] = idx
        elif any(k in low for k in ("bacaan 1", "bacaan 2", "bacaan injil", "daftar lagu", "doa ardas")):
            if auto_map["right_ribbon"] is None:
                auto_map["right_ribbon"] = idx
            if auto_map["full_ribbon"] is None:
                auto_map["full_ribbon"] = idx
        elif any(k in low for k in ("warta paroki", "kolekte", "anamnesis")):
            if auto_map["right_plain"] is None:
                auto_map["right_plain"] = idx
            if auto_map["full_plain"] is None:
                auto_map["full_plain"] = idx
        elif any(k in low for k in ("syahadat", "doa umat", "kudus", "anak domba", "antifon", "panggilan", "kau raja")):
            if auto_map["lower_ribbon"] is None:
                auto_map["lower_ribbon"] = idx
        elif any(k in low for k in ("seruan tobat", "tuhan kasihanilah", "kemuliaan", "doa kolekta", "bapa kami", "berkat")):
            if auto_map["lower_plain"] is None:
                auto_map["lower_plain"] = idx

    # If template has only 1-6 clean slides with no sample text, map sequentially as sensible fallback
    n = len(slides_info)
    if n >= 1 and all(v is None for v in auto_map.values()):
        auto_map["full_ribbon"] = 0
        auto_map["right_ribbon"] = 0
        auto_map["full_plain"] = min(1, n - 1)
        auto_map["right_plain"] = min(1, n - 1)
        auto_map["lower_ribbon"] = min(2, n - 1)
        auto_map["lower_plain"] = min(3, n - 1)

    return {
        "slide_count": n,
        "slides": slides_info,
        "auto_map": auto_map,
    }


def clone_template_slide_decor(src_slide, dst_slide):
    """Copy background and all non-text graphic/picture shapes from src_slide onto dst_slide."""
    # 1. Copy slide background XML (and remap any background image relationship)
    src_bg = src_slide._element.cSld.find(qn("p:bg"))
    if src_bg is not None:
        bg_copy = copy.deepcopy(src_bg)
        _remap_blips(bg_copy, src_slide.part, dst_slide.part)
        dst_csld = dst_slide._element.cSld
        old_bg = dst_csld.find(qn("p:bg"))
        if old_bg is not None:
            dst_csld.remove(old_bg)
        dst_csld.insert(0, bg_copy)

    # 2. Copy graphic/image shapes (skip pure text boxes so old sample text doesn't remain)
    dst_spTree = dst_slide.shapes._spTree
    for sh in src_slide.shapes:
        # Keep pictures, groups, and filled shapes; if a shape is a pure text box with text, skip it
        is_pure_textbox = (
            sh.shape_type == 17  # MSO_SHAPE_TYPE.TEXT_BOX
            or (sh.has_text_frame and sh.shape_type == 1 and sh.fill.type is None)
        )
        if is_pure_textbox:
            continue

        el_copy = copy.deepcopy(sh._element)
        # Clear any leftover text inside decorative shapes (like ribbon shapes with sample title)
        for txBody in el_copy.iter(qn("p:txBody")):
            for t_el in txBody.iter(qn("a:t")):
                t_el.text = ""
        _remap_blips(el_copy, src_slide.part, dst_slide.part)
        dst_spTree.append(el_copy)


def _remap_blips(xml_el, src_part, dst_part):
    """Copy embedded image blobs from src_part to dst_part and rewrite r:embed IDs."""
    for blip in xml_el.iter(BLIP_TAG):
        r_id = blip.get(EMBED_ATTR)
        if not r_id or r_id not in src_part.rels:
            continue
        img_part = src_part.rels[r_id].target_part
        image_bytes = img_part.blob
        _, new_rid = dst_part.get_or_add_image_part(io.BytesIO(image_bytes))
        blip.set(EMBED_ATTR, new_rid)


def delete_slide(prs: Presentation, slide_index: int):
    """Remove a slide cleanly from a Presentation by index."""
    sldIdLst = prs.slides._sldIdLst
    sldId = list(sldIdLst)[slide_index]
    rId = sldId.rId
    prs.part.drop_rel(rId)
    sldIdLst.remove(sldId)
