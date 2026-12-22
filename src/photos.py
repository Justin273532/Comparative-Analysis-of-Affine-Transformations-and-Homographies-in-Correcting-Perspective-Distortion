import csv
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

import numpy as np
from PIL import Image, ImageOps

if __package__:
    from .transforms import corners, estimate_affine, estimate_homography, project_points
    from .warp import warp_inverse
else:
    from transforms import corners, estimate_affine, estimate_homography, project_points
    from warp import warp_inverse


PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png"}
PRESETS = {"A4 potret": (600, 849), "A4 lanskap": (849, 600), "Ukuran khusus": None}
CONDITIONS = ("Sejajar", "Distorsi ringan", "Distorsi sedang", "Distorsi berat")
METHODS = {"afin": estimate_affine, "homografi": estimate_homography}


def list_photos(folder):
    return sorted(
        (path for path in Path(folder).iterdir() if path.suffix.lower() in PHOTO_EXTENSIONS and path.is_file()),
        key=lambda path: path.name.casefold(),
    )


def open_photo(path):
    try:
        with Image.open(path, formats=["JPEG", "PNG"]) as source:
            if min(source.size) < 2:
                raise ValueError("Foto harus berukuran minimal 2 × 2 piksel.")
            image = ImageOps.exif_transpose(source)
            if "A" in image.getbands() or "transparency" in image.info:
                background = Image.new("RGBA", image.size, "white")
                background.alpha_composite(image.convert("RGBA"))
                return background.convert("RGB")
            return image.convert("RGB")
    except Image.DecompressionBombError as error:
        raise ValueError("Ukuran foto terlalu besar untuk dibuka.") from error
    except (OSError, SyntaxError) as error:
        raise ValueError(f"Foto tidak dapat dibaca. Periksa apakah berkas JPG atau PNG utuh. ({error})") from error


def validate_corners(points, image_size):
    try:
        pts = np.asarray(points, dtype=float)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("Koordinat sudut harus berupa angka hingga.") from error
    if pts.shape != (4, 2) or not np.isfinite(pts).all():
        raise ValueError("Pilih empat sudut. Mulai dari kiri atas dan lanjutkan searah jarum jam.")
    if (pts < 0).any() or (pts >= image_size).any():
        raise ValueError("Keempat titik harus berada di dalam foto.")
    edges = np.roll(pts, -1, axis=0) - pts
    next_edges = np.roll(edges, -1, axis=0)
    cross = edges[:, 0] * next_edges[:, 1] - edges[:, 1] * next_edges[:, 0]
    if not np.all(cross > 0):
        raise ValueError("Hubungkan sudut searah jarum jam. Garis tidak boleh berpotongan dan titik tidak boleh segaris.")
    return pts


def output_size(width, height):
    try:
        size = int(width), int(height)
    except (ValueError, TypeError, OverflowError) as error:
        raise ValueError("Masukkan lebar dan tinggi dalam bilangan bulat.") from error
    if any(not isinstance(value, str) and value != number for value, number in zip((width, height), size)):
        raise ValueError("Masukkan lebar dan tinggi dalam bilangan bulat.")
    if min(size) < 2:
        raise ValueError("Lebar dan tinggi hasil masing-masing minimal 2 piksel.")
    if max(size) > 10_000 or size[0] * size[1] > 12_000_000:
        raise ValueError("Ukuran hasil maksimal 10.000 piksel per sisi dan 12 juta piksel seluruhnya.")
    return size


@dataclass(frozen=True)
class PhotoJob:
    path: Path
    image_size: tuple[int, int]
    points: tuple[tuple[float, float], ...]
    size: tuple[int, int]
    preset: str
    condition: str = ""

    def configuration(self):
        return {
            "source": str(self.path),
            "source_size_px": self.image_size,
            "corners_px": self.points,
            "target_size_px": self.size,
            "size_preset": self.preset,
            "condition_label": self.condition,
        }


@dataclass
class BatchItem:
    job: PhotoJob
    folder: Path | None = None
    methods: dict | None = None
    error: str = ""


@dataclass
class BatchResult:
    folder: Path
    items: list[BatchItem]


