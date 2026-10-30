#!/usr/bin/env python3
"""
Pipeline Penerjemah Novel Otomatis: Korean RAW EPUB -> Indonesian Literary EPUB
Menggunakan 9router API (ag/gemini-3.8-flash-high)
"""

import os
import sys
import re
import json
import time
import zipfile
import html
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(BASE_DIR, "cache_id")
os.makedirs(CACHE_DIR, exist_ok=True)

DEFAULT_RAW_EPUB = "/home/priz/novel_raw_conquered_heroine/Conquered_Heroine_RAW.epub"
DEFAULT_OUT_EPUB = os.path.join(BASE_DIR, "Conquered_Heroine_Indonesian_Complete.epub")
FALLBACK_DELIVERY_EPUB = "/home/priz/Conquered_Heroine_Indonesian_Complete.epub"

ROUTER_URL = "https://router.prizftm.my.id/v1/chat/completions"
MODEL_PRIMARY = "ag/gemini-3.8-flash-high"
MODEL_FALLBACK = "cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast"

REFUSAL_KEYWORDS = [
    "tidak dapat menerjemahkan", "konten seksual", "kebijakan keamanan",
    "kebijakan keselamatan", "memuat deskripsi aktivitas seksual", "seksual eksplisit",
    "pornografi", "materi dewasa", "i cannot translate", "as an ai", "i apologize"
]

def is_refusal(text):
    if not text or len(text.strip()) < 10:
        return True
    t_lower = text.lower()
    return any(k in t_lower for k in REFUSAL_KEYWORDS)

def get_api_key():
    key = os.environ.get("HERMES_CUSTOM_ROUTER_PRIZFTM_MY_ID_API_KEY")
    if key:
        return key.strip()
    
    # Try reading from config.yaml
    cfg_path = os.path.expanduser("~/.hermes/config.yaml")
    if os.path.exists(cfg_path):
        import yaml
        with open(cfg_path) as f:
            cfg = yaml.safe_load(f)
            model_info = cfg.get("model", {})
            if isinstance(model_info, dict):
                k = model_info.get("api_key")
                if k and not k.startswith("$"):
                    return k.strip()
    return None

API_KEY = get_api_key()

SYSTEM_PROMPT = """Kamu adalah penerjemah sastra profesional spesialis web novel Korea ke Bahasa Indonesia.
Pedoman Terjemahan:
1. Terjemahkan ke Bahasa Indonesia sastra novel yang luwes, hidup, mengalir alami, dan humanized (tidak kaku seperti Google Translate).
2. Karakter Utama & Nada Dialog:
   - Kim Si-yeon: Gadis tsundere (malu-malu tapi gengsi, sedikit judes tapi perhatian, sering terbata-bata saat salah tingkah).
   - Han Seo-jin: Teman masa kecil / karakter utama pria yang selalu nempel dan perhatian.
3. Istilah Subkultur & Game (Lokalisasi yang Tepat):
   - 미연시 (Miyeonsi) = game kencan / dating sim / galge
   - 남주 (Namju) = karakter utama pria / protagonis pria
   - 여주 (Yeoju) = karakter utama wanita / heroine
   - 절대함락 (Jeoldaehamrak) = penaklukan mutlak / pasti takluk
   - 패배히로인 (Paebae Heroine) = heroine yang kalah / losing heroine
   - 빙의 (Bing-ui) = transmigrasi / masuk ke tubuh karakter
   - 호감도 (Hogamdo) = tingkat kesukaan / poin afeksi
4. Aturan Format Output (WAJIB DIPATUHI):
   - Baris 1 HARUS: JUDUL: <Judul Bab dalam Bahasa Indonesia>
   - Baris berikutnya adalah paragraf-paragraf isi bab secara utuh dan berurutan.
   - Jangan menyatukan dialog karakter yang berbeda baris.
   - Jika ada tag penanda [IMG: ...], pertahankan persis seperti aslinya.
   - Jangan tambahkan catatan kaki, pembuka, atau penutup dari AI."""

