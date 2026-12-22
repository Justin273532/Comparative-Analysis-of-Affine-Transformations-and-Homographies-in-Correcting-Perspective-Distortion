from __future__ import annotations

import csv
import io
import json
import os
import re
import threading
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image

from .experiment import ANGLES, KINDS, run_experiment
from .photos import (
    CONDITIONS,
    PHOTO_EXTENSIONS,
    PRESETS,
    PhotoJob,
    new_run_folder,
    open_photo,
    output_size,
    run_photo_batch,
    validate_corners,
)

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
DEFAULT_PRESET = "A4 potret"
DEFAULT_SIZE = PRESETS[DEFAULT_PRESET]
BASELINE_RUN_ID = "baseline-sintetis"


def _safe_filename(name: str) -> str:
    base = Path(name or "foto.png").name
    cleaned = re.sub(r"[^\w.\- ]+", "_", base).strip(" .")
    return cleaned[:120] or "foto.png"


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _parse_run_timestamp(name: str, folder: Path) -> str:
    match = re.search(r"(\d{8})-(\d{6})", name)
    if match:
        try:
            dt = datetime.strptime(f"{match.group(1)}-{match.group(2)}", "%Y%m%d-%H%M%S")
            return dt.isoformat(timespec="seconds")
        except ValueError:
            pass
    try:
        return datetime.fromtimestamp(folder.stat().st_mtime).isoformat(timespec="seconds")
    except OSError:
        return _now_iso()


def _read_csv_rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = []
        for row in csv.DictReader(fh):
            parsed: dict[str, Any] = {}
            for key, value in row.items():
                if value is None or value == "":
                    parsed[key] = None
                    continue
                try:
                    num = float(value)
                    parsed[key] = int(num) if num.is_integer() and key in ("angle_deg", "lebar_px", "tinggi_px") else num
                except ValueError:
                    parsed[key] = value
            rows.append(parsed)
        return rows


@dataclass
class ManagedPhoto:
    id: str
    original_name: str
    stored_filename: str
    thumb_filename: str
    image_size: tuple[int, int]
    file_bytes: int
    uploaded_at: str
    points: list[list[float]] = field(default_factory=list)
    preset: str = DEFAULT_PRESET
    width: int = DEFAULT_SIZE[0]
    height: int = DEFAULT_SIZE[1]
    condition: str = ""
    last_run_id: str | None = None
    last_item_folder: str | None = None
    last_error: str = ""
    config_dirty: bool = True

    def validate(self) -> dict[str, Any]:
        corners_valid = False
        corners_error = ""
        if len(self.points) == 0:
            corners_error = "Belum ada sudut yang dipilih."
        elif len(self.points) < 4:
            corners_error = f"Baru {len(self.points)} dari 4 sudut dipilih."
        else:
            try:
                validate_corners(self.points, self.image_size)
                corners_valid = True
            except ValueError as err:
                corners_error = str(err)

        size_valid = False
        size_error = ""
        try:
            output_size(self.width, self.height)
            size_valid = True
        except ValueError as err:
            size_error = str(err)

        ready = corners_valid and size_valid
        if self.last_error and not self.config_dirty:
            status = "Gagal"
        elif self.last_run_id and self.last_item_folder and not self.config_dirty:
            status = "Selesai"
        elif ready:
            status = "Siap diproses"
        else:
            status = "Belum disiapkan"

        return {
            "corners_valid": corners_valid,
            "corners_error": corners_error,
            "size_valid": size_valid,
            "size_error": size_error,
            "ready": ready,
            "status": status,
        }

    def to_dict(self) -> dict[str, Any]:
        validation = self.validate()
        return {
            "id": self.id,
            "name": self.original_name,
            "image_size": list(self.image_size),
            "file_bytes": self.file_bytes,
            "uploaded_at": self.uploaded_at,
            "points": self.points,
            "preset": self.preset,
            "width": self.width,
            "height": self.height,
            "condition": self.condition,
            "last_run_id": self.last_run_id,
            "last_item_folder": self.last_item_folder,
            "last_error": self.last_error,
            "status": validation["status"],
            "ready": validation["ready"],
            "corners_valid": validation["corners_valid"],
            "corners_error": validation["corners_error"],
            "size_valid": validation["size_valid"],
            "size_error": validation["size_error"],
            "image_url": f"/api/photos/{self.id}/image",
            "thumbnail_url": f"/api/photos/{self.id}/thumbnail",
        }

    def to_storage_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "original_name": self.original_name,
            "stored_filename": self.stored_filename,
            "thumb_filename": self.thumb_filename,
            "image_size": list(self.image_size),
            "file_bytes": self.file_bytes,
            "uploaded_at": self.uploaded_at,
            "points": self.points,
            "preset": self.preset,
            "width": self.width,
            "height": self.height,
            "condition": self.condition,
            "last_run_id": self.last_run_id,
            "last_item_folder": self.last_item_folder,
            "last_error": self.last_error,
            "config_dirty": self.config_dirty,
        }

    @classmethod
    def from_storage_dict(cls, data: dict[str, Any]) -> "ManagedPhoto":
        return cls(
            id=str(data["id"]),
            original_name=str(data["original_name"]),
            stored_filename=str(data["stored_filename"]),
            thumb_filename=str(data["thumb_filename"]),
            image_size=(int(data["image_size"][0]), int(data["image_size"][1])),
            file_bytes=int(data.get("file_bytes", 0)),
            uploaded_at=str(data.get("uploaded_at", _now_iso())),
            points=[[float(p[0]), float(p[1])] for p in data.get("points", [])],
            preset=str(data.get("preset", DEFAULT_PRESET)),
            width=int(data.get("width", DEFAULT_SIZE[0])),
            height=int(data.get("height", DEFAULT_SIZE[1])),
            condition=str(data.get("condition", "")),
            last_run_id=data.get("last_run_id"),
            last_item_folder=data.get("last_item_folder"),
            last_error=str(data.get("last_error", "")),
            config_dirty=bool(data.get("config_dirty", True)),
        )


