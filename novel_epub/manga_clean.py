"""Manga sayfasında özgün yazıyı silme ve Türkçe dizgi ölçüleri (yalnız okuma sitesinin sunucusunda; numpy + OpenCV).

Akış (manga-image-translator, comic-translate gibi araçlardaki gibi): model yazının yaklaşık yerini ve biçimini verir →
burada yazının içinde durduğu balon/kutu bulunur (kutunun ortasından zemin rengiyle taşma doldurma; kapalı bir bölge
çıkarsa balondur) → balonun içindeki "delikler" yazıdır (balon çizgisi dışarıda kalır) → yazı zemin rengiyle doldurulur
ya da (desenli zeminde) OpenCV ile onarılır → temizlenmiş küçük parça (yama) WebP olarak saklanır. Okuyucu yamayı özgün
görselin üstüne koyup Türkçeyi aynı renk, boyut, eğiklik ve açıyla, balonun iç alanına sığdırarak yazar.
Balonsuz yazıda (ses efekti, çizim üstü) yazı rengine yakın pikseller silinir. Ölçüler sayfanın yüzdesidir.
"""
from __future__ import annotations

import numpy as np

KINDS = ("balon", "dusunce", "anlatim", "bagirma", "efekt", "yazi", "el", "kredi")
FREE_KINDS = ("efekt",)  # balon aramadan doğrudan renkle silinenler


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


def _bubble(img: np.ndarray, box: tuple[int, int, int, int]):
    """Kutuyu içine alan kapalı balon/kutu: (iç alan maskesi, yazı maskesi, zemin rengi) ya da None (tam sayfa boyu)."""
    import cv2

    H, W = img.shape[:2]
    bx0, by0, bx1, by1 = box
    bw, bh = bx1 - bx0, by1 - by0
    wx0, wy0 = max(0, int(bx0 - 2.5 * bw)), max(0, int(by0 - 2.5 * bh))
    wx1, wy1 = min(W, int(bx1 + 2.5 * bw)), min(H, int(by1 + 2.5 * bh))
    win = img[wy0:wy1, wx0:wx1]
    near = img[by0:by1, bx0:bx1].reshape(-1, 3).astype(np.float32)
    if not len(near):
        return None
    bg = _mode_color(near)
    # tohum: kutuda zemin renginde, ortaya en yakın piksel
    ys, xs = np.nonzero(_dist(img[by0:by1, bx0:bx1], bg) < 26)
    if not len(ys):
        return None
    k = int(np.argmin((ys - bh / 2) ** 2 + (xs - bw / 2) ** 2))
    seed = (int(xs[k] + bx0 - wx0), int(ys[k] + by0 - wy0))
    ff = np.zeros((win.shape[0] + 2, win.shape[1] + 2), np.uint8)
    cv2.floodFill(win.copy(), ff, seed, (0, 0, 0), (20, 20, 20), (20, 20, 20),
                  8 | cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE | (255 << 8))
    fm = ff[1:-1, 1:-1] > 0
    fys, fxs = np.nonzero(fm)
    fx0, fy0, fx1, fy1 = fxs.min(), fys.min(), fxs.max() + 1, fys.max() + 1
    if (fx0 == 0 and wx0 > 0) or (fy0 == 0 and wy0 > 0) or (fx1 >= fm.shape[1] and wx1 < W) or (fy1 >= fm.shape[0] and wy1 < H):
        return None  # açık alan (sayfa zemini): balon değil
    if fm.sum() > 0.25 * H * W:
        return None
    if fm.sum() < 0.35 * bw * bh:
        return None  # harf içi boşluk gibi küçük bir bölge
    sub = fm[fy0:fy1, fx0:fx1]
    n, lab, stats, _ = cv2.connectedComponentsWithStats((~sub).astype(np.uint8), connectivity=8)
    sh, sw = sub.shape
    keep = np.zeros(n, bool)
    for c in range(1, n):
        x, y, w, h, _a = stats[c]
        keep[c] = not (x == 0 or y == 0 or x + w >= sw or y + h >= sh)  # kenara değen: balon çizgisi / dışarısı
    holes = keep[lab]
    if not holes.any():
        return None
    inside = np.zeros((H, W), bool)
    inside[wy0 + fy0:wy0 + fy1, wx0 + fx0:wx0 + fx1] = sub | holes
    text = np.zeros((H, W), bool)
    text[wy0 + fy0:wy0 + fy1, wx0 + fx0:wx0 + fx1] = holes
    return inside, text, np.median(win[fm].reshape(-1, 3).astype(np.float32), axis=0)


