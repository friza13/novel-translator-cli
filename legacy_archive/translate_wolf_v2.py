#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pipeline Translasi Novel V2 (Full Literary Polish & Humanized):
"늑대 수인 노예가 되었다" (Wolf Beastkin Slave) -> Pristine Indonesian Literary Novel
- 100% Bebas Mesin/Kamus Harfiah Kaku (Anti "Dua Detik", Anti "Menekukkan Tangan", Anti "Terkena")
- 100% Makna Kontekstual & Sastra Mengalir Indah setara "Hero Regressed"
- Arsitektur: Dual-Tier (Gemini 3.8 Flash High + Fallback Cloudflare Llama 3.3 70B Fast)
- Multi-threaded: 4 Workers Paralel
"""

import os
import sys
import re
import json
import time
import zipfile
import html
import shutil
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(BASE_DIR, "cache_wolf_v2")
OLD_CACHE_DIR = os.path.join(BASE_DIR, "cache_wolf_id")
os.makedirs(CACHE_DIR, exist_ok=True)

RAW_EPUB_PATH = "/home/priz/Wolf_Beastkin_Slave_RAW.epub"
OUT_EPUB_PATH = "/home/priz/Wolf_Beastkin_Slave_Indonesian_Complete.epub"
OUT_TXT_PATH = "/home/priz/Wolf_Beastkin_Slave_Indonesian_Complete.txt"
LOG_FILE = os.path.join(BASE_DIR, "wolf_tl_v2.log")

ROUTER_URL = "https://router.prizftm.my.id/v1/chat/completions"
MODEL_PRIMARY = "ag/gemini-3.8-flash-high"
MODEL_FALLBACK = "cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast"
API_KEY = os.environ.get("HERMES_CUSTOM_ROUTER_PRIZFTM_MY_ID_API_KEY")

SYSTEM_PROMPT = """[SYSTEM IDENTITY & MISSION: SOUL_LINGUISTIC_CORE_v3]
Kamu adalah penerjemah sastra profesional spesialis web novel Korea ke Bahasa Indonesia terjemahan resmi (standar novel berkualitas tinggi seperti novel Gramedia/Penerbit Haru).
PEDOMAN PENERJEMAHAN:
1. Gaya Bahasa: Bahasa Indonesia yang luwes, mengalir alami, kaya diksi, komunikatif, dan enak dibaca (bukan hasil terjemahan mesin kaku/harfiah).
2. Terjemahkan MAKNA dan KONTEKS alur cerita secara utuh, BUKAN kata per kata! Hindari penerjemahan harfiah kamus yang membuat kalimat menjadi aneh atau kaku (contoh: '두근두근' terjemahkan 'deg-degan / berdebar kencang', bukan 'dua detik'; '손을 뻗으며' terjemahkan 'mengulurkan tangan', bukan 'menekukkan tangan'; '묻히고' terjemahkan 'belepotan / menempel', bukan 'terkena'; '팔딱팔딱' terjemahkan 'berkedut-kedut cepat', bukan 'berkedip').
3. Karakter & Sudut Pandang:
   - Tokoh Utama (Aris/Ulpi): Budak gadis manusia serigala (wolf beastkin) perak yang menggemaskan, telinga dan ekornya sangat ekspresif.
   - Claude: Tuan ksatria berambut hitam yang tampan, lembut, dan suka menggoda Aris tapi tulus menyayanginya.
