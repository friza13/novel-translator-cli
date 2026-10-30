import zipfile, xml.etree.ElementTree as ET, os, json, re, html, shutil

BASE_DIR = "/home/priz/Documents/TL_script_novel"
CACHE_DIR = os.path.join(BASE_DIR, "cache_hero_id")
RAW_EPUB = "/home/priz/It_Seems_the_Hero_Regressed_RAW.epub"
OUT_EPUB = os.path.join(BASE_DIR, "It_Seems_the_Hero_Regressed_Indonesian_Complete.epub")
FALLBACK_EPUB = "/home/priz/It_Seems_the_Hero_Regressed_Indonesian_Complete.epub"
FALLBACK_TXT = "/home/priz/It_Seems_the_Hero_Regressed_Indonesian_Complete.txt"

# Master Korean to Indonesian Title Mapping
TITLE_TRANSLATION_MAP = {
    "이번에는 반드시 구해낼 것이다.": "Kali Ini Aku Pasti Akan Menyelamatkannya",
    "용사키우기": "Membesarkan Sang Pahlawan",
    "파티원 모집": "Merekrut Anggota Kelompok",
    "마차": "Kereta Kuda",
    "의심": "Kecurigaan",
    "무신경": "Tak Peka",
    "의뢰": "Permintaan Misi",
    "다짐": "Janji Hati",
    "플라니아": "Kota Plania",
    "사고": "Insiden Tak Terduga",
    "라티칸": "Kota Ratikan",
    "업보": "Karma",
    "비밀": "Rahasia",
    "나들이": "Pelesiran",
    "야반도주": "Kabur Tengah Malam",
    "마지막 밤": "Malam Terakhir",
    "마을로": "Menuju Desa",
    "사령술사": "Sang Necromancer",
    "고민": "Keraguan Hati",
    "축제": "Festival",
    "축제의 밤": "Malam Festival",
    "튜토리얼의 끝": "Akhir dari Tutorial",
    "에르메스": "Pertemuan dengan Hermes",
    "도움": "Pertolongan",
    "루릴": "Ruril",
    "진심": "Kesungguhan Hati",
    "후처리": "Penanganan Masalah",
    "후처리..": "Penanganan Masalah",
    "선물": "Hadiah",
    "놀이공원": "Taman Hiburan",
    "진실": "Kebenaran",
    "황혼이 지는 하늘에서": "Di Bawah Langit Senja",
    "상상도 못한 정체": "Identitas yang Tak Terduga",
    "실종": "Menghilang",
    "산책": "Jalan-Jalan",
    "마지막 기회": "Kesempatan Terakhir",
    "깊은 밤": "Larut Malam",
    "이야기": "Sebuah Cerita",
    "다시 여행": "Memulai Kembali Perjalanan",
    "출항": "Berlayar",
    "마력...": "Kekuatan Sihir...",
    "어디에 있을까": "Di Mana Dia Berada",
    "우리는...": "Kita Berdua...",
    "서큐버스 퀸": "Ratu Succubus",
    "평생을 함께할게요": "Aku Akan Bersamamu Seumur Hidupku",
    "평생을... 함께할게요...?": "Aku Akan... Bersamamu Seumur Hidupku...?",
    "너무해...": "Keterlaluan...",
    "임신": "Kehamilan",
    "조, 좋은 거 보여줄테니까!": "A-Aku Akan Memperlihatkan Hal Bagus, Kok!",
    "나 변태인가...": "Apa Aku Ini Mesum...",
    "변태 맞나봐...": "Ternyata Aku Benar-Benar Mesum...",
    "산책…?": "Jalan-Jalan...?",
    "기묘한 산책": "Jalan-Jalan yang Ganjil",
    "출발": "Keberangkatan",
    "쉬는 시간": "Waktu Istirahat",
    "들켰다": "Ketahuan",
    "얼음마법사는 냉방기야": "Penyihir Es Adalah Pendingin Ruangan",
    "괜찮겠지": "Pasti Akan Baik-Baik Saja",
    "내가 정실이야!": "Akulah Istri yang Sah!",
    "내가 이겼어": "Aku Menang",
    "만지면 커진대": "Katanya Kalau Disentuh Bakal Membesar",
    "정실의 품격": "Martabat Sang Istri Sah",
    "마왕성": "Kastil Raja Iblis",
    "지하수로": "Saluran Air Bawah Tanah",
    "희생": "Pengorbanan",
    "소원": "Permohonan Terakhir",
    "모험의 종지부": "Akhir dari Petualangan",
    "평생을 함께할게요!": "Aku Akan Bersamamu Seumur Hidupku!",
}

NOTICE_MAP = {
    "chapter_notice0001.xhtml": "Pemberitahuan: Catatan Penulis",
    "chapter_notice0002.xhtml": "Pemberitahuan: Rilis Agak Terlambat...",
    "chapter_notice0003.xhtml": "Pemberitahuan: Honorarium Penulis Telah Cair!",
    "chapter_notice0004.xhtml": "Pemberitahuan: Kumpulan Sampul & Fanart",
    "chapter_notice0005.xhtml": "Pemberitahuan: Ilustrasi Resmi Telah Selesai!",
    "chapter_notice0006.xhtml": "Pemberitahuan: Hasil Sayembara Menulis",
}

