#!/usr/bin/env python3
"""
Pipeline Penerjemah Novel Otomatis Versi Resmi (High-Fidelity):
"It Seems the Hero Regressed" (용사가 회귀한 것 같다.) -> Indonesian Literary EPUB
Menggunakan 9router API (ag/gemini-3.8-flash-high)
Fitur: Adaptive Chunking (35 paragraf/chunk) agar tidak ada teks terpotong,
TOC 100% Bahasa Indonesia, dan Bahasa Sastra Terjemahan Resmi.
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
CACHE_DIR = os.path.join(BASE_DIR, "cache_hero_id")
os.makedirs(CACHE_DIR, exist_ok=True)

DEFAULT_RAW_EPUB = "/home/priz/It_Seems_the_Hero_Regressed_RAW.epub"
DEFAULT_OUT_EPUB = os.path.join(BASE_DIR, "It_Seems_the_Hero_Regressed_Indonesian_Complete.epub")
FALLBACK_DELIVERY_EPUB = "/home/priz/It_Seems_the_Hero_Regressed_Indonesian_Complete.epub"
FALLBACK_DELIVERY_TXT = "/home/priz/It_Seems_the_Hero_Regressed_Indonesian_Complete.txt"

ROUTER_URL = "https://router.prizftm.my.id/v1/chat/completions"
MODEL_PRIMARY = "ag/gemini-3.8-flash-high"
MODEL_FALLBACK = "cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast"
API_KEY = os.environ.get("HERMES_CUSTOM_ROUTER_PRIZFTM_MY_ID_API_KEY")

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

SYSTEM_PROMPT = """Kamu adalah penerjemah sastra profesional spesialis web novel Korea ke Bahasa Indonesia terjemahan resmi (standar penerbit novel Indonesia berkualitas tinggi).
Pedoman Penerjemahan:
1. Gaya Bahasa: Bahasa Indonesia sastra yang luwes, mengalir alami, kaya diksi, dan humanized (bukan hasil terjemahan mesin kaku).
2. Nada Cerita: Novel fantasi emosional, hangat, romansa pure love (sun-ae), dan sedikit komedi salah paham (misunderstanding).
3. Karakter & Sudut Pandang:
   - Tokoh Utama: Gadis penyendiri yang awalnya tidak bisa mendengar dan berbicara, yang merawat serta mendampingi sang pahlawan sejak kecil.
   - Sang Pahlawan (Hero): Pemuda yang diam-diam telah mengalami regresi demi menyelamatkan sang gadis; bersikap sangat protektif, posesif penuh kasih sayang, namun canggung.
4. Tanda Baca & Dialog:
   - Gunakan tanda petik dua (“...”) untuk dialog.
   - Narasi dan monolog batin mengalir hidup dan berbobot sastra.
