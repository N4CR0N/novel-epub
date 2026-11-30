"""Okuma sitesi için sunucuda seslendirme (yalnız sunucu; exe'ye girmez).

Kaynaklar (en doğaldan sınırsıza; anahtarı olmayan gizlenir):
- Google Cloud Text-to-Speech: Chirp 3 HD (en yeni, çok doğal) ve WaveNet Türkçe sesleri; ayda 1 milyon (Chirp 3 HD) /
  4 milyon (WaveNet) karakter ücretsiz, faturalandırması açık bir Google Cloud projesinin API anahtarı gerekir
  (`GOOGLE_TTS_KEY` ya da çalışma klasöründe `.google_tts_key`). Ses listesi API'den okunur.
- Microsoft Azure Speech: Türkçenin en sevilen sinir ağı sesleri Emel (kadın) ve Ahmet (erkek); `AZURE_TTS_KEY` +
  `AZURE_TTS_REGION` ya da `.azure_tts_key` (ilk satır anahtar, ikinci satır bölge, ör. westeurope).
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

# id: (sağlayıcı, model/ses adı, görünen ad) — Google sesleri API'den eklenir (`google-<ad>`)
VOICES = {
    "azure-emel": ("azure", "tr-TR-EmelNeural", "Emel · kadın (Microsoft)"),
    "azure-ahmet": ("azure", "tr-TR-AhmetNeural", "Ahmet · erkek (Microsoft)"),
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
CHUNK = {"gemini": 1400, "piper": 1, "google": 1400, "azure": 1400}  # gemini: bir istekte en çok bu kadar karakter (kotayı korur); piper: tek paragraf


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

    def _file_key(self, env: str, name: str) -> list[str]:
        if os.environ.get(env):
            return [os.environ[env], os.environ.get(env.replace("_KEY", "_REGION"), "")]
        f = Path(name)
        return [x.strip() for x in f.read_text().splitlines()] + ["", ""] if f.exists() else ["", ""]

    def google_key(self) -> str:
        return self._file_key("GOOGLE_TTS_KEY", ".google_tts_key")[0]

    def azure_key(self) -> tuple[str, str]:
        k = self._file_key("AZURE_TTS_KEY", ".azure_tts_key")
        return k[0], (k[1] or "westeurope")

    _google_list: tuple[float, dict] = (0.0, {})

    def google_voices(self) -> dict:
        """Google'ın Türkçe Chirp 3 HD ve WaveNet sesleri (günde bir kez API'den)."""
        key = self.google_key()
        if not key:
            return {}
        at, cached = self._google_list
        if cached and time.time() - at < 86400:
            return cached
        from curl_cffi import requests

        try:
            r = requests.get("https://texttospeech.googleapis.com/v1/voices", params={"languageCode": "tr-TR", "key": key},
                             timeout=20)
            items = r.json().get("voices") or []
        except Exception:
            return cached
        out = {}
        for v in sorted(items, key=lambda v: ("Chirp3-HD" not in v["name"], "Wavenet" not in v["name"], v["name"])):
            n = v["name"]
            if "Chirp3-HD" not in n and "Wavenet" not in n:
                continue  # Standard sesler eski ve robotik
            who = "kadın" if v.get("ssmlGender") == "FEMALE" else "erkek"
            short = n.split("-")[-1]
            out["google-" + n] = ("google", n, f"{short} · {who} (Google {'HD' if 'Chirp3' in n else 'WaveNet'})")
        self._google_list = (time.time(), out)
        return out

    def voice(self, vid: str):
        return VOICES.get(vid) or self.google_voices().get(vid)

    def available(self) -> list[dict]:
        out = []
        for vid, (kind, name, label) in {**self.google_voices(), **VOICES}.items():
            if kind == "azure" and not self.azure_key()[0]:
                continue
            if kind == "piper" and not (self.piper_dir / f"tr_TR-{name}-medium.onnx").exists():
                continue
            if kind == "gemini" and not (self.gemini_key() or self.post):
                continue
            out.append({"id": vid, "label": label, "kind": kind,
                        "ok": not (kind == "gemini" and time.time() < self._gemini_off_until)})
        return out

    def chunk_size(self, voice: str) -> int:
        return CHUNK[self.voice(voice)[0]]

    # --- sentez ---------------------------------------------------------------------------------------------------
    def audio(self, voice: str, text: str) -> bytes:
        """Metnin MP3'ü (önbellekten ya da yeni sentez)."""
        kind, name, _ = self.voice(voice)
        key = hashlib.sha1(f"{voice}\n{text}".encode()).hexdigest()
        f = self.cache / voice / key[:2] / f"{key}.mp3"
        if f.exists():
            os.utime(f)
            return f.read_bytes()
        if kind == "gemini":
            mp3 = _to_mp3(*self._gemini(name, text))
        elif kind == "piper":
            mp3 = _to_mp3(*self._piper(name, text))
        elif kind == "google":
            mp3 = self._google(name, text)
        else:
            mp3 = self._azure(name, text)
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

    def _google(self, name: str, text: str) -> bytes:
        from curl_cffi import requests

        body = {"input": {"text": text}, "voice": {"languageCode": "tr-TR", "name": name},
                "audioConfig": {"audioEncoding": "MP3"}}
        r = requests.post("https://texttospeech.googleapis.com/v1/text:synthesize", params={"key": self.google_key()},
                          json=body, timeout=90)
        if r.status_code == 429:
            raise QuotaError("Google ses kotası doldu")
        if r.status_code != 200:
            raise RuntimeError(f"Google sesi alınamadı (HTTP {r.status_code})")
        return base64.b64decode(r.json()["audioContent"])

    def _azure(self, name: str, text: str) -> bytes:
        from curl_cffi import requests
        from xml.sax.saxutils import escape

        key, region = self.azure_key()
        ssml = (f"<speak version='1.0' xml:lang='tr-TR'><voice name='{name}'>"
                + escape(text).replace("\n\n", "<break time='500ms'/>") + "</voice></speak>")
        r = requests.post(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1", data=ssml.encode(),
                          headers={"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml",
                                   "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
                                   "User-Agent": "kitaplik"}, timeout=90)
        if r.status_code == 429:
            raise QuotaError("Microsoft ses kotası doldu")
        if r.status_code != 200:
            raise RuntimeError(f"Microsoft sesi alınamadı (HTTP {r.status_code})")
        return r.content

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
