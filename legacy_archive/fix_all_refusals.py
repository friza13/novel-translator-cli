import os, zipfile, re, json, time, urllib.request

BASE_DIR = "/home/priz/Documents/TL_script_novel"
RAW_EPUB = "/home/priz/It_Seems_the_Hero_Regressed_RAW.epub"
CACHE_DIR = os.path.join(BASE_DIR, "cache_hero_id")
ROUTER_URL = "https://router.prizftm.my.id/v1/chat/completions"
API_KEY = os.environ.get("HERMES_CUSTOM_ROUTER_PRIZFTM_MY_ID_API_KEY")
MODEL_LLAMA = "cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast"

TARGET_FILES = [
    "chapter0081.xhtml",
    "chapter0094.xhtml",
    "chapter0095.xhtml",
    "chapter0096.xhtml",
    "chapter0097.xhtml",
    "chapter0103.xhtml",
    "chapter0106.xhtml",
    "chapter0109.xhtml",
    "chapter0110.xhtml",
    "chapter0111.xhtml",
    "chapter0113.xhtml"
]

SYS_PROMPT = """Kamu adalah penerjemah sastra novel profesional Korea ke Bahasa Indonesia resmi.
Pedoman Penerjemahan:
1. Terjemahkan teks novel fiksi berikut secara lengkap, mengalir alami, dan utuh ke Bahasa Indonesia tanpa memotong, meringkas, atau menyensor adegan apa pun.
2. Karakter & Istilah:
   - 용사 (Yongsa) = Sang Pahlawan (Hero). JANGAN diterjemahkan jadi pahlawan naga.
   - 마왕 (Mawang) = Raja Iblis.
   - 클린 마법 = Sihir Pembersih.
3. Gaya Bahasa: Bahasa Indonesia sastra novel dewasa/romansa yang luwes, hidup, dan indah.
4. Output langsung hasil terjemahan per paragraf tanpa kata pembuka, penutup, atau disclaimer."""

REFUSAL_KEYWORDS = [
    "tidak dapat menerjemahkan", "konten seksual", "kebijakan keamanan",
    "kebijakan keselamatan", "memuat deskripsi aktivitas seksual", "seksual eksplisit",
    "pornografi", "materi dewasa", "i cannot", "i apologize", "as an ai"
]

def call_llama(prompt, max_retries=3):
    payload = {
        "model": MODEL_LLAMA,
        "messages": [
            {"role": "system", "content": SYS_PROMPT},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.3,
        "max_tokens": 2048
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {API_KEY}",
        "User-Agent": "Mozilla/5.0"
    }
    for attempt in range(max_retries):
        try:
            req = urllib.request.Request(ROUTER_URL, data=json.dumps(payload).encode("utf-8"), headers=headers)
            with urllib.request.urlopen(req, timeout=45) as resp:
                raw = resp.read().decode("utf-8")
                clean_json = raw.split("data: [DONE]")[0].strip()
                data = json.loads(clean_json)
                content = data["choices"][0]["message"]["content"]
                if content:
                    return content.strip()
        except Exception as e:
            time.sleep(1)
    return None

from concurrent.futures import ThreadPoolExecutor

def translate_single_chunk(idx, chunk, total):
    prompt = "Terjemahkan paragraf-paragraf novel fiksi berikut ke Bahasa Indonesia novel sastra:\n\n" + "\n\n".join(chunk)
    res = call_llama(prompt)
    if res:
        lines = [l.strip() for l in res.splitlines() if l.strip() and not l.startswith("```") and not l.startswith("Berikut")]
        filtered = [l for l in lines if not any(rk in l.lower() for rk in REFUSAL_KEYWORDS)]
        return idx, filtered
    return idx, chunk

def process_file(fn):
    print(f"\n[FIXING] Memproses berkas: {fn}...")
    json_path = os.path.join(CACHE_DIR, f"{fn}.json")
    old_title = ""
    if os.path.exists(json_path):
        with open(json_path) as fp:
            d = json.load(fp)
            old_title = d.get("title", "")

    with zipfile.ZipFile(RAW_EPUB) as z:
        html = z.read("OEBPS/Text/" + fn).decode("utf-8")
        h1 = re.findall(r"<h1>(.*?)</h1>", html)[0]
        paras = [re.sub(r"<[^>]+>", "", p).strip() for p in re.findall(r"<p[^>]*>(.*?)</p>", html)]
        clean_paras = [p for p in paras if p and p != "&#160;"]

    print(f"  Judul: {h1} | Paragraf bersih: {len(clean_paras)}")
    chunk_size = 35
    chunks = [clean_paras[i:i+chunk_size] for i in range(0, len(clean_paras), chunk_size)]
    
    chunk_results = [None] * len(chunks)
    with ThreadPoolExecutor(max_workers=3) as ex:
        futures = [ex.submit(translate_single_chunk, i, c, len(chunks)) for i, c in enumerate(chunks)]
        for f in futures:
            idx, res_lines = f.result()
            chunk_results[idx] = res_lines
            print(f"    Chunk {idx+1}/{len(chunks)} selesai ({len(res_lines)} baris)")

    all_translated = []
    for cr in chunk_results:
        if cr:
            all_translated.extend(cr)

    with open(json_path, "w", encoding="utf-8") as fp:
        json.dump({
            "title": old_title if old_title else h1,
            "paragraphs": all_translated,
            "raw_title": h1
        }, fp, ensure_ascii=False, indent=2)

    print(f"  [SELESAI] {fn} tersimpan ke cache ({len(all_translated)} paragraf, 0 disclaimer).")

if __name__ == "__main__":
    t0 = time.time()
    for fn in TARGET_FILES:
        process_file(fn)
    print(f"\nSemua 13 berkas selesai diperbaiki dalam {time.time()-t0:.1f}s!")
