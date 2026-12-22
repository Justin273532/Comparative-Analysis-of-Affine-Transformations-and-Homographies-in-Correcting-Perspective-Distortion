import os
import shutil
import subprocess
import sys
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from queue import Empty, Queue
from tkinter import filedialog, font, messagebox, ttk

from .photos import (
    CONDITIONS, PHOTO_EXTENSIONS, PRESETS, BatchItem, PhotoJob, list_photos, new_run_folder,
    open_photo, output_size, run_photo_batch, validate_corners,
)
from .preview import PhotoPreview


ROOT = Path(__file__).resolve().parents[1]
CORNERS = ("Kiri atas", "Kanan atas", "Kanan bawah", "Kiri bawah")
READY = "Siap diproses"
DONE = "Selesai"
FAILED = "Gagal"


@dataclass
class Photo:
    path: Path
    image_size: tuple[int, int] | None
    import_error: str = ""
    points: list = field(default_factory=list)
    confirmed: bool = False
    preset: str = "A4 potret"
    width: str = "600"
    height: str = "849"
    condition: str = ""
    result: BatchItem | None = None

    def job(self):
        if not self.confirmed or self.image_size is None:
            return None
        try:
            size = output_size(self.width, self.height)
        except ValueError:
            return None
        return PhotoJob(self.path, self.image_size, tuple(self.points), size, self.preset, self.condition.strip())

    @property
    def status(self):
        if self.import_error or (self.result and self.result.error):
            return FAILED
        if self.result:
            return DONE
        return READY if self.job() else "Belum disiapkan"


def set_enabled(widget, enabled):
    widget.state(["!disabled" if enabled else "disabled"])