def call_model_api(model, prompt, timeout=60):
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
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
    req = urllib.request.Request(ROUTER_URL, data=json.dumps(payload).encode("utf-8"), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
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
            return "".join(chunks).strip()
        else:
            clean_json = raw.split("data: [DONE]")[0].strip()
            data = json.loads(clean_json)
            return data["choices"][0]["message"]["content"].strip()

def robust_translate(prompt):
    try:
        res = call_model_api(MODEL_PRIMARY, prompt, timeout=45)
        if not is_refusal(res):
            return res
        print("    [CENSOR] Gemini mendeteksi adegan dewasa. Mengalihkan ke Llama 3.3 70B...", flush=True)
    except Exception:
        pass

    try:
        res_fb = call_model_api(MODEL_FALLBACK, prompt, timeout=60)
        lines = [l.strip() for l in res_fb.splitlines() if l.strip()]
        filtered = [l for l in lines if not is_refusal(l) and not l.startswith("```") and not l.startswith("Berikut")]
        return "\n".join(filtered)
    except Exception:
        return None

def parse_chapter_html(raw_html):
    title_m = re.search(r"<h1>(.*?)</h1>", raw_html, re.DOTALL)
    raw_title = title_m.group(1).strip() if title_m else ""
    raw_title = html.unescape(re.sub(r"<[^>]+>", "", raw_title))

    paragraphs = re.findall(r"<p[^>]*>(.*?)</p>", raw_html, re.DOTALL)
    clean_paras = []
    for p in paragraphs:
        img_m = re.search(r"<img[^>]+src=[\"\x27]([^\s\"\x27>]+)[\"\x27]", p)
        if img_m:
            clean_paras.append(f"[IMG: {img_m.group(1)}]")
        else:
            text = html.unescape(re.sub(r"<[^>]+>", "", p)).replace("\xa0", " ").strip()
            if text:
                clean_paras.append(text)
    return raw_title, clean_paras

def translate_chapter(chap_name, raw_html):
    cache_file = os.path.join(CACHE_DIR, f"{os.path.basename(chap_name)}.json")
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                if data.get("paragraphs"):
                    return chap_name, data["title"], data["paragraphs"], True
        except Exception:
            pass

    raw_title, paras = parse_chapter_html(raw_html)
    if not paras:
        return chap_name, raw_title, [], True

    prompt_body = f"JUDUL ASLI: {raw_title}\n\n" + "\n\n".join(paras)
    translated_text = robust_translate(f"Terjemahkan bab novel Korea berikut ke Bahasa Indonesia sesuai panduan:\n\n{prompt_body}")

    if not translated_text:
        return chap_name, raw_title, paras, False

    lines = [l.strip() for l in translated_text.splitlines() if l.strip()]
    id_title = raw_title
    id_paras = []
    for line in lines:
        if line.lower().startswith("judul:") or line.lower().startswith("**judul:"):
            clean_t = re.sub(r"^\*{0,2}judul:\s*", "", line, flags=re.IGNORECASE).rstrip("*").strip()
            if clean_t:
                id_title = clean_t
        else:
            id_paras.append(line)

    if not id_paras:
        id_paras = lines

    # Save to cache
    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump({"title": id_title, "paragraphs": id_paras, "raw_title": raw_title}, f, ensure_ascii=False, indent=2)

    return chap_name, id_title, id_paras, False

def assemble_epub(raw_epub_path, out_epub_path):
    print(f"\n[ASSEMBLY] Merakit kembali EPUB hasil translasi ke {out_epub_path}...", flush=True)
    work_dir = os.path.join(BASE_DIR, "epub_build_temp")
    if os.path.exists(work_dir):
        import shutil
        shutil.rmtree(work_dir)
    os.makedirs(work_dir, exist_ok=True)

    with zipfile.ZipFile(raw_epub_path, "r") as z:
        z.extractall(work_dir)

    # Read spine
    opf_path = os.path.join(work_dir, "OEBPS", "content.opf")
    if not os.path.exists(opf_path):
        opf_path = os.path.join(work_dir, "content.opf")

    with open(opf_path, "r", encoding="utf-8") as f:
        opf_text = f.read()

    # Update metadata
    opf_text = re.sub(r"<dc:title>.*?</dc:title>", "<dc:title>Menjadi Heroine Penaklukan Mutlak Game Dating Sim (미연시의 절대함락 히로인이 되었다)</dc:title>", opf_text)
    opf_text = re.sub(r"<dc:language>.*?</dc:language>", "<dc:language>id</dc:language>", opf_text)
    with open(opf_path, "w", encoding="utf-8") as f:
        f.write(opf_text)

    # Replace each translated chapter
    count_replaced = 0
    for cache_fn in os.listdir(CACHE_DIR):
        if not cache_fn.endswith(".json"):
            continue
        html_name = cache_fn[:-5]
        target_path = os.path.join(work_dir, "OEBPS", "Text", html_name)
        if not os.path.exists(target_path):
            target_path = os.path.join(work_dir, "Text", html_name)

        if os.path.exists(target_path):
            with open(os.path.join(CACHE_DIR, cache_fn), "r", encoding="utf-8") as f:
                cdata = json.load(f)
            
            c_title = html.escape(cdata.get("title", ""))
            paras_html = []
            for p in cdata.get("paragraphs", []):
                if p.startswith("[IMG: ") and p.endswith("]"):
                    img_src = p[6:-1].strip()
                    paras_html.append(f'<p class="calibre_img"><img src="{img_src}" alt="illustration" /></p>')
                else:
                    paras_html.append(f'<p class="calibre1">{html.escape(p)}</p>')
                paras_html.append('<p class="calibre1">&#160;</p>')

            new_html = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="id">
<head>
<meta http-equiv="Content-Type" content="text/html; charset=UTF-8" />
<title>{c_title}</title>
<link rel="stylesheet" type="text/css" href="../Styles/Stylesheet.css" />
</head>
<body>
<h1>{c_title}</h1>
<p>&#160;</p>
{"\n".join(paras_html)}
</body>
</html>
"""
            with open(target_path, "w", encoding="utf-8") as f:
                f.write(new_html)
            count_replaced += 1

    # 4. UPDATE OEBPS/toc.ncx WITH INDONESIAN LABELS
    toc_path = os.path.join(work_dir, "OEBPS", "toc.ncx")
    if os.path.exists(toc_path):
        with open(toc_path, "r", encoding="utf-8") as f:
            toc_xml = f.read()

        toc_xml = re.sub(r"<docTitle>\s*<text>.*?</text>\s*</docTitle>", "<docTitle><text>Menjadi Heroine Penaklukan Mutlak Game Dating Sim</text></docTitle>", toc_xml)
        root = ET.fromstring(toc_xml)
        ns = {"ncx": "http://www.daisy.org/z3986/2005/ncx/"}
        ET.register_namespace("", "http://www.daisy.org/z3986/2005/ncx/")

        # Build toc_titles mapping
        toc_titles = {}
        chap_num = 1
        extra_num = 1
        for n in range(14, 100):
            fn = f"chapter{n:04d}.html"
            cf = os.path.join(CACHE_DIR, f"{fn}.json")
            if os.path.exists(cf):
                with open(cf, "r", encoding="utf-8") as cfp:
                    d = json.load(cfp)
                t = d.get("title", "").strip()
                if fn == "chapter0092.html":
                    final_t = "Kata Penutup: Catatan Akhir Penulis"
                elif n >= 93:
                    clean_t = t.replace("Cerita Tambahan)", "").replace("외전)", "").strip()
                    final_t = f"Cerita Tambahan {extra_num}: {clean_t}"
                    extra_num += 1
                else:
                    final_t = f"Bab {chap_num}: {t}"
                    chap_num += 1
                toc_titles[f"Text/{fn}"] = final_t

        for p in root.findall(".//ncx:navPoint", ns):
            c_elem = p.find("ncx:content", ns)
            if c_elem is not None:
                src = c_elem.attrib.get("src", "")
                if src in toc_titles:
                    lbl_elem = p.find("ncx:navLabel/ncx:text", ns)
                    if lbl_elem is not None:
                        lbl_elem.text = toc_titles[src]

        new_toc_str = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")
        with open(toc_path, "w", encoding="utf-8") as f:
            f.write(new_toc_str)
        print("[ASSEMBLY] Berhasil memperbarui daftar bab (TOC) di toc.ncx ke Bahasa Indonesia.", flush=True)

    # Re-pack EPUB
    with zipfile.ZipFile(out_epub_path, "w") as zout:
        mimetype_path = os.path.join(work_dir, "mimetype")
        if os.path.exists(mimetype_path):
            zout.write(mimetype_path, "mimetype", compress_type=zipfile.ZIP_STORED)
        for root, dirs, files in os.walk(work_dir):
            dirs.sort()
            for file in sorted(files):
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, work_dir)
                if rel_path == "mimetype":
                    continue
                zout.write(full_path, rel_path, compress_type=zipfile.ZIP_DEFLATED)

    # Copy to fallback delivery
    import shutil
    shutil.copy2(out_epub_path, FALLBACK_DELIVERY_EPUB)
    print(f"[SUCCESS] Berkas EPUB siap: {out_epub_path} ({os.path.getsize(out_epub_path)} bytes)", flush=True)
    print(f"[SUCCESS] Salinan pengiriman: {FALLBACK_DELIVERY_EPUB}", flush=True)

def run_translation(max_workers=2, limit=None):
    if not API_KEY:
        print("[ERROR] API Key tidak ditemukan. Pastikan HERMES_CUSTOM_ROUTER_PRIZFTM_MY_ID_API_KEY terpasang.")
        sys.exit(1)

    print(f"[*] Membaca berkas master EPUB: {DEFAULT_RAW_EPUB}")
    with zipfile.ZipFile(DEFAULT_RAW_EPUB, "r") as epub:
        opf = epub.read("OEBPS/content.opf").decode("utf-8")
        root = ET.fromstring(opf)
        ns = {"opf": "http://www.idpf.org/2007/opf"}
        manifest = {item.get("id"): item.get("href") for item in root.findall(".//opf:item", ns)}
        spine = [manifest[itemref.get("idref")] for itemref in root.findall(".//opf:itemref", ns) if itemref.get("idref") in manifest]

        # Filter story chapters (chapter0014.html s.d. chapter0099.html)
        target_items = [s for s in spine if "chapter0" in s]
        if limit:
            target_items = target_items[:limit]

        print(f"[*] Total bab yang akan diproses: {len(target_items)} bab (Workers: {max_workers})")

        tasks = []
        for s in target_items:
            path = "OEBPS/" + s if not s.startswith("OEBPS/") else s
            raw_html = epub.read(path).decode("utf-8", errors="ignore")
            tasks.append((s, raw_html))

    completed = 0
    cached_count = 0
    t0 = time.time()

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(translate_chapter, t[0], t[1]): t[0] for t in tasks}
        for future in as_completed(futures):
            chap_name = futures[future]
            try:
                name, title, paras, was_cached = future.result()
                completed += 1
                if was_cached:
                    cached_count += 1
                    status_tag = "[CACHE]"
                else:
                    status_tag = "[TRANSLATED]"
                
                elapsed = time.time() - t0
                pct = (completed / len(tasks)) * 100
                print(f"{status_tag} ({completed}/{len(tasks)} - {pct:.1f}%) {name} -> {title} [{len(paras)} paragraf] ({elapsed:.1f}s)", flush=True)
            except Exception as e:
                print(f"[ERROR] {chap_name}: {e}", flush=True)

    print(f"\n[*] Selesai menerjemahkan {completed} bab ({cached_count} dari cache). Waktu total: {time.time()-t0:.2f}s", flush=True)
    assemble_epub(DEFAULT_RAW_EPUB, DEFAULT_OUT_EPUB)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Penerjemah Novel Korea EPUB via 9router")
    parser.add_argument("--workers", type=int, default=2, help="Jumlah thread worker paralel (default: 2)")
    parser.add_argument("--limit", type=int, default=None, help="Batas jumlah bab untuk uji coba")
    parser.add_argument("--build-only", action="store_true", help="Hanya merakit ulang EPUB dari cache tanpa translasi")
    args = parser.parse_args()

    if args.build_only:
        assemble_epub(DEFAULT_RAW_EPUB, DEFAULT_OUT_EPUB)
    else:
        run_translation(max_workers=args.workers, limit=args.limit)
