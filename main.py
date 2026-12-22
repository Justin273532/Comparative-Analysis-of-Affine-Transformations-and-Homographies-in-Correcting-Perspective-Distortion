import argparse
import subprocess
import sys
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true", help="Jalankan pengujian otomatis.")
    args = parser.parse_args(argv)
    if args.test:
        command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
        return subprocess.run(command, cwd=Path(__file__).resolve().parent).returncode

    try:
        import tkinter as tk
    except ImportError:
        print("Tkinter belum terpasang. Pada Ubuntu/WSL, jalankan sudo apt install python3-tk.", file=sys.stderr)
        return 1

    try:
        from src.gui import Application
    except ModuleNotFoundError as error:
        print(f"Modul {error.name} belum terpasang. Jalankan python -m pip install -r requirements.txt.", file=sys.stderr)
        return 1
    try:
        root = tk.Tk()
    except tk.TclError:
        print("Layar GUI tidak tersedia. Pada WSL, jalankan dari Ubuntu dengan WSLg aktif. "
              "Pengujian tanpa layar tersedia melalui python main.py --test.", file=sys.stderr)
        return 1
    Application(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