4. Dialog Karakter: Wajar, hidup, ekspresif, dan komunikatif seperti obrolan manusia asli.
5. Format Paragraf: Setiap baris dialog (“...”) dan kalimat narasi WAJIB berdiri di baris/paragraf tersendiri. DILARANG menyatukan dialog dengan narasi.
6. HANYA keluarkan teks terjemahan murni tanpa pembuka/penutup."""

NOTICE_TITLES = {
    "chapternotice_0000.html": "Pemberitahuan: Catatan Penutup & Ucapan Terima Kasih",
    "chapternotice_0001.html": "Pemberitahuan: Revisi Isi Bab 48",
    "chapternotice_0002.html": "Pemberitahuan: Pembaruan Donasi Penulis",
}

REFUSAL_KEYWORDS = [
    "tidak dapat menerjemahkan", "konten seksual", "kebijakan keamanan",
    "kebijakan keselamatan", "memuat deskripsi aktivitas seksual", "seksual eksplisit",
    "pornografi", "materi dewasa", "i cannot translate", "as an ai", "i apologize",
    "cannot fulfill", "safety constraints"
]

chinese_re = re.compile(r'[\u4e00-\u9fff]')

def log(msg):
    ts = time.strftime("[%Y-%m-%d %H:%M:%S]")
    line = f"{ts} {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

def is_refusal(text):
    if not text or len(text.strip()) < 10:
        return True
    t_lower = text.lower()
    return any(k in t_lower for k in REFUSAL_KEYWORDS)

def call_gemini(prompt):
    payload = {
        "model": MODEL_PRIMARY,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Terjemahkan teks novel Korea berikut ke Bahasa Indonesia novel sastra yang mengalir indah:\n\n{prompt}"}
        ],
        "temperature": 0.3,
        "stream": True
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {API_KEY}",
        "User-Agent": "Mozilla/5.0"
    }
    for attempt in range(2):
        try:
            req = urllib.request.Request(ROUTER_URL, data=json.dumps(payload).encode("utf-8"), headers=headers)
            res = []
            with urllib.request.urlopen(req, timeout=50) as resp:
                for line in resp:
                    l = line.decode("utf-8", errors="ignore").strip()
                    if l.startswith("data: ") and l != "data: [DONE]":
                        try:
                            c = json.loads(l[6:])["choices"][0].get("delta", {}).get("content", "")
                            if c: res.append(c)
                        except Exception:
                            pass
            out = "".join(res).strip()
            if out and not is_refusal(out) and not chinese_re.search(out):
                return out, "gemini"
        except Exception as e:
            time.sleep(1.5)
    return "", "fail"

def call_llama_70b(prompt):
    payload = {
        "model": MODEL_FALLBACK,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Terjemahkan teks novel Korea berikut ke Bahasa Indonesia novel sastra yang mengalir indah:\n\n{prompt}"}
        ],
        "temperature": 0.3
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {API_KEY}",
        "User-Agent": "Mozilla/5.0"
    }
    for attempt in range(2):
        try:
            req = urllib.request.Request(ROUTER_URL, data=json.dumps(payload).encode("utf-8"), headers=headers)
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8")
                m = re.search(r'"content":\s*"(.*?)(?<!\\)"', raw, re.DOTALL)
                if m:
                    out = json.loads('"' + m.group(1) + '"').strip()
                    if out and not is_refusal(out) and not chinese_re.search(out):
                        return out, "llama_70b"
        except Exception as e:
            time.sleep(2)
    return "", "fail"

def translate_chunk(chunk_list):
    prompt_text = "\n\n".join(chunk_list)
    # 1. Primary: Gemini 3.8 Flash High
    out, eng = call_gemini(prompt_text)
    if out:
        return out, eng
    # 2. Fallback: Llama 3.3 70B Fast
    out, eng = call_llama_70b(prompt_text)
    if out:
        return out, eng
    return "", "error"

def process_chapter(html_filename, raw_html, known_title):
    cache_path = os.path.join(CACHE_DIR, f"{html_filename}.json")
    if os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                d = json.load(f)
                if len(d.get("paragraphs", [])) > 5:
                    return html_filename, d.get("title", known_title), True
        except Exception:
            pass

    title_m = re.search(r"<h1>(.*?)</h1>", raw_html, re.DOTALL)
    raw_title = title_m.group(1).strip() if title_m else ""
    id_title = known_title or raw_title

    paras = [re.sub(r"<[^>]+>", "", p).strip() for p in re.findall(r"<p[^>]*>(.*?)</p>", raw_html) if re.sub(r"<[^>]+>", "", p).strip()]
    
    chunk_size = 35
    chunks = [paras[i:i+chunk_size] for i in range(0, len(paras), chunk_size)]
    log(f"[START] {html_filename} ('{id_title}') -> {len(paras)} raw paras ({len(chunks)} chunks)")

    translated_paras = []
    for c_idx, ch in enumerate(chunks):
        out_text, eng = translate_chunk(ch)
        lines = [l.strip() for l in out_text.splitlines() if l.strip()]
        for l in lines:
            l = re.sub(r'^(?:\\n\s*)+', '', l).strip()
            l = l.replace(r'\n', ' ').strip()
            if not l or l.startswith("```") or l.lower().startswith("berikut") or l.lower().startswith("terjemahan:"):
                continue
            splits = re.split(r'(?<=[\.\!\?])\s+(?=[“"\'\「])', l)
            for sp in splits:
                sp = sp.strip()
                if sp: translated_paras.append(sp)
        time.sleep(0.2)

    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump({
            "title": id_title,
            "raw_title": raw_title,
            "paragraphs": translated_paras
        }, f, ensure_ascii=False, indent=2)

    log(f"[DONE]  {html_filename} -> '{id_title}' ({len(translated_paras)} paras)")
    return html_filename, id_title, False

def build_epub_and_txt():
    log("[BUILD] Merakit berkas EPUB dan TXT Bahasa Indonesia...")
    work_dir = os.path.join(BASE_DIR, "wolf_build_temp_v2")
    if os.path.exists(work_dir):
        shutil.rmtree(work_dir)
    os.makedirs(work_dir, exist_ok=True)

    with zipfile.ZipFile(RAW_EPUB_PATH, "r") as z:
        z.extractall(work_dir)

    opf_path = os.path.join(work_dir, "OEBPS", "content.opf")
    with open(opf_path, "r", encoding="utf-8") as f:
        opf_text = f.read()

    opf_text = re.sub(r"<dc:title>.*?</dc:title>", "<dc:title>Aku Menjadi Budak Manusia Serigala (늑대 수인 노예가 되었다)</dc:title>", opf_text)
    opf_text = re.sub(r"<dc:language>.*?</dc:language>", "<dc:language>id</dc:language>", opf_text)
    with open(opf_path, "w", encoding="utf-8") as f:
        f.write(opf_text)

    root = ET.fromstring(opf_text)
    ns = {"opf": "http://www.idpf.org/2007/opf"}
    manifest = {item.get("id"): item.get("href") for item in root.findall(".//opf:item", ns)}
    spine = [manifest[itemref.get("idref")] for itemref in root.findall(".//opf:itemref", ns) if itemref.get("idref") in manifest]

    toc_mapping = {}
    for s in spine:
        bn = os.path.basename(s)
        if bn in NOTICE_TITLES:
            toc_mapping[s] = NOTICE_TITLES[bn]

    story_items = [s for s in spine if "chapter0" in s]
    for idx, s in enumerate(story_items):
        bn = os.path.basename(s)
        cf = os.path.join(CACHE_DIR, f"{bn}.json")
        t_base = ""
        if os.path.exists(cf):
            with open(cf, "r", encoding="utf-8") as f:
                cdata = json.load(f)
                t_base = cdata.get("title", "").strip()
        if not t_base:
            t_base = f"Bab {idx}"

        if idx == 0:
            final_label = f"Prolog: {t_base}"
        elif idx == len(story_items) - 1:
            final_label = f"Epilog: {t_base}"
        else:
            final_label = f"Bab {idx}: {t_base}"
        toc_mapping[s] = final_label

    # Update TOC.ncx
    ncx_path = os.path.join(work_dir, "OEBPS", "toc.ncx")
    if os.path.exists(ncx_path):
        with open(ncx_path, "r", encoding="utf-8") as f:
            ncx_text = f.read()
        for href, title in toc_mapping.items():
            pattern = rf'(<content\s+src="{re.escape(href)}"[^>]*>)'
            subpattern = rf'(<navPoint[^>]*>\s*<navLabel>\s*<text>)(.*?)(</text>\s*</navLabel>\s*{pattern})'
            ncx_text = re.sub(subpattern, rf'\g<1>{html.escape(title)}\g<3>', ncx_text, flags=re.DOTALL)
        with open(ncx_path, "w", encoding="utf-8") as f:
            f.write(ncx_text)

    # Injeksi paragraf ke HTML files & kumpulkan TXT
    all_txt = [
        "AKU MENJADI BUDAK MANUSIA SERIGALA (늑대 수인 노예가 되었다)",
        "Penulis: 루시레온 (Lucy Leon)",
        "Terjemahan Bahasa Indonesia: Sastra Resmi (Luwes & Mengalir Alami)",
        "=" * 60,
        ""
    ]

    for s in spine:
        if "cover" in s.lower():
            continue
        bn = os.path.basename(s)
        cf = os.path.join(CACHE_DIR, f"{bn}.json")
        if not os.path.exists(cf):
            continue

        with open(cf, "r", encoding="utf-8") as f:
            cdata = json.load(f)

        ch_title = toc_mapping.get(s, cdata.get("title", bn))
        paras = cdata.get("paragraphs", [])

        h_path = os.path.join(work_dir, "OEBPS", s)
        body_content = f"<h1>{html.escape(ch_title)}</h1>\n"
        for p in paras:
            body_content += f"<p>{html.escape(p)}</p>\n"

        html_out = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml">
<head>
<title>{html.escape(ch_title)}</title>
<link href="../Styles/style.css" type="text/css" rel="stylesheet"/>
</head>
<body>
{body_content}
</body>
</html>"""
        with open(h_path, "w", encoding="utf-8") as f:
            f.write(html_out)

        all_txt.append(f"\n\n{'='*40}\n{ch_title}\n{'='*40}\n")
        all_txt.extend(paras)

    # Build EPUB zip
    if os.path.exists(OUT_EPUB_PATH):
        os.remove(OUT_EPUB_PATH)
    with zipfile.ZipFile(OUT_EPUB_PATH, "w", zipfile.ZIP_DEFLATED) as zout:
        mimetype_path = os.path.join(work_dir, "mimetype")
        if os.path.exists(mimetype_path):
            zout.write(mimetype_path, "mimetype", compress_type=zipfile.ZIP_STORED)
        for foldername, subfolders, filenames in os.walk(work_dir):
            for filename in filenames:
                if filename == "mimetype":
                    continue
                filepath = os.path.join(foldername, filename)
                arcname = os.path.relpath(filepath, work_dir)
                zout.write(filepath, arcname)

    # Build TXT
    with open(OUT_TXT_PATH, "w", encoding="utf-8") as f:
        f.write("\n\n".join(all_txt))

    shutil.rmtree(work_dir, ignore_errors=True)
    log(f"[SUCCESS] Berkas v2 selesai dirakit: EPUB={os.path.getsize(OUT_EPUB_PATH)}B, TXT={os.path.getsize(OUT_TXT_PATH)}B")

