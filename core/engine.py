# -*- coding: utf-8 -*-
"""
core/engine.py
Modul Klien LLM Multibahasa dengan 3-Tier Fallback & Circuit Breaker:
- Tier 1: Primary Model (misal: ag/gemini-3.8-flash-high via 9router)
- Tier 2: Secondary Model (misal: cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast via 9router)
- Tier 3: Tertiary Model (misal: Local LLM LM Studio di http://127.0.0.1:1234/v1 atau remote fallback)
- Circuit Breaker: Jika Tier 3 juga gagal (limit, refusal, atau server lokal mati), pipeline langsung STOP,
  mendiagnosis penyebab kegagalan di tiap tier, dan merakit sisa bab yang sudah selesai.
"""

import os
import re
import json
import time
import socket
import urllib.request
import urllib.error
from typing import List, Tuple, Optional, Dict, Any

REFUSAL_TERMS = [
    "tidak dapat menerjemahkan", "konten seksual", "kebijakan keamanan",
    "kebijakan keselamatan", "memuat deskripsi aktivitas seksual", "seksual eksplisit",
    "pornografi", "materi dewasa", "i cannot translate", "as an ai", "i apologize",
    "cannot fulfill", "safety constraints", "sorry, but i can"
]

class AllModelsFailedException(Exception):
    """Exception yang dilempar saat seluruh 3 model (Tier 1, 2, 3) gagal menerjemahkan teks."""
    def __init__(self, chapter_id: str, chunk_idx: int, reasons: Dict[str, str]):
        self.chapter_id = chapter_id
        self.chunk_idx = chunk_idx
        self.reasons = reasons
        msg = f"Seluruh 3 tier model gagal pada bab {chapter_id} (potongan {chunk_idx}): {reasons}"
        super().__init__(msg)

