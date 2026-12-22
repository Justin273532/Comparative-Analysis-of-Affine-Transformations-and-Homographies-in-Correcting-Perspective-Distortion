import csv
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from matplotlib.figure import Figure

if __package__:
    from .transforms import corners, estimate_affine, estimate_homography, project_points
    from .warp import warp_inverse
else:
    from transforms import corners, estimate_affine, estimate_homography, project_points
    from warp import warp_inverse

W, H = 600, 800
CW, CH = 1000, 1000
ANGLES = (0, 15, 30, 45, 60)
KINDS = ("letter", "invoice", "grid")
METHODS = {"afin": estimate_affine, "homografi": estimate_homography}


def font(size):
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default()


def make_document(kind):
    im = Image.new("L", (W, H), 255)
    draw = ImageDraw.Draw(im)
    draw.rectangle((23, 23, W-24, H-24), outline=40, width=2)
    draw.text((44, 42), {"letter": "SURAT CONTOH", "invoice": "FAKTUR CONTOH",
                        "grid": "LEMBAR PENGUJIAN"}[kind], font=font(28), fill=0)
    draw.line((44, 85, W-44, 85), fill=35, width=2)
    if kind == "letter":
        lines = ["Dokumen sintetis untuk eksperimen.",
                 "Transformasi geometris dan proyeksi.",
                 "Citra ini merupakan data buatan sendiri.",
                 "Baris teks digunakan untuk melihat perubahan",
                 "ukuran, kemiringan, dan bentuk karakter.",
                 "Koreksi perspektif diuji pada beberapa sudut.",
                 "Koordinat titik evaluasi tidak digunakan",
                 "saat menghitung matriks transformasi."]
        for block in range(3):
            y = 110 + block * 190
            for k, line in enumerate(lines[:6]):
                draw.text((45, y+k*24), line, font=font(16), fill=15)
    elif kind == "invoice":
        for i, label in enumerate(("No", "Barang", "Jumlah", "Harga")):
            draw.text((48 + [0,65,260,380][i], 115), label, font=font(16), fill=0)
        for r in range(12):
            y = 145 + r*44
            draw.line((44, y, W-44, y), fill=80, width=1)
            for x, label in zip((48,115,310,430), (str(r+1), f"Item {r+1:02d}", str(r+2), str((r+2)*1500))):
                draw.text((x,y+8), label, font=font(16), fill=0)
        for x in (44,108,300,420,W-44):
            draw.line((x, 108, x, 673), fill=80)
    else:
        for x in range(44, W-40, 35):
            draw.line((x, 110, x, 700), fill=60, width=2)
        for y in range(110, 701, 35):
            draw.line((44, y, W-44, y), fill=60, width=2)
        for y in range(127, 700, 70):
            for x in range(61, W-44, 70):
                draw.ellipse((x-6,y-6,x+6,y+6), fill=10)
    return np.asarray(im)


def camera_transform(angle):
    theta = np.deg2rad(angle)
    unit = (H-1)/2
    N = np.array([[1/unit, 0, -(W-1)/(2*unit)], [0, 1/unit, -1], [0, 0, 1]])
    E = np.array([[1, 0, 0], [0, np.cos(theta), 0], [0, np.sin(theta), 2.5]])
    K = np.array([[875.,0,(CW-1)/2], [0,875.,(CH-1)/2], [0,0,1]])
    return K @ E @ N


def interior_points():
    x, y = np.meshgrid(np.linspace(.1*(W-1), .9*(W-1), 9), np.linspace(.1*(H-1), .9*(H-1), 9))
    return np.column_stack((x.ravel(),y.ravel()))


def geometric_rmse(pred, truth):
    return float(np.sqrt(np.mean(np.sum((pred-truth)**2, axis=1))))


def metrics(actual, reference):
    diff = actual.astype(float) - reference.astype(float)
    mse = float(np.mean(diff**2))
    return float(np.mean(np.abs(diff))), float(20*np.log10(255/np.sqrt(mse))) if mse else float("inf")


def time_median(fn, repeats):
    times = []
    result = fn()
    for _ in range(repeats):
        start = time.perf_counter()
        result = fn()
        times.append((time.perf_counter()-start)*1000)
    return result, float(np.median(times))


def save_image(path, data):
    Image.fromarray(data).save(path)


