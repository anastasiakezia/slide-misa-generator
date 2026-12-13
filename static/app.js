const state = {
  misaData: null,
  misaFileName: "",
  wartaSessions: [],
  wartaFileName: "",
  selectedWartaId: "",
  qris: { qris_1: "", qris_2: "" },
  slides: [],
  activeIndex: -1,
};

let _saveTimer = null;
function setSaveStatus(text, isSaving = false) {
  const el = $("autoSaveStatus");
  if (!el) return;
  el.textContent = text;
  el.classList.toggle("saving", isSaving);
}

function scheduleSaveDraft() {
  setSaveStatus("Menyimpan...", true);
  clearTimeout(_saveTimer);
  _saveTimer = setTimeout(saveDraftNow, 400);
}

function collectDraftPayload() {
  return {
    misaData: state.misaData,
    misaFileName: state.misaFileName,
    wartaSessions: state.wartaSessions,
    wartaFileName: state.wartaFileName,
    selectedWartaId: state.selectedWartaId,
    slides: state.slides,
    activeIndex: state.activeIndex,
    exportFilename: $("exportFilename").value,
    songs: {
      pembukaTitle: $("songPembukaTitle").value,
      pembukaLyrics: $("songPembukaLyrics").value,
      penutupTitle: $("songPenutupTitle").value,
      penutupLyrics: $("songPenutupLyrics").value,
      komuniTitle: $("songKomuniTitle").value,
      komuniLyrics: $("songKomuniLyrics").value,
    },
    options: {
      insertGreen: $("optInsertGreen").checked,
      ardasAwal: $("optArdasAwal").checked,
      ardasAkhir: $("optArdasAkhir").checked,
      includeQris: $("optIncludeQris").checked,
      greenColor: $("optGreenColor").value,
      maxRight: $("optMaxRight").value,
      maxLower: $("optMaxLower").value,
      fontName: $("optFontName").value,
      fontRibbon: $("fontRibbon").value,
      fontBigTitle: $("fontBigTitle").value,
      fontBodyRight: $("fontBodyRight").value,
      fontBodyLower: $("fontBodyLower").value,
    },
  };
}

const LS_DRAFT_KEY = "slide_misa_draft_v1";

async function saveDraftNow() {
  const payload = collectDraftPayload();
  try {
    localStorage.setItem(LS_DRAFT_KEY, JSON.stringify(payload));
  } catch (e) {
    // Ignore localStorage quota error for large base64 images; backend file handles full payload
  }
  try {
    await fetch("/api/draft", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (e) {
    console.error("Draft save failed:", e);
  }
  const now = new Date();
  const hh = String(now.getHours()).padStart(2, "0");
  const mm = String(now.getMinutes()).padStart(2, "0");
  setSaveStatus(`Auto-save · ${hh}:${mm}`, false);
}

async function restoreDraft() {
  try {
    let d = null;
    try {
      const res = await fetch("/api/draft");
      if (res.ok) {
        const json = await res.json();
        d = json.draft || null;
      }
    } catch (_) {}
    if (!d) {
      const raw = localStorage.getItem(LS_DRAFT_KEY);
      if (raw) d = JSON.parse(raw);
    }
    if (!d) return;

    state.misaData = d.misaData || null;
    state.misaFileName = d.misaFileName || "";
    state.wartaSessions = d.wartaSessions || [];
    state.wartaFileName = d.wartaFileName || "";
    state.selectedWartaId = d.selectedWartaId || "";
    state.slides = d.slides || [];
    state.activeIndex = typeof d.activeIndex === "number" ? d.activeIndex : (state.slides.length ? 0 : -1);

    if (d.exportFilename) $("exportFilename").value = d.exportFilename;
    if (d.songs) {
      $("songPembukaTitle").value = d.songs.pembukaTitle || "";
      $("songPembukaLyrics").value = d.songs.pembukaLyrics || "";
      $("songPenutupTitle").value = d.songs.penutupTitle || "";
      $("songPenutupLyrics").value = d.songs.penutupLyrics || "";
      $("songKomuniTitle").value = d.songs.komuniTitle || "";
      $("songKomuniLyrics").value = d.songs.komuniLyrics || "";
    }
    if (d.options) {
      $("optInsertGreen").checked = d.options.insertGreen ?? true;
      $("optArdasAwal").checked = d.options.ardasAwal ?? false;
      $("optArdasAkhir").checked = d.options.ardasAkhir ?? true;
      $("optIncludeQris").checked = d.options.includeQris ?? false;
      if (d.options.greenColor) {
        $("optGreenColor").value = d.options.greenColor;
        $("greenHexLabel").textContent = d.options.greenColor.toUpperCase();
      }
      if (d.options.maxRight) $("optMaxRight").value = d.options.maxRight;
      if (d.options.maxLower) $("optMaxLower").value = d.options.maxLower;
      if (d.options.fontName) $("optFontName").value = d.options.fontName;
      if (d.options.fontRibbon) $("fontRibbon").value = d.options.fontRibbon;
      if (d.options.fontBigTitle) $("fontBigTitle").value = d.options.fontBigTitle;
      if (d.options.fontBodyRight) $("fontBodyRight").value = d.options.fontBodyRight;
      if (d.options.fontBodyLower) $("fontBodyLower").value = d.options.fontBodyLower;
    }

    if (state.misaData) {
      $("misaFileName").textContent = state.misaFileName || "Teks Misa tersimpan";
      $("misaFileName").classList.add("loaded");
      $("btnClearMisa").classList.remove("hidden");
      renderMisaSummary(state.misaData);
      renderDetectedSongs(state.misaData.daftar_lagu || {});
    }

    if (state.wartaSessions.length) {
      $("wartaFileName").textContent = state.wartaFileName || "Warta Paroki tersimpan";
      $("wartaFileName").classList.add("loaded");
      $("btnClearWarta").classList.remove("hidden");
      renderWartaDropdown();
    }

    renderAll();
    setSaveStatus("Draft dipulihkan · Auto-save", false);
  } catch (e) {
    console.error("Draft restore failed:", e);
  }
}

const $ = (id) => document.getElementById(id);

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 3000);
}

function escapeHtml(str) {
  return (str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatBodyHtml(text) {
  return (text || "")
    .split("\n")
    .map((line) => {
      if (line.includes("\t")) {
        const [prefix, ...rest] = line.split("\t");
        return `<div><span class="vmix-speaker">${escapeHtml(prefix.trim())}</span>\t${escapeHtml(rest.join(" ").trim())}</div>`;
      }
      // Also preserve gold highlight for "LABEL : VALUE" (e.g. Daftar Lagu Misa) even if tab was edited out
      const colonMatch = line.match(/^([A-Z][A-Z0-9 ]{1,24})\s*:\s*(.+)$/);
      if (colonMatch) {
        return `<div><span class="vmix-speaker">${escapeHtml(colonMatch[1].trim())}</span>\t: ${escapeHtml(colonMatch[2].trim())}</div>`;
      }
      return `<div>${escapeHtml(line) || "&nbsp;"}</div>`;
    })
    .join("");
}

/* Load saved QRIS on startup */
async function loadQris() {
  try {
    const res = await fetch("/api/qris");
    const data = await res.json();
    state.qris = data;
    renderQrisSlots();
  } catch (e) {
    console.error(e);
  }
}

function renderQrisSlots() {
  [1, 2].forEach((slot) => {
    const img = $(`qrisPreview${slot}`);
    const delBtn = $(`delQris${slot}`);
    const src = state.qris[`qris_${slot}`];
    if (src) {
      img.src = src;
      img.classList.remove("hidden");
      delBtn.classList.remove("hidden");
    } else {
      img.classList.add("hidden");
      delBtn.classList.add("hidden");
    }
  });
}

[1, 2].forEach((slot) => {
  $(`uploadQris${slot}`).addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(`/api/qris/${slot}`, { method: "POST", body: fd });
    if (res.ok) {
      state.qris = await res.json();
      renderQrisSlots();
      showToast(`QRIS Kolekte ${slot} tersimpan.`);
    } else {
      showToast("Gagal upload gambar QRIS.");
    }
    e.target.value = "";
  });

  $(`delQris${slot}`).addEventListener("click", async () => {
    const res = await fetch(`/api/qris/${slot}`, { method: "DELETE" });
    if (res.ok) {
      state.qris = await res.json();
      renderQrisSlots();
      showToast(`QRIS Kolekte ${slot} dihapus.`);
    }
  });
});

