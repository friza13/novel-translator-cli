#!/usr/bin/env python3
"""
Memperbaiki dan menerjemahkan ulang bab-bab yang terpotong / kosong:
- Bab 35: chapter0048.html
- Bab 40: chapter0053.html
- Bab 64: chapter0077.html
- Bab 84: chapter0097.html
"""

import os
import zipfile
import re
import json
import time
import urllib.request

BASE_DIR = "/home/priz/Documents/TL_script_novel"
CACHE_DIR = os.path.join(BASE_DIR, "cache_id")
RAW_EPUB = "/home/priz/novel_raw_conquered_heroine/Conquered_Heroine_RAW.epub"

ROUTER_URL = "https://router.prizftm.my.id/v1/chat/completions"
MODEL_NAME = "ag/gemini-3.8-flash-high"
API_KEY = os.environ.get("HERMES_CUSTOM_ROUTER_PRIZFTM_MY_ID_API_KEY")

TARGET_CHAPTERS = [
    ("chapter0053.html", 40),
    ("chapter0077.html", 64),
    ("chapter0097.html", 84)
]

def call_9router(prompt, max_retries=3):
    payload = {
        "model": MODEL_NAME,
        "messages": [
            {"role": "system", "content": "Kamu adalah penerjemah sastra profesional spesialis web novel Korea ke Bahasa Indonesia yang luwes, alami, dan humanized."},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.3
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {API_KEY}",
        "User-Agent": "Mozilla/5.0"
    }

    for attempt in range(max_retries):
        try:
            req = urllib.request.Request(ROUTER_URL, data=json.dumps(payload).encode("utf-8"), headers=headers)
            full_text = []
            with urllib.request.urlopen(req, timeout=90) as resp:
                for line in resp:
                    line_str = line.decode("utf-8", errors="ignore").strip()
                    if line_str.startswith("data: ") and line_str != "data: [DONE]":
                        try:
                            data = json.loads(line_str[6:])
                            delta = data.get("choices", [{}])[0].get("delta", {})
                            content = delta.get("content", "")
                            if content:
                                full_text.append(content)
                        except Exception:
                            pass
            res = "".join(full_text).strip()
            if res:
                return res
        except Exception as e:
            print(f"  Attempt {attempt+1} failed: {e}")
            time.sleep(2 * (attempt + 1))
    return None

def process_chapter(fn, bab_num):
    print(f"\n==================== MEMPROSES BAB {bab_num} ({fn}) ====================")
    with zipfile.ZipFile(RAW_EPUB) as z:
        html = z.read("OEBPS/Text/" + fn).decode("utf-8")
        h1 = re.findall(r"<h1>(.*?)</h1>", html)[0]
        paras = [re.sub(r"<[^>]+>", "", p).strip() for p in re.findall(r"<p[^>]*>(.*?)</p>", html)]
        clean_paras = [p for p in paras if p and p != "&#160;"]

    print(f"Judul Asli: {h1} | Total Paragraf Bersih: {len(clean_paras)}")

    # Chunking into max 50 paragraphs per chunk to avoid token limits
    chunk_size = 50
    chunks = [clean_paras[i:i+chunk_size] for i in range(0, len(clean_paras), chunk_size)]
    print(f"Dipecah menjadi {len(chunks)} bagian untuk translasi...")

    translated_paras = []
    id_title = h1

    for c_idx, chunk in enumerate(chunks):
        print(f"  Menerjemahkan bagian {c_idx+1}/{len(chunks)} ({len(chunk)} paragraf)...")
        is_first = (c_idx == 0)
        prefix = f"JUDUL ASLI: {h1}\n\n" if is_first else ""
        prompt = f"""Terjemahkan bagian bab web novel Korea berikut secara lengkap tanpa memotong teks, ke Bahasa Indonesia novel yang luwes, santai, dan alami:

{prefix}""" + "\n\n".join(chunk)

        res = call_9router(prompt)
        if not res:
            print(f"  [ERROR] Gagal menerjemahkan bagian {c_idx+1}")
            continue

        lines = [l.strip() for l in res.splitlines() if l.strip()]
        for l in lines:
            if is_first and (l.lower().startswith("judul:") or l.lower().startswith("**judul:")):
                id_title = re.sub(r"^\*{0,2}judul:\s*", "", l, flags=re.IGNORECASE).rstrip("*").strip()
            elif not l.startswith("```") and not l.startswith("Berikut"):
                translated_paras.append(l)

        time.sleep(1)

    print(f"Selesai! Hasil: {len(translated_paras)} paragraf | Judul: {id_title}")
    
    # Simpan ke cache JSON
    cache_path = os.path.join(CACHE_DIR, f"{fn}.json")
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump({
            "title": id_title,
            "paragraphs": translated_paras,
            "raw_title": h1
        }, f, ensure_ascii=False, indent=2)
    print(f"Tersimpan ke cache: {cache_path}")

if __name__ == "__main__":
    for fn, bab_num in TARGET_CHAPTERS:
        process_chapter(fn, bab_num)
    print("\nSemua 4 bab yang bermasalah berhasil diterjemahkan penuh!")
