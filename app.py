from __future__ import annotations

import argparse
import atexit
import os
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_file

from src.web_state import ExperimentWorkspace, MAX_UPLOAD_BYTES

ROOT = Path(__file__).resolve().parent


def create_app(root_dir: str | Path | None = None) -> Flask:
    base_root = Path(root_dir).resolve() if root_dir is not None else ROOT
    app = Flask(
        __name__,
        template_folder=str(ROOT / "templates"),
        static_folder=str(ROOT / "static"),
    )
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES * 20
    app.config["JSON_SORT_KEYS"] = False

    workspace = ExperimentWorkspace(base_root)
    app.extensions["workspace"] = workspace
    atexit.register(workspace.shutdown)

    @app.after_request
    def _security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    @app.errorhandler(413)
    def _too_large(_error):
        return jsonify({"error": "Total ukuran berkas terlalu besar. Unggah dalam kelompok yang lebih kecil."}), 413

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/overview")
    def api_overview():
        return jsonify(workspace.overview())

    @app.get("/api/photos")
    def api_list_photos():
        return jsonify({"photos": workspace.list_photos()})

    @app.post("/api/photos")
    def api_upload_photos():
        files = request.files.getlist("files")
        if not files:
            single = request.files.get("file")
            if single is not None:
                files = [single]
        if not files:
            return jsonify({"error": "Pilih minimal satu berkas foto JPG, JPEG, atau PNG."}), 400

        added = []
        errors = []
        for storage in files:
            filename = storage.filename or "foto.png"
            try:
                raw = storage.read()
                photo = workspace.add_photo_bytes(filename, raw)
                added.append(photo)
            except ValueError as err:
                errors.append({"filename": filename, "error": str(err)})
            except MemoryError:
                errors.append({"filename": filename, "error": "Memori tidak cukup untuk membaca foto ini."})

        status_code = 201 if added else 400
        return jsonify({
            "added": added,
            "errors": errors,
            "photos": workspace.list_photos(),
        }), status_code

    @app.put("/api/photos/<photo_id>")
    def api_update_photo(photo_id: str):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "Isi permintaan harus berupa objek JSON yang valid."}), 400
        try:
            updated = workspace.update_photo(photo_id, payload)
            return jsonify({"photo": updated})
        except KeyError as err:
            return jsonify({"error": str(err).strip("'")}), 404
        except ValueError as err:
            return jsonify({"error": str(err)}), 400

    @app.delete("/api/photos/<photo_id>")
    def api_delete_photo(photo_id: str):
        try:
            workspace.delete_photo(photo_id)
            return jsonify({"deleted": photo_id, "photos": workspace.list_photos()})
        except KeyError as err:
            return jsonify({"error": str(err).strip("'")}), 404
        except RuntimeError as err:
            return jsonify({"error": str(err)}), 409

    @app.get("/api/photos/<photo_id>/image")
    def api_photo_image(photo_id: str):
        try:
            path = workspace.photo_file_path(photo_id, thumbnail=False)
            return send_file(path, mimetype="image/png", max_age=3600)
        except (KeyError, FileNotFoundError):
            return jsonify({"error": "Gambar tidak ditemukan."}), 404

    @app.get("/api/photos/<photo_id>/thumbnail")
    def api_photo_thumbnail(photo_id: str):
        try:
            path = workspace.photo_file_path(photo_id, thumbnail=True)
            return send_file(path, mimetype="image/jpeg", max_age=3600)
        except (KeyError, FileNotFoundError):
            return jsonify({"error": "Thumbnail tidak ditemukan."}), 404

    @app.post("/api/experiments/photos")
    def api_run_photos():
        payload = request.get_json(silent=True) or {}
        if not isinstance(payload, dict):
            return jsonify({"error": "Format permintaan tidak valid."}), 400
        all_ready = bool(payload.get("all_ready", False))
        photo_ids = payload.get("photo_ids")
        if photo_ids is not None and not isinstance(photo_ids, list):
            return jsonify({"error": "photo_ids harus berupa daftar ID foto."}), 400
        try:
            job = workspace.start_photo_experiment(photo_ids=photo_ids, all_ready=all_ready)
            return jsonify({"job": job}), 202
        except ValueError as err:
            return jsonify({"error": str(err)}), 400
        except RuntimeError as err:
            return jsonify({"error": str(err)}), 409

    @app.post("/api/experiments/synthetic")
    def api_run_synthetic():
        payload = request.get_json(silent=True) or {}
        repeats = payload.get("repeats", 3) if isinstance(payload, dict) else 3
        try:
            job = workspace.start_synthetic_experiment(repeats=repeats)
            return jsonify({"job": job}), 202
        except ValueError as err:
            return jsonify({"error": str(err)}), 400
        except RuntimeError as err:
            return jsonify({"error": str(err)}), 409

    @app.get("/api/jobs")
    def api_list_jobs():
        return jsonify({"jobs": workspace.list_jobs(), "active_job": workspace.active_job()})

    @app.get("/api/jobs/<job_id>")
    def api_get_job(job_id: str):
        job = workspace.get_job(job_id)
        if job is None:
            return jsonify({"error": "Pekerjaan tidak ditemukan."}), 404
        return jsonify({"job": job})

    @app.get("/api/runs")
    def api_list_runs():
        return jsonify({"runs": workspace.list_runs()})

    @app.get("/api/runs/<run_id>")
    def api_get_run(run_id: str):
        try:
            return jsonify({"run": workspace.get_run_detail(run_id)})
        except KeyError as err:
            return jsonify({"error": str(err).strip("'")}), 404

    @app.get("/api/runs/<run_id>/file/<path:subpath>")
    def api_run_file(run_id: str, subpath: str):
        try:
            file_path = workspace.resolve_run_file(run_id, subpath)
        except (KeyError, FileNotFoundError):
            return jsonify({"error": "Berkas hasil tidak ditemukan."}), 404
        as_attachment = request.args.get("download") in ("1", "true", "yes")
        return send_file(file_path, as_attachment=as_attachment, download_name=file_path.name)

    @app.get("/api/runs/<run_id>/export/zip")
    def api_export_run_zip(run_id: str):
        try:
            filename, buf = workspace.build_run_zip(run_id)
        except KeyError:
            return jsonify({"error": "Hasil eksperimen tidak ditemukan."}), 404
        return send_file(buf, mimetype="application/zip", as_attachment=True, download_name=filename)

    return app


app = create_app()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Jalankan aplikasi web lokal Afin & Homografi.")
    parser.add_argument("--host", default="127.0.0.1", help="Alamat host (default: 127.0.0.1 / localhost saja).")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "5000")), help="Port server lokal.")
    parser.add_argument("--debug", action="store_true", help="Aktifkan mode debug Flask.")
    args = parser.parse_args(argv)

    print(f"Server lokal berjalan di http://{args.host}:{args.port} (hanya lokal, tanpa layanan eksternal).")
    app.run(host=args.host, port=args.port, debug=args.debug, threaded=True)


if __name__ == "__main__":
    main()