/* Song Tabs */
document.querySelectorAll(".song-tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    const key = btn.dataset.song;
    document.querySelectorAll(".song-tab").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".song-pane").forEach((p) => p.classList.toggle("hidden", p.dataset.pane !== key));
  });
});

/* Color picker label */
$("optGreenColor").addEventListener("input", (e) => {
  $("greenHexLabel").textContent = e.target.value.toUpperCase();
  renderStage();
});

function renderMisaSummary(d) {
  const parts = [];
  if (d.judul_misa) parts.push(`<strong>${escapeHtml(d.judul_misa)}</strong>`);
  const badges = [];
  if (d.bacaan_1?.body) badges.push("Bacaan 1");
  if (d.mazmur?.refren_image) badges.push("Notasi Mazmur");
  if (d.bacaan_2?.body) badges.push("Bacaan 2");
  if (d.bait_pengantar_injil?.ulangan_image) badges.push("Notasi Alleluya");
  if (d.bacaan_injil?.body) badges.push("Injil");
  if (d.anamnesis_code) badges.push(`Anamnesis ${d.anamnesis_code}`);
  parts.push(`Terdeteksi: ${badges.join(", ") || "Struktur dasar"}`);
  $("misaSummary").innerHTML = parts.join("<br/>");
  $("misaSummary").classList.remove("hidden");
}

function renderWartaDropdown() {
  const sel = $("wartaSessionSelect");
  sel.innerHTML = `<option value="">-- Jangan masukkan Warta --</option>` +
    state.wartaSessions.map((s) => `<option value="${s.id}">${escapeHtml(s.title)} (${s.blocks.length} bagian)</option>`).join("");
  if (state.selectedWartaId && state.wartaSessions.some((s) => s.id === state.selectedWartaId)) {
    sel.value = state.selectedWartaId;
  } else if (state.wartaSessions.length > 0) {
    sel.value = state.wartaSessions[0].id;
    state.selectedWartaId = state.wartaSessions[0].id;
  }
  $("wartaSessionWrap").classList.remove("hidden");
}

/* Upload Teks Misa .docx */
$("fileMisa").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  $("misaFileName").textContent = "Membaca...";
  try {
    const res = await fetch("/api/parse-misa", { method: "POST", body: fd });
    const json = await res.json();
    if (!res.ok) throw new Error(json.detail || "Gagal membaca file");
    state.misaData = json.data;
    state.misaFileName = file.filename || file.name;
    $("misaFileName").textContent = state.misaFileName;
    $("misaFileName").classList.add("loaded");
    $("btnClearMisa").classList.remove("hidden");

    const d = json.data;
    renderMisaSummary(d);

    if (d.judul_misa) {
      const cleanName = d.judul_misa.replace(/[^A-Za-z0-9 ]+/g, "").trim().replace(/\s+/g, "_").slice(0, 36);
      if (cleanName) $("exportFilename").value = `${cleanName}_vMix.pptx`;
    }
    renderDetectedSongs(d.daftar_lagu || {});
    scheduleSaveDraft();
    showToast("Teks Misa berhasil dibaca.");
  } catch (err) {
    $("misaFileName").textContent = "Gagal membaca";
    showToast(err.message);
  }
});

function expandSongCodes(rawCode) {
  // Turn "PS. 442/448" -> ["PS. 442", "PS. 448"], or "PS. 402/Rawaseneng" -> ["PS. 402", "Rawaseneng"]
  const cleaned = (rawCode || "").trim();
  if (!cleaned) return [];
  const prefixMatch = cleaned.match(/^(PS\.?|MB\.?|KJ\.?)\s*/i);
  const prefix = prefixMatch ? prefixMatch[1].toUpperCase().replace(/\.?$/, ".") : "";
  const parts = cleaned.split("/").map((p) => p.trim()).filter(Boolean);
  return parts.map((p, idx) => {
    if (idx > 0 && prefix && /^\d+/.test(p)) {
      return `${prefix} ${p}`;
    }
    return p;
  });
}

function buildLyricSearchUrl(code) {
  let query = code;
  if (/^PS\.?\s*\d+/i.test(code)) {
    const num = code.replace(/^PS\.?\s*/i, "");
    query = `lirik lagu Puji Syukur ${num}`;
  } else if (/^MB\.?\s*\d+/i.test(code)) {
    const num = code.replace(/^MB\.?\s*/i, "");
    query = `lirik lagu Madah Bakti ${num}`;
  } else {
    query = `lirik lagu misa ${code}`;
  }
  return `https://www.google.com/search?q=${encodeURIComponent(query)}`;
}

function renderDetectedSongs(daftarLagu) {
  const box = $("detectedSongsBox");
  const list = $("detectedSongsList");
  const entries = Object.entries(daftarLagu).filter(([, val]) => val && val.trim());

  // Update tab labels with detected codes
  $("tabPembuka").textContent = daftarLagu.PEMBUKA ? `Pembuka (${daftarLagu.PEMBUKA})` : "Pembuka";
  $("tabPenutup").textContent = daftarLagu.PENUTUP ? `Penutup (${daftarLagu.PENUTUP})` : "Penutup";
  $("tabKomuni").textContent = daftarLagu.KOMUNI ? `Komuni (${daftarLagu.KOMUNI})` : "Komuni (opsional)";

  if (!entries.length) {
    box.classList.add("hidden");
    return;
  }

  list.innerHTML = entries
    .map(([role, code]) => {
      const codes = expandSongCodes(code);
      const linksHtml = codes
        .map(
          (c) =>
            `<a class="song-search-link" href="${buildLyricSearchUrl(c)}" target="_blank" rel="noopener noreferrer" title="Cari lirik ${escapeHtml(c)} di Google">${escapeHtml(c)} &#8599;</a>`
        )
        .join("");
      return `
        <div class="song-chip-row">
          <span class="song-chip-name">${escapeHtml(role)}</span>
          <div class="song-chip-links">${linksHtml}</div>
        </div>
      `;
    })
    .join("");
  box.classList.remove("hidden");
}

/* Upload Warta Paroki .docx */
$("fileWarta").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  $("wartaFileName").textContent = "Membaca...";
  try {
    const res = await fetch("/api/parse-warta", { method: "POST", body: fd });
    const json = await res.json();
    if (!res.ok) throw new Error(json.detail || "Gagal membaca file");
    state.wartaSessions = json.sessions || [];
    state.wartaFileName = file.name;
    state.selectedWartaId = state.wartaSessions.length > 0 ? state.wartaSessions[0].id : "";
    $("wartaFileName").textContent = file.name;
    $("wartaFileName").classList.add("loaded");
    $("btnClearWarta").classList.remove("hidden");

    renderWartaDropdown();
    scheduleSaveDraft();
    showToast(`Warta Paroki terbaca (${state.wartaSessions.length} sesi).`);
  } catch (err) {
    $("wartaFileName").textContent = "Gagal membaca";
    showToast(err.message);
  }
});

$("wartaSessionSelect").addEventListener("change", (e) => {
  state.selectedWartaId = e.target.value;
});

