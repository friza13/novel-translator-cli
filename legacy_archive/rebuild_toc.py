import zipfile, xml.etree.ElementTree as ET, os, json, re, html, shutil

BASE_DIR = "/home/priz/Documents/TL_script_novel"
CACHE_DIR = os.path.join(BASE_DIR, "cache_id")
RAW_EPUB = "/home/priz/novel_raw_conquered_heroine/Conquered_Heroine_RAW.epub"
OUT_EPUB = os.path.join(BASE_DIR, "Conquered_Heroine_Indonesian_Complete.epub")
FALLBACK_EPUB = "/home/priz/Conquered_Heroine_Indonesian_Complete.epub"

# 1. Ensure 14 notices are in cache
notices_data = [
    ("chapternotice_0000.html", "Pemberitahuan: Besok Cerita Tambahan Mungkin Rilis...!", [
        "Besok... sudah dewasa...!",
        "...Kalau memungkinkan, aku akan segera mengunggahnya...!"
    ]),
    ("chapternotice_0001.html", "Pemberitahuan: Promosi Karya Baru...?", [
        "Serialisasi 'Aku Menjadi Teman Masa Kecil di Dalam Novel' sudah dimulai...!",
        "Kali ini aku akan berjuang sampai tamat...!",
        "[IMG: ../Images/1.webp]"
    ]),
    ("chapternotice_0002.html", "Pemberitahuan: Ilustrasi Terakhir Telah Rilis (Kim Si-yeon)", [
        "Ini adalah ilustrasi pernikahan Kim Si-yeon dengan gaun pengantin...!",
        "[IMG: ../Images/2.webp]"
    ]),
    ("chapternotice_0003.html", "Pemberitahuan: Desain Karakter Han Seo-jin Telah Rilis", [
        "Keren, kan? Ganteng, kan!",
        "[IMG: ../Images/3.webp]"
    ]),
    ("chapternotice_0004.html", "Pemberitahuan: Emotikon Jeoldaehamrak Telah Rilis!", [
        "Emotikon resmi Jeoldaehamrak sudah hadir!",
        "[IMG: ../Images/4.webp]"
    ]),
    ("chapternotice_0005.html", "Pemberitahuan: Menerima Fanart...", [
        "Aku menerima fanart... tapi....",
        "Ini bukan esai pribadi, lho!",
        "[IMG: ../Images/5.webp]"
    ]),
    ("chapternotice_0006.html", "Pemberitahuan: Perubahan Jadwal Rilis", [
        "Senin / Rabu / Jumat / Minggu = Minimal 1 bab",
        "Selasa / Kamis / Sabtu = Rilis tidak berkala (istirahat/bonus)"
    ]),
    ("chapternotice_0007.html", "Pemberitahuan: \"H-harus seperti ini...?\"", [
        "\"...Nggak nyangka kamu beneran bakal melakukannya.\"",
        "\"K-kan kamu yang nyuruh, dasar bodoh...!\"",
        "[IMG: ../Images/6.webp]"
    ]),
    ("chapternotice_0008.html", "Pemberitahuan: Sekarang Aku Sangat Malu", [
        "Karena ini hari pertama kuliah, ada tugas perkenalan diri lewat presentasi PowerPoint.",
        "Jurusan saya adalah Desain Webtoon, jadi saya memasukkan gambar ilustrator favorit dan emotikon...",
        "[IMG: ../Images/7.webp]"
    ]),
    ("chapternotice_0009.html", "Pemberitahuan: Ilustrasi Baru Telah Rilis!", [
        "Ilustrasi baru Kim Si-yeon telah rilis!",
        "[IMG: ../Images/8.webp]"
    ]),
    ("chapternotice_0010.html", "Pemberitahuan: Ilustrasi Baru Telah Rilis!", [
        "Ini adalah adegan saat mereka berada di bioskop!",
        "[IMG: ../Images/9.webp]"
    ]),
    ("chapternotice_0011.html", "Pemberitahuan: 1.000 Bookmark Tercapai! Horeee", [
        "...Sebenarnya sudah tercapai kemarin sih, tapi pokoknya berhasil! Horeee!",
        "[IMG: ../Images/10.webp]"
    ]),
    ("chapternotice_0012.html", "Pemberitahuan: Hadiah dari Master!", [
        "Hehee....",
        "[IMG: ../Images/11.webp]"
    ]),
    ("chapternotice_0013.html", "Pemberitahuan: Masuk Status Plus!", [
        "Ayo meluncur!!!!!"
    ])
]

for fn, title, paras in notices_data:
    cf = os.path.join(CACHE_DIR, f"{fn}.json")
    with open(cf, "w", encoding="utf-8") as f:
        json.dump({"title": title, "paragraphs": paras, "raw_title": title}, f, ensure_ascii=False, indent=2)

print("Saved all 14 notices to cache.")

# 2. Build full chapter titles dictionary for TOC
toc_titles = {}
for fn, title, _ in notices_data:
    toc_titles[f"Text/{fn}"] = title

chap_num = 1
extra_num = 1
for n in range(14, 100):
    fn = f"chapter{n:04d}.html"
    json_path = os.path.join(CACHE_DIR, f"{fn}.json")
    if os.path.exists(json_path):
        with open(json_path) as f:
            d = json.load(f)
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

print(f"Total mapped TOC titles: {len(toc_titles)}")

# 3. Extract and modify EPUB
work_dir = os.path.join(BASE_DIR, "epub_build_temp")
if os.path.exists(work_dir):
    shutil.rmtree(work_dir)
