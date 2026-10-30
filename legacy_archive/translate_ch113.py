import urllib.request, json, zipfile, re, os, time

base_url = "https://router.prizftm.my.id/v1/chat/completions"
api_key = os.environ.get("HERMES_CUSTOM_ROUTER_PRIZFTM_MY_ID_API_KEY")

with zipfile.ZipFile("/home/priz/It_Seems_the_Hero_Regressed_RAW.epub") as z:
    html = z.read("OEBPS/Text/chapter0113.xhtml").decode("utf-8")
    paras = [re.sub(r"<[^>]+>", "", p).strip() for p in re.findall(r"<p[^>]*>(.*?)</p>", html)]
    clean_paras = [p for p in paras if p and p != "&#160;"]

print(f"Total clean paras in chapter 113: {len(clean_paras)}")

chunk_size = 30
chunks = [clean_paras[i:i+chunk_size] for i in range(0, len(clean_paras), chunk_size)]
print(f"Split into {len(chunks)} chunks.")

all_translated = []

for idx, c in enumerate(chunks):
    print(f"Translating chunk {idx+1}/{len(chunks)} ({len(c)} paras)...")
    prompt = """Kamu adalah penerjemah sastra novel profesional Korea ke Bahasa Indonesia resmi.
Konteks: Percakapan akrab dan sedikit nakal antara dua perempuan (Lumia dan peri Ruril) dalam novel fantasi.
Terjemahkan paragraf-paragraf berikut secara lengkap, mengalir alami, dan utuh ke Bahasa Indonesia novel sastra tanpa memotong dialog atau narasi apapun:

""" + "\n\n".join(c)

    payload = {
        "model": "ag/claude-sonnet-4-6",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 2500,
        "temperature": 0.3
    }
    req = urllib.request.Request(
        base_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}", "User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read().decode("utf-8")
        if raw.startswith("data: "):
            lines = [l[6:] for l in raw.splitlines() if l.startswith("data: ") and l != "data: [DONE]"]
            c_txt = "".join([json.loads(l)["choices"][0]["delta"].get("content", "") for l in lines])
        else:
            clean_json = raw.split("data: [DONE]")[0].strip()
            data = json.loads(clean_json)
            c_txt = data["choices"][0]["message"]["content"]
    
    clean_lines = [l.strip() for l in c_txt.strip().splitlines() if l.strip() and not l.startswith("```") and not l.startswith("Berikut")]
    all_translated.extend(clean_lines)
    print(f"  Chunk {idx+1} result lines: {len(clean_lines)}")
    time.sleep(1)

print(f"Total translated paragraphs for Chapter 113: {len(all_translated)}")

korean_lines = [l for l in all_translated if re.search(r"[\uac00-\ud7a3]", l)]
print(f"Korean characters remaining: {len(korean_lines)}")

out_json = "/home/priz/Documents/TL_script_novel/cache_hero_id/chapter0113.xhtml.json"
with open(out_json, "w", encoding="utf-8") as f:
    json.dump({
        "title": "Martabat Sang Istri Sah",
        "paragraphs": all_translated,
        "raw_title": "정실의 품격"
    }, f, ensure_ascii=False, indent=2)

print("Saved chapter0113.xhtml.json successfully!")
