import csv
import io
import json
import time
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

from app import create_app


def _make_sample_image_bytes(size=(240, 180), fmt="PNG", exif_orientation=None):
    img = Image.new("RGB", size, (245, 243, 236))
    draw = ImageDraw.Draw(img)
    w, h = size
    draw.polygon([(35, 24), (w - 45, 16), (w - 18, h - 22), (16, h - 30)], fill=(255, 255, 255), outline=(25, 40, 65), width=3)
    draw.line((45, 55, w - 55, 50), fill=(30, 50, 90), width=2)
    draw.line((40, 90, w - 45, 86), fill=(60, 70, 85), width=2)
    buf = io.BytesIO()
    if exif_orientation is not None and fmt.upper() == "JPEG":
        exif = img.getexif()
        exif[274] = exif_orientation
        img.save(buf, format="JPEG", exif=exif, quality=92)
    else:
        img.save(buf, format=fmt)
    return buf.getvalue()


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.app = create_app(root_dir=self.root)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.addCleanup(self.app.extensions["workspace"].shutdown)

    def _wait_job(self, job_id, timeout=30.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            res = self.client.get(f"/api/jobs/{job_id}")
            self.assertEqual(res.status_code, 200)
            job = res.get_json()["job"]
            if job["status"] in ("completed", "failed"):
                return job
            time.sleep(0.05)
        self.fail(f"Pekerjaan {job_id} melebihi batas waktu {timeout}s.")

    def test_index_and_overview_serve_clean_indonesian_ui(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        self.assertIn("Afin &amp; Homografi", html)
        self.assertIn('id="corner-canvas"', html)
        self.assertIn("Eksperimen Sintetis", html)
        self.assertIn("Hasil Eksperimen", html)
        self.assertNotIn("https://", html)
        self.assertNotIn("http://", html)

        ov = self.client.get("/api/overview")
        self.assertEqual(ov.status_code, 200)
        data = ov.get_json()
        self.assertIn("A4 potret", data["presets"])
        self.assertIn("A4 lanskap", data["presets"])
        self.assertIn("Ukuran khusus", data["presets"])
        self.assertEqual(data["photo_counts"]["total"], 0)

    def test_upload_validation_exif_and_delete_without_restart(self):
        png_bytes = _make_sample_image_bytes((240, 180), "PNG")
        jpg_exif = _make_sample_image_bytes((200, 120), "JPEG", exif_orientation=6)
        res = self.client.post(
            "/api/photos",
            data={
                "files": [
                    (io.BytesIO(png_bytes), "dokumen satu.png"),
                    (io.BytesIO(jpg_exif), "miring_exif.JPG"),
                    (io.BytesIO(b"bukan gambar"), "catatan.txt"),
                    (io.BytesIO(b"korup"), "rusak.jpg"),
                ]
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 201)
        body = res.get_json()
        self.assertEqual(len(body["added"]), 2)
        self.assertEqual(len(body["errors"]), 2)

        by_name = {p["name"]: p for p in body["added"]}
        self.assertEqual(by_name["dokumen satu.png"]["image_size"], [240, 180])
        self.assertEqual(by_name["miring_exif.JPG"]["image_size"], [120, 200])

        pid1 = by_name["dokumen satu.png"]["id"]
        with self.client.get(f"/api/photos/{pid1}/image") as img_res:
            self.assertEqual(img_res.status_code, 200)
        with self.client.get(f"/api/photos/{pid1}/thumbnail") as thumb_res:
            self.assertEqual(thumb_res.status_code, 200)

        del_res = self.client.delete(f"/api/photos/{pid1}")
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(len(del_res.get_json()["photos"]), 1)
        self.assertEqual(self.client.get(f"/api/photos/{pid1}/image").status_code, 404)

    def test_independent_corners_validation_batch_processing_and_exports(self):
        img_a = _make_sample_image_bytes((240, 180), "PNG")
        img_b = _make_sample_image_bytes((220, 160), "PNG")
        up = self.client.post(
            "/api/photos",
            data={"files": [(io.BytesIO(img_a), "surat_miring.png"), (io.BytesIO(img_b), "faktur_miring.png")]},
            content_type="multipart/form-data",
        )
        self.assertEqual(up.status_code, 201)
        photos = up.get_json()["added"]
        pid_a, pid_b = photos[0]["id"], photos[1]["id"]

        bad_bounds = self.client.put(
            f"/api/photos/{pid_a}",
            json={"points": [[0, 0], [300, 0], [200, 150], [10, 150]]},
        )
        self.assertEqual(bad_bounds.status_code, 400)

        bad_size = self.client.put(
            f"/api/photos/{pid_a}",
            json={"preset": "Ukuran khusus", "width": 1, "height": 500},
        )
        self.assertEqual(bad_size.status_code, 400)

        crossed = self.client.put(
            f"/api/photos/{pid_a}",
            json={"points": [[30, 20], [200, 20], [20, 150], [210, 150]]},
        )
        self.assertEqual(crossed.status_code, 200)
        self.assertFalse(crossed.get_json()["photo"]["corners_valid"])
        self.assertFalse(crossed.get_json()["photo"]["ready"])

        pts_a = [[35.0, 24.0], [195.0, 16.0], [222.0, 158.0], [16.0, 150.0]]
        pts_b = [[25.0, 18.0], [190.0, 22.0], [205.0, 145.0], [15.0, 140.0]]

        up_a = self.client.put(
            f"/api/photos/{pid_a}",
            json={"points": pts_a, "preset": "Ukuran khusus", "width": 120, "height": 160, "condition": "Distorsi sedang"},
        )
        self.assertEqual(up_a.status_code, 200)
        self.assertTrue(up_a.get_json()["photo"]["ready"])

        up_b = self.client.put(
            f"/api/photos/{pid_b}",
            json={"points": pts_b, "preset": "A4 lanskap", "condition": "Distorsi berat"},
        )
        self.assertEqual(up_b.status_code, 200)
        photo_b = up_b.get_json()["photo"]
        self.assertTrue(photo_b["ready"])
        self.assertEqual([photo_b["width"], photo_b["height"]], [849, 600])

        single_req = self.client.post("/api/experiments/photos", json={"photo_ids": [pid_a]})
        self.assertEqual(single_req.status_code, 202)
        single_job = self._wait_job(single_req.get_json()["job"]["id"])
        self.assertEqual(single_job["status"], "completed")
        run1 = single_job["run_id"]

        batch_req = self.client.post("/api/experiments/photos", json={"all_ready": True})
        self.assertEqual(batch_req.status_code, 202)
        batch_job = self._wait_job(batch_req.get_json()["job"]["id"])
        self.assertEqual(batch_job["status"], "completed")
        run2 = batch_job["run_id"]
        self.assertNotEqual(run1, run2)

        runs = self.client.get("/api/runs").get_json()["runs"]
        run_ids = [r["run_id"] for r in runs]
        self.assertIn(run1, run_ids)
        self.assertIn(run2, run_ids)

        detail = self.client.get(f"/api/runs/{run2}").get_json()["run"]
        self.assertEqual(detail["folder_path"], f"results/runs/{run2}")
        self.assertEqual(len(detail["items"]), 2)
        item0 = detail["items"][0]
        self.assertEqual(item0["name"], "surat_miring.png")
        self.assertEqual(item0["condition_label"], "Distorsi sedang")
        self.assertEqual(len(item0["methods"]["afin"]["matrix"]), 3)
        self.assertEqual(len(item0["methods"]["homografi"]["matrix"]), 3)
        self.assertLess(item0["methods"]["homografi"]["corner_rmse_px"], 1e-6)
        self.assertGreater(item0["methods"]["afin"]["corner_rmse_px"], 0.1)

        self.assertIn("fitting_residual", detail["metric_notes"])
        self.assertIn("independent_error", detail["metric_notes"])

        for key in ("asli", "afin", "homografi"):
            with self.client.get(item0["images"][key]) as res_img:
                self.assertEqual(res_img.status_code, 200)

        with self.client.get(detail["exports"]["csv"]) as csv_res:
            self.assertEqual(csv_res.status_code, 200)
            rows = list(csv.DictReader(io.StringIO(csv_res.get_data(as_text=True).lstrip("\ufeff"))))
            self.assertEqual(len(rows), 4)
            self.assertEqual(rows[0]["foto"], "surat_miring.png")
            self.assertEqual(Path(rows[0]["sumber"]).parent, Path("results/web_uploads"))

        with self.client.get(detail["exports"]["config"]) as cfg_res:
            self.assertEqual(cfg_res.status_code, 200)
            entries = json.loads(cfg_res.get_data(as_text=True))
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["source"], rows[0]["sumber"])

        with self.client.get(detail["exports"]["zip"]) as zip_res:
            self.assertEqual(zip_res.status_code, 200)
            with zipfile.ZipFile(io.BytesIO(zip_res.data)) as zf:
                names = set(zf.namelist())
                self.assertIn("ringkasan.csv", names)
                self.assertIn("info_batch.json", names)
                self.assertTrue(any(n.endswith("homografi.png") for n in names))

        traversal = self.client.get(f"/api/runs/{run2}/file/../../manifest.json")
        self.assertEqual(traversal.status_code, 404)

    def test_synthetic_experiment_endpoint_and_exports(self):
        bad = self.client.post("/api/experiments/synthetic", json={"repeats": 0})
        self.assertEqual(bad.status_code, 400)

        req = self.client.post("/api/experiments/synthetic", json={"repeats": 1})
        self.assertEqual(req.status_code, 202)
        job = self._wait_job(req.get_json()["job"]["id"], timeout=60.0)
        self.assertEqual(job["status"], "completed")
        run_id = job["run_id"]

        detail = self.client.get(f"/api/runs/{run_id}").get_json()["run"]
        self.assertEqual(detail["type"], "sintetis")
        self.assertEqual(len(detail["cases"]), 15)
        self.assertEqual(len(detail["summary"]), 10)
        self.assertEqual(len(detail["metrics"]), 30)

        references = {case["images"]["referensi"] for case in detail["cases"]}
        self.assertEqual(len(references), 3)
        for url in references:
            with self.subTest(url=url), self.client.get(url) as response:
                with Image.open(io.BytesIO(response.data)) as image:
                    footer = image.crop((32, 720, image.width - 32, image.height - 32))
                    self.assertEqual(footer.getextrema(), (255, 255))

        row60_afin = next(r for r in detail["summary"] if r["angle_deg"] == 60 and r["method"] == "afin")
        row60_homo = next(r for r in detail["summary"] if r["angle_deg"] == 60 and r["method"] == "homografi")
        self.assertGreater(row60_afin["interior_rmse_px"], 50.0)
        self.assertLess(row60_homo["interior_rmse_px"], 1e-6)

        sample_case = detail["cases"][0]
        for key in ("referensi", "terdistorsi", "afin", "homografi"):
            with self.client.get(sample_case["images"][key]) as res_img:
                self.assertEqual(res_img.status_code, 200)
        with self.client.get(detail["exports"]["summary_csv"]) as res_csv:
            self.assertEqual(res_csv.status_code, 200)
        with self.client.get(detail["exports"]["config"]) as res_cfg:
            self.assertEqual(res_cfg.status_code, 200)
        with self.client.get(detail["exports"]["zip"]) as res_zip:
            self.assertEqual(res_zip.status_code, 200)


if __name__ == "__main__":
    unittest.main()