/* Assemble Slides */
$("btnAssemble").addEventListener("click", async () => {
  const selectedSession = state.wartaSessions.find((s) => s.id === state.selectedWartaId);
  const songs = {
    pembuka: { title: $("songPembukaTitle").value.trim(), lyrics: $("songPembukaLyrics").value },
    penutup: { title: $("songPenutupTitle").value.trim(), lyrics: $("songPenutupLyrics").value },
    komuni: { title: $("songKomuniTitle").value.trim(), lyrics: $("songKomuniLyrics").value },
  };
  const hasAnySong = Object.values(songs).some((s) => s.lyrics.trim());
  if (!state.misaData && !selectedSession && !hasAnySong) {
    showToast("Upload minimal Teks Misa, Warta Paroki, atau paste lirik lagu dulu.");
    return;
  }

  const payload = {
    misa: state.misaData,
    warta_blocks: selectedSession ? selectedSession.blocks : null,
    songs,
    options: {
      insert_green: $("optInsertGreen").checked,
      include_doa_ardas_awal: $("optArdasAwal").checked,
      include_doa_ardas_akhir: $("optArdasAkhir").checked,
      include_qris: $("optIncludeQris").checked,
      max_chars_right: parseInt($("optMaxRight").value, 10) || 230,
      max_chars_lower: parseInt($("optMaxLower").value, 10) || 145,
    },
  };

  const res = await fetch("/api/assemble", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const json = await res.json();
  if (!res.ok) {
    showToast(json.detail || "Gagal menyusun slide");
    return;
  }
  state.slides = json.slides || [];
  const firstContentIdx = state.slides.findIndex((s) => s.layout !== "green");
  state.activeIndex = firstContentIdx >= 0 ? firstContentIdx : (state.slides.length > 0 ? 0 : -1);
  renderAll();
  scheduleSaveDraft();
  showToast(`${state.slides.length} slide berhasil disusun.`);
});

/* Render Everything */
function renderAll() {
  $("slideCountBadge").textContent = `${state.slides.length} slide`;
  $("btnExport").disabled = state.slides.length === 0;
  renderStage();
  renderEditor();
  renderSlideList();
}

function getFontSizes() {
  return {
    ribbon: parseInt($("fontRibbon").value, 10) || 34,
    big_title: parseInt($("fontBigTitle").value, 10) || 76,
    body_right: parseInt($("fontBodyRight").value, 10) || 42,
    body_lower: parseInt($("fontBodyLower").value, 10) || 44,
  };
}

function getDefaultBox(s) {
  const lay = s.layout;
  if (lay === "notasi") return { x: 4, y: 7, w: 92, h: 86 };
  if (lay === "kolekte_table") return { x: 4.2, y: 19, w: 91.6, h: 76 };
  if (lay === "full_ribbon") return { x: 5.2, y: s.subtitle ? 25.5 : 17.5, w: 89.5, h: s.subtitle ? 69 : 77 };
  if (lay === "full_plain") return s.title && !s.body ? { x: 5.2, y: 7, w: 89.5, h: 86 } : { x: 5.2, y: s.title ? 16.5 : 6, w: 89.5, h: s.title ? 77 : 88 };
  if (lay === "right_ribbon") return { x: 42.4, y: s.subtitle ? 25.5 : 17.5, w: 54.8, h: s.subtitle ? 69 : 77 };
  if (lay === "right_plain") return s.title && !s.body ? { x: 42.4, y: 7, w: 54.8, h: 86 } : { x: 42.4, y: s.title ? 16.5 : 6, w: 54.8, h: s.title ? 77 : 88 };
  if (lay === "left_ribbon") return { x: 4.2, y: s.subtitle ? 25.5 : 17.5, w: 54.0, h: s.subtitle ? 69 : 77 };
  if (lay === "left_plain") return s.title && !s.body ? { x: 4.2, y: 7, w: 54.0, h: 86 } : { x: 4.2, y: s.title ? 16.5 : 6, w: 54.0, h: s.title ? 77 : 88 };
  if (lay === "lower_ribbon") return { x: 6, y: 73.5, w: 88, h: 24 };
  if (lay === "lower_plain") return { x: 5.2, y: 69.5, w: 89.5, h: 28 };
  return { x: 6, y: 15, w: 88, h: 75 };
}

function getDefaultValign(s) {
  if (s.valign) return s.valign;
  if (s.layout === "kolekte_table" || s.layout === "full_ribbon" || s.layout === "right_ribbon" || s.layout === "left_ribbon") {
    return "top";
  }
  return "middle";
}

function valignToFlex(v) {
  if (v === "top") return "flex-start";
  if (v === "bottom") return "flex-end";
  return "center";
}

function getDefaultAlign(s) {
  if (s.align) return s.align;
  if (s.layout === "lower_plain" || s.layout === "lower_ribbon") {
    return (s.body || "").includes("\t") ? "left" : "center";
  }
  if (s.title && !s.body) return "center";
  return "left";
}

function buildKolekteTableHtml(body, fontPx) {
  const rows = (body || "").split("\n").map((l) => l.trim()).filter(Boolean);
  const isCurrency = rows.some((l) => l.includes("\t") && (l.split("\t", 2)[1] || "").trim().toLowerCase().startsWith("rp"));
  const valAlign = isCurrency ? "right" : "left";
  const trs = rows.map((line) => {
    if (line.includes("\t")) {
      const [lbl, val] = line.split("\t", 2);
      return `<tr class="k-row"><td>${escapeHtml(lbl.trim())}</td><td class="k-val" style="text-align:${valAlign};">${escapeHtml((val || "").trim())}</td></tr>`;
    }
    return `<tr class="k-sub"><td colspan="2">${escapeHtml(line)}</td></tr>`;
  }).join("");
  return `<table class="vmix-kolekte-table" style="font-size:${fontPx}">${trs}</table>`;
}

const HANDLES_HTML = ["nw", "n", "ne", "e", "se", "s", "sw", "w"]
  .map((d) => `<div class="r-handle ${d}" data-dir="${d}"></div>`)
  .join("");

let _selectedTarget = "body"; // "body" or "ribbon"

function fitRibbonPt(title, basePt) {
  const n = (title || "").trim().length;
  if (n <= 16) return Math.max(24, basePt);
  if (n <= 22) return Math.max(24, basePt - 4);
  if (n <= 30) return Math.max(22, basePt - 7);
  return Math.max(20, basePt - 10);
}

function getKolekteAutoPt(body) {
  const rows = (body || "").split("\n").map((l) => l.trim()).filter(Boolean).length;
  if (rows <= 4) return 55;
  if (rows <= 6) return 46;
  if (rows <= 8) return 38;
  return 32;
}

function getDefaultRibbonBox(s) {
  if (s.layout === "right_ribbon") return { x: 37.4, y: 5, w: 31.5, h: 8.8 };
  if (s.layout === "lower_ribbon") return { x: 5, y: 63.5, w: 32, h: 8.8 };
  return { x: 5, y: 5, w: 32, h: 8.8 }; // full_ribbon
}

function getDefaultSubBox(s) {
  if (s.layout === "kolekte_table") return { x: 4.5, y: 3.5, w: 91, h: 13 };
  if (s.layout === "right_ribbon") return { x: 42.4, y: 16, w: 54.8, h: 8.5 };
  if (s.layout === "right_plain") return { x: 42.4, y: 5, w: 54.8, h: 9.5 };
  if (s.layout === "left_ribbon") return { x: 4.2, y: 16, w: 54.0, h: 8.5 };
  if (s.layout === "left_plain") return { x: 4.2, y: 5, w: 54.0, h: 9.5 };
  if (s.layout === "full_ribbon") return { x: 5.2, y: 16, w: 89.5, h: 8.5 };
  return { x: 5.2, y: 4.5, w: 89.5, h: 9.5 };
}

function getCurrentFontPtForTarget(s, targetName) {
  const fs = getFontSizes();
  if (targetName === "ribbon") return s.ribbon_font_size || fitRibbonPt(s.title, fs.ribbon);
  if (targetName === "sub") {
    if (s.sub_font_size) return s.sub_font_size;
    if (s.layout === "kolekte_table") return 50;
    if (s.layout === "full_ribbon" || s.layout === "right_ribbon") return Math.round(fs.body_right * 0.65);
    return Math.round(fs.body_right * 0.85);
  }
  if (s.font_size) return s.font_size;
  if (s.layout === "kolekte_table") return getKolekteAutoPt(s.body);
  if (s.title && !s.body) return fs.big_title;
  if (s.layout === "lower_ribbon" || s.layout === "lower_plain") return fs.body_lower;
  return fs.body_right;
}

function attachPptInteractions(stage, slideObj) {
  const bindElement = (el, boxKey, fontKey, targetName, defaultBoxFn, textField, inputId) => {
    if (!el) return;
    const editable = el.querySelector(".ppt-editable");
    const fontTarget = el.querySelector(".vmix-kolekte-table") || editable;

    const selectThis = () => {
      _selectedTarget = targetName;
      stage.querySelectorAll(".ppt-el, .ppt-ribbon-el, .ppt-sub-el").forEach((n) => n.classList.remove("selected"));
      el.classList.add("selected");
      updateSlideFontBadge(slideObj);
    };

    if (editable && textField) {
      el.addEventListener("dblclick", (e) => {
        e.stopPropagation();
        selectThis();
        el.classList.add("editing");
        editable.contentEditable = "true";
        editable.focus();
      });

      editable.addEventListener("input", () => {
        // Preserve tab separators between speaker/label spans and value text
        const lines = [];
        editable.childNodes.forEach((node) => {
          if (node.nodeType === 3) {
            if (node.textContent.trim()) lines.push(node.textContent);
          } else if (node.nodeType === 1) {
            const sp = node.querySelector && node.querySelector(".vmix-speaker");
            if (sp) {
              const prefix = sp.innerText.trim();
              const full = node.innerText.trim();
              const rest = full.startsWith(prefix) ? full.slice(prefix.length).trim() : full;
              lines.push(`${prefix}\t${rest}`);
            } else {
              lines.push(node.innerText.replace(/\r/g, ""));
            }
          }
        });
        const newText = (lines.length ? lines.join("\n") : editable.innerText.replace(/\r/g, "")).trimEnd();
        slideObj[textField] = newText;
        if (inputId && $(inputId)) $(inputId).value = newText;
        renderSlideList();
        scheduleSaveDraft();
      });

      editable.addEventListener("paste", (e) => {
        e.preventDefault();
        const plain = (e.clipboardData || window.clipboardData).getData("text/plain");
        if (document.queryCommandSupported && document.queryCommandSupported("insertText")) {
          document.execCommand("insertText", false, plain);
        } else {
          const sel = window.getSelection();
          if (sel && sel.rangeCount) {
            sel.deleteFromDocument();
            sel.getRangeAt(0).insertNode(document.createTextNode(plain));
            sel.collapseToEnd();
          }
        }
      });

      editable.addEventListener("blur", () => {
        el.classList.remove("editing");
        editable.contentEditable = "false";
      });

      editable.addEventListener("keydown", (e) => {
        if (e.key === "Escape") editable.blur();
      });
    }

    const startDrag = (e, mode, dir) => {
      if (el.classList.contains("editing")) return;
      e.preventDefault();
      e.stopPropagation();
      selectThis();

      const rect = stage.getBoundingClientRect();
      const stageScale = (rect.width || 960) / 960;
      const orig = slideObj[boxKey] ? { ...slideObj[boxKey] } : defaultBoxFn(slideObj);
      const origPt = getCurrentFontPtForTarget(slideObj, targetName);
      const isCorner = mode === "resize" && dir.length === 2;
      const startX = e.clientX;
      const startY = e.clientY;
      el.classList.add("dragging");

      const onMove = (ev) => {
        const dx = ((ev.clientX - startX) / rect.width) * 100;
        const dy = ((ev.clientY - startY) / rect.height) * 100;
        let { x, y, w, h } = orig;

        if (mode === "move") {
          x = Math.max(0, Math.min(100 - w, orig.x + dx));
          y = Math.max(0, Math.min(100 - h, orig.y + dy));
        } else {
          if (dir.includes("e")) w = Math.max(10, Math.min(100 - orig.x, orig.w + dx));
          if (dir.includes("s")) h = Math.max(5, Math.min(100 - orig.y, orig.h + dy));
          if (dir.includes("w")) {
            const nx = Math.max(0, Math.min(orig.x + orig.w - 10, orig.x + dx));
            w = orig.w + (orig.x - nx);
            x = nx;
          }
          if (dir.includes("n")) {
            const ny = Math.max(0, Math.min(orig.y + orig.h - 5, orig.y + dy));
            h = orig.h + (orig.y - ny);
            y = ny;
          }

          // Corner resize dynamically scales font size smoothly (like Canva / PowerPoint)
          if (isCorner && fontTarget && fontKey) {
            const areaRatio = Math.sqrt((w * h) / Math.max(1, orig.w * orig.h));
            const newPt = Math.max(14, Math.min(120, Math.round(origPt * areaRatio)));
            slideObj[fontKey] = newPt;
            fontTarget.style.fontSize = `${(newPt * stageScale).toFixed(1)}px`;
            updateSlideFontBadge(slideObj);
          }
        }
        const nextBox = { x: +x.toFixed(2), y: +y.toFixed(2), w: +w.toFixed(2), h: +h.toFixed(2) };
        slideObj[boxKey] = nextBox;
        el.style.left = `${nextBox.x}%`;
        el.style.top = `${nextBox.y}%`;
        el.style.width = `${nextBox.w}%`;
        el.style.height = `${nextBox.h}%`;
      };

      const onUp = () => {
        el.classList.remove("dragging");
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
        window.removeEventListener("pointercancel", onUp);
        scheduleSaveDraft();
      };

      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
      window.addEventListener("pointercancel", onUp);
    };

    el.style.touchAction = "none";
    el.addEventListener("pointerdown", (e) => {
      if (e.target.classList.contains("r-handle")) {
        startDrag(e, "resize", e.target.dataset.dir);
      } else {
        startDrag(e, "move", "");
      }
    });
  };

  const bodyField = slideObj.title && !slideObj.body ? "title" : (slideObj.layout === "kolekte_table" || slideObj.layout === "notasi" ? null : "body");
  const bodyInput = slideObj.title && !slideObj.body ? "editTitle" : "editBody";
  bindElement(stage.querySelector(".ppt-el"), "box", "font_size", "body", getDefaultBox, bodyField, bodyInput);
  bindElement(stage.querySelector(".ppt-ribbon-el"), "ribbon_box", "ribbon_font_size", "ribbon", getDefaultRibbonBox, "title", "editTitle");

  const subIsTitle = slideObj.layout === "kolekte_table" || slideObj.layout === "full_plain" || slideObj.layout === "right_plain";
  bindElement(
    stage.querySelector(".ppt-sub-el"),
    "sub_box",
    "sub_font_size",
    "sub",
    getDefaultSubBox,
    subIsTitle ? "title" : "subtitle",
    subIsTitle ? "editTitle" : "editSubtitle"
  );
}

function updateSlideFontBadge(s) {
  if (!s) return;
  if (_selectedTarget === "ribbon") {
    $("slideFontBadge").textContent = s.ribbon_font_size ? `Pita ${s.ribbon_font_size}pt` : "Pita Auto";
  } else if (_selectedTarget === "sub") {
    $("slideFontBadge").textContent = s.sub_font_size ? `Sub ${s.sub_font_size}pt` : "Sub Auto";
  } else {
    $("slideFontBadge").textContent = s.font_size ? `${s.font_size} pt` : "Auto";
  }
}

function renderStage() {
  const stage = $("slideStage");
  const greenHex = $("optGreenColor").value || "#00b050";
  const fontFam = $("optFontName").value || "Calibri";
  stage.style.background = greenHex;
  stage.style.fontFamily = `"${fontFam}", Calibri, "Segoe UI", sans-serif`;
  // Exact 16:9 PowerPoint widescreen width is 13.333 in = 960 pt
  const scale = (stage.clientWidth || 960) / 960;
  const fs = getFontSizes();
  const px = (pt) => `${(pt * scale).toFixed(1)}px`;

  if (state.activeIndex < 0 || !state.slides[state.activeIndex]) {
    stage.innerHTML = `<div class="stage-empty"><p>Upload <strong>Teks Misa (.docx)</strong> atau <strong>Warta Paroki (.docx)</strong> di sebelah kiri, lalu klik <strong>Susun &amp; Preview Slide</strong>.</p></div>`;
    $("stageIndexLabel").textContent = "Belum ada slide";
    $("btnPrev").disabled = true;
    $("btnNext").disabled = true;
    $("btnAddGreen").disabled = true;
    $("btnSplitSlide").disabled = true;
    $("btnMergeNext").disabled = true;
    $("btnDeleteTop").disabled = true;
    return;
  }

  const s = state.slides[state.activeIndex];
  $("stageIndexLabel").textContent = `Slide ${state.activeIndex + 1} / ${state.slides.length}`;
  $("btnPrev").disabled = state.activeIndex <= 0;
  $("btnNext").disabled = state.activeIndex >= state.slides.length - 1;
  $("btnAddGreen").disabled = false;
  $("btnDeleteTop").disabled = false;
  $("btnSplitSlide").disabled = s.layout === "green" || s.layout === "notasi" || s.layout === "qris";
  $("btnMergeNext").disabled = state.activeIndex >= state.slides.length - 1 || s.layout === "green";

  // Pure clean green slide (no text label)
  if (s.layout === "green") {
    stage.innerHTML = "";
    return;
  }

  const box = s.box || getDefaultBox(s);
  const rbox = s.ribbon_box || getDefaultRibbonBox(s);
  const sbox = s.sub_box || getDefaultSubBox(s);
  const align = getDefaultAlign(s);
  const valign = getDefaultValign(s);
  const fmtCss = `${s.bold ? "font-weight:700;" : ""}${s.italic ? "font-style:italic;" : ""}${s.underline ? "text-decoration:underline;" : ""}`;
  const boxStyle = `left:${box.x}%;top:${box.y}%;width:${box.w}%;height:${box.h}%;text-align:${align};justify-content:${valignToFlex(valign)};${fmtCss}`;
  const rboxStyle = `left:${rbox.x}%;top:${rbox.y}%;width:${rbox.w}%;height:${rbox.h}%;`;
  const sboxStyle = `left:${sbox.x}%;top:${sbox.y}%;width:${sbox.w}%;height:${sbox.h}%;text-align:${align};`;
  const ribPt = s.ribbon_font_size || fitRibbonPt(s.title, fs.ribbon);
  const ribbonHtml = `<div class="ppt-ribbon-el" style="${rboxStyle}" title="Tarik sudut untuk besar/kecilkan, klik 2x untuk edit"><div class="ppt-ribbon-inner ppt-editable" style="font-size:${px(ribPt)}">${escapeHtml(s.title)}</div>${HANDLES_HTML}</div>`;

  const makeSubHtml = (txt, isItalic, defaultPt) => {
    if (!txt) return "";
    const sPt = s.sub_font_size || defaultPt;
    const cls = isItalic ? "vmix-subtitle" : "vmix-title-gold";
    return `<div class="ppt-sub-el" style="${sboxStyle}" title="Tarik untuk geser, tarik sudut untuk besar/kecilkan, klik 2x untuk edit"><div class="${cls} ppt-editable" style="font-size:${px(sPt)};margin:0;">${escapeHtml(txt)}</div>${HANDLES_HTML}</div>`;
  };

  if (s.layout === "kolekte_table") {
    const kPt = s.font_size || getKolekteAutoPt(s.body);
    stage.innerHTML = `
      <div class="vmix-full-panel"></div>
      ${makeSubHtml(s.title ? s.title.toUpperCase() : "", false, 50)}
      <div class="ppt-el align-top" style="${boxStyle}" title="Tarik untuk geser, tarik sudut untuk besar/kecilkan tabel">
        ${buildKolekteTableHtml(s.body, px(kPt))}
        ${HANDLES_HTML}
      </div>
    `;
    attachPptInteractions(stage, s);
    return;
  }

  if (s.layout === "full_ribbon") {
    const bodyPt = s.font_size || fs.body_right;
    stage.innerHTML = `
      ${ribbonHtml}
      <div class="vmix-full-panel has-ribbon"></div>
      ${makeSubHtml(s.subtitle, true, Math.round(fs.body_right * 0.65))}
      <div class="ppt-el" style="${boxStyle}" title="Tarik sudut untuk besar/kecilkan, klik 2x untuk ketik langsung">
        <div class="vmix-body ppt-editable" style="font-size:${px(bodyPt)};color:#fff;">${formatBodyHtml(s.body)}</div>
        ${HANDLES_HTML}
      </div>
    `;
    attachPptInteractions(stage, s);
    return;
  }

  if (s.layout === "full_plain") {
    if (s.title && !s.body) {
      const tPt = s.font_size || fs.big_title;
      stage.innerHTML = `
        <div class="vmix-full-panel"></div>
        <div class="ppt-el" style="${boxStyle}" title="Tarik sudut untuk besar/kecilkan, klik 2x untuk ketik langsung">
          <div class="vmix-title-center ppt-editable" style="font-size:${px(tPt)};text-align:${align};">${escapeHtml(s.title)}</div>
          ${HANDLES_HTML}
        </div>
      `;
    } else {
      const bodyPt = s.font_size || fs.body_right;
      stage.innerHTML = `
        <div class="vmix-full-panel"></div>
        ${makeSubHtml(s.title, false, Math.round(fs.body_right * 0.85))}
        <div class="ppt-el" style="${boxStyle}" title="Tarik sudut untuk besar/kecilkan, klik 2x untuk ketik langsung">
          <div class="vmix-body ppt-editable" style="font-size:${px(bodyPt)};color:#fff;">${formatBodyHtml(s.body)}</div>
          ${HANDLES_HTML}
        </div>
      `;
    }
    attachPptInteractions(stage, s);
    return;
  }

  if (s.layout === "right_ribbon") {
    const bodyPt = s.font_size || fs.body_right;
    stage.innerHTML = `
      ${ribbonHtml}
      <div class="vmix-right-panel has-ribbon"></div>
      ${makeSubHtml(s.subtitle, true, Math.round(fs.body_right * 0.65))}
      <div class="ppt-el" style="${boxStyle}" title="Tarik sudut untuk besar/kecilkan, klik 2x untuk ketik langsung">
        <div class="vmix-body ppt-editable" style="font-size:${px(bodyPt)};color:#fff;">${formatBodyHtml(s.body)}</div>
        ${HANDLES_HTML}
      </div>
    `;
    attachPptInteractions(stage, s);
    return;
  }

  if (s.layout === "right_plain") {
    if (s.title && !s.body) {
      const tPt = s.font_size || fs.big_title;
      stage.innerHTML = `
        <div class="vmix-right-panel"></div>
        <div class="ppt-el" style="${boxStyle}" title="Tarik sudut untuk besar/kecilkan, klik 2x untuk ketik langsung">
          <div class="vmix-title-center ppt-editable" style="font-size:${px(tPt)};text-align:${align};">${escapeHtml(s.title)}</div>
          ${HANDLES_HTML}
        </div>
      `;
    } else {
      const bodyPt = s.font_size || fs.body_right;
      stage.innerHTML = `
        <div class="vmix-right-panel"></div>
        ${makeSubHtml(s.title, false, Math.round(fs.body_right * 0.85))}
        <div class="ppt-el" style="${boxStyle}" title="Tarik sudut untuk besar/kecilkan, klik 2x untuk ketik langsung">
          <div class="vmix-body ppt-editable" style="font-size:${px(bodyPt)};color:#fff;">${formatBodyHtml(s.body)}</div>
          ${HANDLES_HTML}
        </div>
      `;
    }
    attachPptInteractions(stage, s);
    return;
  }

  if (s.layout === "left_ribbon") {
    const bodyPt = s.font_size || fs.body_right;
    stage.innerHTML = `
      ${ribbonHtml}
      <div class="vmix-left-panel has-ribbon"></div>
      ${makeSubHtml(s.subtitle, true, Math.round(fs.body_right * 0.65))}
      <div class="ppt-el" style="${boxStyle}" title="Tarik sudut untuk besar/kecilkan, klik 2x untuk ketik langsung">
        <div class="vmix-body ppt-editable" style="font-size:${px(bodyPt)};color:#fff;">${formatBodyHtml(s.body)}</div>
        ${HANDLES_HTML}
      </div>
    `;
    attachPptInteractions(stage, s);
    return;
  }

  if (s.layout === "left_plain") {
    if (s.title && !s.body) {
      const tPt = s.font_size || fs.big_title;
      stage.innerHTML = `
        <div class="vmix-left-panel"></div>
        <div class="ppt-el" style="${boxStyle}" title="Tarik sudut untuk besar/kecilkan, klik 2x untuk ketik langsung">
          <div class="vmix-title-center ppt-editable" style="font-size:${px(tPt)};text-align:${align};">${escapeHtml(s.title)}</div>
          ${HANDLES_HTML}
        </div>
      `;
    } else {
      const bodyPt = s.font_size || fs.body_right;
      stage.innerHTML = `
        <div class="vmix-left-panel"></div>
        ${makeSubHtml(s.title, false, Math.round(fs.body_right * 0.85))}
        <div class="ppt-el" style="${boxStyle}" title="Tarik sudut untuk besar/kecilkan, klik 2x untuk ketik langsung">
          <div class="vmix-body ppt-editable" style="font-size:${px(bodyPt)};color:#fff;">${formatBodyHtml(s.body)}</div>
          ${HANDLES_HTML}
        </div>
      `;
    }
    attachPptInteractions(stage, s);
    return;
  }

  if (s.layout === "lower_ribbon") {
    const bodyPt = s.font_size || fs.body_lower;
    stage.innerHTML = `
      ${ribbonHtml}
      <div class="vmix-lower-panel has-ribbon"></div>
      <div class="ppt-el" style="${boxStyle}" title="Tarik untuk geser/resize, klik 2x untuk ketik langsung">
        <div class="vmix-body ppt-editable" style="font-size:${px(bodyPt)};color:#fff;">${formatBodyHtml(s.body)}</div>
        ${HANDLES_HTML}
      </div>
    `;
    attachPptInteractions(stage, s);
    return;
  }

  if (s.layout === "lower_plain") {
    if (s.title && !s.body) {
      const tPt = s.font_size || fs.big_title;
      stage.innerHTML = `
        <div class="vmix-lower-panel"></div>
        <div class="ppt-el" style="${boxStyle}" title="Tarik untuk geser/resize, klik 2x untuk ketik langsung">
          <div class="vmix-lower-title ppt-editable" style="font-size:${px(tPt)};text-align:${align};">${escapeHtml(s.title)}</div>
          ${HANDLES_HTML}
        </div>
      `;
    } else {
      const bodyPt = s.font_size || fs.body_lower;
      stage.innerHTML = `
        <div class="vmix-lower-panel"></div>
        <div class="ppt-el" style="${boxStyle}" title="Tarik untuk geser/resize, klik 2x untuk ketik langsung">
          <div class="vmix-body ppt-editable" style="font-size:${px(bodyPt)};color:#fff;">${formatBodyHtml(s.body)}</div>
          ${HANDLES_HTML}
        </div>
      `;
    }
    attachPptInteractions(stage, s);
    return;
  }

  if (s.layout === "notasi") {
    stage.innerHTML = `
      <div class="vmix-notasi-box"></div>
      <div class="ppt-el" style="${boxStyle};padding:0;align-items:center;" title="Tarik untuk geser atau besar-kecilkan gambar notasi">
        ${s.image_b64 ? `<img src="${s.image_b64}" alt="Notasi Angka" style="width:100%;height:100%;object-fit:contain;pointer-events:none;" />` : `<div class="ppt-editable" style="color:#222;font-weight:700;font-size:${px(s.font_size || fs.body_right)};">${escapeHtml(s.body || s.title)}</div>`}
        ${HANDLES_HTML}
      </div>
    `;
    attachPptInteractions(stage, s);
    return;
  }

  if (s.layout === "qris") {
    const imgs = (s.qris_images || []).filter(Boolean);
    stage.innerHTML = `
      <div class="vmix-right-panel">
        ${s.title ? `<div class="vmix-title-gold" style="text-align:center;">${escapeHtml(s.title)}</div>` : ""}
        <div class="vmix-qris-grid">
          ${imgs.length ? imgs.map((src) => `<img src="${src}" alt="QRIS" />`).join("") : `<div style="color:#ccc;text-align:center;">Upload gambar QRIS Kolekte 1 &amp; 2 di panel Pengaturan kiri.</div>`}
        </div>
      </div>
    `;
  }
}

function renderEditor() {
  const form = $("editorForm");
  if (state.activeIndex < 0 || !state.slides[state.activeIndex]) {
    form.classList.add("hidden");
    return;
  }
  form.classList.remove("hidden");
  const s = state.slides[state.activeIndex];
  $("editLayout").value = s.layout || "right_plain";
  $("editTitle").value = s.title || "";
  $("editSubtitle").value = s.subtitle || "";
  $("editBody").value = s.body || "";

  const curAlign = getDefaultAlign(s);
  document.querySelectorAll(".align-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.align === curAlign);
  });
  const curValign = getDefaultValign(s);
  document.querySelectorAll(".valign-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.valign === curValign);
  });
  $("btnFmtBold").classList.toggle("active", Boolean(s.bold));
  $("btnFmtItalic").classList.toggle("active", Boolean(s.italic));
  $("btnFmtUnderline").classList.toggle("active", Boolean(s.underline));
  updateSlideFontBadge(s);
}

