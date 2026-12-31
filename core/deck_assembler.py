"""Assemble parsed Teks Misa, Warta Paroki, and Song Lyrics into ordered vMix slides."""

from typing import Any, Dict, List, Optional

from core.presets import (
    ANAK_DOMBA_ALLAH_SLIDES,
    ANAMNESIS_PRESETS,
    DOA_ARDAS_KAS_IX,
    DOA_UMAT_TANGGAPAN,
    KUDUS_SLIDES,
    PERSIAPAN_PERSEMBAHAN_TANGGAPAN,
    SYAHADAT_PARA_RASUL,
)
from core.text_splitter import split_song_lyrics, split_text_smart


def _slide(
    section: str,
    layout: str,
    title: str = "",
    subtitle: str = "",
    body: str = "",
    image_b64: str = "",
    qris_images: Optional[List[str]] = None,
) -> Dict[str, Any]:
    return {
        "section": section,
        "layout": layout,
        "title": title,
        "subtitle": subtitle,
        "body": body,
        "image_b64": image_b64,
        "qris_images": qris_images or [],
    }


def _green_slide(after_section: str) -> Dict[str, Any]:
    return _slide(section=f"Green ({after_section})", layout="green", title="GREEN SLIDE (vMix)")


def assemble_deck(
    misa: Optional[Dict[str, Any]],
    warta_blocks: Optional[List[Dict[str, str]]] = None,
    songs: Optional[Dict[str, Dict[str, str]]] = None,
    options: Optional[Dict[str, Any]] = None,
    qris_images: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Build full ordered list of slides with optional vMix green slides between sections."""
    opts = options or {}
    insert_green = opts.get("insert_green", True)
    include_doa_ardas_awal = opts.get("include_doa_ardas_awal", False)
    include_doa_ardas_akhir = opts.get("include_doa_ardas_akhir", True)
    include_qris = opts.get("include_qris", False)
    max_chars_right = int(opts.get("max_chars_right", 230))
    max_chars_lower = int(opts.get("max_chars_lower", 145))

    songs = songs or {}
    slides: List[Dict[str, Any]] = []

    def add_section(section_name: str, section_slides: List[Dict[str, Any]]):
        if not section_slides:
            return
        if insert_green and slides and slides[-1]["layout"] != "green":
            slides.append(_green_slide(section_name))
        slides.extend(section_slides)

    # Start with a green slide for clean vMix cue-in if requested
    if insert_green:
        slides.append(_green_slide("Awal"))

    # 1. DAFTAR LAGU MISA (Panel Kanan + Pita Merah)
    if misa and misa.get("daftar_lagu"):
        lagu_lines = []
        for k, v in misa["daftar_lagu"].items():
            if v:
                lagu_lines.append(f"{k}\t: {v}")
        if lagu_lines:
            add_section(
                "Daftar Lagu",
                [_slide("Daftar Lagu Misa", "right_ribbon", title="DAFTAR LAGU MISA", body="\n".join(lagu_lines))],
            )

    # 2. DOA ARDAS (Pembuka - opsional, Full 1 Slide)
    if include_doa_ardas_awal:
        full_limit = max(260, int(max_chars_right * 1.45))
        ardas_chunks = split_text_smart(DOA_ARDAS_KAS_IX, max_chars=full_limit, min_chars=120)
        ardas_slides = [
            _slide("Doa Ardas", "full_ribbon", title="DOA ARDAS", body=chunk)
            for chunk in ardas_chunks
        ]
        add_section("Doa Ardas", ardas_slides)

    # 3. LAGU PEMBUKA (pasted lyrics)
    pembuka = songs.get("pembuka") or {}
    if pembuka.get("lyrics", "").strip():
        p_title = (pembuka.get("title") or "LAGU PEMBUKA").strip()
        p_chunks = split_song_lyrics(pembuka["lyrics"], lines_per_slide=2)
        add_section(
            "Lagu Pembuka",
            [_slide("Lagu Pembuka", "lower_ribbon", title=p_title, body=ch) for ch in p_chunks],
        )

    # 4. RITUS PEMBUKA cues
    if misa:
        add_section("Seruan Tobat", [_slide("Seruan Tobat", "lower_plain", title="SERUAN TOBAT")])
        add_section("Tuhan Kasihanilah", [_slide("Tuhan Kasihanilah", "lower_plain", title="TUHAN KASIHANILAH KAMI")])
        if misa.get("has_kemuliaan"):
            add_section("Kemuliaan", [_slide("Kemuliaan", "lower_plain", title="KEMULIAAN")])
        add_section("Doa Kolekta", [_slide("Doa Kolekta", "lower_plain", title="DOA KOLEKTA")])

        # 5. BACAAN 1 (Full 1 slide)
        b1 = misa.get("bacaan_1") or {}
        if b1.get("body"):
            full_limit = max(260, int(max_chars_right * 1.45))
            chunks = split_text_smart(
                b1["body"],
                max_chars=full_limit,
                min_chars=120,
                first_slide_max=max(180, full_limit - 55),
            )
            b1_slides: List[Dict[str, Any]] = []
            for idx, ch in enumerate(chunks):
                if idx == 0:
                    b1_slides.append(
                        _slide("Bacaan 1", "full_ribbon", title="BACAAN 1", subtitle=b1.get("subtitle", ""), body=ch)
                    )
                else:
                    b1_slides.append(_slide("Bacaan 1", "full_plain", body=ch))
            accl = "L\tDemikianlah Sabda Tuhan.\nU\tSyukur kepada Allah."
            if b1_slides and len(b1_slides[-1]["body"]) < 200:
                b1_slides[-1]["body"] = b1_slides[-1]["body"] + "\n\n" + accl
            else:
                b1_slides.append(_slide("Bacaan 1", "full_plain", body=accl))
            add_section("Bacaan 1", b1_slides)

        # 6. MAZMUR TANGGAPAN (Refren notasi -> Ayat 1 -> Refren -> Ayat 2 -> ...)
        mazmur = misa.get("mazmur") or {}
        if mazmur.get("refren_image") or mazmur.get("ayat"):
            m_slides: List[Dict[str, Any]] = []
            ref_img = mazmur.get("refren_image", "")
            ref_lbl = mazmur.get("refren_label", "Refren Mazmur Tanggapan")
            if ref_img:
                m_slides.append(_slide("Mazmur Tanggapan", "notasi", title="REFREN MAZMUR", image_b64=ref_img))
            for ayat in mazmur.get("ayat", []):
                v_chunks = split_text_smart(ayat, max_chars=max_chars_lower, min_chars=65)
                for vc in v_chunks:
                    m_slides.append(_slide("Mazmur Tanggapan", "lower_plain", body=vc))
                if ref_img:
                    m_slides.append(_slide("Mazmur Tanggapan", "notasi", title="REFREN MAZMUR", image_b64=ref_img))
                elif ref_lbl:
                    m_slides.append(_slide("Mazmur Tanggapan", "lower_ribbon", title="MAZMUR TANGGAPAN", body=ref_lbl))
            add_section("Mazmur Tanggapan", m_slides)

        # 7. BACAAN 2 (Full 1 slide)
        b2 = misa.get("bacaan_2") or {}
        if b2.get("body"):
            full_limit = max(260, int(max_chars_right * 1.45))
            chunks = split_text_smart(
                b2["body"],
                max_chars=full_limit,
                min_chars=120,
                first_slide_max=max(180, full_limit - 55),
            )
            b2_slides: List[Dict[str, Any]] = []
            for idx, ch in enumerate(chunks):
                if idx == 0:
                    b2_slides.append(
                        _slide("Bacaan 2", "full_ribbon", title="BACAAN 2", subtitle=b2.get("subtitle", ""), body=ch)
                    )
                else:
                    b2_slides.append(_slide("Bacaan 2", "full_plain", body=ch))
            accl = "L\tDemikianlah Sabda Tuhan.\nU\tSyukur kepada Allah."
            if b2_slides and len(b2_slides[-1]["body"]) < 200:
                b2_slides[-1]["body"] = b2_slides[-1]["body"] + "\n\n" + accl
            else:
                b2_slides.append(_slide("Bacaan 2", "full_plain", body=accl))
            add_section("Bacaan 2", b2_slides)

        # 8. BAIT PENGANTAR INJIL (Alleluya notasi -> Ayat -> Alleluya notasi)
        bpi = misa.get("bait_pengantar_injil") or {}
        if bpi.get("ulangan_image") or bpi.get("ayat"):
            bpi_slides: List[Dict[str, Any]] = []
            ul_img = bpi.get("ulangan_image", "")
            if ul_img:
                bpi_slides.append(_slide("Bait Pengantar Injil", "notasi", title="ALLELUIYA", image_b64=ul_img))
            for ayat in bpi.get("ayat", []):
                for vc in split_text_smart(ayat, max_chars=max_chars_lower, min_chars=65):
                    bpi_slides.append(_slide("Bait Pengantar Injil", "lower_plain", body=vc))
            if ul_img:
                bpi_slides.append(_slide("Bait Pengantar Injil", "notasi", title="ALLELUIYA", image_b64=ul_img))
            add_section("Bait Pengantar Injil", bpi_slides)

        # 9. BACAAN INJIL (Full 1 slide)
        injil = misa.get("bacaan_injil") or {}
        if injil.get("body"):
            full_limit = max(260, int(max_chars_right * 1.45))
            chunks = split_text_smart(
                injil["body"],
                max_chars=full_limit,
                min_chars=120,
                first_slide_max=max(180, full_limit - 55),
            )
            i_slides: List[Dict[str, Any]] = []
            for idx, ch in enumerate(chunks):
                if idx == 0:
                    i_slides.append(
                        _slide("Bacaan Injil", "full_ribbon", title="BACAAN INJIL", subtitle=injil.get("subtitle", ""), body=ch)
                    )
                else:
                    i_slides.append(_slide("Bacaan Injil", "full_plain", body=ch))
            accl = "I\tDemikianlah Sabda Tuhan.\nU\tTerpujilah Kristus."
            if i_slides and len(i_slides[-1]["body"]) < 200:
                i_slides[-1]["body"] = i_slides[-1]["body"] + "\n\n" + accl
            else:
                i_slides.append(_slide("Bacaan Injil", "full_plain", body=accl))
            add_section("Bacaan Injil", i_slides)

        # 10. SYAHADAT PARA RASUL
        syahadat_slides = [
            _slide("Syahadat", "lower_ribbon", title="SYAHADAT PARA RASUL", body=SYAHADAT_PARA_RASUL[0])
        ] + [
            _slide("Syahadat", "lower_plain", body=line) for line in SYAHADAT_PARA_RASUL[1:]
        ]
        add_section("Syahadat", syahadat_slides)

        # 11. DOA UMAT
        add_section(
            "Doa Umat",
            [_slide("Doa Umat", "lower_ribbon", title="DOA UMAT", body=DOA_UMAT_TANGGAPAN)],
        )

        # 12. QRIS KOLEKTE & PERSIAPAN PERSEMBAHAN
        if include_qris:
            add_section(
                "QRIS Kolekte",
                [_slide("QRIS Kolekte", "qris", title="KOLEKTE QRIS", qris_images=qris_images or [])],
            )
        add_section(
            "Persiapan Persembahan",
            [
                _slide("Persiapan Persembahan", "lower_plain", title="PERSIAPAN PERSEMBAHAN"),
                _slide("Persiapan Persembahan", "full_plain", body=PERSIAPAN_PERSEMBAHAN_TANGGAPAN),
            ],
        )

        # 13. KUDUS
        add_section(
            "Kudus",
            [_slide("Kudus", "lower_ribbon", title="KUDUS", body=ch) for ch in KUDUS_SLIDES],
        )

        # 14. DOA SYUKUR AGUNG & ANAMNESIS
        anam_code = (misa.get("anamnesis_code") or "2B").upper()
        anam = ANAMNESIS_PRESETS.get(anam_code, ANAMNESIS_PRESETS["2B"])
        anam_body = f"I\t{anam['imam']}\n\nU\t{anam['umat']}"
        add_section(
            "Doa Syukur Agung",
            [
                _slide("Doa Syukur Agung", "lower_plain", title="DOA SYUKUR AGUNG"),
                _slide("Anamnesis", "full_ribbon", title=anam["label"], body=anam_body),
            ],
        )

        # 15. BAPA KAMI
        add_section("Bapa Kami", [_slide("Bapa Kami", "lower_plain", title="BAPA KAMI")])

        # 16. ANAK DOMBA ALLAH
        add_section(
            "Anak Domba Allah",
            [_slide("Anak Domba Allah", "lower_ribbon", title="ANAK DOMBA ALLAH", body=ch) for ch in ANAK_DOMBA_ALLAH_SLIDES],
        )

        # 17. LAGU KOMUNI (optional pasted lyrics)
        komuni = songs.get("komuni") or {}
        if komuni.get("lyrics", "").strip():
            k_title = (komuni.get("title") or "LAGU KOMUNI").strip()
            k_chunks = split_song_lyrics(komuni["lyrics"], lines_per_slide=2)
            add_section(
                "Lagu Komuni",
                [_slide("Lagu Komuni", "lower_ribbon", title=k_title, body=ch) for ch in k_chunks],
            )

        # 18. ANTIFON KOMUNI
        if misa.get("antifon_komuni"):
            add_section(
                "Antifon Komuni",
                [_slide("Antifon Komuni", "lower_ribbon", title="ANTIFON KOMUNI", body=misa["antifon_komuni"])],
            )

        # 19. DOA SESUDAH KOMUNI
        add_section("Doa Sesudah Komuni", [_slide("Doa Sesudah Komuni", "lower_plain", title="DOA SESUDAH KOMUNI")])

        # 19B. RITUS KHUSUS BOOKLET (mis. Pujian Sakramen Mahakudus / Jumat Pertama / Adorasi)
        ritus_khusus = misa.get("ritus_khusus") or []
        for rk in ritus_khusus:
            kind = rk.get("kind", "")
            rk_title = rk.get("title", "Ritus Khusus")
            if kind == "cue":
                add_section(rk_title, [_slide(rk_title, "lower_plain", title=rk_title)])
            elif kind == "dialogue":
                d_slides: List[Dict[str, Any]] = []
                full_limit = max(240, int(max_chars_right * 1.35))
                buf_lines: List[str] = []
                for ln in rk.get("lines", []):
                    # Split long speaker paragraphs smartly while keeping speaker prefix on the first chunk
                    if len(ln) > full_limit:
                        if buf_lines:
                            d_slides.append(_slide(rk_title, "full_ribbon" if not d_slides else "full_plain", title=rk_title if not d_slides else "", body="\n\n".join(buf_lines)))
                            buf_lines = []
                        prefix = ""
                        content = ln
                        if "\t" in ln:
                            prefix, content = ln.split("\t", 1)
                            prefix = prefix + "\t"
                        chunks = split_text_smart(content, max_chars=full_limit, min_chars=90)
                        for ci, ch in enumerate(chunks):
                            d_slides.append(_slide(rk_title, "full_ribbon" if not d_slides else "full_plain", title=rk_title if not d_slides else "", body=(prefix + ch) if ci == 0 else ch))
                    else:
                        candidate = "\n\n".join(buf_lines + [ln])
                        if buf_lines and len(candidate) > full_limit:
                            d_slides.append(_slide(rk_title, "full_ribbon" if not d_slides else "full_plain", title=rk_title if not d_slides else "", body="\n\n".join(buf_lines)))
                            buf_lines = [ln]
                        else:
                            buf_lines.append(ln)
                if buf_lines:
                    d_slides.append(_slide(rk_title, "full_ribbon" if not d_slides else "full_plain", title=rk_title if not d_slides else "", body="\n\n".join(buf_lines)))
                add_section(rk_title, d_slides)
            elif kind == "dialogue_lower":
                lines = rk.get("lines", [])
                if lines:
                    add_section(rk_title, [_slide(rk_title, "lower_ribbon", title=rk_title, body="\n".join(lines))])
            elif kind == "song":
                s_slides: List[Dict[str, Any]] = []
                for stanza in rk.get("stanzas", []):
                    for ch in split_text_smart(stanza, max_chars=max_chars_lower, min_chars=65):
                        s_slides.append(_slide(rk_title, "lower_ribbon", title=rk_title, body=ch))
                add_section(rk_title, s_slides)
            elif kind == "notasi":
                n_slides: List[Dict[str, Any]] = []
                for img_uri in rk.get("images", []):
                    n_slides.append(_slide(rk_title, "notasi", title=rk_title, image_b64=img_uri))
                if not n_slides and rk.get("lines"):
                    for ln in rk["lines"]:
                        n_slides.append(_slide(rk_title, "lower_ribbon", title=rk_title, body=ln))
                add_section(rk_title, n_slides)

        # 20. DOA ARDAS (Penutup - Full 1 Slide)
        if include_doa_ardas_akhir and not ritus_khusus:
            full_limit = max(260, int(max_chars_right * 1.45))
            ardas_chunks = split_text_smart(DOA_ARDAS_KAS_IX, max_chars=full_limit, min_chars=120)
            ardas_end_slides = [
                _slide("Doa Ardas", "full_ribbon", title="DOA ARDAS", body=ch)
                for ch in ardas_chunks
            ]
            add_section("Doa Ardas", ardas_end_slides)

    # 21. WARTA PAROKI (Full 1 Slide + Kolekte berbentuk Tabel)
    if warta_blocks:
        w_slides: List[Dict[str, Any]] = []
        warta_limit = max(260, int(max_chars_right * 1.45))
        for blk in warta_blocks:
            kind = blk.get("kind", "text")
            b_title = blk.get("title", "")
            b_body = blk.get("body", "")
            if kind == "header":
                w_slides.append(_slide("Warta Paroki", "full_plain", title=b_title))
            elif kind == "marriage":
                w_slides.append(_slide("Warta Paroki", "full_plain", title=b_title or "Pengumuman Perkawinan", body=b_body))
            elif kind == "kolekte":
                w_slides.append(_slide("Warta Paroki", "kolekte_table", title=b_title or "Kolekte dan Sumbangan", body=b_body))
            else:
                for ch in split_text_smart(b_body, max_chars=warta_limit, min_chars=110):
                    w_slides.append(_slide("Warta Paroki", "full_plain", title=b_title, body=ch))
        add_section("Warta Paroki", w_slides)

    # 22. BERKAT DAN PENGUTUSAN (skip if Booklet already ended with Berkat Sakramen Mahakudus)
    if misa:
        has_special_ending = any(rk.get("title") in ("BERKAT SAKRAMEN MAHAKUDUS", "DOA TERPUJILAH ALLAH") for rk in (misa.get("ritus_khusus") or []))
        if not has_special_ending or misa.get("has_berkat_pengutusan"):
            add_section("Berkat dan Pengutusan", [_slide("Berkat dan Pengutusan", "lower_plain", title="BERKAT DAN PENGUTUSAN")])

    # 23. LAGU PENUTUP (pasted lyrics)
    penutup = songs.get("penutup") or {}
    if penutup.get("lyrics", "").strip():
        pt_title = (penutup.get("title") or "LAGU PENUTUP").strip()
        pt_chunks = split_song_lyrics(penutup["lyrics"], lines_per_slide=2)
        add_section(
            "Lagu Penutup",
            [_slide("Lagu Penutup", "lower_ribbon", title=pt_title, body=ch) for ch in pt_chunks],
        )

    # End with a closing green slide for clean vMix fade-out
    if insert_green and slides and slides[-1]["layout"] != "green":
        slides.append(_green_slide("Akhir"))

    return slides