class ExperimentWorkspace:

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.results_dir = self.root / "results"
        self.runs_dir = self.results_dir / "runs"
        self.uploads_dir = self.results_dir / "web_uploads"
        self.manifest_path = self.uploads_dir / "manifest.json"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._photos: dict[str, ManagedPhoto] = {}
        self._jobs: dict[str, dict[str, Any]] = {}
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="exp-worker")
        self._load_manifest()

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=False)

    def _load_manifest(self) -> None:
        if not self.manifest_path.is_file():
            return
        try:
            raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, list):
            return
        with self._lock:
            for entry in raw:
                try:
                    photo = ManagedPhoto.from_storage_dict(entry)
                except (KeyError, TypeError, ValueError):
                    continue
                if (self.uploads_dir / photo.stored_filename).is_file():
                    self._photos[photo.id] = photo

    def _save_manifest(self) -> None:
        with self._lock:
            payload = [photo.to_storage_dict() for photo in self._photos.values()]
        tmp = self.manifest_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.manifest_path)

    def list_photos(self) -> list[dict[str, Any]]:
        with self._lock:
            return [photo.to_dict() for photo in self._photos.values()]

    def get_photo(self, photo_id: str) -> ManagedPhoto | None:
        with self._lock:
            return self._photos.get(photo_id)

    def add_photo_bytes(self, filename: str, raw_bytes: bytes) -> dict[str, Any]:
        safe_name = _safe_filename(filename)
        suffix = Path(safe_name).suffix.lower()
        if suffix not in PHOTO_EXTENSIONS:
            raise ValueError(f"Format berkas '{safe_name}' tidak didukung. Gunakan JPG, JPEG, atau PNG.")
        if not raw_bytes:
            raise ValueError(f"Berkas '{safe_name}' kosong.")
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise ValueError(
                f"Ukuran berkas '{safe_name}' melebihi batas 25 MB."
            )

        photo_id = uuid.uuid4().hex[:12]
        temp_upload = self.uploads_dir / f".tmp-{photo_id}{suffix}"
        stored_name = f"{photo_id}.png"
        thumb_name = f"{photo_id}_thumb.jpg"
        stored_path = self.uploads_dir / stored_name
        thumb_path = self.uploads_dir / thumb_name

        try:
            temp_upload.write_bytes(raw_bytes)
            normalized_img = open_photo(temp_upload)
            width, height = normalized_img.size
            normalized_img.save(stored_path, format="PNG", compress_level=1)

            thumb = normalized_img.copy()
            thumb.thumbnail((360, 360), Image.Resampling.LANCZOS)
            thumb.save(thumb_path, format="JPEG", quality=84)
        except Exception:
            for p in (stored_path, thumb_path):
                if p.exists():
                    p.unlink(missing_ok=True)
            raise
        finally:
            temp_upload.unlink(missing_ok=True)

        photo = ManagedPhoto(
            id=photo_id,
            original_name=safe_name,
            stored_filename=stored_name,
            thumb_filename=thumb_name,
            image_size=(width, height),
            file_bytes=len(raw_bytes),
            uploaded_at=_now_iso(),
        )
        with self._lock:
            self._photos[photo_id] = photo
            self._save_manifest()
            return photo.to_dict()

    def update_photo(self, photo_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            photo = self._photos.get(photo_id)
            if photo is None:
                raise KeyError("Foto tidak ditemukan.")

            changed = False
            if "points" in payload:
                raw_points = payload["points"]
                if not isinstance(raw_points, list) or len(raw_points) > 4:
                    raise ValueError("Daftar titik harus berisi maksimal 4 koordinat [x, y].")
                parsed_points: list[list[float]] = []
                w, h = photo.image_size
                for pt in raw_points:
                    if not isinstance(pt, (list, tuple)) or len(pt) != 2:
                        raise ValueError("Setiap titik sudut harus berupa pasangan angka [x, y].")
                    try:
                        x, y = float(pt[0]), float(pt[1])
                    except (TypeError, ValueError) as err:
                        raise ValueError("Koordinat sudut harus berupa angka hingga.") from err
                    if not (x == x and y == y) or abs(x) == float("inf") or abs(y) == float("inf"):
                        raise ValueError("Koordinat sudut harus berupa angka hingga.")
                    if x < 0 or x >= w or y < 0 or y >= h:
                        raise ValueError("Keempat titik harus berada di dalam batas piksel foto.")
                    parsed_points.append([round(x, 3), round(y, 3)])
                if parsed_points != photo.points:
                    photo.points = parsed_points
                    changed = True

            if "preset" in payload:
                preset = str(payload["preset"])
                if preset not in PRESETS:
                    raise ValueError(f"Preset ukuran tidak dikenal: {preset}.")
                if preset != photo.preset:
                    photo.preset = preset
                    changed = True
                preset_dims = PRESETS[preset]
                if preset_dims is not None:
                    if (photo.width, photo.height) != preset_dims:
                        photo.width, photo.height = preset_dims
                        changed = True

            if "width" in payload or "height" in payload:
                raw_w = payload.get("width", photo.width)
                raw_h = payload.get("height", photo.height)
                w_val, h_val = output_size(raw_w, raw_h)
                if (w_val, h_val) != (photo.width, photo.height):
                    photo.width, photo.height = w_val, h_val
                    changed = True

            if "condition" in payload:
                cond = str(payload["condition"] or "").strip()[:120]
                if cond != photo.condition:
                    photo.condition = cond
                    changed = True

            if changed:
                photo.config_dirty = True
                photo.last_error = ""

            self._save_manifest()
            return photo.to_dict()

    def delete_photo(self, photo_id: str) -> None:
        with self._lock:
            active = self.active_job()
            if active is not None and active.get("type") == "foto":
                raise RuntimeError("Tunggu pemrosesan foto selesai sebelum menghapus foto.")
            photo = self._photos.pop(photo_id, None)
            if photo is None:
                raise KeyError("Foto tidak ditemukan.")
            self._save_manifest()
        for fname in (photo.stored_filename, photo.thumb_filename):
            target = self.uploads_dir / fname
            if target.exists():
                target.unlink(missing_ok=True)

    def photo_file_path(self, photo_id: str, thumbnail: bool = False) -> Path:
        with self._lock:
            photo = self._photos.get(photo_id)
            if photo is None:
                raise KeyError("Foto tidak ditemukan.")
            fname = photo.thumb_filename if thumbnail else photo.stored_filename
        path = (self.uploads_dir / fname).resolve()
        if not path.is_relative_to(self.uploads_dir.resolve()) or not path.is_file():
            raise FileNotFoundError("Berkas foto tidak ditemukan di penyimpanan lokal.")
        return path

    def active_job(self) -> dict[str, Any] | None:
        with self._lock:
            for job in reversed(list(self._jobs.values())):
                if job["status"] in ("queued", "running"):
                    return dict(job)
        return None

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return json.loads(json.dumps(job)) if job is not None else None

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            return [json.loads(json.dumps(j)) for j in reversed(list(self._jobs.values()))][:20]

    def start_photo_experiment(
        self,
        photo_ids: list[str] | None = None,
        all_ready: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            if self.active_job() is not None:
                raise RuntimeError("Masih ada proses eksperimen yang berjalan. Tunggu hingga selesai.")

            if all_ready:
                selected = [p for p in self._photos.values() if p.validate()["ready"]]
            else:
                if not photo_ids:
                    raise ValueError("Pilih minimal satu foto untuk diproses.")
                selected = []
                for pid in photo_ids:
                    photo = self._photos.get(pid)
                    if photo is None:
                        raise ValueError(f"Foto dengan ID '{pid}' tidak ditemukan.")
                    selected.append(photo)

            if not selected:
                raise ValueError("Belum ada foto berstatus 'Siap diproses'. Pastikan 4 sudut dan ukuran hasil sudah benar.")

            jobs_to_run: list[tuple[str, PhotoJob]] = []
            for photo in selected:
                v = photo.validate()
                if not v["corners_valid"]:
                    raise ValueError(f"{photo.original_name}: {v['corners_error']}")
                if not v["size_valid"]:
                    raise ValueError(f"{photo.original_name}: {v['size_error']}")
                pts = tuple((float(x), float(y)) for x, y in photo.points)
                stored_path = self.uploads_dir / photo.stored_filename
                job = PhotoJob(
                    path=stored_path,
                    image_size=photo.image_size,
                    points=pts,
                    size=(photo.width, photo.height),
                    preset=photo.preset,
                    condition=photo.condition.strip(),
                )
                jobs_to_run.append((photo.id, job))

            job_id = uuid.uuid4().hex[:12]
            item_states = {
                pid: {
                    "photo_id": pid,
                    "name": self._photos[pid].original_name,
                    "status": "Menunggu",
                    "error": "",
                    "folder": None,
                }
                for pid, _ in jobs_to_run
            }
            record: dict[str, Any] = {
                "id": job_id,
                "type": "foto",
                "status": "queued",
                "current": 0,
                "total": len(jobs_to_run) * 2,
                "percent": 0,
                "message": "Menyiapkan pemrosesan foto…",
                "started_at": _now_iso(),
                "finished_at": None,
                "run_id": None,
                "error": "",
                "items": list(item_states.values()),
            }
            self._jobs[job_id] = record

        path_to_pid = {str(job.path): pid for pid, job in jobs_to_run}
        id_to_display_name = {pid: self._photos[pid].original_name for pid, _ in jobs_to_run}

        def worker() -> None:
            with self._lock:
                record["status"] = "running"

            def on_progress(current: int, total: int, message: str, item=None) -> None:
                with self._lock:
                    record["current"] = current
                    record["total"] = max(total, 1)
                    record["percent"] = round(min(100.0, (current / max(total, 1)) * 100), 1)
                    pretty_msg = message
                    for pid, pj in jobs_to_run:
                        pretty_msg = pretty_msg.replace(pj.path.name, id_to_display_name[pid])
                    record["message"] = pretty_msg

                    for pid, pj in jobs_to_run:
                        if id_to_display_name[pid] in pretty_msg and item_states[pid]["status"] == "Menunggu":
                            item_states[pid]["status"] = "Memproses"

                    if item is not None:
                        pid = path_to_pid.get(str(item.job.path))
                        if pid is not None:
                            if item.error:
                                item_states[pid]["status"] = "Gagal"
                                item_states[pid]["error"] = item.error
                            else:
                                item_states[pid]["status"] = "Selesai"
                                item_states[pid]["folder"] = item.folder.name if item.folder else None
                    record["items"] = list(item_states.values())

            try:
                batch_result = run_photo_batch([pj for _, pj in jobs_to_run], self.runs_dir, progress=on_progress)
                self._enrich_photo_batch_metadata(batch_result.folder, jobs_to_run, id_to_display_name)
                run_id = batch_result.folder.name

                with self._lock:
                    for item in batch_result.items:
                        pid = path_to_pid.get(str(item.job.path))
                        if pid and pid in self._photos:
                            p = self._photos[pid]
                            if item.error:
                                p.last_error = item.error
                                p.config_dirty = False
                            else:
                                p.last_run_id = run_id
                                p.last_item_folder = item.folder.name if item.folder else None
                                p.last_error = ""
                                p.config_dirty = False
                    self._save_manifest()

                    failed = sum(1 for it in batch_result.items if it.error)
                    ok = len(batch_result.items) - failed
                    record["status"] = "completed"
                    record["current"] = record["total"]
                    record["percent"] = 100.0
                    record["run_id"] = run_id
                    record["finished_at"] = _now_iso()
                    record["message"] = f"Selesai: {ok} foto berhasil diproses" + (f", {failed} gagal." if failed else ".")
            except Exception as err:
                with self._lock:
                    record["status"] = "failed"
                    record["error"] = str(err)
                    record["message"] = f"Pemrosesan gagal: {err}"
                    record["finished_at"] = _now_iso()

        self._executor.submit(worker)
        return self.get_job(job_id)

    def _enrich_photo_batch_metadata(
        self,
        batch_folder: Path,
        jobs_to_run: list[tuple[str, PhotoJob]],
        id_to_display_name: dict[str, str],
    ) -> None:
        path_to_name = {str(job.path): id_to_display_name[pid] for pid, job in jobs_to_run}
        info_path = batch_folder / "info_batch.json"
        if info_path.is_file():
            try:
                entries = json.loads(info_path.read_text(encoding="utf-8"))
                for entry in entries:
                    src = entry.get("source", "")
                    display = path_to_name.get(src)
                    if display:
                        entry["display_name"] = display
                        entry["source"] = Path(src).relative_to(self.root).as_posix()
                        folder_name = entry.get("folder")
                        if folder_name:
                            tf_path = batch_folder / folder_name / "transforms.json"
                            if tf_path.is_file():
                                tf_data = json.loads(tf_path.read_text(encoding="utf-8"))
                                tf_data["display_name"] = display
                                tf_data["source"] = entry["source"]
                                tf_path.write_text(
                                    json.dumps(tf_data, ensure_ascii=False, indent=2),
                                    encoding="utf-8",
                                )
                info_path.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
            except (OSError, ValueError):
                pass

        csv_path = batch_folder / "ringkasan.csv"
        if csv_path.is_file():
            try:
                with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
                    reader = csv.DictReader(fh)
                    fieldnames = reader.fieldnames or []
                    rows = list(reader)
                for row in rows:
                    src = row.get("sumber", "")
                    if src in path_to_name:
                        row["foto"] = path_to_name[src]
                        row["sumber"] = Path(src).relative_to(self.root).as_posix()
                with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
                    writer = csv.DictWriter(fh, fieldnames=fieldnames)
                    writer.writeheader()
                    writer.writerows(rows)
            except (OSError, ValueError):
                pass

    def start_synthetic_experiment(self, repeats: int = 3) -> dict[str, Any]:
        try:
            repeats_int = int(repeats)
        except (TypeError, ValueError) as err:
            raise ValueError("Jumlah pengulangan waktu harus berupa bilangan bulat.") from err
        if repeats_int < 1 or repeats_int > 20:
            raise ValueError("Jumlah pengulangan waktu harus antara 1 hingga 20.")

        with self._lock:
            if self.active_job() is not None:
                raise RuntimeError("Masih ada proses eksperimen yang berjalan. Tunggu hingga selesai.")
            job_id = uuid.uuid4().hex[:12]
            total_cases = len(KINDS) * len(ANGLES)
            record: dict[str, Any] = {
                "id": job_id,
                "type": "sintetis",
                "status": "queued",
                "current": 0,
                "total": total_cases,
                "percent": 0,
                "repeats": repeats_int,
                "message": "Menyiapkan eksperimen sintetis (3 dokumen × 5 sudut)…",
                "started_at": _now_iso(),
                "finished_at": None,
                "run_id": None,
                "error": "",
                "items": [],
            }
            self._jobs[job_id] = record

        def worker() -> None:
            with self._lock:
                record["status"] = "running"

            def on_progress(current: int, total: int, message: str) -> None:
                with self._lock:
                    record["current"] = current
                    record["total"] = max(total, 1)
                    record["percent"] = round(min(100.0, (current / max(total, 1)) * 100), 1)
                    record["message"] = message

            try:
                folder = new_run_folder(self.runs_dir, "sintetis")
                run_experiment(folder, repeats=repeats_int, progress=on_progress)
                with self._lock:
                    record["status"] = "completed"
                    record["current"] = record["total"]
                    record["percent"] = 100.0
                    record["run_id"] = folder.name
                    record["finished_at"] = _now_iso()
                    record["message"] = "Eksperimen sintetis selesai (15 kasus, 30 hasil koreksi)."
            except Exception as err:
                with self._lock:
                    record["status"] = "failed"
                    record["error"] = str(err)
                    record["message"] = f"Eksperimen sintetis gagal: {err}"
                    record["finished_at"] = _now_iso()

        self._executor.submit(worker)
        return self.get_job(job_id)

    def _resolve_run_root(self, run_id: str) -> tuple[str, Path]:
        if run_id == BASELINE_RUN_ID:
            if (self.results_dir / "summary.csv").is_file() and (self.results_dir / "experiment_info.json").is_file():
                return "sintetis", self.root
            raise KeyError("Hasil eksperimen tidak ditemukan.")

        if "/" in run_id or "\\" in run_id or ".." in run_id or not run_id:
            raise KeyError("ID hasil tidak valid.")
        folder = (self.runs_dir / run_id).resolve()
        if not folder.is_relative_to(self.runs_dir.resolve()) or not folder.is_dir():
            raise KeyError("Folder hasil eksperimen tidak ditemukan.")

        if (folder / "info_batch.json").is_file():
            return "foto", folder
        if (folder / "results" / "summary.csv").is_file():
            return "sintetis", folder
        raise KeyError("Folder tidak berisi hasil eksperimen yang lengkap.")

    def list_runs(self) -> list[dict[str, Any]]:
        runs: list[dict[str, Any]] = []
        if self.runs_dir.is_dir():
            for child in self.runs_dir.iterdir():
                if not child.is_dir():
                    continue
                if (child / "info_batch.json").is_file():
                    summary = self._summarize_photo_run(child.name, child)
                    if summary:
                        runs.append(summary)
                elif (child / "results" / "summary.csv").is_file():
                    summary = self._summarize_synthetic_run(child.name, child, is_baseline=False)
                    if summary:
                        runs.append(summary)

        if (self.results_dir / "summary.csv").is_file() and (self.results_dir / "experiment_info.json").is_file():
            baseline = self._summarize_synthetic_run(BASELINE_RUN_ID, self.root, is_baseline=True)
            if baseline:
                runs.append(baseline)

        runs.sort(key=lambda r: (r["is_baseline"], r["created_at"]), reverse=False)
        non_baseline = sorted([r for r in runs if not r["is_baseline"]], key=lambda r: r["created_at"], reverse=True)
        baselines = [r for r in runs if r["is_baseline"]]
        return non_baseline + baselines

    def _summarize_photo_run(self, run_id: str, folder: Path) -> dict[str, Any] | None:
        try:
            entries = json.loads((folder / "info_batch.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        total = len(entries)
        failed = sum(1 for e in entries if e.get("error"))
        succeeded = total - failed
        conditions = sorted({e.get("condition_label", "").strip() for e in entries if e.get("condition_label", "").strip()})
        first_name = ""
        if entries:
            first_name = entries[0].get("display_name") or Path(entries[0].get("source", "foto")).name
        title = first_name if total == 1 else f"Batch {total} foto"
        return {
            "run_id": run_id,
            "type": "foto",
            "title": title,
            "created_at": _parse_run_timestamp(run_id, folder),
            "is_baseline": False,
            "total_items": total,
            "succeeded": succeeded,
            "failed": failed,
            "conditions": conditions,
            "folder_path": folder.relative_to(self.root).as_posix(),
        }

    def _summarize_synthetic_run(self, run_id: str, root_folder: Path, is_baseline: bool) -> dict[str, Any] | None:
        res_dir = root_folder / "results"
        info_path = res_dir / "experiment_info.json"
        info: dict[str, Any] = {}
        if info_path.is_file():
            try:
                info = json.loads(info_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        angles = info.get("angles_deg", list(ANGLES))
        docs = info.get("document_types", list(KINDS))
        return {
            "run_id": run_id,
            "type": "sintetis",
            "title": "Simulasi awal" if is_baseline else "Simulasi dokumen",
            "created_at": _parse_run_timestamp(run_id, res_dir),
            "is_baseline": is_baseline,
            "total_items": len(angles) * len(docs),
            "angles_deg": angles,
            "document_types": docs,
            "timing_repeats": info.get("timing_repeats", 3),
            "opencv_validation": bool(info.get("opencv_validation", False)),
            "folder_path": res_dir.relative_to(self.root).as_posix(),
        }

    def get_run_detail(self, run_id: str) -> dict[str, Any]:
        run_type, root_folder = self._resolve_run_root(run_id)
        if run_type == "foto":
            return self._detail_photo_run(run_id, root_folder)
        return self._detail_synthetic_run(run_id, root_folder, is_baseline=(run_id == BASELINE_RUN_ID))

    def _detail_photo_run(self, run_id: str, folder: Path) -> dict[str, Any]:
        entries = json.loads((folder / "info_batch.json").read_text(encoding="utf-8"))
        items = []
        for idx, entry in enumerate(entries, start=1):
            sub_name = entry.get("folder")
            display_name = entry.get("display_name") or Path(entry.get("source", f"foto_{idx}")).name
            item_data: dict[str, Any] = {
                "index": idx,
                "name": display_name,
                "folder": sub_name,
                "source_size_px": entry.get("source_size_px"),
                "target_size_px": entry.get("target_size_px"),
                "size_preset": entry.get("size_preset"),
                "condition_label": entry.get("condition_label", ""),
                "corners_px": entry.get("corners_px", []),
                "error": entry.get("error", ""),
                "methods": None,
                "images": None,
                "config_url": None,
            }
            if sub_name:
                sub_dir = folder / sub_name
                tf_path = sub_dir / "transforms.json"
                if tf_path.is_file():
                    tf = json.loads(tf_path.read_text(encoding="utf-8"))
                    item_data["methods"] = tf.get("methods")
                    item_data["config_url"] = f"/api/runs/{run_id}/file/{sub_name}/transforms.json"
                item_data["images"] = {
                    "asli": f"/api/runs/{run_id}/file/{sub_name}/asli.png",
                    "afin": f"/api/runs/{run_id}/file/{sub_name}/afin.png",
                    "homografi": f"/api/runs/{run_id}/file/{sub_name}/homografi.png",
                }
            items.append(item_data)

        return {
            "run_id": run_id,
            "type": "foto",
            "title": items[0]["name"] if len(items) == 1 else f"Batch {len(items)} foto",
            "created_at": _parse_run_timestamp(run_id, folder),
            "folder_path": folder.relative_to(self.root).as_posix(),
            "items": items,
            "exports": {
                "csv": f"/api/runs/{run_id}/file/ringkasan.csv?download=1",
                "config": f"/api/runs/{run_id}/file/info_batch.json?download=1",
                "zip": f"/api/runs/{run_id}/export/zip",
            },
            "metric_notes": {
                "fitting_residual": (
                    "Residual Fitting Sudut (RMSE px) mengukur selisih proyeksi 4 titik sudut yang "
                    "dipakai langsung dalam estimasi matriks terhadap 4 sudut tujuan."
                ),
                "independent_error": (
                    "Galat geometris independen (bagian dalam dokumen) tidak tersedia untuk foto nyata "
                    "tanpa titik kontrol pembanding independen atau citra referensi terkalibrasi."
                ),
            },
        }

    def _detail_synthetic_run(self, run_id: str, root_folder: Path, is_baseline: bool) -> dict[str, Any]:
        res_dir = root_folder / "results"
        img_dir = root_folder / "images" / "synthetic"
        info = json.loads((res_dir / "experiment_info.json").read_text(encoding="utf-8"))
        summary_rows = _read_csv_rows(res_dir / "summary.csv")
        metric_rows = _read_csv_rows(res_dir / "metrics.csv")
        opencv_rows = _read_csv_rows(res_dir / "opencv_validation.csv")

        angles = info.get("angles_deg", list(ANGLES))
        docs = info.get("document_types", list(KINDS))
        doc_labels = {"letter": "Surat Contoh", "invoice": "Faktur Contoh", "grid": "Pola Grid"}

        cases = []
        for kind in docs:
            for angle in angles:
                label = f"{kind}_{int(angle):02d}"
                afin_row = next(
                    (r for r in metric_rows if r.get("document") == kind and r.get("angle_deg") == int(angle) and r.get("method") == "afin"),
                    None,
                )
                homo_row = next(
                    (r for r in metric_rows if r.get("document") == kind and r.get("angle_deg") == int(angle) and r.get("method") == "homografi"),
                    None,
                )
                images = {}
                if (img_dir / f"{kind}_reference.png").is_file():
                    images["referensi"] = f"/api/runs/{run_id}/file/images/synthetic/{kind}_reference.png"
                if (img_dir / f"{label}_distorted.png").is_file():
                    images["terdistorsi"] = f"/api/runs/{run_id}/file/images/synthetic/{label}_distorted.png"
                if (res_dir / f"{label}_afin.png").is_file():
                    images["afin"] = f"/api/runs/{run_id}/file/results/{label}_afin.png"
                if (res_dir / f"{label}_homografi.png").is_file():
                    images["homografi"] = f"/api/runs/{run_id}/file/results/{label}_homografi.png"
                cases.append({
                    "id": label,
                    "document": kind,
                    "document_label": doc_labels.get(kind, kind),
                    "angle_deg": int(angle),
                    "images": images,
                    "methods": {"afin": afin_row, "homografi": homo_row},
                })

        plots = {}
        for key, filename in (
            ("geometric_error", "geometric_error.png"),
            ("image_error", "image_error.png"),
            ("warp_time", "warp_time.png"),
            ("comparison_00", "comparison_00.png"),
            ("comparison_30", "comparison_30.png"),
            ("comparison_60", "comparison_60.png"),
        ):
            if (res_dir / filename).is_file():
                plots[key] = f"/api/runs/{run_id}/file/results/{filename}"

        exports: dict[str, str] = {
            "summary_csv": f"/api/runs/{run_id}/file/results/summary.csv?download=1",
            "metrics_csv": f"/api/runs/{run_id}/file/results/metrics.csv?download=1",
            "config": f"/api/runs/{run_id}/file/results/experiment_info.json?download=1",
            "zip": f"/api/runs/{run_id}/export/zip",
        }
        if (res_dir / "opencv_validation.csv").is_file():
            exports["opencv_csv"] = f"/api/runs/{run_id}/file/results/opencv_validation.csv?download=1"

        return {
            "run_id": run_id,
            "type": "sintetis",
            "title": "Simulasi awal" if is_baseline else "Simulasi dokumen",
            "created_at": _parse_run_timestamp(run_id, res_dir),
            "is_baseline": is_baseline,
            "folder_path": res_dir.relative_to(self.root).as_posix(),
            "info": info,
            "summary": summary_rows,
            "metrics": metric_rows,
            "opencv_validation": opencv_rows,
            "cases": cases,
            "plots": plots,
            "exports": exports,
            "metric_notes": {
                "fitting_residual": (
                    "Residual Fitting Sudut (4 titik sudut) mengukur kecocokan pada titik yang dipakai "
                    "untuk menghitung matriks transformasi. Homografi 4-titik hampir nol secara matematis."
                ),
                "independent_error": (
                    "Galat Geometris Independen (81 titik interior grid 9×9) diukur pada titik yang "
                    "tidak digunakan selama estimasi transformasi — menjadi tolok ukur akurasi geometris utama."
                ),
            },
        }

    def resolve_run_file(self, run_id: str, subpath: str) -> Path:
        run_type, root_folder = self._resolve_run_root(run_id)
        clean_sub = subpath.lstrip("/")
        if not clean_sub or ".." in Path(clean_sub).parts:
            raise KeyError("Jalur berkas tidak valid.")

        if run_type == "foto":
            allowed_base = root_folder.resolve()
            candidate = (allowed_base / clean_sub).resolve()
            if not candidate.is_relative_to(allowed_base) or not candidate.is_file():
                raise FileNotFoundError("Berkas hasil tidak ditemukan.")
            return candidate

        allowed_results = (root_folder / "results").resolve()
        allowed_synth_images = (root_folder / "images" / "synthetic").resolve()
        candidate = (root_folder / clean_sub).resolve()
        if not candidate.is_file():
            raise FileNotFoundError("Berkas hasil sintetis tidak ditemukan.")
        if candidate.is_relative_to(allowed_results):
            if run_id == BASELINE_RUN_ID and (
                candidate.is_relative_to(self.runs_dir.resolve())
                or candidate.is_relative_to(self.uploads_dir.resolve())
            ):
                raise KeyError("Akses berkas ditolak.")
            return candidate
        if candidate.is_relative_to(allowed_synth_images):
            return candidate
        raise KeyError("Akses berkas ditolak.")

    def build_run_zip(self, run_id: str) -> tuple[str, io.BytesIO]:
        run_type, root_folder = self._resolve_run_root(run_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            if run_type == "foto":
                for file_path in sorted(root_folder.rglob("*")):
                    if file_path.is_file():
                        zf.write(file_path, arcname=file_path.relative_to(root_folder).as_posix())
            else:
                res_dir = root_folder / "results"
                for file_path in sorted(res_dir.iterdir()):
                    if file_path.is_file():
                        zf.write(file_path, arcname=f"results/{file_path.name}")
                img_dir = root_folder / "images" / "synthetic"
                if img_dir.is_dir():
                    for file_path in sorted(img_dir.iterdir()):
                        if file_path.is_file():
                            zf.write(file_path, arcname=f"images/synthetic/{file_path.name}")
        buf.seek(0)
        return f"{run_id}.zip", buf

    def overview(self) -> dict[str, Any]:
        photos = self.list_photos()
        runs = self.list_runs()
        return {
            "presets": {k: (list(v) if v is not None else None) for k, v in PRESETS.items()},
            "conditions": list(CONDITIONS),
            "photo_counts": {
                "total": len(photos),
                "ready": sum(1 for p in photos if p["ready"]),
                "done": sum(1 for p in photos if p["status"] == "Selesai"),
                "pending": sum(1 for p in photos if p["status"] == "Belum disiapkan"),
            },
            "run_counts": {
                "total": len(runs),
                "foto": sum(1 for r in runs if r["type"] == "foto"),
                "sintetis": sum(1 for r in runs if r["type"] == "sintetis"),
            },
            "active_job": self.active_job(),
            "recent_runs": runs[:6],
        }