os.makedirs(work_dir, exist_ok=True)

with zipfile.ZipFile(RAW_EPUB, "r") as z:
    z.extractall(work_dir)

# Update content.opf
opf_path = os.path.join(work_dir, "OEBPS", "content.opf")
with open(opf_path, "r", encoding="utf-8") as f:
    opf_text = f.read()

opf_text = re.sub(r"<dc:title>.*?</dc:title>", "<dc:title>Menjadi Heroine Penaklukan Mutlak Game Dating Sim (미연시의 절대함락 히로인이 되었다)</dc:title>", opf_text)
opf_text = re.sub(r"<dc:language>.*?</dc:language>", "<dc:language>id</dc:language>", opf_text)
with open(opf_path, "w", encoding="utf-8") as f:
    f.write(opf_text)

# Update HTML files
count_replaced = 0
for cache_fn in os.listdir(CACHE_DIR):
    if not cache_fn.endswith(".json"):
        continue
    html_name = cache_fn[:-5]
    target_path = os.path.join(work_dir, "OEBPS", "Text", html_name)
    if os.path.exists(target_path):
        with open(os.path.join(CACHE_DIR, cache_fn), "r", encoding="utf-8") as f:
            cdata = json.load(f)
        
        # Determine heading
        heading = toc_titles.get(f"Text/{html_name}", cdata.get("title", ""))
        c_title = html.escape(heading)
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

print(f"Replaced {count_replaced} HTML files.")

# Update cover.html text
cover_html_path = os.path.join(work_dir, "OEBPS", "Text", "cover.html")
if os.path.exists(cover_html_path):
    cover_html = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="id">
<head>
<meta http-equiv="Content-Type" content="text/html; charset=UTF-8" />
<title>Menjadi Heroine Penaklukan Mutlak Game Dating Sim</title>
<link rel="stylesheet" type="text/css" href="../Styles/Stylesheet.css" />
</head>
<body>
<h1>Menjadi Heroine Penaklukan Mutlak Game Dating Sim</h1>
<h2>(미연시의 절대함락 히로인이 되었다)</h2>
<p>&#160;</p>
<p class="calibre1"><strong>Penulis:</strong> Han Si-yeon (한시연)</p>
<p class="calibre1"><strong>Genre:</strong> Romansa, Modern, Transmigrasi, Tsundere, Teman Masa Kecil, TS, Komedi</p>
<p class="calibre1"><strong>Status:</strong> Tamat (완결 - 86 Bab Lengkap)</p>
<p class="calibre1"><strong>Terjemahan:</strong> Bahasa Indonesia Sastra (Luwes & Humanized)</p>
<p>&#160;</p>
<h3>Sinopsis</h3>
<p class="calibre1">Aku bereinkarnasi menjadi heroine yang di rute mana pun pasti akan takluk dan jatuh cinta pada protagonis pria...</p>
<p class="calibre1">Tapi masalahnya, aku terbangun di 12 tahun sebelum timeline cerita game dimulai!</p>
<p class="calibre1">Baguslah kalau begitu. Aku cuma perlu menjaga jarak dan tidak akan pernah jatuh cinta pada siapa pun.</p>
<p class="calibre1">...Lalu kenapa Han Seo-jin si protagonis itu sudah duduk di sebelahku di bus jemputan taman kanak-kanak?!</p>
</body>
</html>
"""
    with open(cover_html_path, "w", encoding="utf-8") as f:
        f.write(cover_html)
    print("Updated cover.html to Indonesian.")

# 4. UPDATE OEBPS/toc.ncx WITH INDONESIAN LABELS!
toc_path = os.path.join(work_dir, "OEBPS", "toc.ncx")
if os.path.exists(toc_path):
    with open(toc_path, "r", encoding="utf-8") as f:
        toc_xml = f.read()

    # Update docTitle
    toc_xml = re.sub(r"<docTitle>\s*<text>.*?</text>\s*</docTitle>", "<docTitle><text>Menjadi Heroine Penaklukan Mutlak Game Dating Sim</text></docTitle>", toc_xml)

    # Parse XML and update each navPoint text
    root = ET.fromstring(toc_xml)
    ns = {"ncx": "http://www.daisy.org/z3986/2005/ncx/"}
    ET.register_namespace("", "http://www.daisy.org/z3986/2005/ncx/")

    updated_pts = 0
    for p in root.findall(".//ncx:navPoint", ns):
        c_elem = p.find("ncx:content", ns)
        if c_elem is not None:
            src = c_elem.attrib.get("src", "")
            if src in toc_titles:
                lbl_elem = p.find("ncx:navLabel/ncx:text", ns)
                if lbl_elem is not None:
                    lbl_elem.text = toc_titles[src]
                    updated_pts += 1

    # Write back XML
    new_toc_str = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")
    with open(toc_path, "w", encoding="utf-8") as f:
        f.write(new_toc_str)
    print(f"Updated {updated_pts} navPoint labels in toc.ncx to Indonesian!")

# 5. Re-pack EPUB
with zipfile.ZipFile(OUT_EPUB, "w") as zout:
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

shutil.copy2(OUT_EPUB, FALLBACK_EPUB)
print(f"SUCCESS: Assembled updated EPUB: {OUT_EPUB} ({os.path.getsize(OUT_EPUB)} bytes)")
print(f"SUCCESS: Fallback delivery updated: {FALLBACK_EPUB}")
