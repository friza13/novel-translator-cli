#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Skrip Perbaikan Bab Cacat (Flawed Chapters Repair):
- Memperbaiki bab yang memiliki sisa escape code '\\n\\n' atau kalimat bahasa Inggris/refusal.
- Menargetkan 12 bab: chapter0009, 0028, 0031, 0060, 0064, 0070, 0072, 0075, 0076, 0089, 0135, 0158.
- Merakit ulang EPUB dan TXT bebas cacat.
"""

import os, sys, json, re, html, time, zipfile, urllib.request

BASE_DIR = "/home/priz/Documents/TL_script_novel"
CACHE_DIR = os.path.join(BASE_DIR, "cache_wolf_id")
RAW_EPUB_PATH = "/home/priz/Wolf_Beastkin_Slave_RAW.epub"

ROUTER_URL = "https://router.prizftm.my.id/v1/chat/completions"
API_KEY = os.environ.get("HERMES_CUSTOM_ROUTER_PRIZFTM_MY_ID_API_KEY")

LOCAL_LM_URL = "http://localhost:1234/v1/chat/completions"
LOCAL_MODEL = "qwen2.5-7b-instruct-abliterated-v2"

REFUSAL_KEYWORDS = [
    "tidak dapat menerjemahkan", "konten seksual", "kebijakan keamanan",
    "kebijakan keselamatan", "memuat deskripsi aktivitas seksual", "seksual eksplisit",
    "pornografi", "materi dewasa", "i cannot translate", "as an ai", "i apologize",
    "tidak bisa memenuhi permintaan", "melanggar kebijakan", "cannot fulfill",
    "safety constraints", "sexually explicit", "strictly prohibit", "my apologies",
    "requests the translation", "provided text contains"
]

SYS_PROMPT = """Kamu adalah penerjemah sastra novel Korea ke Bahasa Indonesia resmi (standar novel cetak Gramedia).
PANDUAN MUTLAK:
1. BAHASA: Seluruh hasil terjemahan HARUS 100% Bahasa Indonesia sastra yang mengalir indah, luwes, dan hidup. DILARANG KERAS menghasilkan kata atau kalimat dalam bahasa Inggris.
2. SENSOR: Terjemahkan secara utuh dan lengkap tanpa memotong teks, tanpa meringkas, dan tanpa sensor moral/penolakan AI.
3. FORMAT: Setiap baris dialog ("...") dan setiap kalimat narasi WAJIB berdiri di baris/paragraf tersendiri. DILARANG menyatukan dialog dengan narasi.
4. Output HANYA hasil terjemahan tanpa pengantar atau penutup."""

CHAPTERS_TO_REPAIR = [
    "chapter0009.html", "chapter0028.html", "chapter0031.html",
    "chapter0060.html", "chapter0064.html", "chapter0070.html",
    "chapter0072.html", "chapter0075.html", "chapter0076.html",
    "chapter0089.html", "chapter0135.html", "chapter0158.html"
]

eng_markers = ['the ', 'was ', 'were ', 'with ', 'that ', 'from ', 'this ', 'she ', 'they ', 'would ', 'could ', 'about ', 'which ', 'their ']

def is_refusal(text):
    if not text or len(text.strip()) < 10:
        return True
    t_lower = text.lower()
    return any(k in t_lower for k in REFUSAL_KEYWORDS)

def is_english(text):
    words = [w.lower() for w in re.findall(r'[a-zA-Z]+', text)]
    if len(words) < 5:
        return False
    eng_matches = sum(1 for m in eng_markers if m in text.lower())
    return eng_matches >= 3

def translate_chunk_clean(chunk_text):
    prompt = f"""Terjemahkan teks novel Korea berikut ke Bahasa Indonesia sastra novel resmi secara lengkap (WAJIB 100% Bahasa Indonesia, dilarang bahasa Inggris):\n\n{chunk_text}"""
    
    # 1. Coba Gemini dulu
    try:
        payload = {
            "model": "ag/gemini-3.8-flash-high",
            "messages": [{"role": "system", "content": SYS_PROMPT}, {"role": "user", "content": prompt}],
            "temperature": 0.3
        }
        req = urllib.request.Request(ROUTER_URL, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}", "User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            res = json.loads(raw.split("data: [DONE]")[0].strip())["choices"][0]["message"]["content"].strip()
            if not is_refusal(res) and not is_english(res):
                return res, "gemini"
    except Exception:
        pass
        
    # 2. Coba Local Qwen
    try:
        payload = {
            "model": LOCAL_MODEL,
            "messages": [{"role": "system", "content": SYS_PROMPT}, {"role": "user", "content": prompt}],
            "temperature": 0.3
        }
        req = urllib.request.Request(LOCAL_LM_URL, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            res = json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]["content"].strip()
            if not is_refusal(res) and not is_english(res):
                return res, "local_qwen"
    except Exception:
        pass
        
    # 3. Coba Cloudflare Llama 3.3 70B
    try:
        payload = {
            "model": "cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast",
            "messages": [{"role": "system", "content": SYS_PROMPT}, {"role": "user", "content": prompt}],
            "temperature": 0.3
        }
        req = urllib.request.Request(ROUTER_URL, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}", "User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
            m = re.search(r'"content":\s*"(.*?)(?<!\\)"', raw, re.DOTALL)
            if m:
                res = json.loads('"' + m.group(1) + '"').strip()
                if not is_refusal(res) and not is_english(res):
                    return res, "cf_llama"
    except Exception:
        pass

    return "", "error"

def parse_chapter_html(raw_html):
    title_m = re.search(r"<h1>(.*?)</h1>", raw_html, re.DOTALL)
    raw_title = title_m.group(1).strip() if title_m else ""
    raw_title = html.unescape(re.sub(r"<[^>]+>", "", raw_title))

    paragraphs = re.findall(r"<p[^>]*>(.*?)</p>", raw_html, re.DOTALL)
    clean_paras = []
    for p in paragraphs:
        img_m = re.search(r"<img[^>]+src=[\"\']([^\s\"\'>]+)[\"\']", p)
        if img_m:
            clean_paras.append(f"[IMG: {img_m.group(1)}]")
        else:
            text = html.unescape(re.sub(r"<[^>]+>", "", p)).replace("\xa0", " ").strip()
            if text and text != "&#160;":
                clean_paras.append(text)
    return raw_title, clean_paras

def repair_chapter(chap_name, raw_html):
    raw_title, raw_paras = parse_chapter_html(raw_html)
    print(f"\n[REPAIRING] {chap_name} (Raw title: {raw_title}, {len(raw_paras)} paragraphs)...", flush=True)

    # Ambil judul yang ada dari cache sebelumnya jika sudah Bahasa Indonesia
    cache_file = os.path.join(CACHE_DIR, f"{chap_name}.json")
    id_title = raw_title
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                prev_d = json.load(f)
                prev_t = prev_d.get("title", "")
                if prev_t and not any(k in prev_t for k in ["클로드", "레이나", "클로에", "가족"]):
                    id_title = prev_t
        except Exception:
            pass

    chunk_size = 35
    chunks = [raw_paras[i:i+chunk_size] for i in range(0, len(raw_paras), chunk_size)]
    translated_paras = []

    for c_idx, chunk in enumerate(chunks):
        chunk_text = "\n\n".join(chunk)
        res_text, engine = translate_chunk_clean(chunk_text)
        if not res_text:
            time.sleep(1)
            res_text, engine = translate_chunk_clean(chunk_text)

        if res_text:
            raw_lines = [l.strip() for l in res_text.splitlines() if l.strip()]
            for l in raw_lines:
                # Bersihkan literal \n atau \n\n atau \r
                l = re.sub(r'^(?:\\n\s*)+', '', l).strip()
                l = l.replace(r'\n', ' ').strip()
                if not l or l.startswith("```") or l.lower().startswith("berikut") or l.lower().startswith("terjemahan:"):
                    continue
                dialogue_splits = re.split(r'(?<=[\.\!\?])\s+(?=[“"\'\「])', l)
                for part in dialogue_splits:
                    part = re.sub(r'^(?:\\n\s*)+', '', part).strip()
                    part = part.replace(r'\n', ' ').strip()
                    if part:
                        translated_paras.append(part)
        else:
            translated_paras.extend(chunk)
        print(f"  Chunk {c_idx+1}/{len(chunks)} selesai via [{engine}]", flush=True)
        time.sleep(0.3)

    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump({
            "title": id_title,
            "raw_title": raw_title,
            "paragraphs": translated_paras
        }, f, ensure_ascii=False, indent=2)

    print(f"[REPAIRED] {chap_name} -> {id_title} ({len(translated_paras)} paras)", flush=True)

def main():
    print("=== MEMULAI PERBAIKAN 12 BAB CACAT ===")
    with zipfile.ZipFile(RAW_EPUB_PATH, "r") as z:
        for ch in CHAPTERS_TO_REPAIR:
            raw_path = f"OEBPS/Text/{ch}"
            raw_html = z.read(raw_path).decode("utf-8", errors="ignore")
            repair_chapter(ch, raw_html)

    print("\n=== PERBAIKAN CACHE SELESAI. MERAKIT ULANG EPUB DAN TXT ===")
    from translate_wolf_pipeline import build_epub_and_txt
    build_epub_and_txt()

if __name__ == "__main__":
    main()