def _free_text(img: np.ndarray, box: tuple[int, int, int, int], colors: list):
    """Balonsuz yazı: kutu çevresinde yazı/kontur rengine yakın parçalar (tam sayfa maskesi) ya da None."""
    import cv2

    H, W = img.shape[:2]
    bx0, by0, bx1, by1 = box
    bw, bh = bx1 - bx0, by1 - by0
    pad = int(max(6, 0.3 * max(bw, bh)))
    rx0, ry0, rx1, ry1 = max(0, bx0 - pad), max(0, by0 - pad), min(W, bx1 + pad), min(H, by1 + pad)
    reg = img[ry0:ry1, rx0:rx1]
    ink = np.zeros(reg.shape[:2], bool)
    for c in colors:
        if c is not None:
            ink |= _dist(reg, c) < 60
    if not ink.any():
        return None
    n, lab, stats, cent = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
    keep = np.zeros(n, bool)
    gx0, gy0, gx1, gy1 = bx0 - rx0 - bw * 0.15, by0 - ry0 - bh * 0.15, bx1 - rx0 + bw * 0.15, by1 - ry0 + bh * 0.15
    for c in range(1, n):
        cx, cy = cent[c]
        keep[c] = gx0 <= cx <= gx1 and gy0 <= cy <= gy1 and stats[c][4] < 0.4 * reg.shape[0] * reg.shape[1]
    mask = keep[lab]
    if not mask.any():
        return None
    full = np.zeros((H, W), bool)
    full[ry0:ry1, rx0:rx1] = mask
    return full