function layoutBadge(layout) {
  if (layout === "green") return `<span class="layout-pill green">GREEN</span>`;
  if (layout === "kolekte_table") return `<span class="layout-pill notasi">TABEL</span>`;
  if (layout === "full_ribbon") return `<span class="layout-pill ribbon">FULL + PITA</span>`;
  if (layout === "full_plain") return `<span class="layout-pill">FULL</span>`;
  if (layout === "left_ribbon") return `<span class="layout-pill ribbon">KIRI + PITA</span>`;
  if (layout === "left_plain") return `<span class="layout-pill">KIRI</span>`;
  if (layout === "right_ribbon") return `<span class="layout-pill ribbon">KANAN + PITA</span>`;
  if (layout === "right_plain") return `<span class="layout-pill">KANAN</span>`;
  if (layout === "lower_ribbon") return `<span class="layout-pill ribbon">BAWAH + PITA</span>`;
  if (layout === "lower_plain") return `<span class="layout-pill">BAWAH</span>`;
  if (layout === "notasi") return `<span class="layout-pill notasi">NOTASI</span>`;
  if (layout === "qris") return `<span class="layout-pill notasi">QRIS</span>`;
  return `<span class="layout-pill">${escapeHtml(layout)}</span>`;
}

function renderSlideList() {
  const list = $("slideList");
  const q = ($("slideSearchInput")?.value || "").trim().toLowerCase();
  const qNum = q.startsWith("#") ? q.slice(1) : q;

  const matched = [];
  state.slides.forEach((s, idx) => {
    if (!q) {
      matched.push({ s, idx });
      return;
    }
    const haystack = [
      `#${idx + 1}`,
      String(idx + 1),
      s.section || "",
      s.layout || "",
      s.title || "",
      s.subtitle || "",
      s.body || "",
    ].join(" ").toLowerCase();
    if (haystack.includes(q) || (qNum && String(idx + 1) === qNum)) {
      matched.push({ s, idx });
    }
  });

  const countEl = $("slideSearchCount");
  if (countEl) {
    countEl.textContent = q
      ? `Menampilkan ${matched.length} dari ${state.slides.length} slide`
      : "Klik slide untuk preview & edit";
  }

  if (q && !matched.length) {
    list.innerHTML = `<div style="grid-column:1/-1;padding:18px;text-align:center;color:var(--ink-soft);font-size:12.5px;">Tidak ada slide yang mengandung "<strong>${escapeHtml(q)}</strong>".</div>`;
    return;
  }

  list.innerHTML = matched
    .map(({ s, idx }) => {
      const snippet = s.layout === "green"
        ? "Green Slide (vMix)"
        : (s.body || s.title || s.section || "(kosong)").replace(/\s+/g, " ").trim();
      const cls = ["slide-item"];
      if (idx === state.activeIndex) cls.push("active");
      if (s.layout === "green") cls.push("is-green");
      return `
        <button type="button" class="${cls.join(" ")}" data-idx="${idx}">
          <div class="slide-item-top">
            <span class="slide-num">#${idx + 1} &middot; ${escapeHtml(s.section || "")}</span>
            ${layoutBadge(s.layout)}
          </div>
          <div class="slide-snippet">${escapeHtml(snippet)}</div>
        </button>
      `;
    })
    .join("");

  list.querySelectorAll(".slide-item").forEach((el) => {
    el.addEventListener("click", () => {
      state.activeIndex = parseInt(el.dataset.idx, 10);
      renderAll();
    });
  });
}

