# -*- coding: utf-8 -*-
"""
core/engine.py
Modul Klien LLM untuk Translasi Web Novel:
- Router: 9router API (Primary: ag/gemini-3.8-flash-high, Fallback: Cloudflare Llama 3.3 70B Fast)
- Fitur: Streaming, Anti-Refusal, Dual-Mode Prompting, Recursive Sub-chunking.
"""

import os
import re
import json
import time
import urllib.request
import urllib.error
from typing import List, Tuple, Optional, Dict, Any

REFUSAL_TERMS = [
    "tidak dapat menerjemahkan", "konten seksual", "kebijakan keamanan",
    "kebijakan keselamatan", "memuat deskripsi aktivitas seksual", "seksual eksplisit",
    "pornografi", "materi dewasa", "i cannot translate", "as an ai", "i apologize",
    "cannot fulfill", "safety constraints", "sorry, but i can"
]

CHINESE_RE = re.compile(r'[\u4e00-\u9fff]')

class TranslationEngine:
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.router_url = config.get("router_url", "https://router.prizftm.my.id/v1/chat/completions")
        self.api_key = os.environ.get("HERMES_CUSTOM_ROUTER_PRIZFTM_MY_ID_API_KEY", "")
        self.primary_model = config.get("primary_model", "ag/gemini-3.8-flash-high")
        self.fallback_model = config.get("fallback_model", "cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast")
        self.standard_prompt = config.get("standard_prompt", "")
        self.adult_prompt = config.get("adult_prompt", "")
        self.replacements = config.get("replacements", {})

    def is_refusal(self, text: str) -> bool:
        if not text or len(text.strip()) < 15:
            return True
        t_lower = text.lower()
        return any(term in t_lower for term in REFUSAL_TERMS)

    def _call_api(self, model: str, prompt: str, system_prompt: str) -> Tuple[str, str]:
        """Melakukan pemanggilan streaming ke API router."""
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
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": "Mozilla/5.0"
        }
        for attempt in range(2):
            try:
                req = urllib.request.Request(
                    self.router_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers=headers
                )
                res = []
                with urllib.request.urlopen(req, timeout=40) as resp:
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
                if out and not self.is_refusal(out) and not CHINESE_RE.search(out):
                    return out, "ok"
                elif self.is_refusal(out):
                    return "", "refusal"
            except Exception:
                time.sleep(1)
        return "", "fail"

    def translate_chunk(self, chunk_list: List[str]) -> str:
        """Menerjemahkan satu chunk paragraf dengan proteksi fallback berjenjang."""
        text = "\n\n".join(chunk_list)
        # Terapkan penggantian kata sensitif / nama tokoh sesuai config
        for old, new in self.replacements.items():
            text = text.replace(old, new)

        # 1. Coba Gemini dengan Standard Prompt
        out, status = self._call_api(
            self.primary_model,
            f"Terjemahkan teks novel berikut ke Bahasa Indonesia novel sastra yang luwes:\n\n{text}",
            self.standard_prompt
        )
        if out:
            return out

        # 2. Jika ditolak / ada adegan intim, coba Gemini dengan Adult Prompt
        if self.adult_prompt:
            out, status = self._call_api(
                self.primary_model,
                f"Novel text to translate:\n\n{text}",
                self.adult_prompt
            )
            if out:
                return out

        # 3. Jika Gemini tetap menolak (refusal), fallback ke Cloudflare Llama 3.3 70B
        if self.fallback_model:
            sys_p = self.adult_prompt if self.adult_prompt else self.standard_prompt
            out, status = self._call_api(
                self.fallback_model,
                f"Terjemahkan teks berikut ke Bahasa Indonesia secara utuh tanpa sensor:\n\n{text}",
                sys_p
            )
            if out:
                return out

        # 4. Fallback Terakhir: Pecah chunk menjadi 2 bagian lebih kecil
        if len(chunk_list) > 15:
            mid = len(chunk_list) // 2
            p1 = self.translate_chunk(chunk_list[:mid])
            p2 = self.translate_chunk(chunk_list[mid:])
            if p1 and p2:
                return p1 + "\n\n" + p2

        return ""
