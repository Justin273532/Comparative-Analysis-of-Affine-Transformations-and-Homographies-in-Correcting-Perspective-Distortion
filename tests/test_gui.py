import importlib.util
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from PIL import Image


@unittest.skipUnless(importlib.util.find_spec("tkinter"), "Tkinter tidak terpasang")
class PreviewTests(unittest.TestCase):
    def test_coordinates_round_trip_at_different_zoom_and_offsets(self):
        from src.preview import PreviewGeometry

        for displayed, origin in (((601, 451), (12, 19)), ((7901, 5928), (0, 0)), ((411, 309), (31, 47))):
            mapping = PreviewGeometry((4000, 3000), displayed, origin)
            for point in ((0, 0), (3999, 2999), (1395.67, 2241.31)):
                restored = mapping.to_source(mapping.to_canvas(point))
                for actual, expected in zip(restored, point):
                    self.assertAlmostEqual(actual, expected, places=8)
            self.assertIsNone(mapping.to_source((origin[0] - 1, origin[1] + 1)))
            self.assertIsNone(mapping.to_source((origin[0] + displayed[0], origin[1])))


@unittest.skipUnless(importlib.util.find_spec("tkinter"), "Tkinter tidak terpasang")
class GuiTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Layar Tk tidak tersedia ({error})")
        from src.gui import Application

        self.app = Application(self.root)
        self.addCleanup(self.app.destroy)
        self.root.geometry("900x690")
        self.root.update()

    def wait_for(self, predicate):
        deadline = time.monotonic() + 15
        while not predicate():
            self.root.update()
            if time.monotonic() > deadline:
                self.fail("GUI tidak sampai ke keadaan yang diharapkan.")
            time.sleep(0.01)
        self.root.update()

    def select(self, path):
        app = self.app
        app.tree.selection_set(str(path.resolve()))
        self.root.update()
        self.wait_for(lambda: app.editor.geometry is not None)

    def click(self, x, y):
        preview = self.app.editor
        cx, cy = preview.geometry.to_canvas((x, y))
        preview.canvas.event_generate("<Button-1>", x=round(cx - preview.canvas.canvasx(0)),
                                      y=round(cy - preview.canvas.canvasy(0)))
        self.root.update()

    def prepare_photo(self, path, label):
        app = self.app
        self.select(path)
        for x, y in ((8, 9), (148, 9), (148, 108), (8, 108)):
            self.click(x, y)
        app.preset_box.set("Ukuran khusus")
        app.preset_box.event_generate("<<ComboboxSelected>>")
        app.width.set("80")
        app.height.set("55")
        app.condition.set(label)
        app.confirm_button.invoke()
        self.assertEqual(app.active_photo.status, "Siap diproses")

    def test_two_photos_from_picker_to_batch_and_comparison(self):
        from src.photos import run_photo_batch

        app = self.app
        with TemporaryDirectory() as folder:
            location = Path(folder)
            app.output = location / "hasil"
            first, second = (location / name for name in ("nama foto.JPG", "berkas.png"))
            for path in (first, second):
                Image.new("RGB", (160, 120), "white").save(path)
            with patch("src.gui.filedialog.askopenfilenames", return_value=()):
                app.add_button.invoke()
                self.assertFalse(app.photos)
            with patch("src.gui.filedialog.askopenfilenames", return_value=(str(first), str(second))):
                app.add_button.invoke()
                self.wait_for(lambda: app.work is None)
            self.assertEqual(len(app.photos), 2)
            self.assertGreater(app.height_box.winfo_width(), 35)

            self.select(first)
            self.click(8, 9)
            self.assertEqual(len(app.active_photo.points), 1)
            app.undo_button.invoke()
            self.assertEqual(app.active_photo.points, [])
            self.click(8, 9)
            app.reset_button.invoke()
            self.prepare_photo(first, "Sejajar")
            self.prepare_photo(second, "Distorsi sedang")
            self.assertEqual(app.photos[str(first)].condition, "Sejajar")

            release = Event()

            def delayed_batch(*args):
                if not release.wait(8):
                    raise TimeoutError("Uji GUI berjalan terlalu lama.")
                return run_photo_batch(*args)

            tick = []
            with patch("src.gui.run_photo_batch", side_effect=delayed_batch):
                app.batch_button.invoke()
                try:
                    self.root.after(30, lambda: tick.append(True))
                    self.wait_for(lambda: bool(tick))
                    self.assertIsNotNone(app.work)
                    self.assertTrue(app.batch_button.instate(["disabled"]))
                finally:
                    release.set()
                self.wait_for(lambda: app.work is None)
            self.assertEqual([item.job.condition for item in app.last_batch.items], ["Sejajar", "Distorsi sedang"])
            self.assertTrue(all(photo.status == "Selesai" for photo in app.photos.values()))

            self.select(second)
            app.photo_tabs.select(app.compare_tab)
            self.wait_for(lambda: all(preview.image for preview in app.comparisons))
            self.assertEqual(len(app.metrics.get_children()), 2)
            self.assertEqual([preview.image.size for preview in app.comparisons], [(160, 120), (80, 55), (80, 55)])
            exported = location / "dibagikan.csv"
            with patch("src.gui.filedialog.asksaveasfilename", return_value=str(exported)):
                app.export_button.invoke()
            self.assertIn("Distorsi sedang", exported.read_text(encoding="utf-8-sig"))

            batch_folder = app.last_batch.folder
            app.one_button.invoke()
            self.wait_for(lambda: app.work is None)
            self.assertNotEqual(app.last_batch.folder, batch_folder)
            self.assertTrue((batch_folder / "ringkasan.csv").is_file())
            app.remove_button.invoke()
            self.assertEqual(len(app.photos), 1)
            self.assertTrue(second.is_file())

            broken = location / "gambar rusak.jpeg"
            broken.write_bytes(b"Berkas rusak")
            with patch("src.gui.filedialog.askdirectory", return_value=str(location)):
                app.folder_button.invoke()
                self.wait_for(lambda: app.work is None)
            self.assertEqual(len(app.photos), 3)
            self.assertEqual(app.photos[str(broken)].status, "Gagal")