$("slideSearchInput").addEventListener("input", renderSlideList);

/* Live realtime font family & size updates on preview */
["optFontName", "fontRibbon", "fontBigTitle", "fontBodyRight", "fontBodyLower"].forEach((id) => {
  $(id).addEventListener("input", renderStage);
  $(id).addEventListener("change", renderStage);
});
window.addEventListener("resize", renderStage);

/* Per-slide alignment, vertical align, font +/- and reset box */
document.querySelectorAll(".align-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const s = state.slides[state.activeIndex];
    if (!s) return;
    s.align = btn.dataset.align;
    renderStage();
    renderEditor();
    scheduleSaveDraft();
  });
});

document.querySelectorAll(".valign-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const s = state.slides[state.activeIndex];
    if (!s) return;
    s.valign = btn.dataset.valign;
    renderStage();
    renderEditor();
    scheduleSaveDraft();
  });
});

[
  ["btnFmtBold", "bold"],
  ["btnFmtItalic", "italic"],
  ["btnFmtUnderline", "underline"],
].forEach(([id, prop]) => {
  $(id).addEventListener("click", () => {
    const s = state.slides[state.activeIndex];
    if (!s) return;
    s[prop] = !s[prop];
    renderStage();
    renderEditor();
    scheduleSaveDraft();
  });
});

