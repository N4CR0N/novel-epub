"""Web Push (VAPID), içeriksiz: sunucu yalnız "yeni bildirim var" dürtüsü yollar, sayfanın service worker'ı
bildirimin metnini siteden (/api/bildirimler) çekip gösterir. Böylece içerik şifrelemesi gerekmez.

Yalnız okuma sitesi kullanır; `cryptography` paketi sunucuda gerekir (masaüstü uygulamasına girmez).
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class Vapid:
    """Sitenin VAPID anahtarı (site-veri/vapid.pem, ilk kullanımda üretilir)."""

    def __init__(self, path: Path):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        self.path = Path(path)
        if self.path.exists():
            self.key = serialization.load_pem_private_key(self.path.read_bytes(), password=None)
        else:
            self.key = ec.generate_private_key(ec.SECP256R1())
            self.path.write_bytes(self.key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                         serialization.NoEncryption()))
            os.chmod(self.path, 0o600)

    @property
    def public_key(self) -> str:
        """Tarayıcının applicationServerKey'i: sıkıştırılmamış P-256 noktası, base64url."""
        from cryptography.hazmat.primitives import serialization

        raw = self.key.public_key().public_bytes(serialization.Encoding.X962,
                                                 serialization.PublicFormat.UncompressedPoint)
        return _b64(raw)

    def token(self, endpoint: str, subject: str, ttl: int = 12 * 3600) -> str:
        """ES256 imzalı JWT (aud = bildirim servisinin kökü)."""
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

        parts = urlsplit(endpoint)
        header = _b64(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
        claims = _b64(json.dumps({"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + ttl,
                                  "sub": subject}, separators=(",", ":")).encode())
        signing = f"{header}.{claims}".encode()
        r, s = decode_dss_signature(self.key.sign(signing, ec.ECDSA(hashes.SHA256())))
        return f"{header}.{claims}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def send(vapid: Vapid, endpoint: str, subject: str, post=None) -> int:
    """İçeriksiz bildirim yollar; HTTP durum kodunu döner (404/410 = abonelik geçersiz, silinmeli)."""
    headers = {"TTL": "86400", "Urgency": "normal", "Content-Length": "0",
               "Authorization": f"vapid t={vapid.token(endpoint, subject)}, k={vapid.public_key}"}
    if post:
        return post(endpoint, headers)
    req = urllib.request.Request(endpoint, data=b"", headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0
