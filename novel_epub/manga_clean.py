"""Manga sayfasında özgün yazıyı silme ve Türkçe dizgi ölçüleri (yalnız okuma sitesinin sunucusunda; numpy + OpenCV).

Akış (manga-image-translator, comic-translate gibi araçlardaki gibi): model yazının yaklaşık yerini ve biçimini verir →
burada yazının içinde durduğu balon/kutu bulunur (kutunun ortasından zemin rengiyle taşma doldurma; kapalı bir bölge
çıkarsa balondur) → balonun içindeki "delikler" yazıdır (balon çizgisi dışarıda kalır) → yazı zemin rengiyle doldurulur
ya da (desenli zeminde) OpenCV ile onarılır → temizlenmiş küçük parça (yama) WebP olarak saklanır. Okuyucu yamayı özgün
görselin üstüne koyup Türkçeyi aynı renk, boyut, eğiklik ve açıyla, balonun iç alanına sığdırarak yazar.
Balonsuz yazıda (ses efekti, çizim üstü) yazı rengine yakın pikseller silinir. Ölçüler sayfanın yüzdesidir.
"""
from __future__ import annotations

import re

import numpy as np

KINDS = ("balon", "dusunce", "anlatim", "bagirma", "efekt", "yazi", "el", "kredi")
LEAVE_KINDS = ("efekt", "kredi")  # dokunulmaz: ses efekti çizimin parçası, künye silinince bölüm başlığı da gidebiliyor


def _bgr(hexs: str):
    try:
        h = str(hexs).strip().lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return np.array([b, g, r], dtype=np.float32)
    except (ValueError, IndexError):
        return None


def _hex(bgr) -> str:
    b, g, r = (int(max(0, min(255, round(float(v))))) for v in bgr)
    return f"#{r:02x}{g:02x}{b:02x}"


def _pct(x0, y0, x1, y1, w: int, h: int) -> list[float]:
    """[üst, sol, yükseklik, genişlik] — sayfanın yüzdesi."""
    return [round(float(y0) * 100 / h, 2), round(float(x0) * 100 / w, 2),
            round(float(y1 - y0) * 100 / h, 2), round(float(x1 - x0) * 100 / w, 2)]


def _dist(img: np.ndarray, color: np.ndarray) -> np.ndarray:
    return np.sqrt(((img.astype(np.float32) - color) ** 2).sum(axis=-1))


def _runs(mask: np.ndarray) -> list[int]:
    """Satır yükseklikleri: yatay izdüşümdeki mürekkepli şeritler (aksan/nokta gibi çok ince şeritler sayılmaz)."""
    rows = mask.any(axis=1)
    runs, n = [], 0
    for v in rows:
        if v:
            n += 1
        elif n:
            runs.append(n)
            n = 0
    if n:
        runs.append(n)
    if not runs:
        return []
    top = max(runs)
    return [r for r in runs if r >= top * 0.35]