function adjustSlideFont(delta) {
  const s = state.slides[state.activeIndex];
  if (!s) return;
  const base = getCurrentFontPtForTarget(s, _selectedTarget);
  if (_selectedTarget === "ribbon") {
    s.ribbon_font_size = Math.max(14, Math.min(80, base + delta));
  } else if (_selectedTarget === "sub") {
    s.sub_font_size = Math.max(14, Math.min(90, base + delta));
  } else {
    s.font_size = Math.max(16, Math.min(120, base + delta));
  }
  renderStage();
  renderEditor();
  scheduleSaveDraft();
}

$("btnFontSmaller").addEventListener("click", () => adjustSlideFont(-2));
$("btnFontLarger").addEventListener("click", () => adjustSlideFont(2));
$("btnResetBox").addEventListener("click", () => {
  const s = state.slides[state.activeIndex];
  if (!s) return;
  delete s.box;
  delete s.ribbon_box;
  delete s.sub_box;
  delete s.font_size;
  delete s.ribbon_font_size;
  delete s.sub_font_size;
  delete s.align;
  _selectedTarget = "body";
  renderStage();
  renderEditor();
  scheduleSaveDraft();
  showToast("Posisi & ukuran slide dikembalikan ke default.");
});

$("btnAddSlide").addEventListener("click", () => {
  const newSlide = {
    section: "Slide Baru",
    layout: "full_plain",
    title: "",
    subtitle: "",
    body: "Klik 2x di sini untuk mengetik teks slide baru...",
    image_b64: "",
    qris_images: [],
  };
  const insertAt = state.activeIndex >= 0 ? state.activeIndex + 1 : state.slides.length;
  state.slides.splice(insertAt, 0, newSlide);
  state.activeIndex = insertAt;
  renderAll();
  scheduleSaveDraft();
  showToast("Slide baru ditambahkan.");
});