def run_experiment(root, repeats=3, progress=None):
    root = Path(root)
    images, results = root/"images"/"synthetic", root/"results"
    images.mkdir(parents=True, exist_ok=True)
    results.mkdir(parents=True, exist_ok=True)
    out_corners = corners(W,H)
    check_truth = interior_points()
    rows = []
    checks = []
    total_cases = len(KINDS) * len(ANGLES)
    try:
        import cv2
    except ImportError:
        cv2 = None
    for kind in KINDS:
        ref = make_document(kind)
        save_image(images/f"{kind}_reference.png", ref)
        for angle in ANGLES:
            label = f"{kind}_{angle:02d}"
            if progress is not None:
                completed = len(rows) // len(METHODS)
                progress(completed, total_cases, f"Eksperimen sintetis · Kasus {completed + 1}/{total_cases} · {angle}°")
            G = camera_transform(angle)
            image = warp_inverse(ref,G,CW,CH,border=45)
            save_image(images/f"{label}_distorted.png", image)
            src_corners = project_points(G,out_corners)
            check_photo = project_points(G,check_truth)
            if not ((src_corners >= 0).all() and (src_corners[:,0] <= CW-1).all() and (src_corners[:,1] <= CH-1).all()):
                raise RuntimeError("Dokumen sintetis keluar dari canvas.")
            corrected = {}
            for method, estimator in METHODS.items():
                matrix, estimator_ms = time_median(lambda: estimator(src_corners,out_corners), repeats)
                rectified, warp_ms = time_median(lambda: warp_inverse(image,matrix,W,H,border=45), repeats)
                corner_err = geometric_rmse(project_points(matrix,src_corners),out_corners)
                interior_err = geometric_rmse(project_points(matrix,check_photo),check_truth)
                mae, psnr = metrics(rectified,ref)
                row = dict(document=kind, angle_deg=angle, method=method,
                           corner_rmse_px=corner_err, interior_rmse_px=interior_err,
                           mae_gray=mae, psnr_db=psnr, estimate_ms=estimator_ms,
                           warp_ms=warp_ms)
                rows.append(row)
                corrected[method] = rectified
                save_image(results/f"{label}_{method}.png",rectified)
                if cv2 is not None:
                    if method == "afin":
                        other = cv2.warpAffine(image,matrix[:2],(W,H),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=45)
                    else:
                        other = cv2.warpPerspective(image,matrix,(W,H),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=45)
                    check = dict(document=kind,angle_deg=angle,method=method,warp_mae_vs_opencv=metrics(rectified,other)[0])
                    if method == "homografi":
                        ref_matrix = cv2.getPerspectiveTransform(src_corners.astype(np.float32),out_corners.astype(np.float32))
                        check["homography_corner_rmse_vs_opencv_px"] = geometric_rmse(project_points(matrix,src_corners),project_points(ref_matrix,src_corners))
                    checks.append(check)
            if kind == "letter" and angle in (0,30,60):
                fig = Figure(figsize=(12, 4))
                axes = fig.subplots(1, 4)
                for ax, im, title in zip(axes,(ref,image,corrected["afin"],corrected["homografi"]),("Referensi","Terdistorsi","Afin","Homografi")):
                    ax.imshow(im,cmap="gray",vmin=0,vmax=255)
                    ax.set_title(title)
                    ax.axis("off")
                fig.suptitle(f"Sudut tilt kamera: {angle}°")
                fig.tight_layout()
                fig.savefig(results/f"comparison_{angle:02d}.png",dpi=160,bbox_inches="tight")
    if progress is not None:
        progress(total_cases, total_cases, "Menyimpan tabel dan membuat grafik eksperimen…")
    write_csv(results/"metrics.csv",rows)
    aggregate = []
    fields = ("corner_rmse_px","interior_rmse_px","mae_gray","psnr_db","estimate_ms","warp_ms")
    for angle in ANGLES:
        for method in METHODS:
            group = [r for r in rows if r["angle_deg"]==angle and r["method"]==method]
            aggregate.append(dict(angle_deg=angle,method=method,**{k:float(np.mean([r[k] for r in group])) for k in fields}))
    write_csv(results/"summary.csv", aggregate)
    if checks:
        write_csv(results/"opencv_validation.csv",checks)
    else:
        print("OpenCV belum terpasang: validasi opsional dilewati.")
    for key, unit, name in (("interior_rmse_px","RMSE (piksel)","geometric_error"),("mae_gray","MAE (intensitas 0–255)","image_error"),("warp_ms","Waktu warp (ms)","warp_time")):
        fig = Figure(figsize=(6, 4))
        ax = fig.subplots()
        for method in METHODS:
            values = [r[key] for r in aggregate if r["method"]==method]
            ax.plot(ANGLES, values, marker="o",label=method.capitalize())
        ax.set(xlabel="Sudut tilt (derajat)", ylabel=unit, xticks=ANGLES)
        ax.grid(alpha=.25); ax.legend()
        fig.tight_layout()
        fig.savefig(results/f"{name}.png",dpi=180)
    (results/"experiment_info.json").write_text(json.dumps(dict(
        reference_size=[W,H],camera_canvas=[CW,CH],angles_deg=ANGLES,
        document_types=KINDS,control_points=4,interior_points=len(check_truth),
        timing_repeats=repeats,opencv_validation=cv2 is not None,
        noise="none", model="ideal pinhole; horizontal tilt"),indent=2),encoding="utf-8")
    return aggregate


def write_csv(path, rows):
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with open(path,"w",newline="",encoding="utf-8") as f:
        writer = csv.DictWriter(f,fieldnames=fields)
        writer.writeheader(); writer.writerows(rows)
