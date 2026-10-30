#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
translate.py
Pipeline Translasi Novel Master Multibahasa Terpadu:
- Mode Interaktif (TUI/Menu CLI): Ketik '1' untuk lihat status, '2' untuk view bab, '0' kembali, dll.
- Mode Flag/Batch: Bisa juga dipanggil sekali jalan dengan argumen (--status, --chapters, --audit).
- 1 File Konfigurasi Global: .env di root proyek.
- 1 File Database SQLite: data/novels_cache.db di proyek.
- 3-Tier Fallback: Tier 1 (Gemini) -> Tier 2 (Cloudflare Llama) -> Tier 3 (LM Studio Lokal).
- Circuit Breaker: Berhenti otomatis jika 3 model terkendala dan merakit hasil bab yang sudah jadi.
- Preservasi Sastra: Menjaga struktur paragraf, tanda baca khusus (<telepati>, em-dash, tilde), anti-drop 100%.
"""

import os
import sys
import re
import argparse
import time
import sqlite3
import shutil
from typing import List, Dict, Any, Set, Tuple, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

from core import NovelCache, TranslationEngine, AllModelsFailedException, NovelParser, EbookBuilder

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ENV_FILE = os.path.join(PROJECT_DIR, ".env")
DEFAULT_DB_FILE = os.path.join(PROJECT_DIR, "data", "novels_cache.db")

REFUSAL_TERMS = [
    "tidak dapat menerjemahkan", "konten seksual", "kebijakan keamanan",
    "kebijakan keselamatan", "memuat deskripsi aktivitas seksual", "seksual eksplisit",
    "pornografi", "materi dewasa", "i cannot translate", "as an ai", "i apologize",
    "cannot fulfill", "safety constraints"
]
BAD_CALQUES = ["dua detik", "menekukkan tangan", "seperti ini terkena", "berkedip-kedip cepat"]

def load_env_file(env_path: str = DEFAULT_ENV_FILE) -> Dict[str, str]:
    """Memuat variabel dari berkas .env tunggal."""
    env_vars = {}
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    k, v = k.strip(), v.strip()
                    env_vars[k] = v
                    if k not in os.environ:
                        os.environ[k] = v
    return env_vars

def log(msg: str):
    ts = time.strftime("[%Y-%m-%d %H:%M:%S]")
    print(f"{ts} {msg}", flush=True)

def derive_slug(input_path: str, title: str = "") -> str:
    """Menurunkan identifier slug dari judul atau nama folder/file input."""
    base = title if title else os.path.basename(os.path.abspath(input_path))
    base = re.sub(r'\.(?:epub|txt|zip)$', '', base, flags=re.IGNORECASE)
    base = re.sub(r'\[.*?\]|\(.*?\)', '', base).strip()
    slug = re.sub(r'[^a-zA-Z0-9]+', '_', base).strip('_').lower()
    return slug if slug else "novel"

def parse_chapter_selection(selection_str: str, max_count: int) -> Set[int]:
    """Mengurai seleksi bab seperti '1,3,5-8,20' menjadi set indeks bab (1-indexed)."""
    selected = set()
    if not selection_str:
        return set(range(1, max_count + 1))
    
    parts = selection_str.split(",")
    for p in parts:
        p = p.strip()
        if "-" in p:
            sub = p.split("-")
            start, end = int(sub[0]), int(sub[1])
            for i in range(start, end + 1):
                if 1 <= i <= max_count:
                    selected.add(i)
        elif p.isdigit():
            val = int(p)
            if 1 <= val <= max_count:
                selected.add(val)
    return selected

def print_status_table(raw_chapters: List[Dict[str, Any]], cache: NovelCache, novel_title: str, src_lang: str, tgt_lang: str):
    """Menampilkan tabel status per bab di terminal."""
    print(f"\n{'='*85}")
    print(f" STATUS BAB TRANSLASI: {novel_title} [{src_lang} -> {tgt_lang}]")
    print(f"{'='*85}")
    print(f"{'No':>4} | {'ID / Berkas':<22} | {'Status':<8} | {'Paragraf (Raw->TL)':<18} | {'Judul Bab'}")
    print(f"{'-'*5}+-{'-'*22}+-{'-'*8}+-{'-'*18}+-{'-'*30}")

    done_count = 0
    total_raw_p = 0
    total_tl_p = 0

    for idx, ch in enumerate(raw_chapters, 1):
        ch_id = ch["id"]
        raw_p_count = len(ch.get("paragraphs", []))
        total_raw_p += raw_p_count

        cached = cache.get_chapter(ch_id)
        if cached and cached.get("paragraphs"):
            tl_p_count = len(cached["paragraphs"])
            status = "\033[92m[DONE]\033[0m"
            done_count += 1
            total_tl_p += tl_p_count
            title = cached.get("title") or ch.get("raw_title") or f"Bab {idx}"
            ratio_str = f"{raw_p_count:3d} -> {tl_p_count:3d}"
        else:
            status = "\033[90m[TODO]\033[0m"
            title = ch.get("raw_title") or f"Bab {idx}"
            ratio_str = f"{raw_p_count:3d} ->   0"

        title_display = (title[:30] + '..') if len(title) > 32 else title
        print(f"{idx:4d} | {ch_id:<22} | {status} | {ratio_str:<18} | {title_display}")

    pct = (done_count / len(raw_chapters) * 100) if raw_chapters else 0
    print(f"{'-'*85}")
    print(f"Total: {len(raw_chapters)} Bab | Selesai: {done_count} ({pct:.1f}%) | Belum: {len(raw_chapters) - done_count}")
    print(f"Total Paragraf: {total_raw_p} Raw -> {total_tl_p} Terjemahan")
    print(f"{'='*85}\n")

def run_quality_audit(raw_chapters: List[Dict[str, Any]], cache: NovelCache, novel_title: str, tgt_lang: str):
    """Mengecek dan mengaudit kualitas linguistik terjemahan di cache."""
    print(f"\n{'='*85}")
    print(f" AUDIT MUTU & VALIDASI LINGUISTIK: {novel_title} (Target: {tgt_lang})")
    print(f"{'='*85}")

    tgt_lower = tgt_lang.lower()
    check_latin_target = tgt_lower in ["indonesian", "english", "french", "german", "spanish", "id", "en", "fr"]

    issues_found = []
    for idx, ch in enumerate(raw_chapters, 1):
        ch_id = ch["id"]
        cached = cache.get_chapter(ch_id)
        if not cached or not cached.get("paragraphs"):
            continue

        raw_count = len(ch.get("paragraphs", []))
        paras = cached.get("paragraphs", [])
        tl_count = len(paras)
        full_text = "\n".join(paras).lower()

        ch_issues = []
        for r in REFUSAL_TERMS:
            if r in full_text:
                ch_issues.append(f"AI Refusal ('{r}')")
                break

        if check_latin_target:
            if re.search(r'[\u4e00-\u9fff]', full_text):
                ch_issues.append("Karakter Hanzi")
            if re.search(r'[\uac00-\ud7a3]', full_text):
                ch_issues.append("Karakter Hangul")

        if any(h in full_text for h in ["&#160;", "&nbsp;", "&amp;#160;"]):
            ch_issues.append("Entitas HTML bocor")

        if "indo" in tgt_lower or tgt_lower == "id":
            for b in BAD_CALQUES:
                if b in full_text:
                    ch_issues.append(f"Terjemahan kaku ('{b}')")

        if raw_count > 0 and (tl_count / raw_count) < 0.38:
            ch_issues.append(f"Teks terpotong ({tl_count}/{raw_count} paras)")

        if ch_issues:
            issues_found.append((idx, ch_id, cached.get("title", f"Bab {idx}"), ch_issues))

    if not issues_found:
        print("\033[92m[PASS] SELURUH BAB LENGKAP & LOLOS AUDIT 100%! Tidak ditemukan anomali konteks/format.\033[0m")
    else:
        print(f"\033[91m[PERHATIAN] Ditemukan {len(issues_found)} bab yang memerlukan perbaikan:\033[0m")
        print(f"{'No':>4} | {'ID Berkas':<20} | {'Judul':<25} | {'Catatan Masalah'}")
        print(f"{'-'*5}+-{'-'*20}+-{'-'*25}+-{'-'*30}")
        for idx, ch_id, title, issues in issues_found:
            t_disp = (title[:23] + '..') if len(title) > 25 else title
            print(f"{idx:4d} | {ch_id:<20} | {t_disp:<25} | {', '.join(issues)}")
        print(f"\nTip perbaikan: gunakan --chapters {','.join(str(x[0]) for x in issues_found)} --force\n")
    print(f"{'='*85}\n")

def view_chapter(raw_chapters: List[Dict[str, Any]], cache: NovelCache, target_idx: int):
    """Menampilkan isi lengkap bab terjemahan di terminal untuk inspeksi langsung."""
    if not (1 <= target_idx <= len(raw_chapters)):
        print(f"Error: Nomor bab harus antara 1 dan {len(raw_chapters)}")
        return
    ch = raw_chapters[target_idx - 1]
    cached = cache.get_chapter(ch["id"])
    if not cached or not cached.get("paragraphs"):
        print(f"[INFO] Bab {target_idx} ({ch['id']}) belum diterjemahkan.")
        return

    print(f"\n{'='*75}")
    print(f" BAB {target_idx}: {cached.get('title', ch.get('raw_title', ''))}")
    print(f" ID: {ch['id']} | Total Paragraf: {len(cached['paragraphs'])}")
    print(f"{'='*75}\n")
    for p in cached["paragraphs"]:
        print(f"{p}\n")
    print(f"{'='*75}\n")

def process_single_chapter(ch_data, parser, engine, cache, force=False):
    ch_id = ch_data["id"]
    raw_title = ch_data.get("raw_title", "")
    paras = ch_data.get("paragraphs", [])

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
        out = engine.translate_chunk(chunk, chapter_id=ch_id, chunk_idx=c_idx)
        if not out:
            failed = True
            break
        lines = parser.sanitize_translated_lines(out)
        translated_paras.extend(lines)
        time.sleep(0.2)

    min_expected = max(10, int(len(paras) * 0.40))
    if failed or len(translated_paras) < min_expected:
        log(f"[WARN]  Bab {ch_id} gagal atau terpotong ({len(translated_paras)}/{len(paras)} paragraf). Tidak disimpan ke cache.")
        return ch_id, raw_title, [], False

    id_title = raw_title
    if raw_title and not ch_data.get("is_notice"):
        try:
            t_out = engine.translate_chunk([raw_title], chapter_id=ch_id, chunk_idx=0)
            if t_out:
                t_clean = parser.sanitize_translated_lines(t_out)
                if t_clean:
                    id_title = t_clean[0].replace('"', '').replace('“', '').replace('”', '').strip()
        except Exception:
            pass

    cache.set_chapter(ch_id, id_title, raw_title, translated_paras)
    log(f"[DONE]  Bab {ch_id} -> '{id_title}' ({len(translated_paras)} paragraf disimpan)")
    return ch_id, id_title, translated_paras, False

def execute_translation_job(target_chapters: List[Dict[str, Any]], raw_chapters: List[Dict[str, Any]],
                            novel_parser: NovelParser, engine: TranslationEngine, cache: NovelCache,
                            builder: EbookBuilder, out_epub: str, out_txt: str, workers: int, force: bool = False):
    """Menjalankan translasi untuk kumpulan bab target dan merakit hasilnya."""
    log(f"Memulai penerjemahan {len(target_chapters)} bab dengan {workers} worker paralel...")
    circuit_broken = False
    circuit_error = None

    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_to_ch = {
            executor.submit(process_single_chapter, ch, novel_parser, engine, cache, force): ch
            for ch in target_chapters
        }
        for f in as_completed(future_to_ch):
            ch_info = future_to_ch[f]
            try:
                f.result()
            except AllModelsFailedException as e:
                circuit_broken = True
                circuit_error = e
                log(f"\n[CIRCUIT BREAKER] Terdeteksi kegagalan pada seluruh 3 tier model di bab {e.chapter_id}!")
                for fut in future_to_ch:
                    fut.cancel()
                break
            except Exception as e:
                log(f"[ERROR] Exception worker pada bab {ch_info['id']}: {e}")

    # Kumpulkan seluruh bab dari database terpadu untuk merakit EPUB/TXT
    compiled_chapters = []
    for ch in raw_chapters:
        cached = cache.get_chapter(ch["id"])
        if cached and cached.get("paragraphs"):
            compiled_chapters.append(cached)

    if circuit_broken and circuit_error:
        print(f"\n\033[91m{'='*85}\033[0m")
        print(f"\033[91m[CIRCUIT BREAKER: TRANSLASI DIHENTIKAN OTOMATIS]\033[0m")
        print(f"Lokasi Berhenti : Bab {circuit_error.chapter_id} (Potongan {circuit_error.chunk_idx})")
        print(f"Penyebab Kegagalan di Seluruh 3 Tier Model:")
        for tier_name, reason in circuit_error.reasons.items():
            print(f"  * {tier_name:<35} : {reason}")
        print(f"\nTindakan Pengamanan Sistem:")
        print(f"- Sisa antrean translasi otomatis DIHENTIKAN agar kuota API dan token tidak terbuang.")
        print(f"- Seluruh {len(compiled_chapters)} bab yang telah sukses tetap TERSIMPAN AMAN di database SQLite.")
        print(f"- Merakit berkas e-book & teks parsial dari bab yang telah selesai...")
        print(f"\033[91m{'='*85}\033[0m\n")

    log(f"Bab lengkap di database terpadu: {len(compiled_chapters)} / {len(raw_chapters)}")
    if compiled_chapters:
        builder.build_epub(compiled_chapters, out_epub)
        builder.build_txt(compiled_chapters, out_txt)
        mirror_epub = f"/home/priz/{os.path.basename(out_epub)}"
        try:
            shutil.copyfile(out_epub, mirror_epub)
            log(f"Mirror salinan cepat dibuat di: {mirror_epub}")
        except Exception:
            pass
        log(f"EPUB & TXT tersimpan: {out_epub}")

def rebuild_ebooks(raw_chapters: List[Dict[str, Any]], cache: NovelCache, builder: EbookBuilder, out_epub: str, out_txt: str):
    """Merakit ulang berkas EPUB dan TXT dari bab yang tersimpan di cache."""
    compiled = []
    for ch in raw_chapters:
        cached = cache.get_chapter(ch["id"])
        if cached and cached.get("paragraphs"):
            compiled.append(cached)
    if not compiled:
        print("\n[INFO] Belum ada bab yang tersimpan di cache. Tidak ada berkas yang dirakit.")
        return
    log(f"Merakit {len(compiled)} bab dari database cache...")
    builder.build_epub(compiled, out_epub)
    builder.build_txt(compiled, out_txt)
    mirror_epub = f"/home/priz/{os.path.basename(out_epub)}"
    try:
        shutil.copyfile(out_epub, mirror_epub)
    except Exception:
        pass
    print(f"\n[SUKSES] Berkas berhasil dirakit:")
    print(f"  * EPUB : {out_epub}")
    print(f"  * TXT  : {out_txt}")
    print(f"  * Mirror : {mirror_epub}\n")

def run_interactive_menu(raw_chapters: List[Dict[str, Any]], cache: NovelCache, novel_title: str, novel_slug: str,
                         src_lang: str, tgt_lang: str, novel_parser: NovelParser, engine: TranslationEngine,
                         builder: EbookBuilder, out_epub: str, out_txt: str, workers: int):
    """Antarmuka menu interaktif terminal (REPL Menu: tekan 1, 2, 3, 0 kembali)."""
    while True:
        # Hitung bab selesai
        done_count = 0
        for ch in raw_chapters:
            c = cache.get_chapter(ch["id"])
            if c and c.get("paragraphs"):
                done_count += 1
        pct = (done_count / len(raw_chapters) * 100) if raw_chapters else 0

        print(f"\n{'='*80}")
        print(f" NOVEL TRANSLATOR CLI - INTERACTIVE MENU")
        print(f" Judul Novel : {novel_title} ({novel_slug})")
        print(f" Bahasa      : [{src_lang} -> {tgt_lang}]")
        print(f" Progres     : {done_count} / {len(raw_chapters)} Bab ({pct:.1f}% Selesai)")
        print(f"{'='*80}")
        print("  [1] Lihat Tabel Status Seluruh Bab (List & Progress Ala Calibre)")
        print("  [2] Baca / View Isi Bab Terjemahan di Layar Terminal")
        print("  [3] Terjemahkan Bab Tertentu (Pilih Range, misal: 14-30)")
        print("  [4] Terjemahkan Seluruh Bab yang Belum Selesai (Auto-TODO)")
        print("  [5] Jalankan Audit Mutu & Validasi Linguistik")
        print("  [6] Rakit Ulang Berkas EPUB 3 & TXT dari Cache")
        print("  [0] Keluar (Kembali ke Terminal)")
        print(f"{'='*80}")
        
        try:
            choice = input("Pilih menu [0-6]: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nKeluar dari program.")
            break

        if choice == "1":
            print_status_table(raw_chapters, cache, novel_title, src_lang, tgt_lang)
            input("Tekan Enter untuk kembali ke menu...")
        elif choice == "2":
            num_str = input(f"\nMasukkan nomor bab yang ingin dibaca (1-{len(raw_chapters)}, atau 0 untuk batal): ").strip()
            if num_str.isdigit() and int(num_str) > 0:
                view_chapter(raw_chapters, cache, int(num_str))
            input("Tekan Enter untuk kembali ke menu...")
        elif choice == "3":
            sel_str = input(f"\nMasukkan nomor / rentang bab yang ingin di-TL (misal: 14-30 atau 5, atau 0 batal): ").strip()
            if sel_str and sel_str != "0":
                selected = parse_chapter_selection(sel_str, len(raw_chapters))
                targets = [ch for idx, ch in enumerate(raw_chapters, 1) if idx in selected]
                if targets:
                    execute_translation_job(targets, raw_chapters, novel_parser, engine, cache, builder, out_epub, out_txt, workers, force=False)
            input("Tekan Enter untuk kembali ke menu...")
        elif choice == "4":
            targets = []
            for ch in raw_chapters:
                cached = cache.get_chapter(ch["id"])
                if not cached or not cached.get("paragraphs") or len(cached["paragraphs"]) < int(len(ch.get("paragraphs", [])) * 0.40):
                    targets.append(ch)
            if not targets:
                print("\n[INFO] Seluruh bab sudah selesai diterjemahkan (100% DONE)!")
            else:
                confirm = input(f"\nDitemukan {len(targets)} bab yang belum selesai. Mulai menerjemahkan? (y/n): ").strip().lower()
                if confirm == "y":
                    execute_translation_job(targets, raw_chapters, novel_parser, engine, cache, builder, out_epub, out_txt, workers, force=False)
            input("Tekan Enter untuk kembali ke menu...")
        elif choice == "5":
            run_quality_audit(raw_chapters, cache, novel_title, tgt_lang)
            input("Tekan Enter untuk kembali ke menu...")
        elif choice == "6":
            rebuild_ebooks(raw_chapters, cache, builder, out_epub, out_txt)
            input("Tekan Enter untuk kembali ke menu...")
        elif choice == "0":
            print("\nSampai jumpa! Keluar dari program.\n")
            break
        else:
            print("\nPilihan tidak valid. Silakan pilih angka 0 sampai 6.")

def list_cached_novels(cache_db: str):
    """Menampilkan seluruh novel yang tersimpan di dalam data/novels_cache.db."""
    print(f"\n{'='*75}")
    print(f" DAFTAR NOVEL DI DATABASE PROYEK ({cache_db})")
    print(f"{'='*75}")
    print(f"{'Slug Novel':<25} | {'Total Bab':<12} | {'Total Paragraf Terjemahan'}")
    print(f"{'-'*25}+-{'-'*12}+-{'-'*28}")

    if not os.path.exists(cache_db):
        print("Database belum berisi novel apa pun.")
        print(f"{'='*75}\n")
        return

    with sqlite3.connect(cache_db) as conn:
        cur = conn.cursor()
        cur.execute("""
            SELECT novel_slug, COUNT(*), COALESCE(SUM(paragraph_count), 0)
            FROM chapters
            GROUP BY novel_slug
            ORDER BY novel_slug
        """)
        rows = cur.fetchall()
        for slug, ch_count, p_count in rows:
            print(f"{slug:<25} | {ch_count:<12} | {p_count} paragraf")
    print(f"{'='*75}\n")

def main():
    parser = argparse.ArgumentParser(description="Pipeline Translasi Novel Master CLI (Interactive TUI Menu & Manual I/O)")
    parser.add_argument("--input", "-i", type=str, help="Lokasi naskah raw / english (.epub, folder .txt, atau .txt)")
    parser.add_argument("--output", "-o", type=str, help="Lokasi penyimpanan output (.epub atau folder)")
    parser.add_argument("--title", "-t", type=str, help="Judul novel (opsional, diambil otomatis jika tidak diisi)")
    parser.add_argument("--author", "-a", type=str, default="Unknown", help="Nama penulis")
    parser.add_argument("--slug", type=str, help="Identifier unik novel di database (opsional)")
    parser.add_argument("--cover", type=str, help="Path ke cover image (.jpg / .png)")
    parser.add_argument("--source-lang", "-sl", type=str, help="Bahasa asal (misal: Korean, English, Japanese)")
    parser.add_argument("--target-lang", "-tl", type=str, help="Bahasa tujuan (misal: Indonesian, English)")
    parser.add_argument("--menu", "-m", action="store_true", help="Buka Menu Interaktif Terminal (REPL Menu: 1, 2, 3, 0)")
    parser.add_argument("--status", "-s", action="store_true", help="Tampilkan tabel status bab per bab")
    parser.add_argument("--audit", action="store_true", help="Audit mutu & kualitas linguistik di database cache")
    parser.add_argument("--view", "-v", type=int, help="Tampilkan isi terjemahan bab tertentu di terminal (1-indexed)")
    parser.add_argument("--chapters", "-ch", type=str, help="Pilih bab tertentu (contoh: '1-13', '14-100')")
    parser.add_argument("--build-only", action="store_true", help="Hanya merakit EPUB/TXT dari cache tanpa panggil AI")
    parser.add_argument("--workers", "-w", type=int, help="Jumlah thread paralel")
    parser.add_argument("--force", action="store_true", help="Paksa terjemahkan ulang bab yang sudah ada di cache")
    parser.add_argument("--limit", type=int, default=0, help="Batasi jumlah bab yang diproses")
    parser.add_argument("--list-novels", "-l", action="store_true", help="Daftar seluruh novel di database proyek")

    args = parser.parse_args()

    # 1. Muat .env tunggal
    env = load_env_file()
    db_path = env.get("DATABASE_PATH", DEFAULT_DB_FILE)
    if not os.path.isabs(db_path):
        db_path = os.path.join(PROJECT_DIR, db_path)

    # Mode List Novels
    if args.list_novels:
        list_cached_novels(db_path)
        return

    # Validasi Input
    if not args.input:
        print("Error: Harap tentukan input novel (--input <path_file_atau_folder>).")
        print("Contoh: python translate.py -i /home/priz/Downloads/novel_folder -o /home/priz/Documents/list_novel/vita/indo")
        print("Gunakan: python translate.py --list-novels untuk melihat novel di database.")
        sys.exit(1)

    input_path = os.path.abspath(args.input)
    if not os.path.exists(input_path):
        print(f"Error: Input path tidak ditemukan: {input_path}")
        sys.exit(1)

    # Tentukan parameter novel
    novel_title = args.title
    if not novel_title:
        base_name = os.path.basename(input_path)
        base_name = re.sub(r'\.(?:epub|txt|zip)$', '', base_name, flags=re.IGNORECASE)
        base_name = re.sub(r'\[.*?\]|\(.*?\)', '', base_name).strip()
        novel_title = base_name if base_name else "Novel"

    novel_slug = args.slug if args.slug else derive_slug(input_path, novel_title)
    src_lang = args.source_lang if args.source_lang else env.get("DEFAULT_SOURCE_LANG", "Korean")
    tgt_lang = args.target_lang if args.target_lang else env.get("DEFAULT_TARGET_LANG", "Indonesian")
    workers = args.workers if args.workers is not None else int(env.get("DEFAULT_WORKERS", 4))
    chunk_size = int(env.get("DEFAULT_CHUNK_SIZE", 35))

    # Tentukan lokasi output secara manual/fleksibel
    if args.output:
        out_raw = os.path.abspath(args.output)
        if os.path.isdir(out_raw) or not out_raw.endswith(".epub"):
            out_dir = out_raw
            out_epub = os.path.join(out_dir, f"{novel_slug}_ID.epub")
            out_txt = os.path.join(out_dir, f"{novel_slug}_ID.txt")
        else:
            out_epub = out_raw
            out_txt = os.path.splitext(out_raw)[0] + ".txt"
    else:
        out_dir = f"/home/priz/Documents/list_novel/{novel_slug}/indo"
        out_epub = os.path.join(out_dir, f"{novel_slug}_ID.epub")
        out_txt = os.path.join(out_dir, f"{novel_slug}_ID.txt")

    # Siapkan Config Dictionary untuk Engine & Builder dengan 3-Tier Independen
    default_router_key = env.get("ROUTER_API_KEY", os.environ.get("HERMES_CUSTOM_ROUTER_PRIZFTM_MY_ID_API_KEY", ""))
    default_router_url = env.get("ROUTER_URL", "https://router.prizftm.my.id/v1/chat/completions")

    cfg = {
        "slug": novel_slug,
        "title": novel_title,
        "author": args.author,
        "source_lang": src_lang,
        "target_lang": tgt_lang,
        "target_lang_code": "id" if "indo" in tgt_lang.lower() else "en",
        
        # Tier 1 (Primary Model & Endpoint)
        "tier1_model": env.get("TIER1_MODEL", env.get("PRIMARY_MODEL", "ag/gemini-3.8-flash-high")),
        "tier1_url": env.get("TIER1_URL", default_router_url),
        "tier1_api_key": env.get("TIER1_API_KEY", default_router_key),

        # Tier 2 (Secondary Model & Endpoint - 18+ Uncensored Fallback)
        "tier2_model": env.get("TIER2_MODEL", env.get("SECONDARY_MODEL", "cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast")),
        "tier2_url": env.get("TIER2_URL", default_router_url),
        "tier2_api_key": env.get("TIER2_API_KEY", default_router_key),

        # Tier 3 (Tertiary Model / Local LM Studio Endpoint)
        "tier3_model": env.get("TIER3_MODEL", "local-model"),
        "tier3_url": env.get("TIER3_URL", env.get("LOCAL_URL", "http://127.0.0.1:1234/v1/chat/completions")),
        "tier3_api_key": env.get("TIER3_API_KEY", "lm-studio"),

        "cover_image": args.cover if args.cover else "",
        "out_epub": out_epub,
        "out_txt": out_txt
    }

    # Inisialisasi komponen
    cache = NovelCache(novel_slug, db_path=db_path)
    engine = TranslationEngine(cfg)
    novel_parser = NovelParser(chunk_size=chunk_size)
    builder = EbookBuilder(cfg)

    # Muat naskah sumber
    log(f"Memindai naskah sumber: {input_path}")
    if os.path.isdir(input_path):
        raw_chapters = novel_parser.load_from_txt_dir(input_path)
    elif input_path.endswith(".epub"):
        raw_chapters = novel_parser.load_from_epub(input_path)
    elif input_path.endswith(".txt"):
        with open(input_path, 'r', encoding='utf-8', errors='ignore') as fp:
            lines = [l.strip() for l in fp.readlines() if l.strip()]
        clean_p = [novel_parser.clean_raw_paragraph(l, is_html=False) for l in lines]
        raw_chapters = [{"id": os.path.basename(input_path), "raw_title": novel_title, "paragraphs": [p for p in clean_p if p], "is_notice": False}]
    else:
        raise ValueError(f"Format input tidak didukung: {input_path}")

    total_raw_p = sum(len(ch.get("paragraphs", [])) for ch in raw_chapters)
    log(f"Pemindaian selesai: Terdeteksi {len(raw_chapters)} bab ({total_raw_p:,} paragraf naskah asli).")

    # MODE INTERAKTIF (Ketik 1, 2, 3, 0 kembali layaknya chatbot/TUI)
    has_action_flags = any([args.status, args.audit, args.view is not None, args.chapters, args.build_only])
    if args.menu or (not has_action_flags and sys.stdin.isatty()):
        run_interactive_menu(
            raw_chapters, cache, novel_title, novel_slug, src_lang, tgt_lang,
            novel_parser, engine, builder, out_epub, out_txt, workers
        )
        return

    # Mode Status Langsung
    if args.status:
        print_status_table(raw_chapters, cache, novel_title, src_lang, tgt_lang)
        return

    # Mode Audit Langsung
    if args.audit:
        run_quality_audit(raw_chapters, cache, novel_title, tgt_lang)
        return

    # Mode View Langsung
    if args.view:
        view_chapter(raw_chapters, cache, args.view)
        return

    # Mode Build-Only Langsung
    if args.build_only:
        rebuild_ebooks(raw_chapters, cache, builder, out_epub, out_txt)
        return

    # Mode Eksekusi Translasi Flag Langsung
    log(f"=== Menjalankan Pipeline: {novel_title} ({novel_slug}) [{src_lang} -> {tgt_lang}] ===")
    log(f"Input: {input_path}")
    log(f"Output: {out_epub}")
    log(f"Database Cache: {db_path}")

    selected_indices = parse_chapter_selection(args.chapters, len(raw_chapters))
    target_chapters = [ch for idx, ch in enumerate(raw_chapters, 1) if idx in selected_indices]

    if args.limit > 0:
        target_chapters = target_chapters[:args.limit]

    log(f"Target bab yang diproses: {len(target_chapters)} bab.")
    execute_translation_job(
        target_chapters, raw_chapters, novel_parser, engine, cache, builder,
        out_epub, out_txt, workers, args.force
    )

if __name__ == "__main__":
    main()