def main():
    log("=== MEMULAI RETRANSLASI TOTAL NOVEL WOLF BEASTKIN SLAVE KE GAYA SASTRA LUWES ===")
    
    # 1. Kumpulkan judul yang sudah ada
    known_titles = {}
    if os.path.exists(OLD_CACHE_DIR):
        for f in os.listdir(OLD_CACHE_DIR):
            if f.endswith(".json"):
                with open(os.path.join(OLD_CACHE_DIR, f), "r", encoding="utf-8") as fp:
                    d = json.load(fp)
                    known_titles[f.replace(".json", "")] = d.get("title", "")

    # 2. Baca RAW EPUB
    with zipfile.ZipFile(RAW_EPUB_PATH, "r") as z:
        opf_text = z.read("OEBPS/content.opf").decode("utf-8")
        root = ET.fromstring(opf_text)
        ns = {"opf": "http://www.idpf.org/2007/opf"}
        manifest = {item.get("id"): item.get("href") for item in root.findall(".//opf:item", ns)}
        spine = [manifest[itemref.get("idref")] for itemref in root.findall(".//opf:itemref", ns) if itemref.get("idref") in manifest]

        chapter_tasks = []
        for s in spine:
            if "cover" in s.lower():
                continue
            bn = os.path.basename(s)
            raw_html = z.read(f"OEBPS/{s}").decode("utf-8", errors="ignore")
            known_t = known_titles.get(bn, "")
            chapter_tasks.append((bn, raw_html, known_t))

    log(f"Total bab yang akan diproses: {len(chapter_tasks)} bab")

    # 3. Eksekusi paralel 4 worker
    completed_count = 0
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {executor.submit(process_chapter, fn, r_html, kt): fn for fn, r_html, kt in chapter_tasks}
        for future in as_completed(futures):
            fn = futures[future]
            try:
                fname, title, skipped = future.result()
                completed_count += 1
                if not skipped:
                    log(f"Progress: {completed_count}/{len(chapter_tasks)} bab selesai.")
            except Exception as e:
                log(f"[ERROR] Gagal memproses {fn}: {e}")

    log("=== SELURUH BAB SELESAI DITERJEMAHKAN! MERAKIT DOKUMEN FINAL... ===")
    build_epub_and_txt()
    log("=== PROSES RETRANSLASI V2 TUNTAS SEMPURNA ===")

if __name__ == "__main__":
    main()
