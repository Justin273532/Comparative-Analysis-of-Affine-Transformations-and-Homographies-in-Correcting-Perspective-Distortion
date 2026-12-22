(function () {
  "use strict";
  const PRESETS = {
    "A4 potret": [600, 849],
    "A4 lanskap": [849, 600],
    "Ukuran khusus": null,
  };
  const state = {
    view: "beranda",
    photos: [],
    selectedPhotoId: null,
    photoHistories: {},
    runs: [],
    runFilter: "all",
    selectedRunId: null,
    selectedRunDetail: null,
    selectedBatchItemIdx: 0,
    selectedSynthDoc: "letter",
    selectedSynthAngle: 30,
    activeJobId: null,
    pollTimer: null,
    chartObservers: [],
    compareZoom: 1,
    comparePan: { x: 0, y: 0 },
    syncCompare: true,
    lightbox: { items: [], index: 0, zoom: 1, pan: { x: 0, y: 0 }, drag: null },
  };
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }
  function formatDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString("id-ID", {
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }
  function formatNum(val, digits = 3) {
    if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
    const num = Number(val);
    if (num === 0) return (0).toFixed(digits);
    if (Math.abs(num) < 1e-5) return num.toExponential(2);
    return num.toFixed(digits);
  }
  function statusBadgeClass(status) {
    switch (status) {
      case "Selesai": return "badge-success";
      case "Siap diproses": return "badge-ready";
      case "Gagal": return "badge-danger";
      case "Memproses": return "badge-warning";
      default: return "badge-neutral";
    }
  }
  function toast(message, kind = "info") {
    const region = $("#toast-region");
    const el = document.createElement("div");
    el.className = `toast${kind === "error" ? " is-error" : kind === "success" ? " is-success" : ""}`;
    el.textContent = message;
    region.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transition = "opacity 220ms ease";
      setTimeout(() => el.remove(), 240);
    }, 4200);
  }
  async function api(url, options = {}) {
    const res = await fetch(url, options);
    const contentType = res.headers.get("content-type") || "";
    const data = contentType.includes("application/json") ? await res.json() : null;
    if (!res.ok) {
      const msg = (data && data.error) || `Permintaan gagal (HTTP ${res.status})`;
      throw new Error(msg);
    }
    return data;
  }
  function clearChartObservers() {
    state.chartObservers.forEach((obs) => obs && obs.disconnect());
    state.chartObservers = [];
  }
  function setView(viewName, updateHash = true) {
    const allowed = ["beranda", "foto", "sintetis", "hasil"];
    if (!allowed.includes(viewName)) viewName = "beranda";
    state.view = viewName;
    $$(".view").forEach((sec) => sec.classList.toggle("is-active", sec.id === `view-${viewName}`));
    $$("#main-nav .nav-item").forEach((btn) => {
      const active = btn.dataset.view === viewName;
      btn.classList.toggle("is-active", active);
      if (active) btn.setAttribute("aria-current", "page");
      else btn.removeAttribute("aria-current");
    });
    if (updateHash) window.scrollTo(0, 0);
    if (updateHash && window.location.hash !== `#${viewName}`) {
      history.replaceState(null, "", `#${viewName}`);
    }
    if (viewName === "foto") {

      setTimeout(() => {
        if (cornerCanvas && cornerCanvas.image) cornerCanvas.fitToView();
      }, 30);
    } else if (viewName === "sintetis") {
      loadLatestSyntheticPreview();
    } else if (viewName === "hasil") {
      renderRunsList();
      if (!state.selectedRunId && state.runs.length) {
        selectRun(state.runs[0].run_id);
      }
    } else if (viewName === "beranda") {
      refreshOverview();
    }
  }
  async function refreshOverview() {
    try {
      const data = await api("/api/overview");
      $("#nav-photo-count").textContent = String(data.photo_counts.total);
      $("#nav-run-count").textContent = String(data.run_counts.total);
      renderRecentRuns(data.recent_runs || []);

      if (data.active_job && !state.activeJobId) {
        trackJob(data.active_job.id, data.active_job.type);
      }
    } catch (err) {
      toast(err.message, "error");
    }
  }
  async function loadSample() {
    const run = state.runs.find((item) => item.type === "sintetis");
    if (!run) return;
    const buttons = $$("[data-sample]");
    const select = $("#sample-angle");
    try {
      const data = await api(`/api/runs/${encodeURIComponent(run.run_id)}`);
      const examples = data.run.cases.filter((item) => item.document === "grid" &&
        buttons.every((button) => item.images[button.dataset.sample]));
      if (!examples.length) return;
      for (const item of examples) {
        select.add(new Option(`${item.angle_deg}°`, item.angle_deg, false, item.angle_deg === 45));
      }
      function showAngle() {
        const example = examples[select.selectedIndex];
        const slides = buttons.map((button) => ({
          title: $("strong", button).textContent,
          subtitle: `Simulasi ${example.angle_deg}°`,
          src: example.images[button.dataset.sample],
        }));
        buttons.forEach((button, index) => {
          $("img", button).src = slides[index].src;
          button.onclick = () => openLightbox(slides, index);
        });
      }
      select.onchange = showAngle;
      showAngle();
      $("#sample").hidden = false;
    } catch (error) {
      console.warn("Contoh simulasi tidak tersedia", error);
    }
  }
  function renderRecentRuns(runs) {
    const container = $("#dash-recent-runs");
    if (!runs.length) {
      container.innerHTML = `<div class="empty-inline">Belum ada hasil tersimpan.</div>`;
      return;
    }
    container.innerHTML = runs
      .map((r) => {
        const typeBadge = r.type === "foto"
          ? `<span class="badge badge-ready">Foto Nyata</span>`
          : `<span class="badge badge-homo">Sintetis</span>`;
        const meta = r.type === "foto"
          ? `${r.succeeded}/${r.total_items} foto berhasil · ${formatDate(r.created_at)}`
          : `${r.total_items} kasus · ${formatDate(r.created_at)}`;
        return `
          <button type="button" class="recent-row" data-open-run="${escapeHtml(r.run_id)}">
            <div>
              <span class="recent-row-title">${escapeHtml(r.title)}</span>
              <span class="recent-row-meta">${escapeHtml(meta)}</span>
            </div>
            ${typeBadge}
          </button>`;
      })
      .join("");
    $$("[data-open-run]", container).forEach((btn) => {
      btn.addEventListener("click", () => openRunInResults(btn.dataset.openRun));
    });
  }
  let cornerCanvas = null;
  let saveTimer = null;
  function selectedPhoto() {
    return state.photos.find((p) => p.id === state.selectedPhotoId) || null;
  }
  async function loadPhotos(selectId = null) {
    try {
      const data = await api("/api/photos");
      state.photos = data.photos || [];
      $("#nav-photo-count").textContent = String(state.photos.length);
      $("#photo-list-count").textContent = String(state.photos.length);
      if (selectId && state.photos.some((p) => p.id === selectId)) {
        state.selectedPhotoId = selectId;
      } else if (!state.photos.some((p) => p.id === state.selectedPhotoId)) {
        state.selectedPhotoId = state.photos.length ? state.photos[0].id : null;
      }
      renderPhotoList();
      await syncEditorWithSelectedPhoto();
      updateProcessButtons();
    } catch (err) {
      toast(err.message, "error");
    }
  }
  function renderPhotoList() {
    const list = $("#photo-list");
    if (!state.photos.length) {
      list.innerHTML = `
        <div class="empty-state">
          <p>Belum ada foto diimpor.</p>
        </div>`;
      return;
    }
    list.innerHTML = state.photos
      .map((p) => {
        const isSelected = p.id === state.selectedPhotoId;
        const dims = `${p.image_size[0]}×${p.image_size[1]}`;
        const condTag = p.condition ? `<span>· ${escapeHtml(p.condition)}</span>` : "";
        return `
          <div class="photo-item${isSelected ? " is-selected" : ""}" role="option" aria-selected="${isSelected}" tabindex="0" data-photo-id="${escapeHtml(p.id)}">
            <img class="photo-thumb" src="${escapeHtml(p.thumbnail_url)}" alt="${escapeHtml(p.name)}" loading="lazy">
            <div class="photo-item-body">
              <div class="photo-item-name" title="${escapeHtml(p.name)}">${escapeHtml(p.name)}</div>
              <div class="photo-item-meta">
                <span class="badge ${statusBadgeClass(p.status)}">${escapeHtml(p.status)}</span>
                <span class="mono">${dims}</span>
                ${condTag}
              </div>
            </div>
            <button type="button" class="photo-delete-btn" data-delete-photo="${escapeHtml(p.id)}" title="Hapus foto dari daftar" aria-label="Hapus ${escapeHtml(p.name)}">
              <svg class="icon icon-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>
            </button>
          </div>`;
      })
      .join("");
    $$(".photo-item", list).forEach((el) => {
      el.addEventListener("click", (e) => {
        if (e.target.closest("[data-delete-photo]")) return;
        selectPhoto(el.dataset.photoId);
      });
      el.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          selectPhoto(el.dataset.photoId);
        }
      });
    });
    $$("[data-delete-photo]", list).forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        await deletePhoto(btn.dataset.deletePhoto);
      });
    });
  }
  async function selectPhoto(photoId) {
    if (state.selectedPhotoId && cornerCanvas) {
      state.photoHistories[state.selectedPhotoId] = cornerCanvas.getHistory();
    }
    state.selectedPhotoId = photoId;
    renderPhotoList();
    await syncEditorWithSelectedPhoto();
    updateProcessButtons();
  }
  async function syncEditorWithSelectedPhoto() {
    const photo = selectedPhoto();
    const empty = $("#canvas-empty");
    const widthInput = $("#cfg-width");
    const heightInput = $("#cfg-height");
    const condInput = $("#cfg-condition");
    const jumpBtn = $("#btn-jump-photo-result");
    if (!photo) {
      $("#editor-photo-name").textContent = "Titik sudut";
      $("#editor-photo-dims").textContent = "";
      empty.classList.remove("is-hidden");
      await cornerCanvas.setPhoto(null, null, [], []);
      updateCornerUI([]);
      widthInput.disabled = true;
      heightInput.disabled = true;
      condInput.disabled = true;
      $$(".preset-pill").forEach((b) => (b.disabled = true));
      $$("#condition-chips .chip").forEach((b) => (b.disabled = true));
      jumpBtn.classList.add("is-hidden");
      $("#cfg-size-error").textContent = "";
      $("#corner-validation-bar").className = "validation-bar";
      $("#corner-validation-text").textContent = "";
      return;
    }
    empty.classList.add("is-hidden");
    $("#editor-photo-name").textContent = photo.name;
    $("#editor-photo-dims").textContent = `${photo.image_size[0]} × ${photo.image_size[1]} px`;
    const history = state.photoHistories[photo.id] || [];
    try {
      await cornerCanvas.setPhoto(photo.image_url, photo.image_size, photo.points, history);
    } catch (_e) {
      toast("Gagal memuat pratinjau foto.", "error");
    }
    $$(".preset-pill").forEach((b) => {
      b.disabled = false;
      b.classList.toggle("is-active", b.dataset.preset === photo.preset);
    });
    const isCustom = photo.preset === "Ukuran khusus";
    widthInput.value = String(photo.width);
    heightInput.value = String(photo.height);
    widthInput.disabled = !isCustom;
    heightInput.disabled = !isCustom;
    condInput.disabled = false;
    condInput.value = photo.condition || "";
    $$("#condition-chips .chip").forEach((b) => {
      b.disabled = false;
      b.classList.toggle("is-active", b.dataset.cond === (photo.condition || ""));
    });
    $("#cfg-size-error").textContent = photo.size_valid ? "" : (photo.size_error || "");
    if (photo.last_run_id) {
      jumpBtn.classList.remove("is-hidden");
      jumpBtn.onclick = () => openRunInResults(photo.last_run_id, photo.last_item_folder);
    } else {
      jumpBtn.classList.add("is-hidden");
    }
    updateCornerUI(photo.points);
  }
  function updateCornerUI(points) {
    const photo = selectedPhoto();
    for (let i = 0; i < 4; i++) {
      const pill = $(`.corner-pill[data-corner="${i}"]`);
      const xy = $(`#xy-${i}`);
      const pt = points[i];
      pill.classList.toggle("is-placed", Boolean(pt));
      pill.classList.toggle("is-next", Boolean(photo) && points.length === i);
      xy.textContent = pt ? `${Math.round(pt[0])}, ${Math.round(pt[1])}` : "—";
    }
    $("#btn-corner-undo").disabled = !photo || !cornerCanvas || !cornerCanvas.canUndo();
    $("#btn-corner-reset").disabled = !photo || !points.length;
    const bar = $("#corner-validation-bar");
    const txt = $("#corner-validation-text");
    if (!photo) return;
    if (points.length < 4) {
      bar.className = "validation-bar";
      txt.textContent = `Klik sudut ${points.length + 1} (${window.CORNER_NAMES[points.length]}) pada foto.`;
      return;
    }
    const check = window.validateClockwiseQuad(points, photo.image_size[0], photo.image_size[1]);
    if (check.valid) {
      bar.className = "validation-bar is-valid";
      txt.textContent = check.message;
    } else {
      bar.className = "validation-bar is-error";
      txt.textContent = check.message;
    }
  }
  async function savePhotoUpdate(photoId, payload) {
    try {
      $("#photo-save-state").textContent = "Menyimpan perubahan…";
      const res = await api(`/api/photos/${photoId}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const updated = res.photo;
      const idx = state.photos.findIndex((p) => p.id === updated.id);
      if (idx !== -1) state.photos[idx] = updated;
      $("#photo-save-state").textContent = "Tersimpan otomatis";
      $("#cfg-size-error").textContent = updated.size_valid ? "" : (updated.size_error || "");
      renderPhotoList();
      updateProcessButtons();
      refreshOverview();
    } catch (err) {
      $("#photo-save-state").textContent = err.message;
      if (payload.width !== undefined || payload.height !== undefined) {
        $("#cfg-size-error").textContent = err.message;
      } else {
        toast(err.message, "error");
      }
    }
  }
  function scheduleConfigSave(photoId, payload) {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => savePhotoUpdate(photoId, payload), 280);
  }
  async function uploadFiles(fileList) {
    if (!fileList || !fileList.length) return;
    const fd = new FormData();
    for (const file of fileList) {
      fd.append("files", file);
    }
    try {
      const res = await fetch("/api/photos", { method: "POST", body: fd });
      const data = await res.json();
      if (data.errors && data.errors.length) {
        data.errors.forEach((e) => toast(`${e.filename}: ${e.error}`, "error"));
      }
      if (data.added && data.added.length) {
        toast(`${data.added.length} foto berhasil diimpor.`, "success");
        await loadPhotos(data.added[0].id);
        refreshOverview();
      } else if (!res.ok && data.error) {
        toast(data.error, "error");
      }
    } catch (err) {
      toast(`Gagal mengunggah foto: ${err.message}`, "error");
    }
  }
  async function deletePhoto(photoId) {
    try {
      await api(`/api/photos/${photoId}`, { method: "DELETE" });
      delete state.photoHistories[photoId];
      toast("Foto dihapus dari daftar.", "info");
      await loadPhotos();
      refreshOverview();
    } catch (err) {
      toast(err.message, "error");
    }
  }
  function updateProcessButtons() {
    const busy = Boolean(state.activeJobId);
    const photo = selectedPhoto();
    const readyCount = state.photos.filter((p) => p.ready).length;
    $("#btn-process-single").disabled = busy || !photo || !photo.ready;
    $("#btn-process-batch").disabled = busy || readyCount === 0;
    $("#btn-process-batch-label").textContent = readyCount > 0
      ? `Proses Semua yang Siap (${readyCount})`
      : "Proses Semua yang Siap";
    $("#btn-run-synthetic").disabled = busy;
  }
  async function startPhotoExperiment(allReady) {
    const photo = selectedPhoto();
    const body = allReady ? { all_ready: true } : { photo_ids: photo ? [photo.id] : [] };
    try {
      const res = await api("/api/experiments/photos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      trackJob(res.job.id, "foto");
    } catch (err) {
      toast(err.message, "error");
    }
  }
  async function startSyntheticExperiment() {
    const repeats = Number($("#synth-repeats").value);
    if (!Number.isInteger(repeats) || repeats < 1 || repeats > 20) {
      toast("Jumlah pengulangan waktu harus bilangan bulat antara 1 dan 20.", "error");
      return;
    }
    try {
      const res = await api("/api/experiments/synthetic", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repeats }),
      });
      trackJob(res.job.id, "sintetis");
    } catch (err) {
      toast(err.message, "error");
    }
  }
  function trackJob(jobId, type) {
    state.activeJobId = jobId;
    updateProcessButtons();
    $("#rail-active-job").classList.remove("is-hidden");
    if (type === "foto") {
      const banner = $("#photo-job-banner");
      banner.className = "job-banner";
      $("#btn-open-photo-job-result").classList.add("is-hidden");
    } else {
      const banner = $("#synth-job-banner");
      banner.className = "job-banner";
      $("#btn-open-synth-result").classList.add("is-hidden");
    }
    pollJob(jobId);
  }
  async function pollJob(jobId) {
    clearTimeout(state.pollTimer);
    try {
      const { job } = await api(`/api/jobs/${jobId}`);
      renderJobProgress(job);
      if (job.status === "queued" || job.status === "running") {
        state.pollTimer = setTimeout(() => pollJob(jobId), 350);
        return;
      }
      state.activeJobId = null;
      $("#rail-active-job").classList.add("is-hidden");
      updateProcessButtons();
      await Promise.all([loadPhotos(state.selectedPhotoId), loadRuns(), refreshOverview()]);
      if (job.status === "completed") {
        toast(job.message, "success");
        if (job.type === "sintetis") {
          loadLatestSyntheticPreview(job.run_id);
        }
      } else {
        toast(job.message || "Eksperimen gagal.", "error");
      }
    } catch (err) {
      state.activeJobId = null;
      $("#rail-active-job").classList.add("is-hidden");
      updateProcessButtons();
      toast(err.message, "error");
    }
  }
  function renderJobProgress(job) {
    const pct = Math.round(job.percent || 0);
    $("#rail-job-label").textContent = `${job.type === "foto" ? "Foto" : "Sintetis"} · ${pct}%`;
    $("#rail-job-bar").style.width = `${pct}%`;
    const isDone = job.status === "completed";
    const isErr = job.status === "failed";
    if (job.type === "foto") {
      const banner = $("#photo-job-banner");
      banner.className = `job-banner${isDone ? " is-done" : isErr ? " is-error" : ""}`;
      $("#photo-job-dot").className = `pulse-dot${isDone ? " is-done" : isErr ? " is-error" : ""}`;
      $("#photo-job-message").textContent = job.message;
      $("#photo-job-percent").textContent = `${pct}%`;
      $("#photo-job-bar").style.width = `${pct}%`;
      const itemsEl = $("#photo-job-items");
      itemsEl.innerHTML = (job.items || [])
        .map((it) => `<span class="badge ${statusBadgeClass(it.status)}">${escapeHtml(it.name)}: ${escapeHtml(it.status)}</span>`)
        .join("");
      const openBtn = $("#btn-open-photo-job-result");
      if (isDone && job.run_id) {
        openBtn.classList.remove("is-hidden");
        openBtn.onclick = () => openRunInResults(job.run_id);
      }
    } else {
      const banner = $("#synth-job-banner");
      banner.className = `job-banner${isDone ? " is-done" : isErr ? " is-error" : ""}`;
      $("#synth-job-dot").className = `pulse-dot${isDone ? " is-done" : isErr ? " is-error" : ""}`;
      $("#synth-job-message").textContent = job.message;
      $("#synth-job-percent").textContent = `${pct}%`;
      $("#synth-job-bar").style.width = `${pct}%`;
      const openBtn = $("#btn-open-synth-result");
      if (isDone && job.run_id) {
        openBtn.classList.remove("is-hidden");
        openBtn.onclick = () => openRunInResults(job.run_id);
      }
    }
  }
  async function loadRuns() {
    try {
      const data = await api("/api/runs");
      state.runs = data.runs || [];
      $("#nav-run-count").textContent = String(state.runs.length);
      renderRunsList();
    } catch (err) {
      toast(err.message, "error");
    }
  }
  function renderRunsList() {
    const container = $("#runs-list");
    const filtered = state.runs.filter((r) => state.runFilter === "all" || r.type === state.runFilter);
    if (!filtered.length) {
      container.innerHTML = `<div class="empty-inline">Belum ada hasil pada kategori ini.</div>`;
      return;
    }
    container.innerHTML = filtered
      .map((r) => {
        const selected = r.run_id === state.selectedRunId;
        const badge = r.type === "foto"
          ? `<span class="badge badge-ready">Foto</span>`
          : `<span class="badge badge-homo">Sintetis</span>`;
        const sub = r.type === "foto"
          ? `${r.succeeded}/${r.total_items} berhasil · ${formatDate(r.created_at)}`
          : `${r.total_items} kasus · ${formatDate(r.created_at)}`;
        return `
          <button type="button" class="run-item${selected ? " is-selected" : ""}" data-run-id="${escapeHtml(r.run_id)}">
            <div class="run-item-top">
              <span class="run-item-title">${escapeHtml(r.title)}</span>
              ${badge}
            </div>
            <span class="run-item-sub">${escapeHtml(sub)}</span>
          </button>`;
      })
      .join("");
    $$("[data-run-id]", container).forEach((btn) => {
      btn.addEventListener("click", () => selectRun(btn.dataset.runId));
    });
  }
  async function openRunInResults(runId, itemFolder = null) {
    state.runFilter = "all";
    $$(".filter-tab").forEach((t) => t.classList.toggle("is-active", t.dataset.runFilter === "all"));
    setView("hasil");
    await selectRun(runId, itemFolder);
  }
  async function selectRun(runId, preferredItemFolder = null) {
    state.selectedRunId = runId;
    renderRunsList();
    const stage = $("#run-detail-stage");
    stage.innerHTML = `<div class="panel empty-state"><p>Memuat detail hasil eksperimen…</p></div>`;
    try {
      const { run } = await api(`/api/runs/${encodeURIComponent(runId)}`);
      state.selectedRunDetail = run;
      state.selectedBatchItemIdx = 0;
      if (preferredItemFolder && run.items) {
        const found = run.items.findIndex((it) => it.folder === preferredItemFolder);
        if (found !== -1) state.selectedBatchItemIdx = found;
      }
      resetCompareTransform();
      renderRunDetail(stage, run);
    } catch (err) {
      stage.innerHTML = `<div class="panel empty-state"><p>Gagal memuat hasil</p><span>${escapeHtml(err.message)}</span></div>`;
    }
  }
  async function loadLatestSyntheticPreview(preferredRunId = null) {
    const container = $("#synth-latest-container");
    if (!state.runs.length) await loadRuns();
    const synthRuns = state.runs.filter((r) => r.type === "sintetis");
    const targetId = preferredRunId || (synthRuns.length ? synthRuns[0].run_id : null);
    if (!targetId) {
      container.innerHTML = `
        <div class="panel empty-state">
          <p>Belum ada hasil eksperimen sintetis tersimpan.</p>
        </div>`;
      return;
    }
    try {
      const { run } = await api(`/api/runs/${encodeURIComponent(targetId)}`);
      renderSyntheticDetail(container, run, true);
    } catch (err) {
      container.innerHTML = `<div class="panel empty-state"><p>${escapeHtml(err.message)}</p></div>`;
    }
  }
  function renderRunDetail(container, run) {
    clearChartObservers();
    if (run.type === "foto") {
      renderPhotoRunDetail(container, run);
    } else {
      renderSyntheticDetail(container, run, false);
    }
  }
  function resetCompareTransform() {
    state.compareZoom = 1;
    state.comparePan = { x: 0, y: 0 };
  }
  function applyCompareTransforms(root) {
    const { x, y } = state.comparePan;
    const z = state.compareZoom;
    $$(".compare-viewport img", root).forEach((img) => {
      img.style.transform = `translate(${x}px, ${y}px) scale(${z})`;
    });
    const lbl = $(".compare-zoom-label", root);
    if (lbl) lbl.textContent = `${Math.round(z * 100)}%`;
  }
  function bindCompareViewports(root, lightboxItems) {
    const zoomIn = $(".btn-cmp-zoom-in", root);
    const zoomOut = $(".btn-cmp-zoom-out", root);
    const zoomReset = $(".btn-cmp-zoom-reset", root);
    const setZoom = (val) => {
      state.compareZoom = Math.max(0.5, Math.min(8, val));
      if (state.compareZoom <= 1.01) state.comparePan = { x: 0, y: 0 };
      applyCompareTransforms(root);
    };
    if (zoomIn) zoomIn.onclick = () => setZoom(state.compareZoom * 1.35);
    if (zoomOut) zoomOut.onclick = () => setZoom(state.compareZoom / 1.35);
    if (zoomReset) zoomReset.onclick = () => { resetCompareTransform(); applyCompareTransforms(root); };
    $$(".compare-viewport", root).forEach((vp, idx) => {
      let dragging = false;
      let startX = 0, startY = 0, baseX = 0, baseY = 0;
      vp.addEventListener("wheel", (e) => {
        if (!e.ctrlKey && state.compareZoom <= 1.01 && e.deltaY > 0) return;
        e.preventDefault();
        setZoom(state.compareZoom * (e.deltaY < 0 ? 1.18 : 1 / 1.18));
      }, { passive: false });
      vp.addEventListener("pointerdown", (e) => {
        if (e.button !== 0) return;
        dragging = true;
        startX = e.clientX;
        startY = e.clientY;
        baseX = state.comparePan.x;
        baseY = state.comparePan.y;
        vp.setPointerCapture(e.pointerId);
      });
      vp.addEventListener("pointermove", (e) => {
        if (!dragging) return;
        state.comparePan.x = baseX + (e.clientX - startX);
        state.comparePan.y = baseY + (e.clientY - startY);
        applyCompareTransforms(root);
      });
      vp.addEventListener("pointerup", () => { dragging = false; });
      vp.addEventListener("dblclick", () => openLightbox(lightboxItems, idx));
    });
    $$("[data-open-lb]", root).forEach((btn) => {
      btn.addEventListener("click", () => openLightbox(lightboxItems, Number(btn.dataset.openLb)));
    });
  }
  function renderMatrixHtml(title, badgeClass, matrix, note) {
    const cells = [];
    for (let r = 0; r < 3; r++) {
      for (let c = 0; c < 3; c++) {
        const val = matrix[r][c];
        const isProj = r === 2 && (c === 0 || c === 1);
        const text = Math.abs(val) < 1e-12 ? "0" : Number(val).toPrecision(6);
        cells.push(`<span class="matrix-cell${isProj ? " is-projective" : ""}">${escapeHtml(text)}</span>`);
      }
    }
    const copyText = matrix.map((row) => row.map((v) => Number(v).toPrecision(8)).join("\t")).join("\n");
    return `
      <div class="panel matrix-card">
        <div class="matrix-head">
          <div style="display:flex;align-items:center;gap:8px;">
            <span class="badge ${badgeClass}">${escapeHtml(title)}</span>
            <span class="muted" style="font-size:12px;">Matriks 3 × 3</span>
          </div>
          <button type="button" class="btn btn-ghost btn-sm" data-copy-matrix="${escapeHtml(copyText)}">Salin</button>
        </div>
        <div class="matrix-bracket-wrap">
          <div class="matrix-bracket-left" aria-hidden="true"></div>
          <div class="matrix-cells">${cells.join("")}</div>
          <div class="matrix-bracket-right" aria-hidden="true"></div>
        </div>
        <p class="matrix-caption">${escapeHtml(note)}</p>
      </div>`;
  }
  function bindCopyMatrixButtons(root) {
    $$("[data-copy-matrix]", root).forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(btn.dataset.copyMatrix);
          toast("Matriks 3×3 disalin ke papan klip.", "success");
        } catch (_e) {
          toast("Tidak dapat menyalin otomatis di browser ini.", "error");
        }
      });
    });
  }
  function renderPhotoRunDetail(container, run) {
    const items = run.items || [];
    const activeItem = items[state.selectedBatchItemIdx] || items[0];
    const tabsHtml = items.length > 1
      ? `<div class="item-selector-bar">${items
          .map((it, idx) => {
            const errDot = it.error ? ` <span class="badge badge-danger">Gagal</span>` : "";
            return `<button type="button" class="item-tab${idx === state.selectedBatchItemIdx ? " is-active" : ""}" data-batch-idx="${idx}">${idx + 1}. ${escapeHtml(it.name)}${errDot}</button>`;
          })
          .join("")}</div>`
      : "";
    let itemSectionHtml = "";
    const lightboxItems = [];
    if (!activeItem) {
      itemSectionHtml = `<div class="panel empty-state"><p>Tidak ada foto pada batch ini.</p></div>`;
    } else if (activeItem.error || !activeItem.methods) {
      itemSectionHtml = `
        <div class="panel empty-state">
          <p>Foto "${escapeHtml(activeItem.name)}" gagal diproses</p>
          <span>${escapeHtml(activeItem.error || "Terjadi kesalahan saat pemrosesan.")}</span>
        </div>`;
    } else {
      const afin = activeItem.methods.afin;
      const homo = activeItem.methods.homografi;
      lightboxItems.push(
        { title: `${activeItem.name} — Citra Asli`, subtitle: `${activeItem.source_size_px[0]} × ${activeItem.source_size_px[1]} px`, src: activeItem.images.asli },
        { title: `${activeItem.name} — Hasil Afin`, subtitle: `${activeItem.target_size_px[0]} × ${activeItem.target_size_px[1]} px · Residual ${formatNum(afin.corner_rmse_px, 4)} px`, src: activeItem.images.afin },
        { title: `${activeItem.name} — Hasil Homografi`, subtitle: `${activeItem.target_size_px[0]} × ${activeItem.target_size_px[1]} px · Residual ${formatNum(homo.corner_rmse_px, 4)} px`, src: activeItem.images.homografi }
      );
      itemSectionHtml = `
        <div class="panel compare-panel">
          <div class="compare-toolbar">
            <div>
              <h2>${escapeHtml(activeItem.name)}</h2>
              <span class="muted" style="font-size:12.5px;">
                Asli <span class="mono">${activeItem.source_size_px[0]}×${activeItem.source_size_px[1]}</span> → Target <span class="mono">${activeItem.target_size_px[0]}×${activeItem.target_size_px[1]} px</span> (${escapeHtml(activeItem.size_preset || "Khusus")})
                ${activeItem.condition_label ? ` · Kondisi: <strong>${escapeHtml(activeItem.condition_label)}</strong>` : ""}
              </span>
            </div>
            <div class="zoom-group">
              <button type="button" class="icon-btn btn-cmp-zoom-out" aria-label="Perkecil perbandingan"><svg class="icon icon-sm" viewBox="0 0 24 24"><path d="M5 12h14"/></svg></button>
              <span class="mono zoom-readout compare-zoom-label">100%</span>
              <button type="button" class="icon-btn btn-cmp-zoom-in" aria-label="Perbesar perbandingan"><svg class="icon icon-sm" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg></button>
              <button type="button" class="btn btn-ghost btn-sm btn-cmp-zoom-reset">Pas</button>
            </div>
          </div>
          <div class="compare-grid">
            ${[
              { label: "Citra Asli", badge: "badge-neutral", url: activeItem.images.asli, idx: 0 },
              { label: "Hasil Afin", badge: "badge-afin", url: activeItem.images.afin, idx: 1 },
              { label: "Hasil Homografi", badge: "badge-homo", url: activeItem.images.homografi, idx: 2 },
            ]
              .map(
                (p) => `
              <div class="compare-card">
                <div class="compare-card-head">
                  <span class="badge ${p.badge}">${p.label}</span>
                  <div class="compare-card-actions">
                    <button type="button" class="btn btn-ghost btn-sm" data-open-lb="${p.idx}" title="Buka layar penuh">Penuh</button>
                    <a class="btn btn-ghost btn-sm" href="${escapeHtml(p.url)}?download=1" download>PNG</a>
                  </div>
                </div>
                <div class="compare-viewport" title="Seret untuk menggeser · Klik ganda untuk layar penuh">
                  <img src="${escapeHtml(p.url)}" alt="${p.label} ${escapeHtml(activeItem.name)}">
                </div>
              </div>`
              )
              .join("")}
          </div>
        </div>
        <details class="metric-guide"><summary>Cara membaca metrik</summary><div class="metric-distinction-grid">
          <div class="distinction-box">
            <h3>Residual sudut</h3>
            <p>${escapeHtml(run.metric_notes.fitting_residual)}</p>
          </div>
          <div class="distinction-box is-independent">
            <h3>Galat di bagian dalam</h3>
            <p>${escapeHtml(run.metric_notes.independent_error)}</p>
          </div>
        </div>
        </details>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Metode</th>
                <th class="num">Residual Fitting Sudut (RMSE px)</th>
                <th class="num">Galat Geometris Independen</th>
                <th class="num">Estimasi (ms)</th>
                <th class="num">Warping (ms)</th>
                <th class="num">Total (ms)</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><span class="badge badge-afin">Afin (Least Squares)</span></td>
                <td class="num">${formatNum(afin.corner_rmse_px, 4)}</td>
                <td class="num muted">Butuh acuan</td>
                <td class="num">${formatNum(afin.estimate_ms, 3)}</td>
                <td class="num">${formatNum(afin.warp_ms, 2)}</td>
                <td class="num"><strong>${formatNum(afin.total_ms, 2)}</strong></td>
              </tr>
              <tr>
                <td><span class="badge badge-homo">Homografi (Normalized DLT)</span></td>
                <td class="num">${formatNum(homo.corner_rmse_px, 4)}</td>
                <td class="num muted">Butuh acuan</td>
                <td class="num">${formatNum(homo.estimate_ms, 3)}</td>
                <td class="num">${formatNum(homo.warp_ms, 2)}</td>
                <td class="num"><strong>${formatNum(homo.total_ms, 2)}</strong></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="matrices-grid">
          ${renderMatrixHtml(
            "Afin",
            "badge-afin",
            afin.matrix,
            "Baris ketiga selalu [0, 0, 1] karena transformasi afin tidak memiliki komponen perspektif."
          )}
          ${renderMatrixHtml(
            "Homografi",
            "badge-homo",
            homo.matrix,
            "Elemen h31 dan h32 (disorot hijau) mengendalikan penskalaan perspektif saat dehomogenisasi."
          )}
        </div>`;
    }
    const okItems = items.filter((it) => it.methods);
    const chartsHtml = okItems.length
      ? `
      <div class="charts-grid">
        <div class="panel chart-card">
          <div class="chart-head">
            <h3>Perbandingan Residual Fitting Sudut (px)</h3>
            <div class="chart-legend">
              <span class="legend-item"><span class="series-dot dot-afin"></span>Afin</span>
              <span class="legend-item"><span class="series-dot dot-homo"></span>Homografi</span>
            </div>
          </div>
          <div class="chart-canvas-wrap"><canvas id="chart-photo-residual"></canvas></div>
        </div>
        <div class="panel chart-card">
          <div class="chart-head">
            <h3>Waktu Total Komputasi per Foto (ms)</h3>
            <div class="chart-legend">
              <span class="legend-item"><span class="series-dot dot-afin"></span>Afin</span>
              <span class="legend-item"><span class="series-dot dot-homo"></span>Homografi</span>
            </div>
          </div>
          <div class="chart-canvas-wrap"><canvas id="chart-photo-time"></canvas></div>
        </div>
      </div>`
      : "";
    container.innerHTML = `
      <div class="panel run-header-card">
        <div>
          <h2>${escapeHtml(run.title)}</h2>
          <div class="muted" style="font-size:12.5px;margin-top:3px;">Foto Nyata · ${formatDate(run.created_at)}</div>
          <details class="run-location">
            <summary>Lokasi hasil</summary>
            <code class="run-folder-code mono">${escapeHtml(run.folder_path)}</code>
          </details>
        </div>
        <div class="export-bar">
          <a class="btn btn-secondary btn-sm" href="${escapeHtml(run.exports.csv)}" download>Ekspor CSV</a>
          <a class="btn btn-secondary btn-sm" href="${escapeHtml(run.exports.config)}" download>Konfigurasi JSON</a>
          ${activeItem && activeItem.config_url ? `<a class="btn btn-secondary btn-sm" href="${escapeHtml(activeItem.config_url)}?download=1" download>Matriks JSON</a>` : ""}
          <a class="btn btn-primary btn-sm" href="${escapeHtml(run.exports.zip)}" download>Unduh Paket ZIP</a>
        </div>
      </div>
      ${tabsHtml}
      ${itemSectionHtml}
      ${chartsHtml}`;
    $$("[data-batch-idx]", container).forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedBatchItemIdx = Number(btn.dataset.batchIdx);
        resetCompareTransform();
        renderPhotoRunDetail(container, run);
      });
    });
    if (lightboxItems.length) {
      bindCompareViewports(container, lightboxItems);
      bindCopyMatrixButtons(container);
    }
    if (okItems.length) {
      const labels = okItems.map((it) => it.condition_label ? `${it.name} (${it.condition_label})` : it.name);
      const resCanvas = $("#chart-photo-residual", container);
      const timeCanvas = $("#chart-photo-time", container);
      if (resCanvas) {
        state.chartObservers.push(
          window.ExpCharts.renderGroupedBarChart(resCanvas, {
            labels,
            yUnit: "RMSE sudut (px)",
            series: [
              { key: "afin", name: "Afin", values: okItems.map((it) => it.methods.afin.corner_rmse_px), digits: 4 },
              { key: "homografi", name: "Homografi", values: okItems.map((it) => it.methods.homografi.corner_rmse_px), digits: 4 },
            ],
          })
        );
      }
      if (timeCanvas) {
        state.chartObservers.push(
          window.ExpCharts.renderGroupedBarChart(timeCanvas, {
            labels,
            yUnit: "Total waktu (ms)",
            series: [
              { key: "afin", name: "Afin", values: okItems.map((it) => it.methods.afin.total_ms), digits: 2 },
              { key: "homografi", name: "Homografi", values: okItems.map((it) => it.methods.homografi.total_ms), digits: 2 },
            ],
          })
        );
      }
    }
  }
  function renderSyntheticDetail(container, run, compactMode) {
    const summary = run.summary || [];
    const angles = [...new Set(summary.map((r) => r.angle_deg))].sort((a, b) => a - b);
    const byAngleMethod = (angle, method) => summary.find((r) => r.angle_deg === angle && r.method === method) || {};
    const cases = run.cases || [];
    const docTypes = [...new Set(cases.map((c) => c.document))];
    if (!docTypes.includes(state.selectedSynthDoc) && docTypes.length) {
      state.selectedSynthDoc = docTypes[0];
    }
    if (!angles.includes(state.selectedSynthAngle) && angles.length) {
      state.selectedSynthAngle = angles[Math.floor(angles.length / 2)];
    }
    const activeCase = cases.find((c) => c.document === state.selectedSynthDoc && c.angle_deg === state.selectedSynthAngle) || cases[0];
    const docNames = { letter: "Surat Contoh", invoice: "Faktur Contoh", grid: "Pola Grid" };
    const lightboxItems = [];
    let caseCompareHtml = "";
    if (activeCase && activeCase.images) {
      const panels = [
        { key: "referensi", label: "Acuan (Referensi)", badge: "badge-neutral" },
        { key: "terdistorsi", label: `Terdistorsi (${activeCase.angle_deg}°)`, badge: "badge-warning" },
        { key: "afin", label: "Hasil Afin", badge: "badge-afin" },
        { key: "homografi", label: "Hasil Homografi", badge: "badge-homo" },
      ].filter((p) => activeCase.images[p.key]);
      panels.forEach((p) => {
        lightboxItems.push({
          title: `${activeCase.document_label} (${activeCase.angle_deg}°) — ${p.label}`,
          subtitle: "Eksperimen Sintetis 600 × 800 px",
          src: activeCase.images[p.key],
        });
      });
      const afinCase = activeCase.methods && activeCase.methods.afin;
      const homoCase = activeCase.methods && activeCase.methods.homografi;
      caseCompareHtml = `
        <div class="panel compare-panel">
          <div class="compare-toolbar">
            <div>
              <h2>Inspeksi Visual Kasus Sintetis</h2>
            </div>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <div class="segmented">
                ${docTypes
                  .map((d) => `<button type="button" class="seg-btn${d === state.selectedSynthDoc ? " is-active" : ""}" data-synth-doc="${escapeHtml(d)}">${escapeHtml(docNames[d] || d)}</button>`)
                  .join("")}
              </div>
              <div class="segmented">
                ${angles
                  .map((a) => `<button type="button" class="seg-btn mono${a === state.selectedSynthAngle ? " is-active" : ""}" data-synth-angle="${a}">${a}°</button>`)
                  .join("")}
              </div>
              <div class="zoom-group">
                <button type="button" class="icon-btn btn-cmp-zoom-out" aria-label="Perkecil"><svg class="icon icon-sm" viewBox="0 0 24 24"><path d="M5 12h14"/></svg></button>
                <span class="mono zoom-readout compare-zoom-label">100%</span>
                <button type="button" class="icon-btn btn-cmp-zoom-in" aria-label="Perbesar"><svg class="icon icon-sm" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg></button>
                <button type="button" class="btn btn-ghost btn-sm btn-cmp-zoom-reset">Pas</button>
              </div>
            </div>
          </div>
          <div class="compare-grid cols-4">
            ${panels
              .map(
                (p, idx) => `
              <div class="compare-card">
                <div class="compare-card-head">
                  <span class="badge ${p.badge}">${escapeHtml(p.label)}</span>
                  <div class="compare-card-actions">
                    <button type="button" class="btn btn-ghost btn-sm" data-open-lb="${idx}">Penuh</button>
                    <a class="btn btn-ghost btn-sm" href="${escapeHtml(activeCase.images[p.key])}?download=1" download>PNG</a>
                  </div>
                </div>
                <div class="compare-viewport" title="Seret untuk menggeser · Klik ganda untuk layar penuh">
                  <img src="${escapeHtml(activeCase.images[p.key])}" alt="${escapeHtml(p.label)}">
                </div>
              </div>`
              )
              .join("")}
          </div>
          ${
            afinCase && homoCase
              ? `<div style="display:flex;gap:14px;flex-wrap:wrap;font-size:12.5px;color:var(--ink-secondary);">
                  <span><strong style="color:var(--afin);">Afin (${activeCase.angle_deg}°):</strong> Residual sudut <span class="mono">${formatNum(afinCase.corner_rmse_px, 3)} px</span> · Galat interior 81 titik <span class="mono">${formatNum(afinCase.interior_rmse_px, 3)} px</span> · MAE <span class="mono">${formatNum(afinCase.mae_gray, 2)}</span> · PSNR <span class="mono">${formatNum(afinCase.psnr_db, 2)} dB</span></span>
                  <span><strong style="color:var(--homo);">Homografi (${activeCase.angle_deg}°):</strong> Residual sudut <span class="mono">${formatNum(homoCase.corner_rmse_px, 4)} px</span> · Galat interior 81 titik <span class="mono">${formatNum(homoCase.interior_rmse_px, 4)} px</span> · MAE <span class="mono">${formatNum(homoCase.mae_gray, 2)}</span> · PSNR <span class="mono">${formatNum(homoCase.psnr_db, 2)} dB</span></span>
                </div>`
              : ""
          }
        </div>`;
    }
    const opencvRows = run.opencv_validation || [];
    const opencvHtml = opencvRows.length
      ? `
      <details class="panel" style="padding:14px 16px;">
        <summary style="cursor:pointer;font-weight:600;">Validasi Silang Opsional terhadap OpenCV (${opencvRows.length} baris)</summary>
        <p class="muted" style="font-size:12.5px;margin:6px 0 10px;">Perbandingan dengan OpenCV.</p>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Dokumen</th>
                <th class="num">Sudut</th>
                <th>Metode</th>
                <th class="num">MAE Warp vs OpenCV</th>
                <th class="num">RMSE Sudut Homografi vs OpenCV (px)</th>
              </tr>
            </thead>
            <tbody>
              ${opencvRows
                .map(
                  (r) => `
                <tr>
                  <td>${escapeHtml(docNames[r.document] || r.document)}</td>
                  <td class="num">${r.angle_deg}°</td>
                  <td><span class="badge ${r.method === "afin" ? "badge-afin" : "badge-homo"}">${escapeHtml(r.method)}</span></td>
                  <td class="num">${formatNum(r.warp_mae_vs_opencv, 4)}</td>
                  <td class="num">${r.homography_corner_rmse_vs_opencv_px !== null && r.homography_corner_rmse_vs_opencv_px !== undefined ? formatNum(r.homography_corner_rmse_vs_opencv_px, 6) : "—"}</td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </details>`
      : "";
    const uid = compactMode ? "synth-tab" : "res-tab";
    container.innerHTML = `
      <div class="panel run-header-card">
        <div>
          <h2>${escapeHtml(run.title)}</h2>
          <div class="muted" style="font-size:12.5px;margin-top:3px;">
            ${(run.info.document_types || []).length} dokumen × ${(run.info.angles_deg || []).length} sudut · Pengulangan ${run.info.timing_repeats || 3}× · ${formatDate(run.created_at)}
          </div>
          <details class="run-location">
            <summary>Lokasi hasil</summary>
            <code class="run-folder-code mono">${escapeHtml(run.folder_path)}</code>
          </details>
        </div>
        <div class="export-bar">
          <a class="btn btn-secondary btn-sm" href="${escapeHtml(run.exports.summary_csv)}" download>CSV Ringkasan</a>
          <a class="btn btn-secondary btn-sm" href="${escapeHtml(run.exports.metrics_csv)}" download>CSV detail</a>
          <a class="btn btn-secondary btn-sm" href="${escapeHtml(run.exports.config)}" download>Konfigurasi JSON</a>
          ${run.exports.opencv_csv ? `<a class="btn btn-secondary btn-sm" href="${escapeHtml(run.exports.opencv_csv)}" download>CSV OpenCV</a>` : ""}
          <a class="btn btn-primary btn-sm" href="${escapeHtml(run.exports.zip)}" download>Unduh Paket ZIP</a>
        </div>
      </div>
      <details class="metric-guide"><summary>Cara membaca metrik</summary><div class="metric-distinction-grid">
        <div class="distinction-box">
          <h3>Residual sudut</h3>
          <p>${escapeHtml(run.metric_notes.fitting_residual)}</p>
        </div>
        <div class="distinction-box is-independent">
          <h3>Galat di bagian dalam</h3>
          <p>${escapeHtml(run.metric_notes.independent_error)}</p>
        </div>
      </div>
      </details>
      <div class="charts-grid">
        <div class="panel chart-card">
          <div class="chart-head">
            <h3>Galat 81 titik interior</h3>
            <div class="chart-legend">
              <span class="legend-item"><span class="series-dot dot-afin"></span>Afin</span>
              <span class="legend-item"><span class="series-dot dot-homo"></span>Homografi</span>
            </div>
          </div>
          <div class="chart-canvas-wrap"><canvas id="chart-interior-${uid}"></canvas></div>
        </div>
        <div class="panel chart-card">
          <div class="chart-head">
            <h3>Selisih intensitas (MAE)</h3>
            <div class="chart-legend">
              <span class="legend-item"><span class="series-dot dot-afin"></span>Afin</span>
              <span class="legend-item"><span class="series-dot dot-homo"></span>Homografi</span>
            </div>
          </div>
          <div class="chart-canvas-wrap"><canvas id="chart-mae-${uid}"></canvas></div>
        </div>
        <div class="panel chart-card">
          <div class="chart-head">
            <h3>Kualitas citra (PSNR)</h3>
            <div class="chart-legend">
              <span class="legend-item"><span class="series-dot dot-afin"></span>Afin</span>
              <span class="legend-item"><span class="series-dot dot-homo"></span>Homografi</span>
            </div>
          </div>
          <div class="chart-canvas-wrap"><canvas id="chart-psnr-${uid}"></canvas></div>
        </div>
        <div class="panel chart-card">
          <div class="chart-head">
            <h3>Median waktu koreksi (ms)</h3>
            <div class="chart-legend">
              <span class="legend-item"><span class="series-dot dot-afin"></span>Afin</span>
              <span class="legend-item"><span class="series-dot dot-homo"></span>Homografi</span>
            </div>
          </div>
          <div class="chart-canvas-wrap"><canvas id="chart-warp-${uid}"></canvas></div>
        </div>
      </div>
      ${caseCompareHtml}

      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th class="num">Sudut Tilt</th>
              <th>Metode</th>
              <th class="num">Residual Fitting Sudut (px)</th>
              <th class="num">Galat Interior 81 Titik (px)</th>
              <th class="num">MAE (0–255)</th>
              <th class="num">PSNR (dB)</th>
              <th class="num">Estimasi (ms)</th>
              <th class="num">Warping (ms)</th>
            </tr>
          </thead>
          <tbody>
            ${summary
              .map(
                (r) => `
              <tr>
                <td class="num"><strong>${r.angle_deg}°</strong></td>
                <td><span class="badge ${r.method === "afin" ? "badge-afin" : "badge-homo"}">${r.method === "afin" ? "Afin" : "Homografi"}</span></td>
                <td class="num">${formatNum(r.corner_rmse_px, 4)}</td>
                <td class="num"><strong>${formatNum(r.interior_rmse_px, 4)}</strong></td>
                <td class="num">${formatNum(r.mae_gray, 2)}</td>
                <td class="num">${formatNum(r.psnr_db, 2)}</td>
                <td class="num">${formatNum(r.estimate_ms, 3)}</td>
                <td class="num">${formatNum(r.warp_ms, 2)}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
      ${opencvHtml}`;
    $$("[data-synth-doc]", container).forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedSynthDoc = btn.dataset.synthDoc;
        resetCompareTransform();
        renderSyntheticDetail(container, run, compactMode);
      });
    });
    $$("[data-synth-angle]", container).forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedSynthAngle = Number(btn.dataset.synthAngle);
        resetCompareTransform();
        renderSyntheticDetail(container, run, compactMode);
      });
    });
    if (lightboxItems.length) {
      bindCompareViewports(container, lightboxItems);
    }
    const chartDefs = [
      { id: `chart-interior-${uid}`, key: "interior_rmse_px", yUnit: "RMSE 81 titik (px)", digits: 4 },
      { id: `chart-mae-${uid}`, key: "mae_gray", yUnit: "MAE (0–255)", digits: 2 },
      { id: `chart-psnr-${uid}`, key: "psnr_db", yUnit: "PSNR (dB)", digits: 2 },
      { id: `chart-warp-${uid}`, key: "warp_ms", yUnit: "Waktu warp (ms)", digits: 2 },
    ];
    chartDefs.forEach((def) => {
      const c = $(`#${def.id}`, container);
      if (!c) return;
      state.chartObservers.push(
        window.ExpCharts.renderLineChart(c, {
          labels: angles,
          labelSuffix: "°",
          xLabel: "Sudut kamera",
          yUnit: def.yUnit,
          series: [
            { key: "afin", name: "Afin", values: angles.map((a) => byAngleMethod(a, "afin")[def.key]), digits: def.digits },
            { key: "homografi", name: "Homografi", values: angles.map((a) => byAngleMethod(a, "homografi")[def.key]), digits: def.digits },
          ],
        })
      );
    });
  }
  function openLightbox(items, index = 0) {
    state.lightbox.items = items;
    state.lightbox.index = Math.max(0, Math.min(items.length - 1, index));
    state.lightbox.zoom = 1;
    state.lightbox.pan = { x: 0, y: 0 };
    state.lightbox.trigger = document.activeElement;
    $(".app-shell").inert = true;
    $("#lightbox").classList.remove("is-hidden");
    $("#lb-close").focus();
    renderLightbox();
  }
  function closeLightbox() {
    $("#lightbox").classList.add("is-hidden");
    $(".app-shell").inert = false;
    state.lightbox.trigger?.focus({ preventScroll: true });
  }
  function renderLightbox() {
    const lb = state.lightbox;
    const item = lb.items[lb.index];
    if (!item) return;
    $("#lightbox-title").textContent = item.title;
    $("#lightbox-subtitle").textContent = item.subtitle || "";
    $("#lightbox-img").src = item.src;
    $("#lightbox-img").alt = item.title;
    $("#lb-download").href = `${item.src}?download=1`;
    $("#lb-prev").disabled = lb.items.length <= 1;
    $("#lb-next").disabled = lb.items.length <= 1;
    applyLightboxTransform();
  }
  function applyLightboxTransform() {
    const { zoom, pan } = state.lightbox;
    $("#lightbox-img").style.transform = `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`;
    $("#lb-zoom-label").textContent = `${Math.round(zoom * 100)}%`;
  }
  function bindLightboxEvents() {
    $("#lb-close").onclick = closeLightbox;
    $("#lb-prev").onclick = () => {
      const n = state.lightbox.items.length;
      if (n < 2) return;
      state.lightbox.index = (state.lightbox.index - 1 + n) % n;
      state.lightbox.zoom = 1;
      state.lightbox.pan = { x: 0, y: 0 };
      renderLightbox();
    };
    $("#lb-next").onclick = () => {
      const n = state.lightbox.items.length;
      if (n < 2) return;
      state.lightbox.index = (state.lightbox.index + 1) % n;
      state.lightbox.zoom = 1;
      state.lightbox.pan = { x: 0, y: 0 };
      renderLightbox();
    };
    $("#lb-zoom-in").onclick = () => {
      state.lightbox.zoom = Math.min(8, state.lightbox.zoom * 1.35);
      applyLightboxTransform();
    };
    $("#lb-zoom-out").onclick = () => {
      state.lightbox.zoom = Math.max(0.4, state.lightbox.zoom / 1.35);
      if (state.lightbox.zoom <= 1.01) state.lightbox.pan = { x: 0, y: 0 };
      applyLightboxTransform();
    };
    $("#lb-reset").onclick = () => {
      state.lightbox.zoom = 1;
      state.lightbox.pan = { x: 0, y: 0 };
      applyLightboxTransform();
    };
    const stage = $("#lightbox-stage");
    stage.addEventListener("wheel", (e) => {
      e.preventDefault();
      state.lightbox.zoom = Math.max(0.4, Math.min(8, state.lightbox.zoom * (e.deltaY < 0 ? 1.18 : 1 / 1.18)));
      if (state.lightbox.zoom <= 1.01) state.lightbox.pan = { x: 0, y: 0 };
      applyLightboxTransform();
    }, { passive: false });
    stage.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      state.lightbox.drag = { x: e.clientX, y: e.clientY, bx: state.lightbox.pan.x, by: state.lightbox.pan.y };
      stage.setPointerCapture(e.pointerId);
    });
    stage.addEventListener("pointermove", (e) => {
      if (!state.lightbox.drag) return;
      state.lightbox.pan.x = state.lightbox.drag.bx + (e.clientX - state.lightbox.drag.x);
      state.lightbox.pan.y = state.lightbox.drag.by + (e.clientY - state.lightbox.drag.y);
      applyLightboxTransform();
    });
    stage.addEventListener("pointerup", () => { state.lightbox.drag = null; });
    window.addEventListener("keydown", (e) => {
      if ($("#lightbox").classList.contains("is-hidden")) return;
      if (e.key === "Escape") closeLightbox();
      else if (e.key === "ArrowLeft") $("#lb-prev").click();
      else if (e.key === "ArrowRight") $("#lb-next").click();
      else if (e.key === "+" || e.key === "=") $("#lb-zoom-in").click();
      else if (e.key === "-") $("#lb-zoom-out").click();
      else if (e.key === "0") $("#lb-reset").click();
    });
  }
  function init() {
    $$("#main-nav .nav-item").forEach((btn) => {
      btn.addEventListener("click", () => setView(btn.dataset.view));
    });
    $$("[data-goto]").forEach((btn) => {
      btn.addEventListener("click", () => setView(btn.dataset.goto));
    });
    cornerCanvas = new window.CornerCanvas($("#corner-canvas"), {
      onChange: (pts) => {
        const photo = selectedPhoto();
        if (photo) {
          photo.points = pts;
          state.photoHistories[photo.id] = cornerCanvas.getHistory();
          updateCornerUI(pts);
        }
      },
      onCommit: (pts) => {
        const photo = selectedPhoto();
        if (photo) {
          state.photoHistories[photo.id] = cornerCanvas.getHistory();
          savePhotoUpdate(photo.id, { points: pts });
        }
      },
      onZoomChange: (scale) => {
        $("#canvas-zoom-readout").textContent = `${Math.round(scale * 100)}%`;
      },
      onCursorChange: (pt) => {
        $("#canvas-cursor-hud").textContent = pt
          ? `x: ${pt[0].toFixed(1)} px , y: ${pt[1].toFixed(1)} px`
          : "x: — , y: —";
      },
    });
    $("#mode-select").onclick = () => {
      cornerCanvas.setMode("select");
      $("#mode-select").classList.add("is-active");
      $("#mode-pan").classList.remove("is-active");
    };
    $("#mode-pan").onclick = () => {
      cornerCanvas.setMode("pan");
      $("#mode-pan").classList.add("is-active");
      $("#mode-select").classList.remove("is-active");
    };
    $("#btn-zoom-in").onclick = () => cornerCanvas.zoomBy(1.3);
    $("#btn-zoom-out").onclick = () => cornerCanvas.zoomBy(1 / 1.3);
    $("#btn-zoom-fit").onclick = () => cornerCanvas.fitToView();
    $("#btn-zoom-100").onclick = () => cornerCanvas.setZoom(1.0);
    $("#btn-corner-undo").onclick = () => cornerCanvas.undo();
    $("#btn-corner-reset").onclick = () => cornerCanvas.reset();
    window.addEventListener("keydown", (e) => {
      if (state.view !== "foto") return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !e.shiftKey) {
        const tag = document.activeElement && document.activeElement.tagName;
        if (tag === "INPUT" || tag === "TEXTAREA") return;
        if (cornerCanvas.undo()) e.preventDefault();
      }
    });
    const dropzone = $("#photo-dropzone");
    const fileInput = $("#photo-file-input");
    dropzone.addEventListener("click", () => fileInput.click());
    dropzone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fileInput.click();
      }
    });
    $("#btn-pick-files").addEventListener("click", () => fileInput.click());
    fileInput.addEventListener("change", () => {
      if (fileInput.files.length) {
        uploadFiles(fileInput.files);
        fileInput.value = "";
      }
    });
    ["dragenter", "dragover"].forEach((ev) => {
      dropzone.addEventListener(ev, (e) => {
        e.preventDefault();
        e.stopPropagation();
        dropzone.classList.add("is-dragover");
      });
    });
    ["dragleave", "drop"].forEach((ev) => {
      dropzone.addEventListener(ev, (e) => {
        e.preventDefault();
        e.stopPropagation();
        dropzone.classList.remove("is-dragover");
      });
    });
    dropzone.addEventListener("drop", (e) => {
      if (e.dataTransfer && e.dataTransfer.files.length) {
        uploadFiles(e.dataTransfer.files);
      }
    });
    $$(".preset-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        const photo = selectedPhoto();
        if (!photo) return;
        const preset = btn.dataset.preset;
        const dims = PRESETS[preset];
        $$(".preset-pill").forEach((b) => b.classList.toggle("is-active", b === btn));
        const isCustom = preset === "Ukuran khusus";
        $("#cfg-width").disabled = !isCustom;
        $("#cfg-height").disabled = !isCustom;
        const payload = { preset };
        if (dims) {
          $("#cfg-width").value = String(dims[0]);
          $("#cfg-height").value = String(dims[1]);
          payload.width = dims[0];
          payload.height = dims[1];
        }
        savePhotoUpdate(photo.id, payload);
      });
    });
    const onDimInput = () => {
      const photo = selectedPhoto();
      if (!photo || photo.preset !== "Ukuran khusus") return;
      const w = $("#cfg-width").value;
      const h = $("#cfg-height").value;
      scheduleConfigSave(photo.id, { preset: "Ukuran khusus", width: w, height: h });
    };
    $("#cfg-width").addEventListener("input", onDimInput);
    $("#cfg-height").addEventListener("input", onDimInput);
    $("#cfg-condition").addEventListener("input", () => {
      const photo = selectedPhoto();
      if (!photo) return;
      const val = $("#cfg-condition").value;
      $$("#condition-chips .chip").forEach((b) => b.classList.toggle("is-active", b.dataset.cond === val.trim()));
      scheduleConfigSave(photo.id, { condition: val });
    });
    $$("#condition-chips .chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const photo = selectedPhoto();
        if (!photo) return;
        const cond = chip.dataset.cond;
        $("#cfg-condition").value = cond;
        $$("#condition-chips .chip").forEach((b) => b.classList.toggle("is-active", b === chip));
        savePhotoUpdate(photo.id, { condition: cond });
      });
    });
    $("#btn-process-single").addEventListener("click", () => startPhotoExperiment(false));
    $("#btn-process-batch").addEventListener("click", () => startPhotoExperiment(true));
    $("#btn-run-synthetic").addEventListener("click", () => startSyntheticExperiment());
    $$(".filter-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        state.runFilter = tab.dataset.runFilter;
        $$(".filter-tab").forEach((t) => t.classList.toggle("is-active", t === tab));
        renderRunsList();
      });
    });
    $("#btn-refresh-runs").addEventListener("click", async () => {
      await loadRuns();
      toast("Daftar hasil diperbarui.");
    });
    bindLightboxEvents();

    const initialHash = (window.location.hash || "#beranda").slice(1);
    Promise.all([refreshOverview(), loadPhotos(), loadRuns()]).then(() => {
      setView(initialHash, false);
      loadSample();
    });
  }
  document.addEventListener("DOMContentLoaded", init);
})();