/* Live Editor Bindings */
$("editLayout").addEventListener("change", () => {
  const s = state.slides[state.activeIndex];
  if (!s) return;
  s.layout = $("editLayout").value;
  delete s.box;
  delete s.ribbon_box;
  delete s.sub_box;
  renderStage();
  renderSlideList();
  scheduleSaveDraft();
});

["editTitle", "editSubtitle", "editBody"].forEach((id) => {
  $(id).addEventListener("input", () => {
    const s = state.slides[state.activeIndex];
    if (!s) return;
    s.title = $("editTitle").value;
    s.subtitle = $("editSubtitle").value;
    s.body = $("editBody").value;
    renderStage();
    renderSlideList();
  });
});

/* Navigation & Quick Slide Operations */
$("btnPrev").addEventListener("click", () => {
  if (state.activeIndex > 0) {
    state.activeIndex--;
    renderAll();
  }
});

$("btnNext").addEventListener("click", () => {
  if (state.activeIndex < state.slides.length - 1) {
    state.activeIndex++;
    renderAll();
  }
});

document.addEventListener("keydown", (e) => {
  if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
  if (e.key === "ArrowLeft" && state.activeIndex > 0) {
    state.activeIndex--;
    renderAll();
  } else if (e.key === "ArrowRight" && state.activeIndex < state.slides.length - 1) {
    state.activeIndex++;
    renderAll();
  }
});

$("btnAddGreen").addEventListener("click", () => {
  if (state.activeIndex < 0) return;
  const g = { section: "Green Manual", layout: "green", title: "GREEN SLIDE (vMix)", subtitle: "", body: "", image_b64: "", qris_images: [] };
  state.slides.splice(state.activeIndex + 1, 0, g);
  state.activeIndex++;
  renderAll();
  showToast("Green slide ditambahkan.");
});

$("btnSplitSlide").addEventListener("click", () => {
  const s = state.slides[state.activeIndex];
  if (!s || !s.body) return;
  const textarea = $("editBody");
  let pos = textarea.selectionStart;
  if (!pos || pos <= 3 || pos >= s.body.length - 3) {
    // Find nearest space to midpoint
    const mid = Math.floor(s.body.length / 2);
    const leftSpace = s.body.lastIndexOf(" ", mid);
    const rightSpace = s.body.indexOf(" ", mid);
    pos = leftSpace > 0 ? leftSpace : (rightSpace > 0 ? rightSpace : mid);
  }
  const head = s.body.slice(0, pos).trim();
  const tail = s.body.slice(pos).trim();
  if (!head || !tail) return;

  s.body = head;
  const nextLayout = s.layout === "full_ribbon"
    ? "full_plain"
    : (s.layout === "right_ribbon" ? "right_plain" : (s.layout === "lower_ribbon" ? "lower_plain" : s.layout));
  const nextSlide = {
    section: s.section,
    layout: nextLayout,
    title: nextLayout.endsWith("_ribbon") ? s.title : "",
    subtitle: "",
    body: tail,
    image_b64: "",
    qris_images: [],
  };
  state.slides.splice(state.activeIndex + 1, 0, nextSlide);
  renderAll();
  showToast("Slide dipecah menjadi 2.");
});

$("btnMergeNext").addEventListener("click", () => {
  if (state.activeIndex < 0 || state.activeIndex >= state.slides.length - 1) return;
  const cur = state.slides[state.activeIndex];
  const nxt = state.slides[state.activeIndex + 1];
  if (nxt.layout === "green") {
    showToast("Tidak bisa menggabung dengan Green Slide.");
    return;
  }
  cur.body = [cur.body, nxt.body].filter(Boolean).join(" ").trim();
  state.slides.splice(state.activeIndex + 1, 1);
  renderAll();
  showToast("Slide digabung dengan slide berikutnya.");
});

$("btnMoveUp").addEventListener("click", () => {
  if (state.activeIndex <= 0) return;
  const [item] = state.slides.splice(state.activeIndex, 1);
  state.slides.splice(state.activeIndex - 1, 0, item);
  state.activeIndex--;
  renderAll();
});

$("btnMoveDown").addEventListener("click", () => {
  if (state.activeIndex < 0 || state.activeIndex >= state.slides.length - 1) return;
  const [item] = state.slides.splice(state.activeIndex, 1);
  state.slides.splice(state.activeIndex + 1, 0, item);
  state.activeIndex++;
  renderAll();
});

$("btnDuplicate").addEventListener("click", () => {
  const s = state.slides[state.activeIndex];
  if (!s) return;
  state.slides.splice(state.activeIndex + 1, 0, JSON.parse(JSON.stringify(s)));
  state.activeIndex++;
  renderAll();
});

function deleteCurrentSlide() {
  if (state.activeIndex < 0) return;
  state.slides.splice(state.activeIndex, 1);
  if (state.activeIndex >= state.slides.length) state.activeIndex = state.slides.length - 1;
  renderAll();
  scheduleSaveDraft();
  showToast("Slide dihapus.");
}

$("btnDeleteSlide").addEventListener("click", deleteCurrentSlide);
$("btnDeleteTop").addEventListener("click", deleteCurrentSlide);