def rectify_image(image, points, width, height, output, on_method=None):
    source = np.asarray(image)
    height_source, width_source = source.shape[:2]
    pts = validate_corners(points, (width_source, height_source))
    target = corners(width, height)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    info = {}
    for name, estimate in METHODS.items():
        if on_method is not None:
            on_method(name)
        started = time.perf_counter()
        matrix = estimate(pts, target)
        elapsed_estimate = time.perf_counter() - started
        started = time.perf_counter()
        restored = warp_inverse(source, matrix, width, height, border=45)
        elapsed_warp = time.perf_counter() - started
        Image.fromarray(restored).save(output / f"{name}.png")
        residuals = project_points(matrix, pts) - target
        info[name] = {
            "matrix": matrix.tolist(),
            "corner_rmse_px": float(np.sqrt(np.mean(np.sum(residuals**2, axis=1)))),
            "estimate_ms": elapsed_estimate * 1000,
            "warp_ms": elapsed_warp * 1000,
            "total_ms": (elapsed_estimate + elapsed_warp) * 1000,
        }
    return info


def new_run_folder(parent, prefix):
    parent = Path(parent).expanduser().resolve()
    parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return Path(mkdtemp(prefix=f"{prefix}-{stamp}-", dir=parent))


def run_photo_batch(jobs, parent, progress=None):
    jobs = tuple(jobs)
    if not jobs:
        raise ValueError("Siapkan setidaknya satu foto untuk diproses.")
    folder = new_run_folder(parent, "foto")
    items = []
    total = len(jobs) * len(METHODS)
    for index, job in enumerate(jobs, start=1):
        stem = re.sub(r"[^\w.-]", "_", job.path.stem).strip("._")[:60] or "foto"
        destination = folder / f"{index:03d}-{stem}"
        step = (index - 1) * len(METHODS)

        def report_method(method):
            nonlocal step
            if progress is not None:
                progress(step, total, f"Foto {index}/{len(jobs)} · {job.path.name} · {method.capitalize()}")
            step += 1

        try:
            image = open_photo(job.path)
            if image.size != job.image_size:
                raise ValueError("Ukuran foto berubah. Hapus foto dari daftar dan impor kembali.")
            width, height = output_size(*job.size)
            with TemporaryDirectory(prefix=".foto-", dir=folder) as temporary:
                staging = Path(temporary) / "hasil"
                methods = rectify_image(image, job.points, width, height, staging, report_method)
                image.save(staging / "asli.png", compress_level=1)
                write_json(staging / "transforms.json", {**job.configuration(), "methods": methods})
                staging.rename(destination)
            item = BatchItem(job, destination, methods)
        except (ValueError, OSError, MemoryError, np.linalg.LinAlgError) as error:
            item = BatchItem(job, error=str(error) or "Memori tidak cukup untuk ukuran gambar ini.")
        items.append(item)
        if progress is not None:
            progress(index * len(METHODS), total, f"Foto {index}/{len(jobs)} · {job.path.name}", item)

    write_batch_csv(folder / "ringkasan.csv", items)
    write_json(folder / "info_batch.json", [
        {**item.job.configuration(), "folder": item.folder.name if item.folder else None, "error": item.error}
        for item in items
    ])
    return BatchResult(folder, items)


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def write_batch_csv(path, items):
    fields = (
        "foto", "sumber", "kondisi", "preset", "lebar_px", "tinggi_px", "status", "metode",
        "estimasi_ms", "ubah_citra_ms", "total_ms", "residual_sudut_rmse_px", "folder_hasil", "pesan",
    )
    with Path(path).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for item in items:
            job = item.job
            row = {
                "foto": job.path.name, "sumber": str(job.path), "kondisi": job.condition, "preset": job.preset,
                "lebar_px": job.size[0], "tinggi_px": job.size[1],
            }
            if item.methods is None:
                writer.writerow({**row, "status": "Gagal", "pesan": item.error})
                continue
            for name, metrics in item.methods.items():
                writer.writerow({
                    **row, "status": "Selesai", "metode": name, "folder_hasil": item.folder.name,
                    "estimasi_ms": metrics["estimate_ms"], "ubah_citra_ms": metrics["warp_ms"],
                    "total_ms": metrics["total_ms"], "residual_sudut_rmse_px": metrics["corner_rmse_px"],
                })
