"""Okuma sitesi için sunucuda seslendirme (yalnız sunucu; exe'ye girmez).

İki kaynak:
- Piper (açık kaynak, sunucuda çalışır, sınırsız): Türkçe erkek sesleri Fettah, Fahrettin, DFKI. Modeller
  `NOVEL_EPUB_PIPER_DIR` klasöründe (`tr_TR-<ad>-medium.onnx` + `.onnx.json`; veri kümeleri CC0).
- Gemini TTS (en doğal, kadın ve erkek sesleri; ücretsiz kotası sınırlı): anahtar `GEMINI_API_KEY`. Kota bitince
  istek `QuotaError` verir, site Piper'a düşer.
Ses MP3'e çevrilir (ffmpeg) ve metnin özetiyle diskte saklanır: aynı paragraf ikinci kez sentezlenmez. Önbellek
`limit_mb`'yi aşınca en eski dosyalar silinir.
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import subprocess
import threading
import time
import wave
from pathlib import Path

# id: (sağlayıcı, model/ses adı, görünen ad)
VOICES = {
    "gemini-kore": ("gemini", "Kore", "Kore · kadın, sakin (en doğal)"),
    "gemini-aoede": ("gemini", "Aoede", "Aoede · kadın, ferah (en doğal)"),
    "gemini-charon": ("gemini", "Charon", "Charon · erkek, tok (en doğal)"),
    "gemini-puck": ("gemini", "Puck", "Puck · erkek, canlı (en doğal)"),
    "piper-fettah": ("piper", "fettah", "Fettah · erkek (sınırsız)"),
    "piper-fahrettin": ("piper", "fahrettin", "Fahrettin · erkek (sınırsız)"),
    "piper-dfki": ("piper", "dfki", "DFKI · erkek (sınırsız)"),
}
FALLBACK = "piper-fettah"
GEMINI_MODELS = ("gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts")
STYLE = "Bir sesli kitap anlatıcısı gibi doğal, akıcı ve sakin bir tonla oku:\n\n"
CHUNK = {"gemini": 1400, "piper": 1}  # gemini: bir istekte en çok bu kadar karakter (kotayı korur); piper: tek paragraf


class QuotaError(RuntimeError):
    pass


class Speech:
    def __init__(self, cache: Path, piper_dir: Path | None = None, limit_mb: int = 800, post=None):
        self.cache = Path(cache)
        self.piper_dir = Path(piper_dir or os.environ.get("NOVEL_EPUB_PIPER_DIR", "/var/lib/devspace-mcp/piper"))
        self.limit = limit_mb * 1024 * 1024
        self.post = post  # testte sahte Gemini
        self._voices: dict = {}
        self._lock = threading.Lock()
        self._gemini_off_until = 0.0
        self._last_prune = 0.0

    # --- hangi sesler var ------------------------------------------------------------------------------------------
    def gemini_key(self) -> str:
        key = os.environ.get("GEMINI_API_KEY", "")
        if not key and Path(".gemini_key").exists():  # sunucuda proje klasöründeki anahtar dosyası
            key = Path(".gemini_key").read_text().strip()
        return key

    def available(self) -> list[dict]:
        out = []
        for vid, (kind, name, label) in VOICES.items():
            if kind == "piper" and not (self.piper_dir / f"tr_TR-{name}-medium.onnx").exists():
                continue
            if kind == "gemini" and not (self.gemini_key() or self.post):
                continue
            out.append({"id": vid, "label": label, "kind": kind,
                        "ok": not (kind == "gemini" and time.time() < self._gemini_off_until)})
        return out

    def chunk_size(self, voice: str) -> int:
        return CHUNK[VOICES[voice][0]]

    # --- sentez ---------------------------------------------------------------------------------------------------
    def audio(self, voice: str, text: str) -> bytes:
        """Metnin MP3'ü (önbellekten ya da yeni sentez)."""
        kind, name, _ = VOICES[voice]
        key = hashlib.sha1(f"{voice}\n{text}".encode()).hexdigest()
        f = self.cache / voice / key[:2] / f"{key}.mp3"
        if f.exists():
            os.utime(f)
            return f.read_bytes()
        if kind == "gemini":
            pcm, rate = self._gemini(name, text)
        else:
            pcm, rate = self._piper(name, text)
        mp3 = _to_mp3(pcm, rate)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_bytes(mp3)
        os.replace(tmp, f)
        self._prune()
        return mp3

    def _piper(self, name: str, text: str) -> tuple[bytes, int]:
        from piper import PiperVoice

        with self._lock:
            v = self._voices.get(name)
            if v is None:
                v = self._voices[name] = PiperVoice.load(str(self.piper_dir / f"tr_TR-{name}-medium.onnx"))
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                v.synthesize_wav(text, w)
        buf.seek(0)
        with wave.open(buf, "rb") as w:
            return w.readframes(w.getnframes()), w.getframerate()

    def _gemini(self, name: str, text: str) -> tuple[bytes, int]:
        if time.time() < self._gemini_off_until:
            raise QuotaError("Gemini ses kotası doldu")
        body = {"contents": [{"parts": [{"text": STYLE + text}]}],
                "generationConfig": {"responseModalities": ["AUDIO"],
                                     "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": name}}}}}
        last = ""
        for model in GEMINI_MODELS:
            if self.post:
                status, data = self.post(model, body)
            else:
                from curl_cffi import requests

                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                  headers={"x-goog-api-key": self.gemini_key()}, json=body, timeout=120)
                status, data = r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else {})
            if status == 200:
                try:
                    part = data["candidates"][0]["content"]["parts"][0]["inlineData"]
                except (KeyError, IndexError, TypeError):
                    last = "boş yanıt"
                    continue
                rate = 24000
                for bit in (part.get("mimeType") or "").split(";"):
                    if bit.strip().startswith("rate="):
                        rate = int(bit.split("=")[1])
                return base64.b64decode(part["data"]), rate
            last = f"HTTP {status}"
            if status not in (429, 404, 400):
                break
        if last == "HTTP 429":
            # günlük kota: Pasifik gece yarısında yenilenir; bir saat sonra yeniden dene
            self._gemini_off_until = time.time() + 3600
            raise QuotaError("Gemini ses kotası doldu")
        raise RuntimeError(f"Gemini sesi alınamadı ({last})")

    def _prune(self):
        if time.time() - self._last_prune < 300:
            return
        self._last_prune = time.time()
        files = [(p.stat().st_mtime, p.stat().st_size, p) for p in self.cache.rglob("*.mp3")]
        total = sum(s for _, s, _ in files)
        for _, size, p in sorted(files):
            if total <= self.limit:
                break
            p.unlink(missing_ok=True)
            total -= size


def _to_mp3(pcm: bytes, rate: int) -> bytes:
    """16 bit tek kanal PCM → MP3 (konuşma için 48 kb/sn yeter)."""
    p = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "pipe:0",
                        "-c:a", "libmp3lame", "-b:a", "48k", "-f", "mp3", "pipe:1"],
                       input=pcm, capture_output=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg: " + p.stderr.decode(errors="replace")[:200])
    return p.stdout


def chunk(texts: list[str], start: int, limit: int) -> tuple[int, str]:
    """`start`'tan başlayıp toplamı `limit` karakteri geçmeyen paragraflar (en az bir tane): (son sıra, metin)."""
    end, total = start, len(texts[start])
    while end + 1 < len(texts) and total + len(texts[end + 1]) + 2 <= limit:
        end += 1
        total += len(texts[end]) + 2
    return end, "\n\n".join(texts[start:end + 1])
