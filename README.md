# Affine and Homography

Proyek makalah mata kuliah Aljabar Linear dan Geometri, Institut Teknologi Bandung, dengan judul **Analisis Perbandingan Transformasi Afin dan Homografi dalam Koreksi Distorsi Perspektif Citra Dokumen**.

## Deskripsi

Proyek ini membandingkan transformasi afin dan homografi dalam memperbaiki distorsi perspektif pada foto dokumen. Kedua metode akan diterapkan pada citra dokumen dengan beberapa tingkat distorsi untuk mengetahui perbedaan hasil koreksinya.

## Tujuan

- Mengimplementasikan transformasi afin dan homografi pada citra dokumen.
- Membandingkan hasil koreksi kedua metode pada berbagai tingkat distorsi perspektif.
- Menganalisis kelebihan dan keterbatasan masing-masing metode.

## Struktur Repository

```text
affine-homography/
├── src/              # Kode program
├── images/           # Citra dokumen untuk pengujian
├── results/          # Hasil transformasi dan visualisasi
├── .gitignore
├── README.md
└── requirements.txt  # Daftar library Python
```

## Library yang Digunakan

- NumPy — perhitungan matriks.
- OpenCV — pemrosesan dan transformasi citra.
- Matplotlib — visualisasi hasil.

## Cara Menggunakan

1. Clone repository ini.

   ```bash
   git clone https://github.com/Justin273532/affine-homography.git
   cd affine-homography
   ```

2. Instal library yang diperlukan.

   ```bash
   python -m pip install -r requirements.txt
   ```

3. Masukkan citra dokumen yang ingin diuji ke folder `images/`.

4. Setelah program selesai diimplementasikan, jalankan program di folder `src/`. Hasil pengujian direncanakan disimpan di folder `results/`.

## Status

Proyek masih dalam tahap awal. Struktur repository dan daftar library sudah disiapkan, sedangkan implementasi algoritma, perintah menjalankan program, serta hasil eksperimen akan ditambahkan setelah tersedia.

## Penulis

**Justin William** — [Justin273532](https://github.com/Justin273532)
