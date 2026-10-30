#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
translate.py
Entry point CLI utama untuk Pipeline Translasi Novel (Official Publishing Quality).

Penggunaan:
    python translate.py --config configs/vita_wont_lose.yaml
    python translate.py --config configs/vita_wont_lose.yaml --build-only
    python translate.py --novel wolf_slave
"""

import os
import sys
import argparse
import time
import yaml
from concurrent.futures import ThreadPoolExecutor, as_completed

from core import NovelCache, TranslationEngine, NovelParser, EbookBuilder

def load_yaml_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def log(msg: str):
    ts = time.strftime("[%Y-%m-%d %H:%M:%S]")
    print(f"{ts} {msg}", flush=True)

def process_single_chapter(ch_data, parser, engine, cache, force=False):
    ch_id = ch_data["id"]
    raw_title = ch_data.get("raw_title", "")
    paras = ch_data.get("paragraphs", [])

    # Cek cache
    if not force:
        cached = cache.get_chapter(ch_id)
        if cached and cached.get("paragraphs"):
            p_len = len(cached["paragraphs"])
            if p_len >= int(len(paras) * 0.40) and p_len > 15:
                return ch_id, cached["title"], cached["paragraphs"], True

    if not paras:
        return ch_id, raw_title, [], True

    chunks = parser.chunk_paragraphs(paras)
    translated_paras = []
    failed = False

    for c_idx, chunk in enumerate(chunks, 1):
        out = engine.translate_chunk(chunk)
        if not out:
            failed = True
            break
        lines = parser.sanitize_translated_lines(out)
        translated_paras.extend(lines)
        time.sleep(0.2)

    # Validasi rasio kelengkapan
    min_expected = max(10, int(len(paras) * 0.40))
    if failed or len(translated_paras) < min_expected:
        log(f"[WARN]  Bab {ch_id} gagal atau terpotong ({len(translated_paras)}/{len(paras)} paragraf). Tidak disimpan ke cache.")
        return ch_id, raw_title, [], False

    # Dapatkan judul bahasa Indonesia jika belum ada
    id_title = raw_title
    if raw_title and not ch_data.get("is_notice"):
        # Terjemahkan judul jika bukan notice
        t_out = engine.translate_chunk([raw_title])
        if t_out:
            t_clean = parser.sanitize_translated_lines(t_out)
            if t_clean:
                id_title = t_clean[0].replace('"', '').replace('“', '').replace('”', '').strip()

    cache.set_chapter(ch_id, id_title, raw_title, translated_paras)
    log(f"[DONE]  Bab {ch_id} -> '{id_title}' ({len(translated_paras)} paragraf disimpan)")
    return ch_id, id_title, translated_paras, False

def main():
    parser = argparse.ArgumentParser(description="Pipeline Translasi Novel Master")
    parser.add_argument("--config", "-c", type=str, help="Path ke berkas konfigurasi YAML novel")
    parser.add_argument("--novel", "-n", type=str, help="Nama slug novel (mencari di configs/<slug>.yaml)")
    parser.add_argument("--build-only", action="store_true", help="Hanya merakit EPUB/TXT dari cache tanpa memanggil AI")
    parser.add_argument("--workers", "-w", type=int, default=4, help="Jumlah thread paralel (default: 4)")
    parser.add_argument("--force", action="store_true", help="Paksa terjemahkan ulang bab yang sudah ada di cache")
    parser.add_argument("--limit", type=int, default=0, help="Batasi jumlah bab yang diproses (0 = semua)")

    args = parser.parse_args()

    # Tentukan path config
    config_path = args.config
    if not config_path and args.novel:
        config_path = os.path.join(os.path.dirname(__file__), "configs", f"{args.novel}.yaml")

    if not config_path or not os.path.exists(config_path):
        print(f"Error: Berkas konfigurasi tidak ditemukan: {config_path}")
        print("Gunakan: python translate.py --novel <nama_novel> atau --config configs/<nama_novel>.yaml")
        sys.exit(1)

    cfg = load_yaml_config(config_path)
    novel_slug = cfg.get("slug", "novel")
    log(f"=== Memulai Pipeline Translasi: {cfg.get('title', novel_slug)} ===")

    # Inisialisasi komponen
    db_path = cfg.get("cache_db")
    if not db_path:
        db_path = f"/home/priz/Documents/list_novel/{novel_slug}/cache.db"
    
    cache = NovelCache(db_path)
    engine = TranslationEngine(cfg)
    novel_parser = NovelParser(chunk_size=cfg.get("chunk_size", 35))
    builder = EbookBuilder(cfg)

    # 1. Muat naskah sumber
    source_type = cfg.get("source_type", "epub")
    source_path = cfg.get("source_path", "")

    log(f"Memuat naskah sumber ({source_type}): {source_path}")
    if source_type == "epub":
        raw_chapters = novel_parser.load_from_epub(source_path)
    elif source_type == "txt_dir":
        raw_chapters = novel_parser.load_from_txt_dir(source_path, cfg.get("chapter_titles"))
    else:
        raise ValueError(f"Tipe sumber tidak dikenal: {source_type}")

    total_chapters = len(raw_chapters)
    log(f"Total bab terdeteksi: {total_chapters}")

    if args.limit > 0:
        raw_chapters = raw_chapters[:args.limit]
        log(f"Dibatasi ke {len(raw_chapters)} bab.")

    # 2. Proses Terjemahan (jika bukan build-only)
    if not args.build_only:
        log(f"Menjalankan penerjemahan dengan {args.workers} worker paralel...")
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = [
                executor.submit(process_single_chapter, ch, novel_parser, engine, cache, args.force)
                for ch in raw_chapters
            ]
            for f in as_completed(futures):
                try:
                    f.result()
                except Exception as e:
                    log(f"[ERROR] Exception pada thread: {e}")

    # 3. Kumpulkan data bab dari cache untuk assembling
    log("Mengumpulkan data bab terjemahan dari database cache...")
    compiled_chapters = []
    missing_count = 0

    for ch in raw_chapters:
        ch_id = ch["id"]
        cached = cache.get_chapter(ch_id)
        if cached and cached.get("paragraphs"):
            compiled_chapters.append(cached)
        else:
            missing_count += 1

    log(f"Bab siap dirakit: {len(compiled_chapters)} / {total_chapters} (Belum selesai: {missing_count})")

    if not compiled_chapters:
        log("[ERROR] Tidak ada bab yang berhasil diterjemahkan. EPUB tidak dirakit.")
        return

    # 4. Rakit EPUB dan TXT
    out_epub = cfg.get("out_epub", f"/home/priz/Documents/list_novel/{novel_slug}/indo/{novel_slug}_ID.epub")
    out_txt = cfg.get("out_txt", f"/home/priz/Documents/list_novel/{novel_slug}/indo/{novel_slug}_ID.txt")

    log(f"Merakit EPUB -> {out_epub}")
    builder.build_epub(compiled_chapters, out_epub)

    log(f"Merakit TXT -> {out_txt}")
    builder.build_txt(compiled_chapters, out_txt)

    # Mirror copy untuk Telegram MEDIA
    mirror_epub = f"/home/priz/{os.path.basename(out_epub)}"
    try:
        import shutil
        shutil.copyfile(out_epub, mirror_epub)
        log(f"Mirror salinan cepat dibuat di: {mirror_epub}")
    except Exception:
        pass

    log(f"=== Sukses! Selesai merakit {len(compiled_chapters)} bab. ===")

if __name__ == "__main__":
    main()