class Application:
    def __init__(self, root):
        self.root = root
        self.photos = {}
        self.active_photo = None
        self.output = ROOT / "results" / "runs"
        self.last_batch = None
        self.synthetic_results = None
        self.workers = ThreadPoolExecutor(max_workers=1)
        self.preview_workers = ThreadPoolExecutor(max_workers=1)
        self.events = Queue()
        self.work = None
        self.preview_work = None
        self.preview_key = None
        self.loading_form = False

        root.title("Afin dan Homografi · Koreksi Foto Dokumen")
        root.geometry("1120x780")
        root.minsize(900, 690)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.configure_style()
        header = ttk.Frame(root, padding=(18, 12))
        header.pack(fill="x")
        self.output_button = ttk.Button(header, text="Folder penyimpanan…", command=self.choose_output)
        self.output_button.pack(side="right", padx=(12, 0))
        ttk.Label(header, text="Koreksi Foto Dokumen", style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text="Bandingkan koreksi perspektif dengan transformasi afin dan homografi.").pack(anchor="w")

        pages = ttk.Notebook(root)
        pages.pack(fill="both", expand=True, padx=14)
        self.build_photo_page(pages)
        self.build_synthetic_page(pages)

        footer = ttk.Frame(root, padding=(18, 8))
        footer.pack(fill="x")
        footer.columnconfigure(0, weight=1)
        self.status_text = tk.StringVar(value="Tambahkan foto atau buka tab Eksperimen sintetis.")
        ttk.Label(footer, textvariable=self.status_text, wraplength=670).grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(footer, length=165, maximum=1)
        self.progress.grid(row=0, column=1, sticky="e", padx=(12, 0))
        self.show_selection()
        self.poll_id = root.after(40, self.poll_workers)

    def configure_style(self):
        default = font.nametofont("TkDefaultFont", root=self.root)
        default.configure(size=11)
        font.nametofont("TkTextFont", root=self.root).configure(size=11)
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background="#f6f8fc")
        style.configure("TLabel", background="#f6f8fc", foreground="#172a45")
        style.configure("Title.TLabel", font=(default.actual("family"), 20, "bold"))
        style.configure("Section.TLabel", font=(default.actual("family"), 11, "bold"))
        style.configure("TNotebook", background="#f6f8fc", borderwidth=0)
        style.configure("TNotebook.Tab", padding=(12, 6), background="#e5ecf6", foreground="#172a45")
        style.map("TNotebook.Tab", background=[("selected", "#ffffff"), ("active", "#d8e5f6")])
        style.configure("TButton", padding=(8, 5), background="#eaf0f8", foreground="#172a45")
        style.map("TButton", background=[("disabled", "#edf0f4"), ("active", "#dbeafe")],
                  foreground=[("disabled", "#596a80")])
        style.configure("Compact.TButton", padding=(5, 2), width=0)
        style.configure("Primary.TButton", background="#174c9d", foreground="white")
        style.map("Primary.TButton", background=[("disabled", "#e6eaf0"), ("active", "#113e81")],
                  foreground=[("disabled", "#596a80"), ("!disabled", "white")])
        style.configure("Treeview", rowheight=28)
        style.configure("Treeview.Heading", background="#e5ecf6", foreground="#172a45")
        style.configure("Horizontal.TProgressbar", troughcolor="#e3eaf3", background="#2862ad",
                        lightcolor="#2862ad", darkcolor="#2862ad")

    def build_photo_page(self, pages):
        split = ttk.Panedwindow(pages, orient="horizontal")
        pages.add(split, text="Foto dokumen")
        left = ttk.Frame(split, padding=10, width=300)
        right = ttk.Notebook(split)
        split.add(left, weight=0)
        split.add(right, weight=1)
        self.photo_tabs = right
        left.columnconfigure(0, weight=1)
        left.rowconfigure(2, weight=1)
        ttk.Label(left, text="Daftar foto", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        imports = ttk.Frame(left)
        imports.grid(row=1, column=0, sticky="ew", pady=(6, 8))
        self.add_button = ttk.Button(imports, text="Tambah foto…", command=self.choose_files)
        self.add_button.pack(side="left")
        self.folder_button = ttk.Button(imports, text="Impor folder…", command=self.choose_folder)
        self.folder_button.pack(side="left", padx=(5, 0))

        list_frame = ttk.Frame(left)
        list_frame.grid(row=2, column=0, sticky="nsew")
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(list_frame, columns=("name", "status"), show="headings", selectmode="browse", height=8)
        self.tree.heading("name", text="Nama foto")
        self.tree.heading("status", text="Status")
        self.tree.column("name", width=151, minwidth=72)
        self.tree.column("status", width=126, minwidth=120, stretch=False)
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self.show_selection())
        self.tree.bind("<Delete>", lambda _event: self.remove_photo())

        actions = ttk.Frame(left)
        actions.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        actions.columnconfigure((0, 1), weight=1)
        self.remove_button = ttk.Button(actions, text="Hapus dari daftar", command=self.remove_photo)
        self.one_button = ttk.Button(actions, text="Proses foto terpilih", command=lambda: self.process_batch(False))
        self.batch_button = ttk.Button(actions, text="Proses semua yang siap", command=lambda: self.process_batch(True),
                                       style="Primary.TButton")
        self.export_button = ttk.Button(actions, text="Ekspor CSV…", command=self.export_csv)
        self.batch_folder_button = ttk.Button(actions, text="Buka folder batch", command=self.open_batch_folder)
        self.remove_button.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        self.one_button.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        self.batch_button.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 7))
        self.export_button.grid(row=3, column=0, sticky="ew", padx=(0, 3))
        self.batch_folder_button.grid(row=3, column=1, sticky="ew", padx=(3, 0))

        self.prepare_tab = ttk.Frame(right, padding=10)
        self.compare_tab = ttk.Frame(right, padding=10)
        right.add(self.prepare_tab, text="Siapkan foto")
        right.add(self.compare_tab, text="Bandingkan hasil")
        right.bind("<<NotebookTabChanged>>", lambda _event: self.update_previews())
        self.build_prepare_tab()
        self.build_compare_tab()

    def build_prepare_tab(self):
        tab = self.prepare_tab
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)
        self.photo_title = tk.StringVar()
        self.photo_hint = tk.StringVar()
        ttk.Label(tab, textvariable=self.photo_title, style="Section.TLabel", wraplength=540).grid(sticky="w")
        ttk.Label(tab, text="① Kiri atas  →  ② Kanan atas  →  ③ Kanan bawah  →  ④ Kiri bawah",
                  wraplength=510).grid(row=1, sticky="w", pady=(4, 3))
        self.editor = PhotoPreview(tab, "", self.add_point)
        self.editor.grid(row=2, sticky="nsew")
        ttk.Label(tab, textvariable=self.photo_hint, wraplength=510).grid(row=3, sticky="w", pady=(4, 3))

        corners_bar = ttk.Frame(tab)
        corners_bar.grid(row=4, sticky="w", pady=(0, 6))
        self.undo_button = ttk.Button(corners_bar, text="Batalkan titik terakhir", command=lambda: self.edit_points(False))
        self.reset_button = ttk.Button(corners_bar, text="Hapus semua titik", command=lambda: self.edit_points(True))
        self.confirm_button = ttk.Button(corners_bar, text="Konfirmasi sudut", command=self.confirm_points,
                                         style="Primary.TButton")
        for button in (self.undo_button, self.reset_button, self.confirm_button):
            button.pack(side="left", padx=(0, 6))

        form = ttk.Frame(tab)
        form.grid(row=5, sticky="ew")
        self.preset = tk.StringVar()
        self.width = tk.StringVar()
        self.height = tk.StringVar()
        self.condition = tk.StringVar()
        ttk.Label(form, text="Ukuran hasil").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.preset_box = ttk.Combobox(form, values=tuple(PRESETS), textvariable=self.preset, state="readonly", width=13)
        self.preset_box.grid(row=0, column=1, sticky="w", padx=(0, 8))
        self.preset_box.bind("<<ComboboxSelected>>", self.change_preset)
        size = ttk.Frame(form)
        size.grid(row=0, column=2, sticky="w")
        ttk.Label(size, text="Lebar × tinggi (px)").pack(side="left", padx=(0, 6))
        self.width_box = ttk.Entry(size, textvariable=self.width, width=6)
        self.width_box.pack(side="left")
        ttk.Label(size, text="×").pack(side="left", padx=3)
        self.height_box = ttk.Entry(size, textvariable=self.height, width=6)
        self.height_box.pack(side="left")
        ttk.Label(form, text="Kondisi foto").grid(row=1, column=0, sticky="w", pady=(5, 0))
        self.condition_box = ttk.Combobox(form, values=CONDITIONS, textvariable=self.condition, width=13)
        self.condition_box.grid(row=1, column=1, sticky="w", pady=(5, 0))
        ttk.Label(form, text="Label pilihan untuk mengelompokkan hasil.", wraplength=265).grid(
            row=1, column=2, sticky="w", pady=(5, 0),
        )
        for value in (self.width, self.height, self.condition):
            value.trace_add("write", self.update_form)

    def build_compare_tab(self):
        tab = self.compare_tab
        tab.rowconfigure(1, weight=1)
        tab.columnconfigure(0, weight=1)
        methods_hint = ttk.Label(tab, wraplength=500, text=(
            "Afin memperbaiki kemiringan dan skala. Homografi juga mengoreksi perspektif."
        ))
        methods_hint.grid(row=0, column=0, sticky="w", pady=(0, 5))
        images = ttk.Frame(tab)
        images.grid(row=1, column=0, sticky="nsew")
        images.columnconfigure((0, 1, 2), weight=1, uniform="compare")
        images.rowconfigure(0, weight=1)
        self.comparisons = tuple(PhotoPreview(images, title) for title in ("Asli", "Afin", "Homografi"))
        for index, preview in enumerate(self.comparisons):
            preview.grid(row=0, column=index, sticky="nsew", padx=(0, 4 if index < 2 else 0))

        fields = ("method", "estimate", "warp", "total", "residual")
        self.metrics = ttk.Treeview(tab, show="headings", columns=fields, height=2, selectmode="none")
        for field, title, width in zip(fields, ("Metode", "Estimasi (ms)", "Ubah (ms)", "Total (ms)", "Residual (px)"),
                                        (88, 112, 91, 91, 113)):
            self.metrics.heading(field, text=title)
            self.metrics.column(field, width=width, minwidth=62, anchor="center")
        self.metrics.grid(row=2, column=0, sticky="ew", pady=(8, 4))
        metrics_hint = ttk.Label(tab, wraplength=500, text=(
            "Estimasi menghitung matriks. Ubah citra menerapkannya. Residual merangkum selisih empat sudut pilihan "
            "dari sudut tujuan. Galat di bagian dalam memerlukan acuan."
        ))
        metrics_hint.grid(row=3, column=0, sticky="w")
        tab.bind("<Configure>", lambda event: self.wrap_labels(event, methods_hint, metrics_hint))
        row = ttk.Frame(tab)
        row.grid(row=4, column=0, sticky="w", pady=(6, 0))
        self.matrix_button = ttk.Button(row, text="Lihat matriks…", command=self.show_matrices)
        self.matrix_button.pack(side="left", padx=(0, 6))
        self.photo_folder_button = ttk.Button(row, text="Buka folder hasil", command=self.open_photo_folder)
        self.photo_folder_button.pack(side="left")

    @staticmethod
    def wrap_labels(event, *labels):
        for label in labels:
            label.configure(wraplength=max(100, event.width - 20))

    def build_synthetic_page(self, pages):
        page = ttk.Frame(pages, padding=16)
        pages.add(page, text="Eksperimen sintetis")
        ttk.Label(page, text="Uji dengan dokumen buatan", style="Section.TLabel").pack(anchor="w")
        ttk.Label(page, text=("Program membuat tiga dokumen pada lima sudut kamera simulasi. "
                              "Dokumen acuan dipakai untuk mengukur selisih piksel dan galat titik di bagian dalam."),
                  wraplength=730).pack(anchor="w", pady=(4, 12))
        controls = ttk.Frame(page)
        controls.pack(fill="x", pady=(0, 8))
        ttk.Label(controls, text="Pengulangan pengukuran waktu").pack(side="left", padx=(0, 6))
        self.repeats = tk.StringVar(value="3")
        ttk.Entry(controls, width=5, textvariable=self.repeats).pack(side="left", padx=(0, 10))
        self.synthetic_button = ttk.Button(controls, text="Jalankan eksperimen", style="Primary.TButton",
                                           command=self.process_synthetic)
        self.synthetic_button.pack(side="left", padx=(0, 6))
        self.synthetic_folder_button = ttk.Button(controls, text="Buka folder hasil", command=self.open_synthetic_folder)
        self.synthetic_folder_button.pack(side="left")

        headings = ("Sudut simulasi", "Metode", "Galat titik (px)", "Selisih piksel (MAE)", "Ubah citra (ms)")
        self.synthetic_table = ttk.Treeview(page, columns=headings, show="headings", height=10)
        for heading in headings:
            self.synthetic_table.heading(heading, text=heading)
            self.synthetic_table.column(heading, width=151, anchor="center")
        self.synthetic_table.pack(fill="x")
        ttk.Label(page, text="Folder hasil berisi grafik, contoh perbandingan, dan tabel lengkap.").pack(
            anchor="w", pady=(8, 0),
        )

    def choose_output(self):
        folder = filedialog.askdirectory(parent=self.root, title="Pilih folder penyimpanan")
        if folder:
            self.output = Path(folder)
            self.status_text.set(f"Folder penyimpanan · {self.output}")

    def choose_files(self):
        paths = filedialog.askopenfilenames(parent=self.root, title="Pilih satu atau beberapa foto", filetypes=[
            ("Foto JPG, JPEG, dan PNG", "*.jpg *.jpeg *.png *.JPG *.JPEG *.PNG"), ("Semua berkas", "*"),
        ])
        if paths:
            self.import_photos(paths)

    def choose_folder(self):
        folder = filedialog.askdirectory(parent=self.root, title="Pilih folder berisi foto")
        if folder:
            self.import_photos(folder=folder)

    def import_photos(self, paths=(), folder=None):
        known = set(self.photos)

        def work(progress):
            sources = list_photos(folder) if folder else [Path(path) for path in paths]
            added, found = [], []
            for index, source in enumerate(sources, 1):
                progress(index - 1, len(sources), f"Membaca {index}/{len(sources)} · {source.name}")
                try:
                    path = source.resolve()
                except (OSError, RuntimeError):
                    path = source.absolute()
                key = str(path)
                if key not in known:
                    try:
                        if source.suffix.lower() not in PHOTO_EXTENSIONS:
                            raise ValueError("Gunakan berkas JPG, JPEG, atau PNG.")
                        added.append((key, Photo(path, open_photo(path).size)))
                    except (ValueError, MemoryError) as error:
                        added.append((key, Photo(path, None, str(error) or "Memori tidak cukup untuk membuka foto.")))
                    known.add(key)
                found.append(key)
            if sources:
                progress(len(sources), len(sources), "Selesai membaca foto.")
            return added, found

        self.start_work("Membaca foto…", work, self.finish_import)

    def finish_import(self, payload):
        added, found = payload
        for key, photo in added:
            self.photos[key] = photo
            self.tree.insert("", "end", iid=key, values=(photo.path.name, photo.status))
        if found:
            first = next((key for key in found if self.photos[key].image_size is not None), found[0])
            self.tree.selection_set(first)
            self.tree.see(first)
            self.show_selection()
        failed = sum(bool(photo.import_error) for _key, photo in added)
        if not found:
            self.status_text.set("Folder tidak berisi foto JPG, JPEG, atau PNG.")
        elif not added:
            self.status_text.set("Foto yang dipilih sudah ada dalam daftar.")
        else:
            self.status_text.set(f"{len(added) - failed} foto ditambahkan · {failed} gagal dibuka.")

    def selected(self):
        selection = self.tree.selection()
        return self.photos.get(selection[0]) if selection else None

    def show_selection(self):
        photo = self.selected()
        self.active_photo = photo
        self.loading_form = True
        self.preset.set(photo.preset if photo else "")
        self.width.set(photo.width if photo else "")
        self.height.set(photo.height if photo else "")
        self.condition.set(photo.condition if photo else "")
        self.loading_form = False
        if not photo or not photo.result or not photo.result.folder:
            self.photo_tabs.select(self.prepare_tab)
        self.refresh_photo()

    def remove_photo(self):
        selection = self.tree.selection()
        if self.work is not None or not selection:
            return
        key = selection[0]
        replacement = self.tree.next(key) or self.tree.prev(key)
        self.tree.delete(key)
        del self.photos[key]
        if replacement:
            self.tree.selection_set(replacement)
            self.tree.see(replacement)
        self.show_selection()

    def refresh_photo(self):
        photo = self.active_photo
        self.photo_title.set(photo.path.name if photo else "Pilih foto dari daftar")
        if photo and photo.image_size:
            width, height = photo.image_size
            self.photo_title.set(f"{photo.path.name} · {width} × {height} px")
        hint = "Perbesar foto dengan tombol + atau roda tetikus. Geser dengan klik kanan dan seret."
        if photo:
            if photo.import_error:
                hint = photo.import_error
            elif photo.result and photo.result.error:
                hint = f"Pemrosesan gagal. {photo.result.error}"
            elif photo.confirmed and photo.job() is None:
                try:
                    output_size(photo.width, photo.height)
                except ValueError as error:
                    hint = str(error)
            elif photo.confirmed:
                hint = "Empat sudut dikonfirmasi. Anda dapat memproses foto ini."
            elif len(photo.points) < 4:
                hint = f"Klik titik {len(photo.points) + 1} · {CORNERS[len(photo.points)].lower()}. {hint}"
            else:
                hint = "Periksa keempat titik lalu pilih Konfirmasi sudut."
        self.photo_hint.set(hint)
        self.editor.set_points(photo.points if photo else (), bool(photo and photo.confirmed))
        self.show_metrics()
        self.update_previews()
        self.update_buttons()

    def add_point(self, point):
        photo = self.active_photo
        if self.work is None and photo and photo.image_size and len(photo.points) < 4:
            photo.points.append(point)
            photo.confirmed = False
            self.photo_changed()

    def edit_points(self, reset):
        photo = self.active_photo
        if self.work is None and photo and photo.points:
            if reset:
                photo.points.clear()
            else:
                photo.points.pop()
            photo.confirmed = False
            self.photo_changed()

    def confirm_points(self):
        photo = self.active_photo
        if self.work is not None or not photo or not photo.image_size:
            return
        try:
            validate_corners(photo.points, photo.image_size)
        except ValueError as error:
            self.photo_hint.set(str(error))
            return
        photo.confirmed = True
        self.photo_changed()

    def change_preset(self, _event):
        self.loading_form = True
        size = PRESETS[self.preset.get()]
        if size is not None:
            self.width.set(str(size[0]))
            self.height.set(str(size[1]))
        self.loading_form = False
        self.update_form()

    def update_form(self, *_args):
        photo = self.active_photo
        if self.loading_form or not photo:
            return
        photo.preset = self.preset.get()
        photo.width = self.width.get()
        photo.height = self.height.get()
        photo.condition = self.condition.get()
        self.photo_changed()

    def photo_changed(self):
        photo = self.active_photo
        photo.result = None
        self.tree.set(str(photo.path), "status", photo.status)
        self.refresh_photo()

    def update_buttons(self):
        photo = self.active_photo
        form = bool(self.work is None and photo and photo.image_size)
        custom = form and self.preset.get() == "Ukuran khusus"
        self.width_box.configure(state="normal" if custom else ("readonly" if form else "disabled"))
        self.height_box.configure(state="normal" if custom else ("readonly" if form else "disabled"))
        result = self.current_result()
        idle = self.work is None
        for widget, enabled in (
            (self.output_button, idle), (self.add_button, idle), (self.folder_button, idle),
            (self.remove_button, idle and photo is not None), (self.preset_box, form), (self.condition_box, form),
            (self.undo_button, form and bool(photo.points)), (self.reset_button, form and bool(photo.points)),
            (self.confirm_button, form and len(photo.points) == 4 and not photo.confirmed),
            (self.one_button, idle and photo is not None and photo.job() is not None),
            (self.batch_button, idle and any(photo.status == READY for photo in self.photos.values())),
            (self.export_button, self.last_batch is not None), (self.batch_folder_button, self.last_batch is not None),
            (self.matrix_button, result is not None), (self.photo_folder_button, result is not None),
            (self.synthetic_button, idle), (self.synthetic_folder_button, self.synthetic_results is not None),
        ):
            set_enabled(widget, enabled)

    def current_result(self):
        item = self.active_photo.result if self.active_photo else None
        return item if item and item.folder else None

    def update_previews(self):
        photo = self.active_photo
        item = self.current_result()
        compare = self.photo_tabs.select() == str(self.compare_tab)
        key = (photo.path if photo else None, compare, item.folder if compare and item else None)
        if key == self.preview_key:
            return
        self.preview_key = key
        if self.preview_work:
            self.preview_work[0].cancel()
            self.preview_work = None
        for preview in (self.editor, *self.comparisons):
            preview.set_image(None)
        if compare:
            widgets = self.comparisons
            paths = [item.folder / f"{name}.png" for name in ("asli", "afin", "homografi")] if item else []
            blank = "Proses foto untuk melihat perbandingan."
        else:
            widgets = (self.editor,)
            paths = [photo.path] if photo and photo.image_size else []
            blank = "Foto tidak dapat dibuka." if photo else "Pilih foto untuk menampilkan pratinjau."
        for widget in widgets:
            widget.set_image(None, "Memuat gambar…" if paths else blank)
        if paths:
            self.preview_work = (self.preview_workers.submit(self.read_previews, paths), widgets)

    @staticmethod
    def read_previews(paths):
        images = []
        for path in paths:
            try:
                images.append((open_photo(path), ""))
            except (ValueError, MemoryError):
                images.append((None, "Gambar tidak dapat dibuka. Periksa berkas gambar."))
        return images

    def show_metrics(self):
        self.metrics.delete(*self.metrics.get_children())
        item = self.current_result()
        if item:
            for method, row in item.methods.items():
                self.metrics.insert("", "end", values=(
                    method.capitalize(), f"{row['estimate_ms']:.2f}", f"{row['warp_ms']:.2f}",
                    f"{row['total_ms']:.2f}", f"{row['corner_rmse_px']:.4f}",
                ))

    def show_matrices(self):
        item = self.current_result()
        if not item:
            return
        window = tk.Toplevel(self.root)
        window.title("Matriks transformasi")
        window.transient(self.root)
        content = ttk.Frame(window, padding=14)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="Matriks 3 × 3 memetakan koordinat foto asli ke gambar hasil.", wraplength=490).pack(anchor="w")
        text = tk.Text(content, width=53, height=11, font="TkFixedFont", padx=10, pady=8)
        text.pack(fill="both", expand=True, pady=(8, 0))
        for name, row in item.methods.items():
            text.insert("end", f"{name.capitalize()}\n")
            text.insert("end", "\n".join("  ".join(f"{value: .8g}" for value in values) for values in row["matrix"]))
            text.insert("end", "\n\n")
        text.configure(state="disabled")

    def process_batch(self, all_ready):
        photo = self.active_photo
        if all_ready:
            selection = [entry for entry in self.photos.values() if entry.status == READY]
        else:
            selection = [photo] if photo else []
        jobs = [job for entry in selection if (job := entry.job()) is not None]
        if not jobs:
            return
        output = self.output

        def finish(result):
            self.last_batch = result
            failed = sum(bool(item.error) for item in result.items)
            self.status_text.set(f"Batch selesai · {len(result.items) - failed} berhasil · {failed} gagal.")
            if not all_ready and self.active_photo is photo and self.current_result():
                self.photo_tabs.select(self.compare_tab)
                self.update_previews()

        self.start_work("Menyiapkan pemrosesan foto…", lambda progress: run_photo_batch(jobs, output, progress), finish)

    def process_synthetic(self):
        try:
            repeats = int(self.repeats.get())
            if repeats < 1:
                raise ValueError
        except ValueError:
            messagebox.showerror("Isian belum benar", "Isi pengulangan dengan bilangan bulat minimal 1.", parent=self.root)
            return
        output = self.output

        def work(progress):
            from .experiment import run_experiment

            folder = new_run_folder(output, "sintetis")
            return folder / "results", run_experiment(folder, repeats, progress=progress)

        def finish(payload):
            self.synthetic_results, rows = payload
            self.synthetic_table.delete(*self.synthetic_table.get_children())
            for row in rows:
                self.synthetic_table.insert("", "end", values=(
                    f"{row['angle_deg']}°", row['method'].capitalize(), f"{row['interior_rmse_px']:.4f}",
                    f"{row['mae_gray']:.2f}", f"{row['warp_ms']:.2f}",
                ))
            self.status_text.set("Eksperimen sintetis selesai · 15 kasus, masing-masing dengan dua metode.")

        self.start_work("Menyiapkan eksperimen sintetis…", work, finish)

    def start_work(self, label, run, finish):
        if self.work is not None:
            return
        self.status_text.set(label)
        self.progress.configure(value=0, maximum=1)

        def enqueue(current, total, message, item=None):
            self.events.put((current, total, message, item))

        self.work = (self.workers.submit(run, enqueue), finish)
        self.update_buttons()

    def poll_workers(self):
        if self.work:
            future, finish = self.work
            finished = future.done()
            while True:
                try:
                    current, total, message, item = self.events.get_nowait()
                except Empty:
                    break
                self.progress.configure(value=current, maximum=max(total, 1))
                self.status_text.set(message)
                if item is not None:
                    key = str(item.job.path)
                    photo = self.photos[key]
                    photo.result = item
                    self.tree.set(key, "status", photo.status)
                    if self.active_photo is photo:
                        self.refresh_photo()
            if finished:
                self.work = None
                try:
                    finish(future.result())
                except Exception as error:
                    self.status_text.set("Proses gagal.")
                    messagebox.showerror("Proses gagal", str(error), parent=self.root)
                self.update_buttons()
        if self.preview_work and self.preview_work[0].done():
            future, widgets = self.preview_work
            self.preview_work = None
            for widget, (image, message) in zip(widgets, future.result()):
                widget.set_image(image, message)
        self.poll_id = self.root.after(40, self.poll_workers)

    def export_csv(self):
        if not self.last_batch:
            return
        target = filedialog.asksaveasfilename(parent=self.root, title="Ekspor ringkasan batch terakhir",
                                             initialfile=f"{self.last_batch.folder.name}.csv", defaultextension=".csv",
                                             filetypes=[("Berkas CSV", "*.csv")])
        if target:
            source = self.last_batch.folder / "ringkasan.csv"
            try:
                if Path(target).resolve() != source.resolve():
                    shutil.copyfile(source, target)
                self.status_text.set(f"Ringkasan disimpan · {target}")
            except OSError as error:
                messagebox.showerror("Ekspor gagal", str(error), parent=self.root)

    def open_photo_folder(self):
        item = self.current_result()
        if item:
            self.open_folder(item.folder)

    def open_batch_folder(self):
        if self.last_batch:
            self.open_folder(self.last_batch.folder)

    def open_synthetic_folder(self):
        if self.synthetic_results:
            self.open_folder(self.synthetic_results)

    def open_folder(self, path):
        try:
            if not path.is_dir():
                raise OSError("Folder hasil tidak ditemukan. Folder mungkin sudah dipindah.")
            if sys.platform == "win32":
                os.startfile(path)
            elif shutil.which("explorer.exe") and shutil.which("wslpath"):
                windows_path = subprocess.check_output(["wslpath", "-w", str(path)], text=True).strip()
                subprocess.Popen(["explorer.exe", windows_path])
            else:
                opener = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.Popen([opener, str(path)])
        except (OSError, subprocess.CalledProcessError) as error:
            messagebox.showerror("Folder tidak dapat dibuka", str(error), parent=self.root)

    def close(self):
        if self.work is not None:
            messagebox.showinfo("Pemrosesan berlangsung", "Tunggu sampai proses selesai sebelum menutup program.",
                                parent=self.root)
            return
        self.destroy()

    def destroy(self):
        self.root.after_cancel(self.poll_id)
        self.workers.shutdown(wait=False, cancel_futures=True)
        self.preview_workers.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()