def translate_korean_title(raw_t):
    clean = raw_t.strip()
    if clean in TITLE_TRANSLATION_MAP:
        return TITLE_TRANSLATION_MAP[clean]
    for k, v in TITLE_TRANSLATION_MAP.items():
        if k in clean:
            return clean.replace(k, v)
    return clean

# Step 1: Read RAW EPUB to get ordered raw titles
with zipfile.ZipFile(RAW_EPUB, "r") as z:
    opf_text = z.read("OEBPS/content.opf").decode("utf-8")
    root = ET.fromstring(opf_text)
    ns = {"opf": "http://www.idpf.org/2007/opf"}
    manifest = {item.get("id"): item.get("href") for item in root.findall(".//opf:item", ns)}
    spine = [manifest[itemref.get("idref")] for itemref in root.findall(".//opf:itemref", ns) if itemref.get("idref") in manifest]

    raw_h1s = {}
    for s in spine:
        path = "OEBPS/" + s if not s.startswith("OEBPS/") else s
        if path in z.namelist():
            html_content = z.read(path).decode("utf-8", errors="ignore")
            h1_m = re.search(r"<h1>(.*?)</h1>", html_content)
            raw_h1s[s] = h1_m.group(1).strip() if h1_m else ""

# Step 2: Build Indonesian titles with sequential numbering for repeat arc titles
chapter_labels = {}
title_counters = {}
story_items = [s for s in spine if "chapter0" in s]

# First pass: count totals of each title
for idx, s in enumerate(story_items):
    raw_t = raw_h1s.get(s, "")
    id_t = translate_korean_title(raw_t)
    if idx > 0 and idx < len(story_items) - 1:
        title_counters[id_t] = title_counters.get(id_t, 0) + 1

# Second pass: assign final labels
current_counts = {}
for idx, s in enumerate(story_items):
    raw_t = raw_h1s.get(s, "")
    id_t = translate_korean_title(raw_t)

    if idx == 0:
        label = f"Prolog: {id_t}"
    elif idx == len(story_items) - 1:
        label = f"Epilog: {id_t}"
    else:
        # Check if title repeats
        if title_counters.get(id_t, 0) > 1:
            current_counts[id_t] = current_counts.get(id_t, 0) + 1
            part_str = f" ({current_counts[id_t]})"
        else:
            part_str = ""
        label = f"Bab {idx}: {id_t}{part_str}"
    
    chapter_labels[s] = label

for s in spine:
    bn = os.path.basename(s)
    if bn in NOTICE_MAP:
        chapter_labels[s] = NOTICE_MAP[bn]

print(f"Generated {len(chapter_labels)} complete Indonesian chapter labels.")
for s in list(chapter_labels.keys())[:10]:
    print(" ", s, "->", chapter_labels[s])

# Step 3: Extract & Rebuild EPUB
work_dir = os.path.join(BASE_DIR, "hero_build_temp")
if os.path.exists(work_dir):
    shutil.rmtree(work_dir)
os.makedirs(work_dir, exist_ok=True)

with zipfile.ZipFile(RAW_EPUB, "r") as z:
    z.extractall(work_dir)

# Update metadata in content.opf
opf_path = os.path.join(work_dir, "OEBPS", "content.opf")
with open(opf_path, "r", encoding="utf-8") as f:
    opf_text = f.read()

opf_text = re.sub(r"<dc:title>.*?</dc:title>", "<dc:title>Tampaknya Sang Pahlawan Telah Mengalami Regresi (용사가 회귀한 것 같다.)</dc:title>", opf_text)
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
        
        c_label = chapter_labels.get(f"Text/{html_name}", cdata.get("title", ""))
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

print(f"Replaced {count_replaced} chapter HTML files.")

# Update info.xhtml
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
<p class="calibre1"><strong>Status:</strong> Tamat (완결 - 122 Bab Lengkap)</p>
<p class="calibre1"><strong>Terjemahan:</strong> Bahasa Indonesia Sastra Resmi (Luwes, Alami, & Humanized)</p>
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

# Update OEBPS/toc.ncx with 100% Indonesian labels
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
            if src in chapter_labels:
                lbl_elem = p.find("ncx:navLabel/ncx:text", ns)
                if lbl_elem is not None:
                    lbl_elem.text = chapter_labels[src]
                    updated_pts += 1

    new_toc_str = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")
    with open(toc_path, "w", encoding="utf-8") as f:
        f.write(new_toc_str)
    print(f"Updated {updated_pts} navPoint labels in toc.ncx to 100% Indonesian!")

# Re-pack EPUB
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
print(f"SUCCESS: EPUB updated at: {OUT_EPUB} ({os.path.getsize(OUT_EPUB)} bytes)")
print(f"SUCCESS: Fallback EPUB updated: {FALLBACK_EPUB}")

# Rebuild full TXT
print("Rebuilding full TXT file...")
full_text = [
    "TAMPAKNYA SANG PAHLAWAN TELAH MENGALAMI REGRESI\n(용사가 회귀한 것 같다.)\nPenulis: Grim (그림)\nTerjemahan: Bahasa Indonesia Sastra Resmi\n" + "="*50 + "\n"
]
with zipfile.ZipFile(OUT_EPUB, "r") as ez:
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

with open(FALLBACK_TXT, "w", encoding="utf-8") as tf:
    tf.write("\n".join(full_text))

print(f"SUCCESS: TXT updated at: {FALLBACK_TXT} ({os.path.getsize(FALLBACK_TXT)} bytes)")
