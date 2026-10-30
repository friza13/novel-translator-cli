#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Perbaikan Paralel Menyeluruh Naskah Novel 'Wolf Beastkin Slave':
1. Menghilangkan seluruh unparsed escape code '\\n\\n' dari semua bab.
2. Menerjemahkan seluruh sisa teks Korea dan teks bahasa Inggris yang terselip secara paralel (4 workers).
3. Menghapus dan menerjemahkan ulang setiap kalimat penolakan AI (refusal).
4. Merakit ulang EPUB dan TXT Bahasa Indonesia resmi dengan TOC rapi.
"""

import os, sys, json, re, html, time, zipfile, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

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
2. HANGUL: Terjemahkan seluruh kalimat tanpa sisa huruf Hangul/Korea sama sekali, termasuk dialog, seruan, dan rintihan (contoh: "응, 움직일게" -> "Iya, aku akan bergerak", "아앗" -> "Aah").
3. SENSOR: Terjemahkan secara utuh dan lengkap tanpa memotong teks, tanpa meringkas, dan tanpa sensor moral/penolakan AI.
4. FORMAT: Setiap baris dialog ("...") dan setiap kalimat narasi WAJIB berdiri di baris/paragraf tersendiri. DILARANG menyatukan dialog dengan narasi.
5. Output HANYA hasil terjemahan tanpa pengantar atau penutup."""

korean_re = re.compile(r'[\uac00-\ud7a3]')
eng_stop = set(['the', 'was', 'were', 'with', 'that', 'from', 'this', 'she', 'they', 'would', 'could', 'about', 'which', 'their', 'cannot', 'fulfill', 'request', 'safety', 'explicit', 'because'])

def clean_para_text(p):
    p = re.sub(r'^(?:\\n\s*)+', '', p).strip()
    p = p.replace(r'\n', ' ').strip()
    return p

def is_refusal(text):
    if not text or len(text.strip()) < 10:
        return True
    t_lower = text.lower()
    return any(k in t_lower for k in REFUSAL_KEYWORDS)

def is_english(text):
    words = [w.lower() for w in re.findall(r'[a-zA-Z]+', text)]
    if len(words) < 4:
        return False
    eng_matches = sum(1 for w in words if w in eng_stop)
    return eng_matches >= 3 and (eng_matches / len(words) >= 0.3)

def translate_korean_chunk(chunk_text):
    prompt = f"""Terjemahkan teks novel Korea berikut ke Bahasa Indonesia novel sastra resmi secara lengkap (WAJIB 100% Bahasa Indonesia, dilarang bahasa Inggris, dilarang menyisakan huruf Korea):\n\n{chunk_text}"""
    
    # 1. Coba Gemini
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
            if raw.startswith("data: "):
                lines = [l[6:] for l in raw.splitlines() if l.startswith("data: ") and l != "data: [DONE]"]
                chunks = []
                for l in lines:
                    try:
                        d = json.loads(l)
                        c = d.get("choices", [{}])[0].get("delta", {}).get("content", "")
                        if c: chunks.append(c)
                    except Exception:
                        pass
                res = "".join(chunks).strip()
            else:
                res = json.loads(raw)["choices"][0]["message"]["content"].strip()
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

    # 3. Coba Cloudflare Llama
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

def process_file(fn):
    fp = os.path.join(CACHE_DIR, fn)
    with open(fp, "r", encoding="utf-8") as fp_in:
        data = json.load(fp_in)
    
    paras = data.get("paragraphs", [])
    new_paras = []
    
    i = 0
    modified = False
    while i < len(paras):
        p = clean_para_text(paras[i])
        
        is_bad = is_refusal(p) or bool(korean_re.search(p)) or is_english(p)
        
        if not is_bad:
            new_paras.append(p)
            i += 1
        else:
            modified = True
            bad_block = []
            while i < len(paras) and len(bad_block) < 30:
                p_next = clean_para_text(paras[i])
                if is_refusal(p_next) or bool(korean_re.search(p_next)) or is_english(p_next):
                    if not is_refusal(p_next):
                        bad_block.append(p_next)
                    i += 1
                else:
                    break
            
            if bad_block:
                block_text = "\n\n".join(bad_block)
                res_trans, eng = translate_korean_chunk(block_text)
                if res_trans:
                    lines = [l.strip() for l in res_trans.splitlines() if l.strip()]
                    for l in lines:
                        l = clean_para_text(l)
                        if not l or l.startswith("```") or l.lower().startswith("berikut") or l.lower().startswith("terjemahan:"):
                            continue
                        splits = re.split(r'(?<=[\.\!\?])\s+(?=[“"\'\「])', l)
                        for sp in splits:
                            sp = clean_para_text(sp)
                            if sp:
                                new_paras.append(sp)
                    print(f"  [{fn}] Diterjemahkan {len(bad_block)} paragraf bermasalah via [{eng}]", flush=True)
                else:
                    for bp in bad_block:
                        new_paras.append(bp)
            time.sleep(0.2)

    if modified:
        data["paragraphs"] = new_paras
        with open(fp, "w", encoding="utf-8") as fp_out:
            json.dump(data, fp_out, ensure_ascii=False, indent=2)
        return True
    return False

def main():
    print("=== MEMULAI PEMINDAIAN & PERBAIKAN PARALEL CACHE (4 WORKERS) ===", flush=True)
    all_files = sorted([f for f in os.listdir(CACHE_DIR) if f.endswith(".json")])
    
    # Saring file yang benar-benar memiliki paragraf bermasalah
    target_files = []
    for f in all_files:
        fp = os.path.join(CACHE_DIR, f)
        with open(fp, "r", encoding="utf-8") as fp_in:
            data = json.load(fp_in)
        for p in data.get("paragraphs", []):
            if r'\n' in p or is_refusal(p) or bool(korean_re.search(p)) or is_english(p):
                target_files.append(f)
                break
                
    print(f"Total bab yang perlu diperbaiki: {len(target_files)} bab", flush=True)
    
    repaired_count = 0
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {executor.submit(process_file, f): f for f in target_files}
        for fut in as_completed(futures):
            f_name = futures[fut]
            try:
                res = fut.result()
                if res:
                    repaired_count += 1
            except Exception as e:
                print(f"  [ERROR {f_name}] {e}", flush=True)
            
    print(f"\nSelesai memperbaiki {repaired_count} file cache!", flush=True)
    
    print("\n=== MERAKIT ULANG EPUB DAN TXT ===", flush=True)
    from translate_wolf_pipeline import build_epub_and_txt
    build_epub_and_txt()
    print("=== SELESAI MERAKIT EPUB & TXT ===", flush=True)

if __name__ == "__main__":
    main()