def process_page(blob: bytes, items: list[dict], quality: int = 82) -> tuple[list[dict], list[bytes], tuple[int, int]]:
    """items: modelin öğeleri (box 0–1000, kind, color, stroke, lines...). Döner: (dizgi bilgileri, yamalar, (w, h)).

    Her öğeye eklenen: "area" (Türkçenin yazılacağı alan), "fs" (özgün yazı boyu, sayfa yüksekliğinin %'si),
    "color", "stroke", "patch" (yama yeri) ve "pi" (yamalar listesindeki sırası; yoksa -1)."""
    import cv2

    img = cv2.imdecode(np.frombuffer(blob, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("görsel okunamadı")
    H, W = img.shape[:2]
    clean = img.copy()
    cleaned: list[np.ndarray | None] = []
    out: list[dict] = []
    for it in items:
        y0, x0, y1, x1 = it["box"]
        bx0, by0 = int(x0 * W / 1000), int(y0 * H / 1000)
        box = (bx0, by0, min(W, max(bx0 + 3, int(x1 * W / 1000))), min(H, max(by0 + 3, int(y1 * H / 1000))))
        tcol, scol = _bgr(it.get("color", "")), _bgr(it.get("stroke", ""))
        o = {**it}
        found = None if it.get("kind") in FREE_KINDS else _bubble(img, box)
        if found:
            inside, text, bg = found
            iys, ixs = np.nonzero(inside)
            ix0, iy0, ix1, iy1 = ixs.min(), iys.min(), ixs.max() + 1, iys.max() + 1
            rect = inside.sum() / max(1, (ix1 - ix0) * (iy1 - iy0)) > 0.9  # dikdörtgen kutu mu, oval balon mu
            core = img[text & (_dist(img, bg) > 120)]
            color = _hex(np.median(core.reshape(-1, 3), axis=0)) if len(core) else (_hex(tcol) if tcol is not None else "#000000")
            stroke = ""
            limit = inside
            rest = img[inside & ~text]
            uniform = len(rest) > 0 and float(np.std(rest.reshape(-1, 3), axis=0).mean()) < 14
        else:
            text = _free_text(img, box, [tcol, scol])
            if text is None:  # yazı bulunamadı: Türkçe yalnız kontur gölgesiyle okunur
                o.update(area=_pct(*box, W, H), fs=round((box[3] - box[1]) * 100 / H / max(1, int(it.get("lines") or 1)) * 0.8, 3),
                         color=_hex(tcol) if tcol is not None else "#ffffff",
                         stroke=_hex(scol) if scol is not None else "#000000", pi=-1)
                cleaned.append(None)
                out.append(o)
                continue
            limit, rect, uniform, bg = None, False, False, None
            color = _hex(tcol) if tcol is not None else "#000000"
            stroke = _hex(scol) if scol is not None else ""
        ys, xs = np.nonzero(text)
        ex0, ey0, ex1, ey1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
        runs = _runs(text[ey0:ey1, ex0:ex1])
        try:
            said = max(1, int(it.get("lines") or 1))
        except (TypeError, ValueError):
            said = 1
        lines = max(len(runs), said)
        fs_px = float(np.median(runs)) / 0.72 if runs else (ey1 - ey0) / lines * 0.8
        fs_px = min(fs_px, (ey1 - ey0) / lines * 1.05)
        k = max(2, int(round(fs_px * 0.12)))
        dil = cv2.dilate(text.astype(np.uint8), np.ones((2 * k + 1, 2 * k + 1), np.uint8)) > 0
        if limit is not None:
            dil &= limit  # balonun çizgisine dokunma
        if uniform and bg is not None:
            clean[dil] = bg.astype(np.uint8)
        else:
            ys2, xs2 = np.nonzero(dil)
            sx0, sy0 = max(0, xs2.min() - 8), max(0, ys2.min() - 8)
            sx1, sy1 = min(W, xs2.max() + 9), min(H, ys2.max() + 9)
            sub = (slice(sy0, sy1), slice(sx0, sx1))
            clean[sub] = cv2.inpaint(clean[sub], dil[sub].astype(np.uint8) * 255, 3, cv2.INPAINT_TELEA)
        cleaned.append(dil)
        # Türkçenin alanı: balonun iç alanına sığan dikdörtgen (oval balonda ~%76), yoksa yazının alanı
        if found:
            s = 0.94 if rect else 0.76
            cx, cy = (ix0 + ix1) / 2, (iy0 + iy1) / 2
            hw, hh = (ix1 - ix0) * s / 2, (iy1 - iy0) * (s + 0.04) / 2
            area = (min(ex0, cx - hw), min(ey0, cy - hh), max(ex1, cx + hw), max(ey1, cy + hh))
            area = (max(ix0, area[0]), max(iy0, area[1]), min(ix1, area[2]), min(iy1, area[3]))
        else:
            gx, gy = (ex1 - ex0) * 0.08 + 2, (ey1 - ey0) * 0.08 + 2
            area = (max(0, ex0 - gx), max(0, ey0 - gy), min(W, ex1 + gx), min(H, ey1 + gy))
        o.update(area=_pct(*area, W, H), fs=round(fs_px * 100 / H, 3), color=color, stroke=stroke, lines=lines)
        out.append(o)
    # yamalar: bütün silmeler bittikten sonra kesilir (üst üste binen öğeler birbirini bozmasın)
    patches: list[bytes] = []
    for o, m in zip(out, cleaned):
        if m is None:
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
