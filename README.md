# Pipeline Translasi Novel Master (High-Fidelity Indonesian)

Engine penerjemahan web novel & light novel profesional (Korea/Jepang/English) ke Bahasa Indonesia sastra resmi standar penerbitan.

## Arsitektur Proyek
```text
TL_script_novel/
├── core/
│   ├── cache.py       # Manajemen SQLite cache inline per novel (cache.db)
│   ├── engine.py      # Klien AI (Gemini 3.8 Flash High via 9router + Cloudflare Llama 3.3 70B Fallback)
│   ├── parser.py      # Parser naskah (.epub dan folder .txt), pembersih HTML & regex dialog
│   └── builder.py     # Assembler EPUB 3 & TXT berstandar publikasi resmi
├── configs/           # Konfigurasi parameter & prompt per novel
│   ├── vita_wont_lose.yaml
│   ├── wolf_slave.yaml
│   └── hero_regressed.yaml
├── translate.py       # CLI Entrypoint tunggal
└── README.md
```

## Penggunaan (CLI)

### 1. Menjalankan Penerjemahan Novel
```bash
# Menggunakan nama konfigurasi novel
python translate.py --novel vita_wont_lose

# Atau tentukan berkas YAML langsung
python translate.py --config configs/vita_wont_lose.yaml
```

### 2. Opsi Perintah Tambahan
* `--build-only` : Hanya merakit EPUB 3 dan TXT dari cache SQLite tanpa memanggil API AI.
* `--workers 4` : Menentukan jumlah thread penerjemahan paralel (default: 4).
* `--limit 10` : Batasi pemrosesan hanya untuk N bab awal (untuk pengetesan).
* `--force` : Terjemahkan ulang bab meskipun sudah tersimpan di cache.

## Fitur Unggulan
1. **Cache Inline SQLite (`cache.db`)**: Seluruh progres terjemahan tersimpan aman di folder novel masing-masing (`~/Documents/list_novel/<novel>/cache.db`), kebal tumpang-tindih antar novel.
2. **Anti-Drop & Atomic Chapter**: Bab hanya disimpan ke database jika 100% potongan teks sukses tanpa pemotongan.
3. **Dual-Mode Prompting**: Beralih otomatis antara *Standard Literary Localizer* dan *Adult Romance Fiction Localizer* untuk memintas filter sensor false-positive.
4. **Sanitasi Tipografi**: 100% bebas kode HTML bocor (`&#160;`, `&nbsp;`), bebas artefak karakter asing, dan pemisahan dialog per baris.
