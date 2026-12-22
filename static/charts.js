(function (global) {
  "use strict";
  const COLORS = {
    afin: "#c2591a",
    homografi: "#0f766e",
    grid: "#e3dfd4",
    axis: "#9ca3af",
    text: "#4b5563",
    ink: "#141d29",
  };
  function niceMax(val) {
    if (!Number.isFinite(val) || val <= 0) return 1;
    const exp = Math.floor(Math.log10(val));
    const pow = Math.pow(10, exp);
    const frac = val / pow;
    let nice = 10;
    if (frac <= 1.2) nice = 1.2;
    else if (frac <= 1.5) nice = 1.5;
    else if (frac <= 2) nice = 2;
    else if (frac <= 2.5) nice = 2.5;
    else if (frac <= 3) nice = 3;
    else if (frac <= 4) nice = 4;
    else if (frac <= 5) nice = 5;
    else if (frac <= 6) nice = 6;
    else if (frac <= 8) nice = 8;
    return nice * pow;
  }
  function formatTick(v) {
    if (Math.abs(v) < 1e-12) return "0";
    if (Math.abs(v) >= 100) return v.toFixed(0);
    if (Math.abs(v) >= 10) return v.toFixed(1);
    if (Math.abs(v) >= 1) return v.toFixed(2);
    if (Math.abs(v) >= 0.01) return v.toFixed(3);
    return v.toExponential(1);
  }
  function formatVal(v, digits = 3) {
    if (v === null || v === undefined || !Number.isFinite(v)) return "—";
    if (Math.abs(v) < 1e-6 && v !== 0) return v.toExponential(2);
    return Number(v).toFixed(digits);
  }
  function setupCanvas(canvas) {
    const wrap = canvas.parentElement;
    const w = Math.max(200, Math.floor(wrap.clientWidth));
    const h = Math.max(180, Math.floor(wrap.clientHeight));
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    canvas.style.width = `${w}px`;
    canvas.style.height = `${h}px`;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w, h };
  }
  function ensureTooltip(wrap) {
    let tip = wrap.querySelector(".chart-tooltip");
    if (!tip) {
      tip = document.createElement("div");
      tip.className = "chart-tooltip is-hidden";
      wrap.appendChild(tip);
    }
    return tip;
  }
  function renderLineChart(canvas, config) {
    const wrap = canvas.parentElement;
    const tooltip = ensureTooltip(wrap);
    let hoverIdx = -1;
    function draw() {
      const { ctx, w, h } = setupCanvas(canvas);
      const pad = { top: 16, right: 20, bottom: 38, left: 56 };
      const plotW = Math.max(40, w - pad.left - pad.right);
      const plotH = Math.max(40, h - pad.top - pad.bottom);
      const allVals = config.series.flatMap((s) => s.values.filter(Number.isFinite));
      const rawMax = allVals.length ? Math.max(...allVals) : 1;
      const yMax = niceMax(rawMax === 0 ? 1 : rawMax * 1.08);
      const ticks = 4;
      ctx.clearRect(0, 0, w, h);

      ctx.font = "11px ui-monospace, Menlo, monospace";
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      for (let i = 0; i <= ticks; i++) {
        const ratio = i / ticks;
        const y = pad.top + plotH - ratio * plotH;
        const val = ratio * yMax;
        ctx.strokeStyle = i === 0 ? COLORS.axis : COLORS.grid;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(pad.left, y + 0.5);
        ctx.lineTo(pad.left + plotW, y + 0.5);
        ctx.stroke();
        ctx.fillStyle = COLORS.text;
        ctx.fillText(formatTick(val), pad.left - 8, y);
      }
      if (config.yUnit) {
        ctx.save();
        ctx.fillStyle = COLORS.text;
        ctx.font = "500 11px Inter, system-ui, sans-serif";
        ctx.textAlign = "left";
        ctx.fillText(config.yUnit, pad.left, 8);
        ctx.restore();
      }
      const n = config.labels.length;
      const xPos = (i) => (n <= 1 ? pad.left + plotW / 2 : pad.left + (i / (n - 1)) * plotW);
      const yPos = (v) => pad.top + plotH - (Math.max(0, v) / yMax) * plotH;
      ctx.fillStyle = COLORS.text;
      ctx.font = "11px ui-monospace, Menlo, monospace";
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      config.labels.forEach((lbl, i) => {
        ctx.fillText(`${lbl}${config.labelSuffix || ""}`, xPos(i), pad.top + plotH + 8);
      });
      if (config.xLabel) {
        ctx.font = "500 11px Inter, system-ui, sans-serif";
        ctx.fillText(config.xLabel, pad.left + plotW / 2, h - 13);
      }
      if (hoverIdx >= 0 && hoverIdx < n) {
        const hx = xPos(hoverIdx);
        ctx.save();
        ctx.strokeStyle = "rgba(27, 79, 216, 0.35)";
        ctx.lineWidth = 1.2;
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(hx, pad.top);
        ctx.lineTo(hx, pad.top + plotH);
        ctx.stroke();
        ctx.restore();
      }
      config.series.forEach((s) => {
        const color = s.color || COLORS[s.key] || COLORS.afin;
        ctx.save();
        ctx.strokeStyle = color;
        ctx.lineWidth = 2.4;
        ctx.lineJoin = "round";
        ctx.beginPath();
        s.values.forEach((v, i) => {
          if (!Number.isFinite(v)) return;
          const x = xPos(i);
          const y = yPos(v);
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        });
        ctx.stroke();
        s.values.forEach((v, i) => {
          if (!Number.isFinite(v)) return;
          const x = xPos(i);
          const y = yPos(v);
          const r = i === hoverIdx ? 5.5 : 3.8;
          ctx.beginPath();
          ctx.arc(x, y, r, 0, Math.PI * 2);
          ctx.fillStyle = color;
          ctx.fill();
          ctx.lineWidth = 1.8;
          ctx.strokeStyle = "#ffffff";
          ctx.stroke();
        });
        ctx.restore();
      });
    }
    canvas.onmousemove = (e) => {
      const rect = canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const padLeft = 56;
      const padRight = 20;
      const plotW = Math.max(40, rect.width - padLeft - padRight);
      const n = config.labels.length;
      if (n === 0) return;
      const ratio = (mx - padLeft) / plotW;
      const idx = Math.max(0, Math.min(n - 1, Math.round(ratio * (n - 1))));
      if (idx !== hoverIdx) {
        hoverIdx = idx;
        draw();
      }
      const lines = [`<strong>${config.labels[idx]}${config.labelSuffix || ""}</strong>`];
      config.series.forEach((s) => {
        const val = s.values[idx];
        const col = s.color || COLORS[s.key];
        lines.push(
          `<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${col};margin-right:6px;"></span>${s.name}: <span class="mono">${formatVal(val, s.digits ?? 3)}</span>`
        );
      });
      tooltip.innerHTML = lines.join("<br>");
      tooltip.classList.remove("is-hidden");
      const tipW = tooltip.offsetWidth;
      const tx = mx + 14 + tipW > rect.width ? Math.max(6, mx - tipW - 14) : mx + 14;
      tooltip.style.left = `${tx}px`;
      tooltip.style.top = `14px`;
    };
    canvas.onmouseleave = () => {
      hoverIdx = -1;
      tooltip.classList.add("is-hidden");
      draw();
    };
    draw();
    const ro = new ResizeObserver(() => draw());
    ro.observe(wrap);
    return ro;
  }
  function renderGroupedBarChart(canvas, config) {
    const wrap = canvas.parentElement;
    const tooltip = ensureTooltip(wrap);
    let hoverIdx = -1;
    function draw() {
      const { ctx, w, h } = setupCanvas(canvas);
      const pad = { top: 20, right: 16, bottom: 42, left: 56 };
      const plotW = Math.max(40, w - pad.left - pad.right);
      const plotH = Math.max(40, h - pad.top - pad.bottom);
      const allVals = config.series.flatMap((s) => s.values.filter(Number.isFinite));
      const rawMax = allVals.length ? Math.max(...allVals) : 1;
      const yMax = niceMax(rawMax === 0 ? 1 : rawMax * 1.12);
      const ticks = 4;
      ctx.clearRect(0, 0, w, h);
      ctx.font = "11px ui-monospace, Menlo, monospace";
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      for (let i = 0; i <= ticks; i++) {
        const ratio = i / ticks;
        const y = pad.top + plotH - ratio * plotH;
        ctx.strokeStyle = i === 0 ? COLORS.axis : COLORS.grid;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(pad.left, y + 0.5);
        ctx.lineTo(pad.left + plotW, y + 0.5);
        ctx.stroke();
        ctx.fillStyle = COLORS.text;
        ctx.fillText(formatTick(ratio * yMax), pad.left - 8, y);
      }
      if (config.yUnit) {
        ctx.fillStyle = COLORS.text;
        ctx.font = "500 11px Inter, system-ui, sans-serif";
        ctx.textAlign = "left";
        ctx.fillText(config.yUnit, pad.left, 9);
      }
      const groups = config.labels.length;
      if (!groups) return;
      const groupW = plotW / groups;
      const seriesCount = config.series.length;
      const barGap = 4;
      const barW = Math.max(10, Math.min(34, (groupW * 0.68 - barGap * (seriesCount - 1)) / seriesCount));
      const clusterW = seriesCount * barW + (seriesCount - 1) * barGap;
      for (let g = 0; g < groups; g++) {
        const gx = pad.left + g * groupW + (groupW - clusterW) / 2;
        if (g === hoverIdx) {
          ctx.fillStyle = "rgba(27, 79, 216, 0.06)";
          ctx.fillRect(pad.left + g * groupW + 2, pad.top, groupW - 4, plotH);
        }
        config.series.forEach((s, si) => {
          const val = s.values[g];
          if (!Number.isFinite(val)) return;
          const bh = Math.max(val > 0 ? 2 : 0, (val / yMax) * plotH);
          const bx = gx + si * (barW + barGap);
          const by = pad.top + plotH - bh;
          ctx.fillStyle = s.color || COLORS[s.key] || COLORS.afin;
          ctx.beginPath();
          ctx.roundRect(bx, by, barW, bh, [3, 3, 0, 0]);
          ctx.fill();
        });
        ctx.fillStyle = COLORS.text;
        ctx.font = "11px Inter, system-ui, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "top";
        const rawLabel = String(config.labels[g]);
        const shortLabel = rawLabel.length > 15 ? `${rawLabel.slice(0, 14)}…` : rawLabel;
        ctx.fillText(shortLabel, pad.left + (g + 0.5) * groupW, pad.top + plotH + 8);
      }
    }
    canvas.onmousemove = (e) => {
      const rect = canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const padLeft = 56;
      const padRight = 16;
      const plotW = Math.max(40, rect.width - padLeft - padRight);
      const groups = config.labels.length;
      if (!groups) return;
      const idx = Math.floor(((mx - padLeft) / plotW) * groups);
      if (idx < 0 || idx >= groups) {
        if (hoverIdx !== -1) {
          hoverIdx = -1;
          tooltip.classList.add("is-hidden");
          draw();
        }
        return;
      }
      if (idx !== hoverIdx) {
        hoverIdx = idx;
        draw();
      }
      const lines = [`<strong>${config.labels[idx]}</strong>`];
      config.series.forEach((s) => {
        const col = s.color || COLORS[s.key];
        lines.push(
          `<span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${col};margin-right:6px;"></span>${s.name}: <span class="mono">${formatVal(s.values[idx], s.digits ?? 3)}</span>`
        );
      });
      tooltip.innerHTML = lines.join("<br>");
      tooltip.classList.remove("is-hidden");
      const tipW = tooltip.offsetWidth;
      const tx = mx + 14 + tipW > rect.width ? Math.max(6, mx - tipW - 14) : mx + 14;
      tooltip.style.left = `${tx}px`;
      tooltip.style.top = `14px`;
    };
    canvas.onmouseleave = () => {
      hoverIdx = -1;
      tooltip.classList.add("is-hidden");
      draw();
    };
    draw();
    const ro = new ResizeObserver(() => draw());
    ro.observe(wrap);
    return ro;
  }
  global.ExpCharts = { renderLineChart, renderGroupedBarChart, COLORS, formatVal };
})(window);