def _mode_color(px: np.ndarray) -> np.ndarray:
    q = (px // 24).astype(np.int32)
    codes = q[:, 0] * 10000 + q[:, 1] * 100 + q[:, 2]
    vals, counts = np.unique(codes, return_counts=True)
    return np.median(px[codes == vals[counts.argmax()]], axis=0)


def _grow(inside: np.ndarray, r: tuple[int, int, int, int], need: float, axes: str, step: int):
    H, W = inside.shape
    x0, y0, x1, y1 = r
    grew = True
    while grew:
        grew = False
        if "x" in axes:
            if x0 - step >= 0 and inside[y0:y1, x0 - step:x0].mean() >= need:
                x0 -= step; grew = True
            if x1 + step <= W and inside[y0:y1, x1:x1 + step].mean() >= need:
                x1 += step; grew = True
        if "y" in axes:
            if y0 - step >= 0 and inside[y0 - step:y0, x0:x1].mean() >= need:
                y0 -= step; grew = True
            if y1 + step <= H and inside[y1:y1 + step, x0:x1].mean() >= need:
                y1 += step; grew = True
    return x0, y0, x1, y1


def inscribed_rect(inside: np.ndarray, rect: tuple[int, int, int, int], need: float = 0.97) -> tuple[int, int, int, int]:
    """Balonun içinde kalan geniş bir dikdörtgen: yazının alanından başlayıp, eklenen satır/sütunun neredeyse tamamı
    balonun içindeyse büyütülür (sivri/oval balonda dışarı taşan köşeler alınmaz). Önce yana sonra boya, önce boya sonra
    yana ve birlikte büyütme denenir; Türkçe yatay yazıldığı için çok dar (uzun ince) olmayan en büyüğü seçilir."""
    H, W = inside.shape
    x0, y0, x1, y1 = (int(v) for v in rect)
    r = (max(0, x0), max(0, y0), min(W, max(x1, x0 + 1)), min(H, max(y1, y0 + 1)))
    step = max(1, int(max(r[2] - r[0], r[3] - r[1]) / 60))
    best, best_score = r, -1.0
    for order in (("x", "y"), ("y", "x"), ("xy",)):
        g = r
        for axes in order:
            g = _grow(inside, g, need, axes, step)
        g = _grow(inside, g, need, "xy", step)
        w, h = g[2] - g[0], g[3] - g[1]
        score = w * h * min(1.0, w / max(1, 0.8 * h))
        if score > best_score:
            best, best_score = g, score
    return best


class _Cand(dict):
    """Balon adayı. Yazı ("text") ve Türkçenin alanı ("shape") maskeleri istenince bölgenin ortak dizilerinden hesaplanır:
    hepsi önceden ayrı ayrı tutulunca yüzlerce kümeli karanlık sayfada tek sayfa 2 GB'ı aşıyordu (Berserk)."""

    def __missing__(self, key):
        r, g = self["_region"], self["_g"]
        if key == "text":
            return (r["ql"] == g) & r["text_all"]
        if key == "shape":
            return r["shape"] & ~(r["all"] & (r["ql"] != g))  # öteki kümeler Türkçenin alanından çıkar
        raise KeyError(key)


def page_bubbles(img: np.ndarray) -> list[dict]:
    """Sayfadaki açık renkli balon/kutu adayları (modelden bağımsız): içi açık renkli, kapalı bir bölge ve içinde yazıya
    benzeyen "delikler" (çok sayıda küçük parça; tek büyük parça çizimdir). Model kutusu kayık geldiğinde öğeyi en
    yakın adaya oturtmak için kullanılır. Her aday: bbox, text_bbox, inside/text maskeleri (bbox içinde), bg."""
    import cv2

    H, W = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    out = []
    out.extend(_zone_bubbles(img, (gray > 200).astype(np.uint8), H, W))  # açık balonlar ve açık zemin
    out.extend(_zone_bubbles(img, (gray < 50).astype(np.uint8), H, W, boxy=True))  # siyah anlatım kutuları
    return out


def _zone_bubbles(img: np.ndarray, zone: np.ndarray, H: int, W: int, boxy: bool = False) -> list[dict]:
    """Bir renk bölgesindeki (açık ya da koyu) kapalı alanlar → yazı kümeleri.

    Bölgenin içindeki "delikler" harf boyundaysa yazı, çok büyükse çizimdir (açık zeminli panelde kişi, eşya). Yazı
    delikleri satır/paragraf olarak kümelenir; her küme ayrı bir aday olur (aynı zeminde iki ayrı anlatım ayrı dizilir).
    Türkçenin alanı (shape) bölgenin içi, çizim ve öteki kümeler çıkarılarak hesaplanır."""
    import cv2

    n, lab, stats, _ = cv2.connectedComponentsWithStats(zone, connectivity=4)
    out = []
    for c in range(1, n):
        x, y, w, h, a = stats[c]
        if a < 0.0015 * H * W or a > 0.6 * H * W or w < 12 or h < 12:
            continue
        sub = lab[y:y + h, x:x + w] == c
        m, hl, hs, _ = cv2.connectedComponentsWithStats((~sub).astype(np.uint8), connectivity=8)
        keep = np.zeros(m, bool)
        for k in range(1, m):
            hx, hy, hw, hh, _ha = hs[k]
            keep[k] = not (hx == 0 or hy == 0 or hx + hw >= w or hy + hh >= h)
        idx = np.nonzero(keep)[0]
        if len(idx) < 2:
            continue
        hh_all = hs[idx, 3]
        small = hh_all[(hh_all >= 3) & (hh_all <= max(8, 0.3 * h))]
        if not len(small):
            continue
        glyph = float(np.median(small))  # harf boyu
        textlike = np.zeros(m, bool)
        for k in idx:
            hx, hy, hw, hh, ha = hs[k]
            textlike[k] = 2 <= hh <= 2.6 * glyph and hw <= 12 * glyph and ha >= 4
        text_all = textlike[hl]
        art = keep[hl] & ~text_all
        if text_all.sum() < 20:
            continue
        inside = sub | keep[hl]
        if (inside.sum() / max(1, w * h)) < (0.8 if boxy else 0.3):
            continue  # ince uzun/dağınık zemin (panel arası boşluk); koyu bölgede yalnız dikdörtgen kutular (saç değil)
        # yazı kümeleri: harfleri satır ve paragraf olarak birleştir
        kx, ky = max(3, int(glyph * 1.6)) | 1, max(3, int(glyph * 1.1)) | 1
        merged = cv2.dilate(text_all.astype(np.uint8), np.ones((ky, kx), np.uint8))
        q, ql, qs, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
        art_d = cv2.dilate(art.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0 if art.any() else np.zeros_like(art)
        # Türkçenin alanı için bölgenin tam iç şekli (kenara değen yazının çentikleri kapatılmış), çizim hariç
        cnts, _ = cv2.findContours(inside.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        shape = np.zeros_like(inside, np.uint8)
        cv2.drawContours(shape, cnts, -1, 1, thickness=-1)
        kk = max(3, int(0.04 * max(w, h)) | 1)
        shape = (cv2.morphologyEx(shape, cv2.MORPH_CLOSE, np.ones((kk, kk), np.uint8)) > 0) | inside
        shape &= ~art_d
        bg = np.median(img[y:y + h, x:x + w][sub].reshape(-1, 3).astype(np.float32), axis=0)
        clusters = []  # (küme no, yazı kutusu) — küme maskeleri saklanmaz (bellek), gerektiğinde _Cand hesaplar
        comp_cluster = {}  # yazı benzeri delik → küme
        for k in idx:
            if textlike[k]:
                hx, hy, hw, hh, _ha = hs[k]
                comp_cluster.setdefault(int(ql[hy + hh // 2, hx + hw // 2]), []).append(k)
        for g in range(1, q):
            gx, gy, gw, gh, _ga = qs[g]
            comps = comp_cluster.get(g, [])
            if gh < glyph * 0.8 or len(comps) < 3:
                continue
            cl = (ql[gy:gy + gh, gx:gx + gw] == g) & text_all[gy:gy + gh, gx:gx + gw]
            if cl.sum() < 20:
                continue
            # yazıya benziyor mu: harflerin boyu birbirine yakın, küme seyrek değil/dolu değil, en az iki harf genişliğinde
            hts = hs[comps, 3].astype(np.float32)
            mh = float(np.median(hts))
            even = float(((hts >= 0.6 * mh) & (hts <= 1.6 * mh)).mean())
            dens = cl.sum() / max(1, gw * gh)
            if even < 0.6 or not 0.06 <= dens <= 0.65 or gw < 2 * mh:
                continue
            ys, xs = np.nonzero(cl)
            clusters.append((g, (x + gx + xs.min(), y + gy + ys.min(), x + gx + xs.max() + 1, y + gy + ys.max() + 1)))
        if not clusters:
            continue
        ratio = text_all.sum() / max(1, inside.sum())
        if not 0.005 <= ratio <= 0.5:
            continue
        region = {"ql": ql, "text_all": text_all, "shape": shape,
                  "all": np.isin(ql, [g for g, _ in clusters])}
        for g, tb in clusters:
            out.append(_Cand({"bbox": (x, y, x + w, y + h), "text_bbox": tb, "inside": inside, "bg": bg,
                              "glyph": glyph, "_g": g, "_region": region}))
    return out


def _iou(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def match_bubbles(boxes: list[tuple | None], cands: list[dict], W: int, H: int,
                  far_ok: list[bool] | None = None) -> dict[int, int]:
    """Öğe → aday balon eşlemesi: önce örtüşenler (kutu ile balonun yazısı ya da balonun kendisi), sonra kutusu kayık
    olanlar en yakın boştaki adaya (yazı alanı benzer büyüklükte, sayfa köşegeninin %18'inden yakın)."""
    pairs = []
    diag = (W * W + H * H) ** 0.5
    for i, b in enumerate(boxes):
        if b is None:
            continue
        ba = max(1, (b[2] - b[0]) * (b[3] - b[1]))
        bc = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        for j, c in enumerate(cands):
            tb, bb = c["text_bbox"], c["bbox"]
            over = max(_iou(b, tb), 0.6 * _iou(b, bb))
            ta = max(1, (tb[2] - tb[0]) * (tb[3] - tb[1]))
            size_ok = 0.15 <= ta / ba <= 6
            tc = ((tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2)
            dist = ((bc[0] - tc[0]) ** 2 + (bc[1] - tc[1]) ** 2) ** 0.5 / diag
            if over >= 0.08:
                pairs.append((0, -over, i, j))
            elif size_ok and dist < 0.18 and (far_ok is None or far_ok[i]):
                pairs.append((1, dist, i, j))
    pairs.sort()
    got: dict[int, int] = {}
    used: set[int] = set()
    for tier, _v, i, j in pairs:
        if i in got:
            continue
        if j in used and tier == 1:
            continue  # kayık kutu başka öğenin balonunu almasın (örtüşenler aynı balonu paylaşabilir: birleşir)
        got[i] = j
        used.add(j)
    return got


def _flood(img: np.ndarray, win: tuple[int, int, int, int], seed: tuple[int, int]):
    """Penceredeki (x0, y0, x1, y1) taşma doldurma maskesi (pencere koordinatında)."""
    import cv2

    wx0, wy0, wx1, wy1 = win
    sub = img[wy0:wy1, wx0:wx1]
    ff = np.zeros((sub.shape[0] + 2, sub.shape[1] + 2), np.uint8)
    cv2.floodFill(sub.copy(), ff, (seed[0] - wx0, seed[1] - wy0), (0, 0, 0), (20, 20, 20), (20, 20, 20),
                  8 | cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE | (255 << 8))
    return ff[1:-1, 1:-1] > 0


def _bubble(img: np.ndarray, box: tuple[int, int, int, int]):
    """Kutuyu içine alan kapalı balon/kutu: (iç alan maskesi, yazı maskesi, zemin rengi) ya da None.

    Modelin kutusu birkaç piksel kayık olabilir: kutunun içinden (gerekirse biraz genişletilmiş hâlinden) birkaç tohumla
    doldurma denenir; yazısı ("delikleri") modelin kutusuyla en çok örtüşen kapalı bölge seçilir."""
    import cv2

    H, W = img.shape[:2]
    bx0, by0, bx1, by1 = box
    bw, bh = max(1, bx1 - bx0), max(1, by1 - by0)
    best, best_score, tried = None, 0.0, set()
    for grow in (0.0, 0.35):
        sx0, sy0 = max(0, int(bx0 - grow * bw)), max(0, int(by0 - grow * bh))
        sx1, sy1 = min(W, int(bx1 + grow * bw)), min(H, int(by1 + grow * bh))
        near = img[sy0:sy1, sx0:sx1]
        if not near.size:
            continue
        bg = _mode_color(near.reshape(-1, 3).astype(np.float32))
        ok = _dist(near, bg) < 26
        ys, xs = np.nonzero(ok)
        if not len(ys):
            continue
        # tohumlar: ortaya en yakın nokta + kutuya yayılmış birkaç nokta
        order = np.argsort((ys - (sy1 - sy0) / 2) ** 2 + (xs - (sx1 - sx0) / 2) ** 2)
        picks = list(order[:1]) + list(order[:: max(1, len(order) // 8)][:8])
        span = max(sx1 - sx0, sy1 - sy0)
        win = (max(0, sx0 - int(2.5 * span)), max(0, sy0 - int(2.5 * span)),
               min(W, sx1 + int(2.5 * span)), min(H, sy1 + int(2.5 * span)))
        for k in picks:
            seed = (int(xs[k] + sx0), int(ys[k] + sy0))
            fm = _flood(img, win, seed)
            fys, fxs = np.nonzero(fm)
            fx0, fy0, fx1, fy1 = fxs.min(), fys.min(), fxs.max() + 1, fys.max() + 1
            key = (fx0, fy0, fx1, fy1, int(fm.sum()))
            if key in tried:
                continue
            tried.add(key)
            wx0, wy0, wx1, wy1 = win
            if (fx0 == 0 and wx0 > 0) or (fy0 == 0 and wy0 > 0) or (fx1 >= fm.shape[1] and wx1 < W) or \
                    (fy1 >= fm.shape[0] and wy1 < H):
                continue  # açık alan (sayfa zemini): balon değil
            area = fm.sum()
            if area > 0.25 * H * W or area < 0.3 * bw * bh or area > 14 * bw * bh:
                continue  # sayfa zemini / modelin kutusuna göre çok büyük bölge (gökyüzü, duvar): balon değil
            sub = fm[fy0:fy1, fx0:fx1]
            n, lab, stats, _ = cv2.connectedComponentsWithStats((~sub).astype(np.uint8), connectivity=8)
            sh, sw = sub.shape
            keep = np.zeros(n, bool)
            for c in range(1, n):
                x, y, w, h, _a = stats[c]
                keep[c] = not (x == 0 or y == 0 or x + w >= sw or y + h >= sh)  # kenara değen: balon çizgisi
            holes = keep[lab]
            if not holes.any():
                continue
            parts = stats[1:][keep[1:]]
            if parts.shape[0] < 2 or parts[:, 4].max() > 0.6 * holes.sum():
                continue  # tek büyük delik: çizim (panel zemininin içindeki karakter), yazı değil
            # Balon mu, çizimin bir parçası mı: içi düz renkli, deliklerin (yazının) payı makul olmalı.
            inner_px = img[wy0 + fy0:wy0 + fy1, wx0 + fx0:wx0 + fx1][sub]
            ratio = holes.sum() / max(1, (sub | holes).sum())
            if not 0.008 <= ratio <= 0.5 or float(np.std(inner_px.reshape(-1, 3), axis=0).mean()) > 22:
                continue
            hys, hxs = np.nonzero(holes)
            tx0, ty0 = hxs.min() + fx0 + wx0, hys.min() + fy0 + wy0
            tx1, ty1 = hxs.max() + 1 + fx0 + wx0, hys.max() + 1 + fy0 + wy0
            ix = max(0, min(tx1, bx1) - max(tx0, bx0))
            iy = max(0, min(ty1, by1) - max(ty0, by0))
            inter = ix * iy
            union = (tx1 - tx0) * (ty1 - ty0) + bw * bh - inter
            score = inter / union if union else 0.0
            if score > best_score:
                inside = np.zeros((H, W), bool)
                inside[wy0 + fy0:wy0 + fy1, wx0 + fx0:wx0 + fx1] = sub | holes
                text = np.zeros((H, W), bool)
                text[wy0 + fy0:wy0 + fy1, wx0 + fx0:wx0 + fx1] = holes
                fill = np.median(img[wy0:wy1, wx0:wx1][fm].reshape(-1, 3).astype(np.float32), axis=0)
                best, best_score = (inside, text, fill), score
        if best_score >= 0.25:
            break
    return best if best_score >= 0.12 else None


def _free_text(img: np.ndarray, box: tuple[int, int, int, int], colors: list):
    """Balon bulunamayan yazı: (yazı maskesi, zemin rengi, açık_zemin_mi) ya da None.

    Modelin kutusu biraz genişletilip bakılır. Kutunun çoğu düz renkliyse (açık balonun ya da kutunun içi) yazı, o
    zeminden belirgin ayrılan ve kutunun kenarına değmeyen parçalardır. Değilse (çizim üstü) modelin verdiği yazı/kontur
    rengine yakın, kutunun kenarına değmeyen parçalar alınır. Maske kutunun çoğunu kaplıyorsa çizim sayılır (None)."""
    import cv2

    H, W = img.shape[:2]
    bx0, by0, bx1, by1 = box
    bw, bh = bx1 - bx0, by1 - by0
    pad = int(max(4, 0.12 * max(bw, bh)))
    rx0, ry0, rx1, ry1 = max(0, bx0 - pad), max(0, by0 - pad), min(W, bx1 + pad), min(H, by1 + pad)
    reg = img[ry0:ry1, rx0:rx1]
    if not reg.size:
        return None
    bg = _mode_color(reg.reshape(-1, 3).astype(np.float32))
    plain = (_dist(reg, bg) < 30).mean() >= 0.5
    if plain:
        ink = _dist(reg, bg) > 100
    else:
        ink = np.zeros(reg.shape[:2], bool)
        for c in colors:
            if c is not None:
                ink |= _dist(reg, c) < 55
    if not ink.any():
        return None
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
    rh, rw = ink.shape
    keep = np.zeros(n, bool)
    for c in range(1, n):
        x, y, w, h, a = stats[c]
        touches = x == 0 or y == 0 or x + w >= rw or y + h >= rh
        keep[c] = not touches and h < 0.9 * rh and a > 3
    mask = keep[lab]
    if not mask.any() or mask.mean() > 0.45 or (keep.sum() < 2 and mask.sum() < 40):
        return None
    full = np.zeros((H, W), bool)
    full[ry0:ry1, rx0:rx1] = mask
    return full, bg, plain


def _contrast(bg) -> str:
    b, g, r = (float(v) for v in bg)
    return "#111111" if 0.299 * r + 0.587 * g + 0.114 * b > 140 else "#ffffff"


def process_page(blob: bytes, items: list[dict], quality: int = 80) -> tuple[list[dict], list[bytes], tuple[int, int]]:
    """items: modelin öğeleri (box 0–1000, kind, color, stroke, lines...). Döner: (dizgi bilgileri, yamalar, (w, h)).

    Her öğeye eklenen: "area" (Türkçenin yazılacağı alan), "max" (sığmazsa genişleyebileceği en büyük alan),
    "fs" (özgün yazı boyu, sayfa yüksekliğinin %'si), "color", "stroke", "patch" (yama yeri), "pi" (yama sırası; yoksa -1).
    Yazısı bulunamayan, ses efekti ve künye öğeleri dizilmez ("skip": True; özgün yazı yerinde kalır).
    Aynı balona düşen öğeler tek metinde birleşir (üst üste yazılmasın)."""
    import cv2

    img = cv2.imdecode(np.frombuffer(blob, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("görsel okunamadı")
    H, W = img.shape[:2]
    clean = img.copy()
    cleaned: list[np.ndarray | None] = []
    out: list[dict] = []
    owner: dict[tuple, int] = {}  # balon → onu kullanan ilk öğe
    cands = page_bubbles(img)
    boxes = []
    for it in items:
        if it.get("kind") == "kredi" or (it.get("kind") == "efekt" and not it.get("mark_box")) or \
                not str(it.get("tr") or "").strip():
            boxes.append(None)
            continue
        y0, x0, y1, x1 = it["box"]
        boxes.append((int(x0 * W / 1000), int(y0 * H / 1000), int(x1 * W / 1000), int(y1 * H / 1000)))
    # Kayık kutuyu uzaktaki bir balona taşımak yalnız kutunun kendisinde yazı yoksa: kutuda yazı varsa model doğru
    # yeri göstermiştir (balonsuz anlatım, açık zemin), en yakın balon başka bir konuşmadır.
    far_ok = []
    for it, b in zip(items, boxes):
        # OCR'nin bulduğu yazının yeri kesindir: uzaktaki bir balona taşınmaz
        far_ok.append(b is not None and not it.get("ocr") and
                      _free_text(img, b, [_bgr(it.get("color", "")), _bgr(it.get("stroke", ""))]) is None)
    assigned = match_bubbles(boxes, cands, W, H, far_ok)
    # Numaralı işaretle çevrilen öğe: yeri kesin (adayın yazı alanı) — aynı adayı yeniden bul.
    for n_it, it in enumerate(items):
        mb = it.get("mark_box")
        if not mb or boxes[n_it] is None:
            continue
        t, l, h, w = mb
        want = (l * W / 100, t * H / 100, (l + w) * W / 100, (t + h) * H / 100)
        best = max(range(len(cands)), key=lambda j: _iou(want, cands[j]["text_bbox"]), default=None)
        if best is not None and _iou(want, cands[best]["text_bbox"]) >= 0.5:
            assigned[n_it] = best
    for n_it, it in enumerate(items):
        o = {**it, "mcolor": it.get("color", ""), "mstroke": it.get("stroke", "")}  # modelin dediği (yeniden dizgi için)
        y0, x0, y1, x1 = it["box"]
        bx0, by0 = int(x0 * W / 1000), int(y0 * H / 1000)
        box = (bx0, by0, min(W, max(bx0 + 3, int(x1 * W / 1000))), min(H, max(by0 + 3, int(y1 * H / 1000))))
        leave = it.get("kind") == "kredi" or (it.get("kind") == "efekt" and not it.get("mark_box"))
        if leave or not str(it.get("tr") or "").strip():
            o.update(skip=True, pi=-1)
            cleaned.append(None)
            out.append(o)
            continue
        tcol, scol = _bgr(it.get("color", "")), _bgr(it.get("stroke", ""))
        if n_it in assigned:
            c = cands[assigned[n_it]]
            cx0_, cy0_, cx1_, cy1_ = c["bbox"]
            inside_f = np.zeros((H, W), bool)
            inside_f[cy0_:cy1_, cx0_:cx1_] = c["inside"]
            text_f = np.zeros((H, W), bool)
            text_f[cy0_:cy1_, cx0_:cx1_] = c["text"]
            found = (inside_f, text_f, c["bg"])
            shape_f = np.zeros((H, W), bool)
            shape_f[cy0_:cy1_, cx0_:cx1_] = c["shape"]
        else:
            found = _bubble(img, box)
            shape_f = found[0] if found else None
        if found:
            inside, text, bg = found
            iys, ixs = np.nonzero(inside)
            ix0, iy0, ix1, iy1 = ixs.min(), iys.min(), ixs.max() + 1, iys.max() + 1
            # aynı yazı kümesi (aday) ya da aynı balon: ikinci öğe birinciye eklenir
            key = ("c", assigned[n_it]) if n_it in assigned else (int(ix0), int(iy0), int(ix1), int(iy1))
            if key in owner:  # aynı balonda ikinci parça: metni ilk öğeye ekle
                first = out[owner[key]]
                first.setdefault("tr0", first["tr"])
                first["tr"] = (first["tr"].rstrip() + " " + str(it.get("tr") or "").strip()).strip()
                first["text"] = (str(first.get("text") or "") + " " + str(it.get("text") or "")).strip()
                o.update(skip=True, merged=True, pi=-1)
                cleaned.append(None)
                out.append(o)
                continue
            owner[key] = len(out)
            rect = inside.sum() / max(1, (ix1 - ix0) * (iy1 - iy0)) > 0.9  # dikdörtgen kutu mu, oval balon mu
            core = img[text & (_dist(img, bg) > 120)]
            color = _hex(np.median(core.reshape(-1, 3), axis=0)) if len(core) else _contrast(bg)
            stroke = ""
            limit = inside
            rest = img[inside & ~text]
            uniform = len(rest) > 0 and float(np.std(rest.reshape(-1, 3), axis=0).mean()) < 14
            card = False
        else:
            free = _free_text(img, box, [tcol, scol])
            if free is None and it.get("ocr"):
                # OCR'nin kesin bulduğu yazı (noktalı/desenli zemin): yazının kutusuna kart
                tmask = np.zeros((H, W), bool)
                tmask[box[1]:box[3], box[0]:box[2]] = True
                free = (tmask, _mode_color(img[box[1]:box[3], box[0]:box[2]].reshape(-1, 3).astype(np.float32)), False)
            if free is None:  # yazı bulunamadı: kutu güvenilmez, yanlış yere yazmaktansa dokunma
                o.update(skip=True, pi=-1)
                cleaned.append(None)
                out.append(o)
                continue
            text, bg, plain = free
            if it.get("extra"):
                # İşaretlenmemiş yazı (modelin kendi kutusu): yalnız yazı açıkça bulunduysa ve kutuyla uyuşuyorsa dizilir
                tys, txs = np.nonzero(text)
                tb = (txs.min(), tys.min(), txs.max() + 1, tys.max() + 1)
                n_parts = cv2.connectedComponents(text.astype(np.uint8))[0] - 1
                if n_parts < 3 or _iou(tb, box) < 0.3:
                    o.update(skip=True, pi=-1)
                    cleaned.append(None)
                    out.append(o)
                    continue
            limit, rect = None, True
            card = not plain  # düz zeminde (kapanmayan balon) zemin rengiyle silinir, çizim üstünde kart
            color = _contrast(bg) if plain else ""
            stroke = ""
            uniform = plain
        ys, xs = np.nonzero(text)
        ex0, ey0, ex1, ey1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
        runs = _runs(text[ey0:ey1, ex0:ex1])
        try:
            said = max(1, int(it.get("lines") or 1))
        except (TypeError, ValueError):
            said = 1
        lines = max(len(runs), said)
        fs_px = float(np.median(runs)) / 0.72 if runs else (ey1 - ey0) / lines * 0.8
        fs_px = min(fs_px, (ey1 - ey0) / lines * 1.05, (box[3] - box[1]) / lines * 1.1)
        if n_it in assigned:
            fs_px = min(fs_px, cands[assigned[n_it]]["glyph"] / 0.72 * 1.15)
        if found is None and not card:
            # kapanmayan balon: yazıyı zemin rengiyle sil, Türkçe modelin kutusu + yazının alanına yazılır
            k = max(2, int(round(fs_px * 0.12)))
            dil = cv2.dilate(text.astype(np.uint8), np.ones((2 * k + 1, 2 * k + 1), np.uint8)) > 0
            clean[dil] = bg.astype(np.uint8)
            # Türkçenin alanı: yazının çevresindeki düz zeminde kalan en geniş dikdörtgen
            bw_, bh_ = box[2] - box[0], box[3] - box[1]
            wx0, wy0 = max(0, box[0] - bw_), max(0, box[1] - bh_)
            wx1, wy1 = min(W, box[2] + bw_), min(H, box[3] + bh_)
            plain_m = np.zeros((H, W), bool)
            plain_m[wy0:wy1, wx0:wx1] = _dist(img[wy0:wy1, wx0:wx1], bg) < 30
            plain_m |= dil
            g = inscribed_rect(plain_m, (ex0, ey0, ex1, ey1))
            mw, mh = (g[2] - g[0]) * 0.06, (g[3] - g[1]) * 0.06
            mx = (g[0] + mw / 2, g[1] + mh / 2, g[2] - mw / 2, g[3] - mh / 2)
            area = (g[0] + mw, g[1] + mh, g[2] - mw, g[3] - mh)
        elif card:
            # Çizim üstündeki yazı: yazının kapladığı yere düz renkli bir kart (çevresinin baskın rengi) konur;
            # desenli zeminde onarım (inpaint) leke bırakıyordu.
            pad = max(3, int(fs_px * 0.35))
            cx0, cy0 = max(0, ex0 - pad), max(0, ey0 - pad)
            cx1, cy1 = min(W, ex1 + pad), min(H, ey1 + pad)
            ring = img[max(0, cy0 - pad):min(H, cy1 + pad), max(0, cx0 - pad):min(W, cx1 + pad)].reshape(-1, 3)
            fill = _mode_color(ring.astype(np.float32))
            dil = np.zeros((H, W), bool)
            dil[cy0:cy1, cx0:cx1] = True
            clean[dil] = fill.astype(np.uint8)
            color = _contrast(fill)
            area = (cx0, cy0, cx1, cy1)
            gx, gy = (cx1 - cx0) * 0.25, (cy1 - cy0) * 0.25
            mx = (max(0, cx0 - gx), max(0, cy0 - gy), min(W, cx1 + gx), min(H, cy1 + gy))
        else:
            k = max(2, int(round(fs_px * 0.12)))
            dil = cv2.dilate(text.astype(np.uint8), np.ones((2 * k + 1, 2 * k + 1), np.uint8)) > 0
            dil &= limit  # balonun çizgisine dokunma
            if uniform:
                clean[dil] = bg.astype(np.uint8)
            else:
                ys2, xs2 = np.nonzero(dil)
                sx0, sy0 = max(0, xs2.min() - 8), max(0, ys2.min() - 8)
                sx1, sy1 = min(W, xs2.max() + 9), min(H, ys2.max() + 9)
                sub = (slice(sy0, sy1), slice(sx0, sx1))
                clean[sub] = cv2.inpaint(clean[sub], dil[sub].astype(np.uint8) * 255, 3, cv2.INPAINT_TELEA)
            # Türkçenin alanı: yazının alanından başlayıp balonun içinde kalarak büyüyen en geniş dikdörtgen (kenarlardan
            # biraz pay); sığmazsa okuyucu en çok bu dikdörtgenin tamamını kullanır.
            g = inscribed_rect(shape_f if shape_f is not None else inside, (ex0, ey0, ex1, ey1))
            mw, mh = (g[2] - g[0]) * 0.05, (g[3] - g[1]) * 0.05
            mx = (g[0] + mw / 2, g[1] + mh / 2, g[2] - mw / 2, g[3] - mh / 2)
            area = (g[0] + mw, g[1] + mh, g[2] - mw, g[3] - mh)
        cleaned.append(dil)
        o.update(area=_pct(*area, W, H), max=_pct(*mx, W, H), fs=round(fs_px * 100 / H, 3), color=color,
                 stroke=stroke, lines=lines, card=card)
        out.append(o)
    # yamalar: bütün silmeler bittikten sonra kesilir (üst üste binen öğeler birbirini bozmasın)
    patches: list[bytes] = []
    for o, m in zip(out, cleaned):
        if m is None:
            o.setdefault("pi", -1)
            continue
        ys, xs = np.nonzero(m)
        px0, py0, px1, py1 = max(0, xs.min() - 1), max(0, ys.min() - 1), min(W, xs.max() + 2), min(H, ys.max() + 2)
        ok, enc = cv2.imencode(".webp", clean[py0:py1, px0:px1], [cv2.IMWRITE_WEBP_QUALITY, quality])
        if not ok:
            o["pi"] = -1
            continue
        o["patch"] = _pct(px0, py0, px1, py1, W, H)
        o["pi"] = len(patches)
        patches.append(enc.tobytes())
    return out, patches, (W, H)


def annotate(img: np.ndarray, cands: list[dict], max_side: int = 1600) -> bytes:
    """Modele gönderilecek işaretli sayfa: her adayın yazısı numaralı bir çerçeveyle gösterilir (model yazının yerini
    bulmak zorunda kalmaz, yalnız okuyup çevirir). JPEG döner."""
    import cv2

    H, W = img.shape[:2]
    k = min(1.0, max_side / max(H, W))
    out = cv2.resize(img, (int(W * k), int(H * k)), interpolation=cv2.INTER_AREA) if k < 1 else img.copy()
    th = max(2, int(round(2 * k * max(H, W) / 1200)))
    for i, c in enumerate(cands, 1):
        x0, y0, x1, y1 = (int(v * k) for v in c["text_bbox"])
        cv2.rectangle(out, (x0 - 3, y0 - 3), (x1 + 3, y1 + 3), (0, 0, 230), th)
        label = str(i)
        fs = max(0.5, 0.55 * max(H, W) * k / 1200)
        (tw, tht), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, fs, 2)
        lx, ly = max(0, x0 - 3), max(tht + 4, y0 - 5)
        cv2.rectangle(out, (lx, ly - tht - 4), (lx + tw + 4, ly + 2), (0, 0, 230), -1)
        cv2.putText(out, label, (lx + 2, ly - 1), cv2.FONT_HERSHEY_SIMPLEX, fs, (255, 255, 255), 2, cv2.LINE_AA)
    ok, enc = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return enc.tobytes()


def decode(blob: bytes) -> np.ndarray:
    import cv2

    img = cv2.imdecode(np.frombuffer(blob, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("görsel okunamadı")
    return img


def thumb(img: np.ndarray, max_side: int = 768, quality: int = 60) -> bytes:
    """Modele bağlam için küçük sayfa görseli (yazıyı okumaz, sahneyi ve konuşanı görür). JPEG döner."""
    import cv2

    H, W = img.shape[:2]
    k = min(1.0, max_side / max(H, W))
    out = cv2.resize(img, (int(W * k), int(H * k)), interpolation=cv2.INTER_AREA) if k < 1 else img
    return cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


_OCR = None
OCR_MAX_SIDE = 1800


def ocr_available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


def ocr_lines(img: np.ndarray, engine=None) -> list[dict]:
    """RapidOCR (yerel, ücretsiz) satırları: [{x0, y0, x1, y1, t, c}]. Açı sınıflandırıcısı kapalı: kısa İngilizce
    satırları ters çevirip bozuyordu."""
    global _OCR
    if engine is None:
        if _OCR is None:
            from rapidocr_onnxruntime import RapidOCR

            _OCR = RapidOCR()
        engine = _OCR
    # Büyük sayfa (2000×3000 renkli tarama) onnxruntime'da GB'larca bellek tutuyordu (günlük iş OOM ile öldü):
    # OCR küçültülmüş kopyada yapılır, kutular özgün boya geri ölçeklenir.
    k = min(1.0, OCR_MAX_SIDE / max(img.shape[:2]))
    if k < 1.0:
        import cv2

        img = cv2.resize(img, (int(img.shape[1] * k), int(img.shape[0] * k)), interpolation=cv2.INTER_AREA)
    res, _ = engine(img, use_cls=False)
    out = []
    for box, text, conf in res or []:
        b = np.asarray(box, float) / k
        t = str(text).strip()
        if t and float(conf) >= 0.5:
            out.append({"x0": b[:, 0].min(), "y0": b[:, 1].min(), "x1": b[:, 0].max(), "y1": b[:, 1].max(), "t": t,
                        "c": float(conf)})
    return out


def _join_lines(lines: list[dict]) -> str:
    text = ""
    for ln in sorted(lines, key=lambda d: (d["y0"] + d["y1"]) / 2):
        t = ln["t"]
        if text.endswith("-") and len(text) > 1 and text[-2].isalpha() and t[:1].isalpha():
            text = text[:-1] + t  # satır sonunda bölünmüş kelime
        else:
            text = (text + " " + t).strip()
    return text


def ocr_blocks(img: np.ndarray, cands: list[dict], lines: list[dict] | None = None) -> list[dict]:
    """Sayfadaki yazı blokları, okuma sırasıyla (sağdan sola manga sırası): OCR satırları bir balon adayına
    (page_bubbles) düşüyorsa o balonda birleşir, kalanlar (çizim ya da noktalı zemin üstü yazı) yakınlıkla kümelenir.
    Döner [{text, bbox (x0, y0, x1, y1), conf, lines, cand}] (cand: aday indeksi ya da None)."""
    H, W = img.shape[:2]
    lines = ocr_lines(img) if lines is None else lines
    by_cand: dict[int, list[dict]] = {}
    rest: list[dict] = []
    for ln in lines:
        cx, cy = (ln["x0"] + ln["x1"]) / 2, (ln["y0"] + ln["y1"]) / 2
        hits = [i for i, c in enumerate(cands)
                if c["bbox"][0] <= cx <= c["bbox"][2] and c["bbox"][1] <= cy <= c["bbox"][3]]
        if hits:
            # Bir balonda (ya da bitişik iki balonda) birden çok yazı kümesi olabilir: satır, kendi kümesine (yazı
            # kutusu içinde ya da en yakın) gider; yoksa ikinci küme hiç silinmeden İngilizce kalıyordu.
            def dist(i):
                x0, y0, x1, y1 = cands[i]["text_bbox"]
                return max(x0 - cx, 0, cx - x1) + max(y0 - cy, 0, cy - y1)

            best = min(hits, key=lambda i: (dist(i), (cands[i]["bbox"][2] - cands[i]["bbox"][0]) *
                                            (cands[i]["bbox"][3] - cands[i]["bbox"][1])))
            by_cand.setdefault(best, []).append(ln)
        else:
            rest.append(ln)
    # balonsuz satırlar: dikeyde yakın (satır boyu kadar) ve yatayda örtüşen/bitişik satırlar aynı blok
    parent = list(range(len(rest)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(rest):
        ha = a["y1"] - a["y0"]
        for j in range(i + 1, len(rest)):
            b = rest[j]
            hb = b["y1"] - b["y0"]
            if max(ha, hb) > 1.8 * min(ha, hb):
                continue
            gap_y = max(b["y0"] - a["y1"], a["y0"] - b["y1"])
            gap_x = max(b["x0"] - a["x1"], a["x0"] - b["x1"])
            if gap_y < 0.9 * min(ha, hb) and gap_x < 0.8 * min(ha, hb):
                parent[find(i)] = find(j)
    groups: dict[int, list[dict]] = {}
    for i, ln in enumerate(rest):
        groups.setdefault(find(i), []).append(ln)
    blocks = []
    for ci, lns in by_cand.items():
        text = _join_lines(lns)
        if sum(ch.isalpha() for ch in text) < 2 and not re.search(r"[!?]", text):
            continue  # tek harf (çizimden okunmuş "D" gibi): dizilirse balonda anlamsız harf kalıyordu
        blocks.append((lns, ci))
    for lns in groups.values():
        text = _join_lines(lns)
        letters = sum(ch.isalpha() for ch in text)
        if letters < 2 or (letters < 4 and len(lns) == 1 and max(l["c"] for l in lns) < 0.9):
            continue  # sayfa numarası, tek harf, çizimden okunmuş çöp
        blocks.append((lns, None))
    out = []
    for lns, ci in blocks:
        x0, y0 = min(l["x0"] for l in lns), min(l["y0"] for l in lns)
        x1, y1 = max(l["x1"] for l in lns), max(l["y1"] for l in lns)
        out.append({"text": _join_lines(lns), "bbox": (int(x0), int(y0), int(np.ceil(x1)), int(np.ceil(y1))),
                    "conf": round(float(np.mean([l["c"] for l in lns])), 3), "lines": len(lns), "cand": ci})
    band = 0.08 * H
    out.sort(key=lambda b: (int(((b["bbox"][1] + b["bbox"][3]) / 2) // band), -(b["bbox"][0] + b["bbox"][2]) / 2))
    return out
