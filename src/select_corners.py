import argparse
import json

from PIL import Image


def select_corners(image_path):
    try:
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots()
    except ImportError:
        return None

    try:
        if fig.canvas.required_interactive_framework is None:
            return None
        with Image.open(image_path) as image:
            ax.imshow(image.convert("RGB"))
        ax.set_title("Klik: kiri atas, kanan atas, kanan bawah, kiri bawah")
        return plt.ginput(4, timeout=0, show_clicks=True)
    finally:
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    args = parser.parse_args()
    points = select_corners(args.image)
    if points is None:
        raise SystemExit("Backend GUI Matplotlib tidak tersedia.")
    if len(points) != 4:
        raise SystemExit("Pemilihan dibatalkan; empat titik diperlukan.")
    print(json.dumps([[round(x, 2), round(y, 2)] for x,y in points]))

if __name__ == "__main__":
    main()