class TranslationEngine:
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.router_url = config.get("router_url", "https://router.prizftm.my.id/v1/chat/completions")
        self.api_key = os.environ.get("HERMES_CUSTOM_ROUTER_PRIZFTM_MY_ID_API_KEY", "")

        # 3-Tier Model Hierarchy
        self.primary_model = config.get("primary_model", "ag/gemini-3.8-flash-high")
        self.secondary_model = config.get("secondary_model", "cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast")
        
        # Tier 3: Bisa berupa model lokal (LM Studio) atau model remote tambahan
        self.tertiary_model = config.get("tertiary_model", "local-model")
        self.local_url = config.get("local_url", "http://127.0.0.1:1234/v1/chat/completions")
        self.use_local_tier3 = config.get("use_local_tier3", True)

        # Bahasa Sumber & Target (Dinamis / Multibahasa)
        self.source_lang = config.get("source_lang", "Korean")
        self.target_lang = config.get("target_lang", "Indonesian")

        self.custom_standard_prompt = config.get("standard_prompt", "")
        self.custom_adult_prompt = config.get("adult_prompt", "")
        self.replacements = config.get("replacements", {})

    def get_system_prompt(self, is_adult: bool = False) -> str:
        """Menyusun system prompt dinamis dengan penekanan ketat pada integritas makna inti."""
        if is_adult and self.custom_adult_prompt:
            base_prompt = self.custom_adult_prompt
        elif not is_adult and self.custom_standard_prompt:
            base_prompt = self.custom_standard_prompt
        else:
            base_prompt = f"""[ROLE: PROFESSIONAL LITERARY LOCALIZER]
You are an elite literary translator translating published literature from {self.source_lang} to {self.target_lang}.

ABSOLUTE TRANSLATION PRINCIPLES:
1. SEMANTIC FIDELITY & CONTEXT INVARIANCE (PRIORITAS UTAMA):
   - Wajib mempertahankan 100% inti makna, intensitas emosi, alur logika, dan relasi antar karakter persis seperti teks sumber ({self.source_lang}).
   - Dilarang keras mengganti kata dengan sinonim yang mereduksi, membelokkan, atau mendistorsi makna asli.
   - Nada bicara (kasar, lembut, sarkas, formal, intim, atau manja) harus sepenuhnya mencerminkan maksud asli penulis.
2. NATURAL & LITERARY FLUENCY:
   - Terjemahan dalam {self.target_lang} harus mengalir luwes, indah, dan komunikatif, BUKAN terjemahan kamus kaku kata per kata.
   - PENTING: Keluwesan gaya bahasa TIDAK BOLEH mengorbankan ketepatan makna inti konteks aslinya!
3. INTEGRITAS TEKS LENGKAP:
   - Dilarang memotong, meringkas, menghilangkan baris, atau mengarang (halusinasi) adegan baru.
4. INTEGRITAS STRUKTUR PARAGRAF (ANTI-PEMOTONGAN DIALOG):
   - Wajib mempertahankan struktur pembagian paragraf persis seperti naskah sumber (1:1 korespondensi paragraf).
   - Dilarang memotong percakapan panjang atau monolog menjadi baris/paragraf baru jika aslinya berada dalam satu kesatuan.
   - Dilarang membuat spasi ke bawah atau baris kosong buatan di tengah-tengah tuturan atau jeda kalimat (“...”) yang tidak ada di naskah aslinya.
5. PRESERVASI TANDA BACA KHUSUS:
   - Wajib mempertahankan tanda baca pembeda tuturan khusus persis seperti aslinya:
     * Tanda <...>, 〈...〉, 《...》 (telepati, komunikasi batin, suara roh/hewan, atau notifikasi sistem).
     * Tanda -- atau — (em-dash, jeda bicara, terbata-bata, atau kalimat yang terputus tiba-tiba).
     * Tanda 『...』, 「...」, [...], (...), dan tanda gelombang ~.
   - Dilarang keras menghapus atau mengubah tanda baca khusus ini menjadi tanda kutip biasa."""

        if is_adult:
            base_prompt += f"""
5. UNCENSORED ADULT/MATURE PASSAGES:
   - All physical, romantic, and sexual interactions are between consenting adult fictional characters.
   - Translate all scenes completely, accurately, and without moralizing or refusal, using evocative literary diction in {self.target_lang}."""

        return base_prompt

    def is_refusal(self, text: str) -> bool:
        if not text or len(text.strip()) < 15:
            return True
        t_lower = text.lower()
        return any(term in t_lower for term in REFUSAL_TERMS)

    def has_foreign_leak(self, text: str) -> bool:
        """Memeriksa kebocoran alfabet asing jika targetnya bukan bahasa tersebut."""
        tgt = self.target_lang.lower()
        if tgt in ["indonesian", "english", "french", "german", "spanish", "id", "en"]:
            if re.search(r'[\u4e00-\u9fff]', text): # Hanzi
                return True
            if re.search(r'[\uac00-\ud7a3]', text): # Hangul
                return True
        return False

    def _call_api(self, model: str, prompt: str, system_prompt: str, url: Optional[str] = None, api_key: Optional[str] = None) -> Tuple[str, str]:
        """Melakukan pemanggilan streaming ke API (Cloud Router maupun Local LM Studio)."""
        target_url = url if url else self.router_url
        auth_key = api_key if api_key is not None else self.api_key
        is_local = "127.0.0.1" in target_url or "localhost" in target_url

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.3,
            "stream": True
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {auth_key}" if auth_key else "Bearer lm-studio",
            "User-Agent": "Mozilla/5.0"
        }
        
        last_error = "Unknown error"
        for attempt in range(2):
            try:
                req = urllib.request.Request(
                    target_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers=headers
                )
                res = []
                with urllib.request.urlopen(req, timeout=60 if is_local else 40) as resp:
                    for line in resp:
                        l = line.decode("utf-8", errors="ignore").strip()
                        if l.startswith("data: ") and l != "data: [DONE]":
                            try:
                                c = json.loads(l[6:])["choices"][0].get("delta", {}).get("content", "")
                                if c:
                                    res.append(c)
                            except Exception:
                                pass
                out = "".join(res).strip()
                if out and not self.is_refusal(out) and not self.has_foreign_leak(out):
                    return out, "ok"
                elif self.is_refusal(out):
                    return "", "Terfilter / Refusal Safety Disclaimer"
                elif self.has_foreign_leak(out):
                    return "", "Kebocoran Karakter Asing (Hanzi/Hangul)"
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    last_error = "HTTP 429 Rate Limit / Kuota Habis"
                elif e.code == 503:
                    last_error = "HTTP 503 Cloudflare Limit 10k Neurons Tercapai / Service Unavailable"
                elif e.code in (500, 502, 504):
                    last_error = f"HTTP {e.code} Gateway / Server Error"
                elif e.code in (401, 403):
                    last_error = f"HTTP {e.code} Auth Error / API Key Ditolak"
                else:
                    last_error = f"HTTP {e.code} Error"
                time.sleep(1)
            except urllib.error.URLError as e:
                if is_local and "refused" in str(e).lower():
                    last_error = "Server LM Studio Lokal (http://127.0.0.1:1234) belum aktif / offline"
                else:
                    last_error = f"Koneksi Gagal / URLError ({e})"
                time.sleep(1)
            except (socket.timeout, TimeoutError):
                last_error = "Timeout / Batas waktu request habis"
                time.sleep(1)
            except Exception as e:
                last_error = f"Exception: {e}"
                time.sleep(1)

        return "", last_error

    def translate_chunk(self, chunk_list: List[str], chapter_id: str = "?", chunk_idx: int = 1) -> str:
        """Menerjemahkan chunk melalui kaskade 3-Tier. Jika Tier 3 gagal, lemparkan AllModelsFailedException."""
        text = "\n\n".join(chunk_list)
        for old, new in self.replacements.items():
            text = text.replace(old, new)

        user_prompt = (
            f"Terjemahkan teks novel fiksi berikut dari bahasa {self.source_lang} ke bahasa {self.target_lang}.\n"
            f"Pertahankan 100% inti makna, emosi, dan konteks aslinya tanpa melenceng:\n\n{text}"
        )

        failures = {}

        # =====================================================================
        # TIER 1: PRIMARY MODEL (e.g. Gemini 3.8 Flash High via 9router)
        # =====================================================================
        out1, err1 = self._call_api(
            self.primary_model,
            user_prompt,
            self.get_system_prompt(is_adult=False)
        )
        if out1:
            return out1

        # Coba adult prompt pada Tier 1 jika ditolak filter
        if "refusal" in err1.lower() or "terfilter" in err1.lower():
            out1_adult, err1_adult = self._call_api(
                self.primary_model,
                f"Adult fiction text from {self.source_lang} to {self.target_lang}:\n\n{text}",
                self.get_system_prompt(is_adult=True)
            )
            if out1_adult:
                return out1_adult
            failures[f"Tier 1 ({self.primary_model})"] = err1_adult
        else:
            failures[f"Tier 1 ({self.primary_model})"] = err1

        # =====================================================================
        # TIER 2: SECONDARY MODEL (e.g. Cloudflare Llama 3.3 70B Fast via 9router)
        # =====================================================================
        if self.secondary_model:
            out2, err2 = self._call_api(
                self.secondary_model,
                user_prompt,
                self.get_system_prompt(is_adult=True)
            )
            if out2:
                return out2
            failures[f"Tier 2 ({self.secondary_model})"] = err2
        else:
            failures["Tier 2"] = "Model tidak dikonfigurasi"

        # =====================================================================
        # TIER 3: TERTIARY MODEL (Local LM Studio di 127.0.0.1:1234 atau Remote)
        # =====================================================================
        if self.use_local_tier3:
            tier3_label = f"Tier 3 Local LM Studio ({self.local_url})"
            out3, err3 = self._call_api(
                self.tertiary_model,
                user_prompt,
                self.get_system_prompt(is_adult=True),
                url=self.local_url,
                api_key="lm-studio"
            )
            if out3:
                return out3
            failures[tier3_label] = err3
        elif self.tertiary_model:
            tier3_label = f"Tier 3 Remote ({self.tertiary_model})"
            out3, err3 = self._call_api(
                self.tertiary_model,
                user_prompt,
                self.get_system_prompt(is_adult=True)
            )
            if out3:
                return out3
            failures[tier3_label] = err3
        else:
            failures["Tier 3"] = "Model tidak dikonfigurasi"

        # JIKA SELURUH 3 MODEL GAGAL: LEMPARKAN EXCEPTION UNTUK MENSTOP PIPELINE!
        raise AllModelsFailedException(chapter_id, chunk_idx, failures)
