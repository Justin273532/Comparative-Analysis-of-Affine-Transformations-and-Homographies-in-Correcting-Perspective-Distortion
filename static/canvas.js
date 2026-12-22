(function (global) {
  "use strict";
  const CORNER_NAMES = ["Kiri atas", "Kanan atas", "Kanan bawah", "Kiri bawah"];
  const HIT_RADIUS_PX = 18;
  const MIN_SCALE = 0.08;
  const MAX_SCALE = 12.0;
  function validateClockwiseQuad(points, imgW, imgH) {
    if (!points || points.length < 4) {
      return { valid: false, complete: false, message: "" };
    }
    for (const [x, y] of points) {
      if (!Number.isFinite(x) || !Number.isFinite(y) || x < 0 || x >= imgW || y < 0 || y >= imgH) {
        return { valid: false, complete: true, message: "Keempat titik harus berada di dalam batas foto." };
      }
    }
    for (let i = 0; i < 4; i++) {
      const p0 = points[i];
      const p1 = points[(i + 1) % 4];
      const p2 = points[(i + 2) % 4];
      const e1x = p1[0] - p0[0];
      const e1y = p1[1] - p0[1];
      const e2x = p2[0] - p1[0];
      const e2y = p2[1] - p1[1];
      const cross = e1x * e2y - e1y * e2x;
      if (!(cross > 0)) {
        return {
          valid: false,
          complete: true,
          message: "Hubungkan sudut searah jarum jam (1→2→3→4). Garis tidak boleh berpotongan dan titik tidak boleh segaris.",
        };
      }
    }
    return { valid: true, complete: true, message: "Empat sudut valid (searah jarum jam & konveks). Siap diproses." };
  }
  class CornerCanvas {
    constructor(canvas, options = {}) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.onChange = options.onChange || (() => {});
      this.onCommit = options.onCommit || (() => {});
      this.onZoomChange = options.onZoomChange || (() => {});
      this.onCursorChange = options.onCursorChange || (() => {});
      this.image = null;
      this.imageWidth = 0;
      this.imageHeight = 0;
      this.points = [];
      this.history = [];
      this.scale = 1;
      this.offsetX = 0;
      this.offsetY = 0;
      this.mode = "select";
      this.spaceDown = false;
      this.hoverIndex = -1;
      this.dragIndex = -1;
      this.dragStartSnapshot = null;
      this.isPanning = false;
      this.panStart = null;
      this.pointerCanvas = null;
      this.pointerImage = null;
      this._dpr = window.devicePixelRatio || 1;
      this._cssW = 1;
      this._cssH = 1;
      this._bindEvents();
      this._observeResize();
      this.render();
    }
    _observeResize() {
      const updateSize = () => {
        const rect = this.canvas.parentElement.getBoundingClientRect();
        this._cssW = Math.max(1, Math.floor(rect.width));
        this._cssH = Math.max(1, Math.floor(rect.height));
        this._dpr = window.devicePixelRatio || 1;
        this.canvas.width = Math.round(this._cssW * this._dpr);
        this.canvas.height = Math.round(this._cssH * this._dpr);
        this.canvas.style.width = `${this._cssW}px`;
        this.canvas.style.height = `${this._cssH}px`;
        if (this.image && !this._hasFittedOnce) {
          this.fitToView();
        } else {
          this.render();
        }
      };
      this._resizeObserver = new ResizeObserver(updateSize);
      this._resizeObserver.observe(this.canvas.parentElement);
      updateSize();
    }
    _bindEvents() {
      this.canvas.addEventListener("contextmenu", (e) => e.preventDefault());
      this.canvas.addEventListener("pointerdown", (e) => this._onPointerDown(e));
      this.canvas.addEventListener("pointermove", (e) => this._onPointerMove(e));
      this.canvas.addEventListener("pointerup", (e) => this._onPointerUp(e));
      this.canvas.addEventListener("pointercancel", (e) => this._onPointerUp(e));
      this.canvas.addEventListener("pointerleave", () => {
        if (this.dragIndex === -1 && !this.isPanning) {
          this.pointerCanvas = null;
          this.pointerImage = null;
          this.hoverIndex = -1;
          this.onCursorChange(null);
          this.render();
        }
      });
      this.canvas.addEventListener("wheel", (e) => this._onWheel(e), { passive: false });
      window.addEventListener("keydown", (e) => {
        if (e.code === "Space" && !this._isTypingTarget(e.target)) {
          this.spaceDown = true;
          this._updateCursorStyle();
        }
      });
      window.addEventListener("keyup", (e) => {
        if (e.code === "Space") {
          this.spaceDown = false;
          this._updateCursorStyle();
        }
      });
    }
    _isTypingTarget(el) {
      if (!el) return false;
      const tag = el.tagName;
      return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
    }
    setMode(mode) {
      this.mode = mode === "pan" ? "pan" : "select";
      this._updateCursorStyle();
    }
    setPhoto(imageUrl, imageSize, points, history) {
      this.points = (points || []).map((p) => [Number(p[0]), Number(p[1])]);
      this.history = history ? history.map((snap) => snap.map((p) => [p[0], p[1]])) : [];
      this.dragIndex = -1;
      this.hoverIndex = -1;
      this.isPanning = false;
      this._hasFittedOnce = false;
      if (!imageUrl) {
        this.image = null;
        this.imageWidth = 0;
        this.imageHeight = 0;
        this.render();
        this.onZoomChange(1);
        return Promise.resolve();
      }
      return new Promise((resolve, reject) => {
        const img = new Image();
        img.onload = () => {
          this.image = img;
          this.imageWidth = (imageSize && imageSize[0]) || img.naturalWidth;
          this.imageHeight = (imageSize && imageSize[1]) || img.naturalHeight;
          this.fitToView();
          resolve();
        };
        img.onerror = (err) => {
          this.image = null;
          this.render();
          reject(err);
        };
        img.src = imageUrl;
      });
    }
    getPoints() {
      return this.points.map((p) => [Number(p[0].toFixed(3)), Number(p[1].toFixed(3))]);
    }
    getHistory() {
      return this.history.map((snap) => snap.map((p) => [p[0], p[1]]));
    }
    canUndo() {
      return this.history.length > 0;
    }
    _pushHistory(snapshot) {
      const copy = snapshot.map((p) => [p[0], p[1]]);
      this.history.push(copy);
      if (this.history.length > 40) {
        this.history.shift();
      }
    }
    undo() {
      if (!this.history.length) return false;
      this.points = this.history.pop();
      this.render();
      this.onChange(this.getPoints());
      this.onCommit(this.getPoints());
      return true;
    }
    reset() {
      if (!this.points.length) return false;
      this._pushHistory(this.points);
      this.points = [];
      this.render();
      this.onChange(this.getPoints());
      this.onCommit(this.getPoints());
      return true;
    }
    imageToCanvas(ix, iy) {
      return [
        this.offsetX + (ix + 0.5) * this.scale,
        this.offsetY + (iy + 0.5) * this.scale,
      ];
    }
    canvasToImage(cx, cy, clamp = false) {
      if (!this.image || this.imageWidth < 1 || this.imageHeight < 1) return null;
      const dispW = this.imageWidth * this.scale;
      const dispH = this.imageHeight * this.scale;
      if (!clamp) {
        if (cx < this.offsetX || cx >= this.offsetX + dispW || cy < this.offsetY || cy >= this.offsetY + dispH) {
          return null;
        }
      }
      const rawX = (cx - this.offsetX) / this.scale - 0.5;
      const rawY = (cy - this.offsetY) / this.scale - 0.5;
      const x = Math.max(0, Math.min(this.imageWidth - 1, rawX));
      const y = Math.max(0, Math.min(this.imageHeight - 1, rawY));
      return [x, y];
    }
    fitToView() {
      if (!this.image) return;
      const pad = 28;
      const availW = Math.max(60, this._cssW - pad * 2);
      const availH = Math.max(60, this._cssH - pad * 2);
      const fit = Math.min(availW / this.imageWidth, availH / this.imageHeight, 1.5);
      this.scale = Math.max(MIN_SCALE, Math.min(MAX_SCALE, fit));
      this.offsetX = (this._cssW - this.imageWidth * this.scale) / 2;
      this.offsetY = (this._cssH - this.imageHeight * this.scale) / 2;
      this._hasFittedOnce = true;
      this.onZoomChange(this.scale);
      this.render();
    }
    setZoom(targetScale, pivotX = this._cssW / 2, pivotY = this._cssH / 2) {
      if (!this.image) return;
      const clamped = Math.max(MIN_SCALE, Math.min(MAX_SCALE, targetScale));
      const imgX = (pivotX - this.offsetX) / this.scale;
      const imgY = (pivotY - this.offsetY) / this.scale;
      this.scale = clamped;
      this.offsetX = pivotX - imgX * this.scale;
      this.offsetY = pivotY - imgY * this.scale;
      this.onZoomChange(this.scale);
      this.render();
    }
    zoomBy(factor) {
      this.setZoom(this.scale * factor);
    }
    _canvasPos(event) {
      const rect = this.canvas.getBoundingClientRect();
      return [event.clientX - rect.left, event.clientY - rect.top];
    }
    _hitCorner(cx, cy) {
      let bestIdx = -1;
      let bestDist = HIT_RADIUS_PX;
      for (let i = 0; i < this.points.length; i++) {
        const [px, py] = this.imageToCanvas(this.points[i][0], this.points[i][1]);
        const d = Math.hypot(cx - px, cy - py);
        if (d <= bestDist) {
          bestDist = d;
          bestIdx = i;
        }
      }
      return bestIdx;
    }
    _updateCursorStyle() {
      if (!this.image) {
        this.canvas.style.cursor = "default";
        return;
      }
      if (this.isPanning) {
        this.canvas.style.cursor = "grabbing";
      } else if (this.mode === "pan" || this.spaceDown) {
        this.canvas.style.cursor = "grab";
      } else if (this.dragIndex !== -1) {
        this.canvas.style.cursor = "grabbing";
      } else if (this.hoverIndex !== -1) {
        this.canvas.style.cursor = "move";
      } else if (this.points.length < 4) {
        this.canvas.style.cursor = "crosshair";
      } else {
        this.canvas.style.cursor = "default";
      }
    }
    _onWheel(e) {
      if (!this.image) return;
      e.preventDefault();
      const [cx, cy] = this._canvasPos(e);
      const factor = e.deltaY < 0 ? 1.18 : 1 / 1.18;
      this.setZoom(this.scale * factor, cx, cy);
    }
    _onPointerDown(e) {
      if (!this.image) return;
      const [cx, cy] = this._canvasPos(e);
      this.pointerCanvas = [cx, cy];
      if (e.button === 1 || e.button === 2 || this.mode === "pan" || this.spaceDown) {
        this.isPanning = true;
        this.panStart = { cx, cy, offsetX: this.offsetX, offsetY: this.offsetY };
        this.canvas.setPointerCapture(e.pointerId);
        this._updateCursorStyle();
        return;
      }
      if (e.button !== 0) return;

      const hit = this._hitCorner(cx, cy);
      if (hit !== -1) {
        this.dragIndex = hit;
        this.dragStartSnapshot = this.points.map((p) => [p[0], p[1]]);
        this.canvas.setPointerCapture(e.pointerId);
        this._updateCursorStyle();
        this.render();
        return;
      }
      if (this.points.length < 4) {
        const pt = this.canvasToImage(cx, cy, false);
        if (pt) {
          this._pushHistory(this.points);
          this.points.push(pt);
          this.dragIndex = this.points.length - 1;
          this.dragStartSnapshot = null;
          this.canvas.setPointerCapture(e.pointerId);
          this.onChange(this.getPoints());
          this.render();
        }
        return;
      }
      this.isPanning = true;
      this.panStart = { cx, cy, offsetX: this.offsetX, offsetY: this.offsetY };
      this.canvas.setPointerCapture(e.pointerId);
      this._updateCursorStyle();
    }
    _onPointerMove(e) {
      if (!this.image) return;
      const [cx, cy] = this._canvasPos(e);
      this.pointerCanvas = [cx, cy];
      const imgPt = this.canvasToImage(cx, cy, false);
      this.pointerImage = imgPt;
      this.onCursorChange(imgPt);
      if (this.isPanning && this.panStart) {
        this.offsetX = this.panStart.offsetX + (cx - this.panStart.cx);
        this.offsetY = this.panStart.offsetY + (cy - this.panStart.cy);
        this.render();
        return;
      }
      if (this.dragIndex !== -1) {
        const clamped = this.canvasToImage(cx, cy, true);
        if (clamped) {
          this.points[this.dragIndex] = clamped;
          this.pointerImage = clamped;
          this.onCursorChange(clamped);
          this.onChange(this.getPoints());
          this.render();
        }
        return;
      }
      const prevHover = this.hoverIndex;
      this.hoverIndex = this.mode === "select" ? this._hitCorner(cx, cy) : -1;
      this._updateCursorStyle();
      if (prevHover !== this.hoverIndex || this.points.length < 4) {
        this.render();
      }
    }
    _onPointerUp(e) {
      if (this.isPanning) {
        this.isPanning = false;
        this.panStart = null;
        this._updateCursorStyle();
        return;
      }
      if (this.dragIndex !== -1) {
        if (this.dragStartSnapshot) {
          const prev = this.dragStartSnapshot[this.dragIndex];
          const curr = this.points[this.dragIndex];
          if (Math.hypot(curr[0] - prev[0], curr[1] - prev[1]) > 0.05) {
            this._pushHistory(this.dragStartSnapshot);
          }
          this.dragStartSnapshot = null;
        }
        this.dragIndex = -1;
        this._updateCursorStyle();
        this.render();
        this.onCommit(this.getPoints());
      }
    }
    render() {
      const ctx = this.ctx;
      ctx.save();
      ctx.setTransform(this._dpr, 0, 0, this._dpr, 0, 0);
      ctx.clearRect(0, 0, this._cssW, this._cssH);
      if (!this.image) {
        ctx.restore();
        return;
      }
      const dispW = this.imageWidth * this.scale;
      const dispH = this.imageHeight * this.scale;

      ctx.fillStyle = "#ffffff";
      ctx.fillRect(this.offsetX - 1, this.offsetY - 1, dispW + 2, dispH + 2);
      ctx.imageSmoothingEnabled = this.scale < 3;
      ctx.drawImage(this.image, this.offsetX, this.offsetY, dispW, dispH);
      ctx.strokeStyle = "rgba(16, 33, 56, 0.25)";
      ctx.lineWidth = 1;
      ctx.strokeRect(this.offsetX - 0.5, this.offsetY - 0.5, dispW + 1, dispH + 1);
      const quadStatus = validateClockwiseQuad(this.points, this.imageWidth, this.imageHeight);
      const strokeColor = !quadStatus.complete ? "#1b4fd8" : (quadStatus.valid ? "#0f766e" : "#be123c");
      const fillTint = !quadStatus.complete ? null : (quadStatus.valid ? "rgba(15, 118, 110, 0.12)" : "rgba(190, 18, 60, 0.11)");
      const screenPts = this.points.map(([ix, iy]) => this.imageToCanvas(ix, iy));
      if (screenPts.length >= 2) {
        ctx.beginPath();
        ctx.moveTo(screenPts[0][0], screenPts[0][1]);
        for (let i = 1; i < screenPts.length; i++) {
          ctx.lineTo(screenPts[i][0], screenPts[i][1]);
        }
        if (screenPts.length === 4) {
          ctx.closePath();
          if (fillTint) {
            ctx.fillStyle = fillTint;
            ctx.fill();
          }
        }
        ctx.save();
        ctx.strokeStyle = "rgba(255, 255, 255, 0.92)";
        ctx.lineWidth = 4.5;
        ctx.lineJoin = "round";
        ctx.stroke();
        ctx.strokeStyle = strokeColor;
        ctx.lineWidth = 2.2;
        if (quadStatus.complete && !quadStatus.valid) {
          ctx.setLineDash([7, 5]);
        }
        ctx.stroke();
        ctx.restore();
      }
      if (
        this.mode === "select" &&
        !this.isPanning &&
        this.dragIndex === -1 &&
        this.points.length > 0 &&
        this.points.length < 4 &&
        this.pointerImage
      ) {
        const [lastX, lastY] = screenPts[screenPts.length - 1];
        const [curX, curY] = this.imageToCanvas(this.pointerImage[0], this.pointerImage[1]);
        ctx.save();
        ctx.beginPath();
        ctx.moveTo(lastX, lastY);
        ctx.lineTo(curX, curY);
        ctx.strokeStyle = "rgba(27, 79, 216, 0.65)";
        ctx.lineWidth = 1.5;
        ctx.setLineDash([5, 4]);
        ctx.stroke();
        ctx.restore();
      }
      screenPts.forEach(([sx, sy], idx) => {
        const isHot = idx === this.hoverIndex || idx === this.dragIndex;
        const radius = isHot ? 13.5 : 11.5;
        if (isHot) {
          ctx.beginPath();
          ctx.arc(sx, sy, radius + 5, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(27, 79, 216, 0.18)";
          ctx.fill();
        }
        ctx.beginPath();
        ctx.moveTo(sx - 18, sy);
        ctx.lineTo(sx - radius - 2, sy);
        ctx.moveTo(sx + radius + 2, sy);
        ctx.lineTo(sx + 18, sy);
        ctx.moveTo(sx, sy - 18);
        ctx.lineTo(sx, sy - radius - 2);
        ctx.moveTo(sx, sy + radius + 2);
        ctx.lineTo(sx, sy + 18);
        ctx.strokeStyle = "rgba(255,255,255,0.9)";
        ctx.lineWidth = 2.5;
        ctx.stroke();
        ctx.strokeStyle = strokeColor;
        ctx.lineWidth = 1.25;
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(sx, sy, radius, 0, Math.PI * 2);
        ctx.fillStyle = strokeColor;
        ctx.fill();
        ctx.lineWidth = 2.2;
        ctx.strokeStyle = "#ffffff";
        ctx.stroke();
        ctx.fillStyle = "#ffffff";
        ctx.font = "700 12px Inter, system-ui, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(String(idx + 1), sx, sy + 0.5);
      });
      if (this.pointerImage && (this.dragIndex !== -1 || (this.mode === "select" && this.points.length < 4 && this.hoverIndex === -1))) {
        this._drawLoupe(ctx, this.pointerImage[0], this.pointerImage[1], strokeColor);
      }
      ctx.restore();
    }

    _drawLoupe(ctx, imgX, imgY, accentColor) {
      const size = 112;
      const pad = 14;
      const [pcx, pcy] = this.pointerCanvas || [0, 0];
      const placeLeft = pcx > this._cssW - size - pad * 3 && pcy < size + pad * 3;
      const lx = placeLeft ? pad : this._cssW - size - pad;
      const ly = pad;
      const sampleSpan = Math.max(18, Math.min(90, 44 / Math.max(0.4, this.scale)));
      const loupeZoom = size / sampleSpan;
      const midX = lx + size / 2;
      const midY = ly + size / 2;
      ctx.save();
      ctx.beginPath();
      ctx.roundRect(lx, ly, size, size, 8);
      ctx.fillStyle = "#102138";
      ctx.fill();
      ctx.clip();
      ctx.save();
      ctx.imageSmoothingEnabled = false;
      ctx.translate(midX, midY);
      ctx.scale(loupeZoom, loupeZoom);
      ctx.drawImage(this.image, -(imgX + 0.5), -(imgY + 0.5), this.imageWidth, this.imageHeight);
      ctx.restore();
      ctx.strokeStyle = "rgba(255,255,255,0.85)";
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(midX - 14, midY); ctx.lineTo(midX + 14, midY);
      ctx.moveTo(midX, midY - 14); ctx.lineTo(midX, midY + 14);
      ctx.stroke();
      ctx.strokeStyle = accentColor;
      ctx.lineWidth = 1.25;
      ctx.beginPath();
      ctx.moveTo(midX - 14, midY); ctx.lineTo(midX + 14, midY);
      ctx.moveTo(midX, midY - 14); ctx.lineTo(midX, midY + 14);
      ctx.stroke();
      ctx.fillStyle = "rgba(16, 33, 56, 0.85)";
      ctx.fillRect(lx, ly + size - 20, size, 20);
      ctx.fillStyle = "#f8fafc";
      ctx.font = "600 10.5px ui-monospace, Menlo, monospace";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      const label = this.dragIndex !== -1 ? `#${this.dragIndex + 1} (${Math.round(imgX)}, ${Math.round(imgY)})` : `(${Math.round(imgX)}, ${Math.round(imgY)})`;
      ctx.fillText(label, lx + size / 2, ly + size - 10);
      ctx.restore();
      ctx.save();
      ctx.beginPath();
      ctx.roundRect(lx, ly, size, size, 8);
      ctx.strokeStyle = "rgba(16, 33, 56, 0.55)";
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.restore();
    }
  }
  global.CornerCanvas = CornerCanvas;
  global.validateClockwiseQuad = validateClockwiseQuad;
  global.CORNER_NAMES = CORNER_NAMES;
})(window);
