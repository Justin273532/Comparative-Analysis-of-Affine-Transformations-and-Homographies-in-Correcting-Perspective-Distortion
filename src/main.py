import argparse
import json
from pathlib import Path

from PIL import Image

if __package__:
    from .photos import new_run_folder, rectify_image
else:
    from photos import new_run_folder, rectify_image

ROOT = Path(__file__).resolve().parents[1]


def rectify_photo(image_path, points, width, height, output):
    output = Path(output)
    with Image.open(image_path) as im:
        methods = rectify_image(im.convert("RGB"), points, width, height, output)
    info = {name: {key: metrics[key] for key in ("matrix", "corner_rmse_px")} for name, metrics in methods.items()}
    (output / "transforms.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(f"Hasil foto: {output}")


def run_synthetic_experiment(root, repeats):
    if __package__:
        from .experiment import run_experiment
    else:
        from experiment import run_experiment

    for row in run_experiment(root, repeats):
        print(
            f"{row['angle_deg']:2d}° | {row['method']:10} | "
            f"interior RMSE={row['interior_rmse_px']:.4f}px | MAE={row['mae_gray']:.3f}"
        )
    print(f"Hasil eksperimen: {root / 'results'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parent = ROOT / "results" / "runs"
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("experiment", help="Jalankan semua eksperimen sintetis.")
    exp.add_argument("--repeats", type=int, default=3, help="Pengulangan pengukuran waktu per kasus.")
    exp.add_argument("--root", type=Path, default=parent, help="Folder induk keluaran.")
    real = sub.add_parser("rectify", help="Koreksi foto dengan empat sudut manual.")
    real.add_argument("--image", required=True)
    real.add_argument("--corners", required=True, help="JSON koordinat kiri atas, kanan atas, kanan bawah, kiri bawah.")
    real.add_argument("--width", required=True, type=int)
    real.add_argument("--height", required=True, type=int)
    real.add_argument("--output", type=Path, default=parent, help="Folder induk keluaran.")
    args = parser.parse_args()
    if args.command == "experiment":
        if args.repeats < 1:
            parser.error("--repeats harus positif.")
        run_synthetic_experiment(new_run_folder(args.root, "sintetis"), args.repeats)
    else:
        points = json.loads(args.corners)
        rectify_photo(args.image, points, args.width, args.height, new_run_folder(args.output, "foto"))


if __name__ == "__main__":
    main()