/* Custom Canva .pptx Template */
const MAP_FIELDS = [
  ["mapFullRibbon", "full_ribbon"],
  ["mapFullPlain", "full_plain"],
  ["mapRightRibbon", "right_ribbon"],
  ["mapRightPlain", "right_plain"],
  ["mapLowerRibbon", "lower_ribbon"],
  ["mapLowerPlain", "lower_plain"],
  ["mapQris", "qris"],
  ["mapGreen", "green"],
];

let _tplActive = false;

function renderTemplateMeta(active, meta) {
  _tplActive = Boolean(active && meta);
  if (!_tplActive) {
    $("tplFileName").textContent = "Default bawaan";
    $("tplFileName").classList.remove("loaded");
    $("tplMappingWrap").classList.add("hidden");
    $("btnResetTemplate").classList.add("hidden");
    return;
  }
  $("tplFileName").textContent = meta.filename || "Template_Canva.pptx";
  $("tplFileName").classList.add("loaded");
  $("tplMappingWrap").classList.remove("hidden");
  $("btnResetTemplate").classList.remove("hidden");

  const optsHtml = `<option value="">-- Pakai Default Bawaan --</option>` +
    (meta.slides || []).map((s) => `<option value="${s.index}">${escapeHtml(s.label)}</option>`).join("");
  const currentMap = meta.map || meta.auto_map || {};
  MAP_FIELDS.forEach(([elId, key]) => {
    const sel = $(elId);
    sel.innerHTML = optsHtml;
    const val = currentMap[key];
    sel.value = val !== null && val !== undefined ? String(val) : "";
  });
}

function getSelectedTemplateMap() {
  if (!_tplActive) return null;
  const out = {};
  MAP_FIELDS.forEach(([elId, key]) => {
    const v = $(elId).value;
    out[key] = v === "" ? null : parseInt(v, 10);
  });
  return out;
}

async function loadTemplatePptx() {
  try {
    const res = await fetch("/api/template-pptx");
    const json = await res.json();
    renderTemplateMeta(json.active, json.meta);
  } catch (e) {
    console.error(e);
  }
}

$("fileTemplatePptx").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  $("tplFileName").textContent = "Membaca...";
  const res = await fetch("/api/template-pptx", { method: "POST", body: fd });
  const json = await res.json();
  if (res.ok) {
    renderTemplateMeta(json.active, json.meta);
    showToast(`Template Canva (${json.meta.slide_count} slide) berhasil dimuat!`);
  } else {
    $("tplFileName").textContent = "Gagal membaca";
    showToast(json.detail || "Gagal membaca file .pptx");
  }
  e.target.value = "";
});

$("btnResetTemplate").addEventListener("click", async () => {
  const res = await fetch("/api/template-pptx", { method: "DELETE" });
  if (res.ok) {
    renderTemplateMeta(false, null);
    showToast("Template dikembalikan ke default bawaan.");
  }
});

/* Export PPTX */
$("btnExport").addEventListener("click", async () => {
  if (!state.slides.length) return;
  $("btnExport").disabled = true;
  $("btnExport").textContent = "Membuat PPTX...";
  try {
    const res = await fetch("/api/export-pptx", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        slides: state.slides,
        green_hex: $("optGreenColor").value || "#00B050",
        font_name: $("optFontName").value || "Calibri",
        font_sizes: {
          ribbon: parseInt($("fontRibbon").value, 10) || 32,
          big_title: parseInt($("fontBigTitle").value, 10) || 72,
          body_right: parseInt($("fontBodyRight").value, 10) || 40,
          body_lower: parseInt($("fontBodyLower").value, 10) || 38,
        },
        template_map: getSelectedTemplateMap(),
        filename: $("exportFilename").value.trim() || "Slide_Misa_vMix.pptx",
      }),
    });
    if (!res.ok) throw new Error("Gagal membuat file PPTX");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = $("exportFilename").value.trim() || "Slide_Misa_vMix.pptx";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    showToast("File PPTX berhasil di-download!");
  } catch (err) {
    showToast(err.message);
  } finally {
    $("btnExport").disabled = false;
    $("btnExport").textContent = "Download PPTX";
  }
});

/* Auto-save on input/setting changes */
[
  "exportFilename", "wartaSessionSelect",
  "songPembukaTitle", "songPembukaLyrics",
  "songPenutupTitle", "songPenutupLyrics",
  "songKomuniTitle", "songKomuniLyrics",
  "optInsertGreen", "optArdasAwal", "optArdasAkhir", "optIncludeQris",
  "optGreenColor", "optMaxRight", "optMaxLower",
  "optFontName", "fontRibbon", "fontBigTitle", "fontBodyRight", "fontBodyLower",
  "editLayout", "editTitle", "editSubtitle", "editBody",
].forEach((id) => {
  const el = $(id);
  if (!el) return;
  el.addEventListener("input", scheduleSaveDraft);
  el.addEventListener("change", scheduleSaveDraft);
});

[
  "btnAddGreen", "btnSplitSlide", "btnMergeNext",
  "btnMoveUp", "btnMoveDown", "btnDuplicate", "btnDeleteSlide",
].forEach((id) => {
  const el = $(id);
  if (el) el.addEventListener("click", scheduleSaveDraft);
});

$("btnClearMisa").addEventListener("click", () => {
  state.misaData = null;
  state.misaFileName = "";
  $("fileMisa").value = "";
  $("misaFileName").textContent = "Belum dipilih";
  $("misaFileName").classList.remove("loaded");
  $("misaSummary").classList.add("hidden");
  $("btnClearMisa").classList.add("hidden");
  $("detectedSongsBox").classList.add("hidden");
  $("tabPembuka").textContent = "Pembuka";
  $("tabPenutup").textContent = "Penutup";
  $("tabKomuni").textContent = "Komuni";
  scheduleSaveDraft();
  showToast("File Teks Misa dihapus. Silakan upload yang baru.");
});

$("btnClearWarta").addEventListener("click", () => {
  state.wartaSessions = [];
  state.wartaFileName = "";
  state.selectedWartaId = "";
  $("fileWarta").value = "";
  $("wartaFileName").textContent = "Belum dipilih";
  $("wartaFileName").classList.remove("loaded");
  $("wartaSessionWrap").classList.add("hidden");
  $("btnClearWarta").classList.add("hidden");
  scheduleSaveDraft();
  showToast("File Warta Paroki dihapus. Silakan upload yang baru.");
});

/* Reset All with Confirmation Alert */
$("btnResetAll").addEventListener("click", async () => {
  const ok = window.confirm(
    "Yakin ingin mereset semua data (Teks Misa, Warta Paroki, Lirik Lagu, dan seluruh slide)?\n\nData yang belum di-download akan dihapus."
  );
  if (!ok) return;

  localStorage.removeItem(LS_DRAFT_KEY);
  try { await fetch("/api/draft", { method: "DELETE" }); } catch (_) {}
  state.misaData = null;
  state.misaFileName = "";
  state.wartaSessions = [];
  state.wartaFileName = "";
  state.selectedWartaId = "";
  state.slides = [];
  state.activeIndex = -1;

  $("fileMisa").value = "";
  $("fileWarta").value = "";
  $("misaFileName").textContent = "Belum dipilih";
  $("misaFileName").classList.remove("loaded");
  $("misaSummary").classList.add("hidden");
  $("btnClearMisa").classList.add("hidden");
  $("wartaFileName").textContent = "Belum dipilih";
  $("wartaFileName").classList.remove("loaded");
  $("wartaSessionWrap").classList.add("hidden");
  $("btnClearWarta").classList.add("hidden");
  $("detectedSongsBox").classList.add("hidden");
  $("tabPembuka").textContent = "Pembuka";
  $("tabPenutup").textContent = "Penutup";
  $("tabKomuni").textContent = "Komuni (opsional)";
  $("exportFilename").value = "Slide_Misa_vMix.pptx";

  ["songPembukaTitle", "songPembukaLyrics", "songPenutupTitle", "songPenutupLyrics", "songKomuniTitle", "songKomuniLyrics"].forEach((id) => {
    $(id).value = "";
  });

  renderAll();
  showToast("Semua data berhasil direset.");
});

loadQris();
loadTemplatePptx();
restoreDraft();

window.addEventListener("beforeunload", () => {
  try {
    localStorage.setItem(LS_DRAFT_KEY, JSON.stringify(collectDraftPayload()));
  } catch (_) {}
});
