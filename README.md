# Comparative Analysis of Affine Transformations and Homographies in Correcting Perspective Distortion in Document Images

Aplikasi web lokal untuk membandingkan transformasi **afin** dan **homografi** dalam koreksi perspektif foto dokumen. Makalah Aljabar Linier dan Geometri.

## Menjalankan aplikasi

Gunakan Python 3.10 atau lebih baru. Aplikasi memproses gambar dan menyimpan hasil secara lokal di komputer pengguna pada `http://127.0.0.1:5000`.

### Linux, macOS, atau WSL

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

### Windows

```
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

## Mulai menggunakan

1. Pilih **Koreksi foto** di beranda dan unggah JPG, JPEG, atau PNG.
2. Tandai keempat sudut mulai dari kiri atas, lalu kanan atas, kanan bawah, dan kiri bawah. Pilih ukuran keluaran dan proses foto.
3. Buka **Hasil eksperimen** untuk membandingkan hasil afin dan homografi atau mengunduh berkas.

Pilih **Uji simulasi**, lalu **Jalankan simulasi** untuk menguji kedua metode dengan dokumen sintetis.

## Fitur Aplikasi Web

### 1. Beranda

Beranda memakai hasil sintetis terbaru yang tersedia sebagai contoh. Pilih sudut simulasi untuk membandingkan foto awal, hasil afin, dan hasil homografi, lalu klik gambar untuk memperbesar.

### 2. Pengelolaan Foto Dokumen
- **Drag and drop** banyak gambar sekaligus atau gunakan pemilih berkas dengan *multiple selection* (JPG, JPEG, PNG hingga 25 MB per berkas).
- Pratinjau thumbnail, resolusi piksel asli, label kondisi, serta status tiap foto.
- Tambah atau hapus foto tanpa memulai ulang server.
- Orientasi EXIF diterapkan otomatis saat impor sehingga koordinat pada kanvas browser selalu cocok persis dengan resolusi pemrosesan backend.

### 3. Seleksi Empat Sudut (HTML5 Canvas)
- Klik untuk meletakkan 4 sudut searah jarum jam (**1 Kiri atas → 2 Kanan atas → 3 Kanan bawah → 4 Kiri bawah**) dan **seret** penanda lingkaran untuk penyelarasan presisi.
- Menampilkan garis penghubung poligon, nomor titik, loupe pembesar optik di sudut kanvas, serta pembacaan koordinat piksel asli `(x, y)` secara langsung.
- Mendukung **zoom** (`+`, `−`, `Pas`, `100%`, roda tetikus ke arah kursor), **pan** (mode Geser, `Spasi + seret`, atau klik kanan + seret), **Undo** (`Ctrl+Z`), dan **Reset**.
- Titik sudut, preset ukuran, dan label kondisi disimpan secara independen untuk setiap foto.

### 4. Eksperimen Foto Nyata & Sintetis
- **Preset ukuran keluaran**: **A4 Potret** (`600 × 849 px`), **A4 Lanskap** (`849 × 600 px`), dan **Ukuran Khusus** (`2–10.000 px` per sisi, maksimal `12 juta piksel`).
- **Label kondisi distorsi** bebas atau dari pilihan cepat (*Sejajar*, *Distorsi ringan*, *Distorsi sedang*, *Distorsi berat*).
- Pemrosesan **satu foto terpilih** atau **banyak foto sekaligus (batch)** di latar belakang dengan indikator kemajuan dan status per foto.
- **Eksperimen sintetis** menguji surat, faktur, dan grid tanpa catatan kaki demonstrasi. Lima sudut kamera yang disimulasikan (`0°`, `15°`, `30°`, `45°`, `60°`) menghasilkan total 15 kasus. Jumlah pengulangan pengukuran waktu dapat diatur dari 1 hingga 20.

### 5. Hasil, Matriks, Grafik, dan Ekspor
- Perbandingan berdampingan **Citra Asli**, **Hasil Afin**, dan **Hasil Homografi** (ditambah **Citra Referensi** pada eksperimen sintetis) dengan zoom tersinkronisasi, pan, dan **mode layar penuh (fullscreen lightbox)**.
- Menampilkan **matriks transformasi 3 × 3** beserta metrik komputasi (`Estimasi ms`, `Warping ms`, `Total ms`) dan metrik galat.
- **Residual sudut** mengukur RMSE pada empat titik yang dipakai untuk menghitung transformasi.
- **Galat geometris independen** diukur pada 81 titik interior dalam grid 9 × 9 pada simulasi. MAE dan PSNR memakai citra referensi sintetis.
- Grafik perbandingan interaktif berbasis Canvas (tanpa pustaka eksternal) untuk galat geometris, MAE, PSNR, residual fitting, dan waktu komputasi.
- Ekspor **gambar PNG**, **CSV** (`ringkasan.csv`, `summary.csv`, `metrics.csv`), **konfigurasi JSON** (`transforms.json`, `info_batch.json`, `experiment_info.json`), dan **paket ZIP lengkap**.

## Lokasi data

- `images/synthetic/` berisi gambar referensi dan foto terdistorsi untuk simulasi awal. Citra koreksi, grafik, dan metrik simulasi awal berada langsung di `results/`. Keduanya dipakai oleh entri **Simulasi awal**.
- `results/runs/` menyimpan hasil foto dan simulasi yang dijalankan pengguna. Setiap pemrosesan membuat folder baru.
- `results/web_uploads/` menyimpan unggahan dan data foto pada ruang kerja web.

## Pengujian dan validasi opsional

Jalankan seluruh pengujian otomatis:

```bash
python main.py --test
```

Untuk validasi silang opsional terhadap OpenCV pada simulasi (algoritma inti tetap memakai NumPy):

```bash
python -m pip install -r requirements-opencv.txt
```

## Struktur Repositori

```text
app.py                  # Server web Flask lokal (entri utama: python app.py)
main.py                 # GUI Tkinter dan perintah pengujian
templates/
  index.html            # Antarmuka web satu halaman berbahasa Indonesia
static/
  styles.css            # Sistem desain Lembar Ukur Optik
  canvas.js             # Kanvas HTML5 seleksi 4 sudut, zoom, pan, loupe, undo/reset
  charts.js             # Grafik perbandingan interaktif berbasis Canvas
  app.js                # Pengendali alur eksperimen, polling progress, dan lightbox
src/
  web_state.py          # Pengelolaan foto, antrean latar belakang, hasil & ekspor web
  transforms.py         # Estimasi afin (least squares) & homografi (normalized DLT + SVD)
  warp.py               # Inverse mapping & interpolasi bilinear (NumPy murni)
  photos.py             # Validasi foto/sudut, koreksi batch, dan penyimpanan terpisah
  experiment.py         # Simulasi kamera lubang jarum sintetis, metrik, dan grafik
  main.py               # CLI argumen lama untuk reproduksibilitas
  select_corners.py     # Pemilih sudut Matplotlib lama
  gui.py, preview.py    # GUI Tkinter lama
tests/                  # Pengujian unit algoritma, foto, API web, dan GUI
images/synthetic/       # Gambar simulasi awal
results/                # Simulasi awal dan penyimpanan hasil lokal
```