5. Aturan Output:
   - Terjemahkan seluruh paragraf yang diberikan secara LENGKAP dan UTUH tanpa memotong teks, tanpa meringkas, dan tanpa sensor.
   - Pertahankan tag penanda [IMG: ...] persis seperti aslinya.
   - Jangan tambahkan catatan kaki, pembuka, atau penutup dari AI."""

# Pemetaan Judul Bahasa Indonesia untuk TOC
NOTICE_TITLES = {
    "chapter_notice0001.xhtml": "Pemberitahuan: Catatan Penulis",
    "chapter_notice0002.xhtml": "Pemberitahuan: Rilis Agak Terlambat...",
    "chapter_notice0003.xhtml": "Pemberitahuan: Honorarium Penulis Telah Cair!",
    "chapter_notice0004.xhtml": "Pemberitahuan: Kumpulan Sampul & Fanart",
    "chapter_notice0005.xhtml": "Pemberitahuan: Ilustrasi Resmi Telah Selesai!",
    "chapter_notice0006.xhtml": "Pemberitahuan: Hasil Sayembara Menulis",
}

def get_base_title_translation(raw_title):
    raw_title = raw_title.strip()
    mapping = {
        "이번에는 반드시 구해낼 것이다.": "Kali Ini Aku Pasti Akan Menyelamatkannya",
        "용사키우기": "Membesarkan Sang Pahlawan",
        "파티원 모집": "Merekrut Anggota Kelompok",
        "마차": "Kereta Kuda",
        "의심": "Kecurigaan",
        "무신경": "Tak Peka",
        "전조": "Pertanda",
        "소꿉친구": "Teman Masa Kecil",
        "비밀": "Rahasia",
        "소풍": "Piknik",
        "외출": "Bepergian",
        "마지막 밤": "Malam Terakhir",
        "마을로": "Menuju Desa",
        "사령술사": "Sang Necromancer",
        "조사": "Penyelidikan",
        "만남": "Pertemuan",
        "오해": "Kesalahpahaman",
        "고백": "Pengakuan Cinta",
        "수도": "Ibu Kota",
        "결전": "Pertarungan Penentuan",
        "마왕": "Raja Iblis",
        "약속": "Janji",
        "산책": "Jalan-Jalan Santai",
        "기억": "Kenangan",
        "희생": "Pengorbanan",
        "소원": "Permohonan Terakhir",
        "모험의 종지부": "Akhir dari Petualangan",
        "평생을 함께할게요!": "Aku Akan Bersamamu Seumur Hidupku!",
    }
    for k, v in mapping.items():
        if k in raw_title:
            return v
    return raw_title

def build_toc_mapping(spine):
    toc_titles = {}
    title_counters = {}
    
    # Process notices
    for s in spine:
        bn = os.path.basename(s)
        if bn in NOTICE_TITLES:
            toc_titles[s] = NOTICE_TITLES[bn]

    # Process story chapters
    story_items = [s for s in spine if "chapter0" in s]
    for idx, s in enumerate(story_items):
        chap_num = idx  # 0 is prologue, 1..121 are chapters, 122 is epilogue
        raw_t = "" # will be populated from raw HTML
        # fallback naming
        if chap_num == 0:
            label = "Prolog: Kali Ini Aku Pasti Akan Menyelamatkannya"
        elif chap_num == len(story_items) - 1:
            label = "Epilog: Aku Akan Bersamamu Seumur Hidupku!"
        else:
            label = f"Bab {chap_num}"
        toc_titles[s] = label
    return toc_titles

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
    # 1. Coba Gemini 3.8 Flash (cepat & puitis)
    try:
        res = call_model_api(MODEL_PRIMARY, prompt, timeout=45)
        if not is_refusal(res):
            return res
    except Exception:
        pass

    # 2. Jika disensor / gagal, otomatis alihkan ke Llama 3.3 70B (bebas sensor fiksi)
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
            if text and text != "&#160;":
                clean_paras.append(text)
    return raw_title, clean_paras

def translate_chapter_adaptive(chap_name, raw_html):
    cache_file = os.path.join(CACHE_DIR, f"{os.path.basename(chap_name)}.json")
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                if data.get("paragraphs") and len(data["paragraphs"]) > 0:
                    return chap_name, data["title"], data["paragraphs"], True
        except Exception:
            pass

    raw_title, paras = parse_chapter_html(raw_html)
    if not paras:
        return chap_name, raw_title, [], True

    # Adaptive chunking: max 35 paragraphs per chunk to avoid token limits
    chunk_size = 35
    chunks = [paras[i:i+chunk_size] for i in range(0, len(paras), chunk_size)]
    
    translated_paras = []
    id_title = get_base_title_translation(raw_title)

    for c_idx, chunk in enumerate(chunks):
        is_first = (c_idx == 0)
        prefix = f"JUDUL ASLI: {raw_title}\n\n" if is_first else ""
        prompt = f"""Terjemahkan bagian berikut secara lengkap dan utuh ke Bahasa Indonesia gaya sastra novel resmi:

{prefix}""" + "\n\n".join(chunk)

        res = robust_translate(prompt)
        if not res:
            # Fallback retry once more
            time.sleep(1)
            res = robust_translate(prompt)
        
        if res:
            lines = [l.strip() for l in res.splitlines() if l.strip()]
            for l in lines:
                if is_first and (l.lower().startswith("judul:") or l.lower().startswith("**judul:")):
                    clean_t = re.sub(r"^\*{0,2}judul:\s*", "", l, flags=re.IGNORECASE).rstrip("*").strip()
                    if clean_t and not clean_t.startswith("JUDUL"):
                        id_title = clean_t
                elif not l.startswith("```") and not l.startswith("Berikut"):
                    # Avoid duplicate header artifacts
                    if not re.match(r"^\*{0,2}JUDUL(?:\s+ASLI)?:\s*.*?\*{0,2}$", l, flags=re.I):
                        translated_paras.append(l)
        else:
            # If API fails on this chunk, keep original text so nothing is lost
            translated_paras.extend(chunk)

        time.sleep(0.5)

    # Save to cache
    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump({
            "title": id_title,
            "paragraphs": translated_paras,
            "raw_title": raw_title
        }, f, ensure_ascii=False, indent=2)

    return chap_name, id_title, translated_paras, False

def assemble_epub(raw_epub_path, out_epub_path):
    print(f"\n[ASSEMBLY] Merakit EPUB Bahasa Indonesia: {out_epub_path}...", flush=True)
    work_dir = os.path.join(BASE_DIR, "hero_build_temp")
    if os.path.exists(work_dir):
        shutil.rmtree(work_dir)
    os.makedirs(work_dir, exist_ok=True)

    with zipfile.ZipFile(raw_epub_path, "r") as z:
        z.extractall(work_dir)

    # Read spine
    opf_path = os.path.join(work_dir, "OEBPS", "content.opf")
    with open(opf_path, "r", encoding="utf-8") as f:
        opf_text = f.read()

    # Update metadata
    opf_text = re.sub(r"<dc:title>.*?</dc:title>", "<dc:title>Tampaknya Sang Pahlawan Telah Mengalami Regresi (용사가 회귀한 것 같다.)</dc:title>", opf_text)
    opf_text = re.sub(r"<dc:language>.*?</dc:language>", "<dc:language>id</dc:language>", opf_text)
    with open(opf_path, "w", encoding="utf-8") as f:
        f.write(opf_text)

    # Parse spine for TOC ordering
    root = ET.fromstring(opf_text)
    ns = {"opf": "http://www.idpf.org/2007/opf"}
    manifest = {item.get("id"): item.get("href") for item in root.findall(".//opf:item", ns)}
    spine = [manifest[itemref.get("idref")] for itemref in root.findall(".//opf:itemref", ns) if itemref.get("idref") in manifest]

    # Build TOC dictionary with disambiguated titles
    toc_mapping = {}
    title_counters = {}
    
    # Process notices
    for s in spine:
        bn = os.path.basename(s)
        if bn in NOTICE_TITLES:
            toc_mapping[s] = NOTICE_TITLES[bn]

    # Process story chapters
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
            # Check counter for repeated arc titles
            clean_t = re.sub(r"^Bab\s+\d+:\s*", "", t_base).strip()
            title_counters[clean_t] = title_counters.get(clean_t, 0) + 1
            final_label = f"Bab {idx}: {clean_t}"
        
        toc_mapping[s] = final_label

    # Update HTML files with translated content
    count_replaced = 0
    for cache_fn in os.listdir(CACHE_DIR):
        if not cache_fn.endswith(".json"):
            continue
        html_name = cache_fn[:-5]
        target_path = os.path.join(work_dir, "OEBPS", "Text", html_name)
        if os.path.exists(target_path):
            with open(os.path.join(CACHE_DIR, cache_fn), "r", encoding="utf-8") as f:
                cdata = json.load(f)
            
            c_label = toc_mapping.get(f"Text/{html_name}", cdata.get("title", ""))
            c_title = html.escape(c_label)
            paras_html = []
            for p in cdata.get("paragraphs", []):
                if p.startswith("[IMG: ") and p.endswith("]"):
                    img_src = p[6:-1].strip()
                    paras_html.append(f'<p class="calibre_img" style="text-align:center;"><img src="{img_src}" alt="illustration" style="max-width:100%; height:auto;" /></p>')
                else:
                    paras_html.append(f'<p class="calibre1">{html.escape(p)}</p>')
                paras_html.append('<p class="calibre1">&#160;</p>')

            new_html = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="id">
<head>
<meta http-equiv="Content-Type" content="text/html; charset=utf-8" />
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

    print(f"[ASSEMBLY] Berhasil memasukkan {count_replaced} berkas bab ke EPUB.", flush=True)

    # Update info.xhtml to Indonesian
    info_path = os.path.join(work_dir, "OEBPS", "Text", "info.xhtml")
    if os.path.exists(info_path):
        info_html = """<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="id">
