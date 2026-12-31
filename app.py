"""FastAPI server for Slide Misa vMix Generator (Gereja St. Yusup Pekerja Mertoyudan)."""

import base64
import io
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel

from core.deck_assembler import assemble_deck
from core.docx_parser import parse_teks_misa_docx, parse_warta_paroki_docx
from core.overlay_assets import ensure_overlays
from core.pptx_builder import build_pptx
from core.template_pptx import inspect_template_pptx

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = Path("/tmp/slide_misa_assets") if os.environ.get("VERCEL") else (BASE_DIR / "assets")
STATIC_DIR = BASE_DIR / "static"

ensure_overlays(ASSETS_DIR)

app = FastAPI(title="Slide Misa Generator")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _load_saved_qris() -> List[str]:
    result: List[str] = []
    for slot in (1, 2):
        p = ASSETS_DIR / f"qris_{slot}.png"
        if p.exists():
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            result.append(f"data:image/png;base64,{b64}")
        else:
            result.append("")
    return result


@app.get("/")
def index():
    return FileResponse(
        str(STATIC_DIR / "index.html"),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


DRAFT_FILE = ASSETS_DIR / "draft_state.json"


@app.get("/api/draft")
def get_draft():
    if not DRAFT_FILE.exists():
        return {"ok": True, "draft": None}
    try:
        return {"ok": True, "draft": json.loads(DRAFT_FILE.read_text(encoding="utf-8"))}
    except Exception:
        return {"ok": True, "draft": None}


@app.post("/api/draft")
def save_draft(payload: Dict[str, Any]):
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    DRAFT_FILE.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return {"ok": True}


@app.delete("/api/draft")
def clear_draft():
    if DRAFT_FILE.exists():
        DRAFT_FILE.unlink()
    return {"ok": True}


@app.get("/api/qris")
def get_qris():
    imgs = _load_saved_qris()
    return {"qris_1": imgs[0], "qris_2": imgs[1]}


@app.post("/api/qris/{slot}")
async def upload_qris(slot: int, file: UploadFile = File(...)):
    if slot not in (1, 2):
        raise HTTPException(status_code=400, detail="Slot harus 1 atau 2")
    raw = await file.read()
    try:
        with Image.open(io.BytesIO(raw)) as im:
            out = io.BytesIO()
            im.convert("RGBA").save(out, format="PNG")
            (ASSETS_DIR / f"qris_{slot}.png").write_bytes(out.getvalue())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"File gambar tidak valid: {exc}")
    imgs = _load_saved_qris()
    return {"qris_1": imgs[0], "qris_2": imgs[1]}


@app.delete("/api/qris/{slot}")
def delete_qris(slot: int):
    if slot not in (1, 2):
        raise HTTPException(status_code=400, detail="Slot harus 1 atau 2")
    p = ASSETS_DIR / f"qris_{slot}.png"
    if p.exists():
        p.unlink()
    imgs = _load_saved_qris()
    return {"qris_1": imgs[0], "qris_2": imgs[1]}


@app.post("/api/parse-misa")
async def api_parse_misa(file: UploadFile = File(...)):
    fname = (file.filename or "").lower()
    if fname.endswith(".doc"):
        raise HTTPException(status_code=400, detail="File masih format Word lama (.doc). Buka di Word lalu Save As sebagai .docx dulu ya.")
    if not fname.endswith(".docx"):
        raise HTTPException(status_code=400, detail="Mohon upload file Word (.docx)")
    raw = await file.read()
    try:
        parsed = parse_teks_misa_docx(raw)
        return {"ok": True, "filename": file.filename, "data": parsed}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal membaca Teks Misa: {exc}")


@app.post("/api/parse-warta")
async def api_parse_warta(file: UploadFile = File(...)):
    fname = (file.filename or "").lower()
    if fname.endswith(".doc"):
        raise HTTPException(status_code=400, detail="File masih format Word lama (.doc). Buka di Word lalu Save As sebagai .docx dulu ya.")
    if not fname.endswith(".docx"):
        raise HTTPException(status_code=400, detail="Mohon upload file Word (.docx)")
    raw = await file.read()
    try:
        sessions = parse_warta_paroki_docx(raw)
        return {"ok": True, "filename": file.filename, "sessions": sessions}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal membaca Warta Paroki: {exc}")


class AssembleRequest(BaseModel):
    misa: Optional[Dict[str, Any]] = None
    warta_blocks: Optional[List[Dict[str, str]]] = None
    songs: Optional[Dict[str, Dict[str, str]]] = None
    options: Optional[Dict[str, Any]] = None


@app.post("/api/assemble")
def api_assemble(req: AssembleRequest):
    qris = [q for q in _load_saved_qris() if q]
    slides = assemble_deck(
        misa=req.misa,
        warta_blocks=req.warta_blocks,
        songs=req.songs,
        options=req.options,
        qris_images=qris,
    )
    return {"ok": True, "count": len(slides), "slides": slides}


