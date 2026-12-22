import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from src.photos import PhotoJob, list_photos, open_photo, output_size, run_photo_batch, validate_corners


class PhotoTests(unittest.TestCase):
    def test_file_types_folder_import_and_exif(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            image = Image.new("RGB", (40, 25), "white")
            for name in ("Asli.JPG", "Foto.jpeg", "foto.png"):
                image.save(root / name)
            (root / "notes.txt").write_text("bukan foto", encoding="utf-8")
            (root / "berkas.jpg").mkdir()
            self.assertEqual([p.name for p in list_photos(root)], ["Asli.JPG", "Foto.jpeg", "foto.png"])

            exif = image.getexif()
            exif[274] = 6
            oriented = root / "orientasi.jpeg"
            image.save(oriented, exif=exif)
            self.assertEqual(open_photo(oriented).size, (25, 40))
            self.assertEqual(open_photo(root / "Asli.JPG").size, (40, 25))

    def test_validate_corners_and_dimensions(self):
        self.assertEqual(validate_corners([(0, 0), (19, 0), (17, 9), (1, 9)], (20, 10)).shape, (4, 2))
        for invalid in (
            [(0, 0), (20, 0), (17, 9), (1, 9)],
            [(0, 0), (19, 0), (1, 9), (17, 9)],
            [(0, 0), (19, 0), (15, 1), (18, 9)],
            [(0, 0), (19, 0), (19, 0), (1, 9)],
            [(0, 0), (19, 0), (float("nan"), 9), (1, 9)],
            [(0, 0), (19, 0), (1, 9)],
        ):
            with self.subTest(points=invalid), self.assertRaises(ValueError):
                validate_corners(invalid, (20, 10))
        self.assertEqual(output_size("600", "849"), (600, 849))
        for bad_size in (("abc", 9), (2.5, 9), (1, 9), (10_001, 2), (5000, 5000)):
            with self.subTest(size=bad_size), self.assertRaises(ValueError):
                output_size(*bad_size)

    def test_batch_keeps_results_separate_and_continues_after_corrupt_photo(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            first = root / "kiri" / "foto.png"
            second = root / "kanan" / "foto.png"
            for path, color in ((first, "red"), (second, "blue")):
                path.parent.mkdir()
                Image.new("RGB", (20, 10), color).save(path)
            corrupt = root / "rusak.jpg"
            corrupt.write_bytes(b"Berkas rusak")
            points = ((0.25, 0.25), (18.75, 0.25), (18.75, 8.75), (0.25, 8.75))
            jobs = [PhotoJob(path, (20, 10), points, (30, 15), "Ukuran khusus", "Distorsi ringan")
                    for path in (first, corrupt, second)]
            events = []
            batch = run_photo_batch(jobs, root / "hasil", lambda *event: events.append(event))
            repeat = run_photo_batch(jobs[:1], root / "hasil")
            self.assertNotEqual(batch.folder, repeat.folder)
            self.assertNotEqual(batch.items[0].folder, batch.items[2].folder)
            self.assertEqual(events[-1][:2], (6, 6))
            self.assertEqual([event[0] for event in events], sorted(event[0] for event in events))
            self.assertFalse(list(batch.folder.glob(".foto-*")))
            self.assertIsNone(batch.items[1].folder)
            self.assertIn("Foto tidak dapat dibaca", batch.items[1].error)

            for item, color in ((batch.items[0], (255, 0, 0)), (batch.items[2], (0, 0, 255))):
                saved = json.loads((item.folder / "transforms.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["corners_px"], [list(point) for point in points])
                self.assertEqual(saved["condition_label"], "Distorsi ringan")
                self.assertEqual(saved["target_size_px"], [30, 15])
                self.assertTrue((item.folder / "asli.png").is_file())
                self.assertEqual(set(saved["methods"]), {"afin", "homografi"})
                for name, metrics in saved["methods"].items():
                    self.assertEqual(len(metrics["matrix"]), 3)
                    self.assertLess(metrics["corner_rmse_px"], 1e-9)
                    self.assertGreater(metrics["total_ms"], 0.0)
                    self.assertAlmostEqual(metrics["total_ms"], metrics["estimate_ms"] + metrics["warp_ms"])
                    with Image.open(item.folder / f"{name}.png") as result:
                        self.assertEqual(result.size, (30, 15))
                        self.assertEqual(result.getpixel((10, 7)), color)
            with (batch.folder / "ringkasan.csv").open(encoding="utf-8-sig", newline="") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual([row["status"] for row in rows], ["Selesai", "Selesai", "Gagal", "Selesai", "Selesai"])
            self.assertEqual(rows[2]["total_ms"], "")
            self.assertFalse({"mae", "psnr"} & set(rows[0]))

    def test_changing_source_dimensions_requires_preparation_again(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "foto.png"
            Image.new("RGB", (20, 11), "white").save(source)
            job = PhotoJob(source, (20, 10), ((0, 0), (19, 0), (19, 9), (0, 9)), (20, 10), "Ukuran khusus")
            result = run_photo_batch([job], root)
            self.assertIsNone(result.items[0].folder)
            self.assertIn("Ukuran foto berubah", result.items[0].error)