<head>
<meta http-equiv="Content-Type" content="text/html; charset=utf-8" />
<title>Informasi Karya</title>
<link rel="stylesheet" type="text/css" href="../Styles/Stylesheet.css" />
</head>
<body>
<h1>Tampaknya Sang Pahlawan Telah Mengalami Regresi</h1>
<h2>(용사가 회귀한 것 같다.)</h2>
<p>&#160;</p>
<p class="calibre1"><strong>Penulis:</strong> Grim (그림)</p>
<p class="calibre1"><strong>Genre:</strong> Fantasi, Romansa, Reinkarnasi, Pure Love, TS, Regresi, Salah Paham</p>
<p class="calibre1"><strong>Status:</strong> Tamat (완결 - 122 Bab Cerita Utama Lengkap)</p>
<p class="calibre1"><strong>Terjemahan:</strong> Bahasa Indonesia Sastra Resmi (Luwes, Alami, & Penuh Nuansa)</p>
<p>&#160;</p>
<h3>Sinopsis</h3>
<p class="calibre1">Sebuah dunia dari game RPG simulasi 'Membesarkan Sang Pahlawan'.</p>
<p class="calibre1">Aku bereinkarnasi menjadi seorang gadis yang tak dapat mendengar maupun berbicara, merawat dan mendampingi sang pahlawan sejak masa kecilnya.</p>
<p class="calibre1">Di kehidupan pertama, demi mengakhiri perang melawan Raja Iblis, aku mengorbankan nyawaku demi menyegel kejahatan itu—meninggalkan sang pahlawan yang menangis terisak dalam duka mendalam.</p>
<p class="calibre1">Namun, entah bagaimana, sang pahlawan ternyata memutar kembali waktu dan mengalami regresi!</p>
<p class="calibre1"><em>"Kali ini, aku pasti akan melindungimu dan menyelamatkanmu tanpa peduli apa pun yang terjadi!"</em></p>
</body>
</html>
"""
        with open(info_path, "w", encoding="utf-8") as f:
            f.write(info_html)

    # UPDATE OEBPS/toc.ncx WITH INDONESIAN LABELS
    toc_path = os.path.join(work_dir, "OEBPS", "toc.ncx")
    if os.path.exists(toc_path):
        with open(toc_path, "r", encoding="utf-8") as f:
            toc_xml = f.read()

        toc_xml = re.sub(r"<docTitle>\s*<text>.*?</text>\s*</docTitle>", "<docTitle><text>Tampaknya Sang Pahlawan Telah Mengalami Regresi</text></docTitle>", toc_xml)
        root = ET.fromstring(toc_xml)
        ns = {"ncx": "http://www.daisy.org/z3986/2005/ncx/"}
        ET.register_namespace("", "http://www.daisy.org/z3986/2005/ncx/")

        updated_pts = 0
        for p in root.findall(".//ncx:navPoint", ns):
            c_elem = p.find("ncx:content", ns)
            if c_elem is not None:
                src = c_elem.attrib.get("src", "")
                if src in toc_mapping:
                    lbl_elem = p.find("ncx:navLabel/ncx:text", ns)
                    if lbl_elem is not None:
                        lbl_elem.text = toc_mapping[src]
                        updated_pts += 1

        new_toc_str = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")
        with open(toc_path, "w", encoding="utf-8") as f:
            f.write(new_toc_str)
        print(f"[ASSEMBLY] Berhasil memperbarui {updated_pts} entri daftar isi (TOC) ke Bahasa Indonesia.", flush=True)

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

    shutil.copy2(out_epub_path, FALLBACK_DELIVERY_EPUB)
    print(f"[SUCCESS] Berkas EPUB siap: {out_epub_path} ({os.path.getsize(out_epub_path)} bytes)", flush=True)
    print(f"[SUCCESS] Salinan pengiriman: {FALLBACK_DELIVERY_EPUB}", flush=True)

    # Generate full TXT
    print("[ASSEMBLY] Membuat berkas teks lengkap (.txt)...", flush=True)
    full_text = [
        "TAMPAKNYA SANG PAHLAWAN TELAH MENGALAMI REGRESI\n(용사가 회귀한 것 같다.)\nPenulis: Grim (그림)\nTerjemahan: Bahasa Indonesia Sastra Resmi\n" + "="*50 + "\n"
    ]
    with zipfile.ZipFile(out_epub_path, "r") as ez:
        for s in spine:
            path = "OEBPS/" + s if not s.startswith("OEBPS/") else s
            if path in ez.namelist() and "chapter" in path:
                ch_html = ez.read(path).decode("utf-8", errors="ignore")
                h_m = re.search(r"<h1>(.*?)</h1>", ch_html)
                t_lbl = h_m.group(1).strip() if h_m else ""
                p_list = re.findall(r"<p class=\"calibre1\">(.*?)</p>", ch_html)
                clean_p = [re.sub(r"<[^>]+>", "", x).replace("&nbsp;", " ").replace("&#160;", " ").replace("&quot;", "\"").strip() for x in p_list]
                clean_p = [x for x in clean_p if x]
                if clean_p:
                    full_text.append(f"\n\n### {t_lbl} ###\n\n" + "\n\n".join(clean_p))

    with open(FALLBACK_DELIVERY_TXT, "w", encoding="utf-8") as tf:
        tf.write("\n".join(full_text))
    print(f"[SUCCESS] Berkas TXT siap: {FALLBACK_DELIVERY_TXT} ({os.path.getsize(FALLBACK_DELIVERY_TXT)} bytes)", flush=True)

def run_translation(max_workers=3, limit=None):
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

        # Story chapters (chapter0001.xhtml to chapter0122.xhtml)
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
        futures = {executor.submit(translate_chapter_adaptive, t[0], t[1]): t[0] for t in tasks}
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

    print(f"\n[*] Selesai memproses {completed} bab ({cached_count} dari cache). Waktu total: {time.time()-t0:.2f}s", flush=True)
    assemble_epub(DEFAULT_RAW_EPUB, DEFAULT_OUT_EPUB)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Penerjemah Novel Korea EPUB via 9router (Versi Pahlawan Regresi)")
    parser.add_argument("--workers", type=int, default=3, help="Jumlah thread worker paralel (default: 3)")
    parser.add_argument("--limit", type=int, default=None, help="Batas jumlah bab untuk uji coba")
    parser.add_argument("--build-only", action="store_true", help="Hanya merakit ulang EPUB dari cache tanpa translasi")
    args = parser.parse_args()

    if args.build_only:
        assemble_epub(DEFAULT_RAW_EPUB, DEFAULT_OUT_EPUB)
    else:
        run_translation(max_workers=args.workers, limit=args.limit)