VALID_OVERLAYS = ("right_ribbon", "right_plain", "lower_ribbon", "lower_plain", "full_ribbon", "full_plain")


@app.post("/api/overlay/{kind}")
async def upload_overlay(kind: str, file: UploadFile = File(...)):
    if kind not in VALID_OVERLAYS:
        raise HTTPException(status_code=400, detail="Jenis overlay tidak valid")
    raw = await file.read()
    try:
        with Image.open(io.BytesIO(raw)) as im:
            out = io.BytesIO()
            im.convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS).save(out, format="PNG")
            (ASSETS_DIR / f"overlay_{kind}.png").write_bytes(out.getvalue())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gambar overlay tidak valid: {exc}")
    return {"ok": True, "kind": kind}


@app.post("/api/overlays/reset")
def reset_overlays():
    for kind in VALID_OVERLAYS:
        p = ASSETS_DIR / f"overlay_{kind}.png"
        if p.exists():
            p.unlink()
    ensure_overlays(ASSETS_DIR)
    return {"ok": True}


CUSTOM_TEMPLATE_FILE = ASSETS_DIR / "custom_template.pptx"
TEMPLATE_META_FILE = ASSETS_DIR / "custom_template_meta.json"


@app.get("/api/template-pptx")
def get_template_pptx():
    if not CUSTOM_TEMPLATE_FILE.exists():
        return {"ok": True, "active": False, "meta": None}
    meta = inspect_template_pptx(CUSTOM_TEMPLATE_FILE)
    if TEMPLATE_META_FILE.exists():
        try:
            saved = json.loads(TEMPLATE_META_FILE.read_text(encoding="utf-8"))
            meta["filename"] = saved.get("filename", "Template_Canva.pptx")
            if saved.get("map"):
                meta["map"] = saved["map"]
        except Exception:
            pass
    return {"ok": True, "active": True, "meta": meta}


@app.post("/api/template-pptx")
async def upload_template_pptx(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".pptx"):
        raise HTTPException(status_code=400, detail="Mohon upload file PowerPoint (.pptx)")
    raw = await file.read()
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    CUSTOM_TEMPLATE_FILE.write_bytes(raw)
    try:
        meta = inspect_template_pptx(CUSTOM_TEMPLATE_FILE)
    except Exception as exc:
        CUSTOM_TEMPLATE_FILE.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"File .pptx tidak valid: {exc}")
    meta["filename"] = file.filename
    meta["map"] = meta["auto_map"]
    TEMPLATE_META_FILE.write_text(json.dumps({"filename": file.filename, "map": meta["map"]}), encoding="utf-8")
    return {"ok": True, "active": True, "meta": meta}


@app.delete("/api/template-pptx")
def delete_template_pptx():
    CUSTOM_TEMPLATE_FILE.unlink(missing_ok=True)
    TEMPLATE_META_FILE.unlink(missing_ok=True)
    return {"ok": True, "active": False}


class ExportRequest(BaseModel):
    slides: List[Dict[str, Any]]
    green_hex: str = "#00B050"
    font_name: str = "Calibri"
    font_sizes: Optional[Dict[str, int]] = None
    template_map: Optional[Dict[str, Optional[int]]] = None
    theme: Optional[Dict[str, Any]] = None
    filename: str = "Slide_Misa_vMix.pptx"


@app.post("/api/export-pptx")
def api_export_pptx(req: ExportRequest):
    if not req.slides:
        raise HTTPException(status_code=400, detail="Daftar slide masih kosong")
    use_tpl = CUSTOM_TEMPLATE_FILE if CUSTOM_TEMPLATE_FILE.exists() else None
    tmap = req.template_map
    if use_tpl and tmap is not None:
        try:
            saved = json.loads(TEMPLATE_META_FILE.read_text(encoding="utf-8")) if TEMPLATE_META_FILE.exists() else {}
            saved["map"] = tmap
            TEMPLATE_META_FILE.write_text(json.dumps(saved), encoding="utf-8")
        except Exception:
            pass
    pptx_bytes = build_pptx(
        slides_data=req.slides,
        assets_dir=ASSETS_DIR,
        green_hex=req.green_hex,
        font_name=req.font_name,
        font_sizes=req.font_sizes,
        template_pptx_path=use_tpl,
        template_map=tmap,
        theme=req.theme,
    )
    safe_name = re.sub(r"[^A-Za-z0-9._\- ]+", "", req.filename or "Slide_Misa_vMix.pptx").strip()
    if not safe_name.lower().endswith(".pptx"):
        safe_name += ".pptx"
    return Response(
        content=pptx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )
