"""Manga sayfasında özgün yazıyı silme ve Türkçe dizgi ölçüleri (yalnız okuma sitesinin sunucusunda; numpy + OpenCV).

Akış (manga-image-translator, comic-translate gibi araçlardaki gibi): model yazının yerini ve biçimini verir →
burada kutunun çevresinden zemin rengi bulunur, mürekkep (yazı pikselleri) ayrılır, balonun çizgisi korunur (bölgenin
kenarına değen parçalar yazı sayılmaz) → yazı zemin rengiyle doldurulur ya da (desenli zeminde) OpenCV ile onarılır →
temizlenmiş küçük parça (yama) WebP olarak saklanır; okuyucu yamayı özgün görselin üstüne koyup Türkçeyi aynı renk,
boyut, eğiklik ve açıyla yazar. Ölçüler sayfanın yüzdesi olarak tutulur (görsel hangi boyda açılırsa açılsın oturur).
"""
from __future__ import annotations

import numpy as np

KINDS = ("balon", "dusunce", "anlatim", "bagirma", "efekt", "yazi", "el", "kredi")
BUBBLE_KINDS = ("balon", "dusunce", "bagirma", "anlatim")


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


def _pct(x0: int, y0: int, x1: int, y1: int, w: int, h: int) -> list[float]:
    """[üst, sol, yükseklik, genişlik] — sayfanın yüzdesi."""
    return [round(y0 * 100 / h, 2), round(x0 * 100 / w, 2), round((y1 - y0) * 100 / h, 2), round((x1 - x0) * 100 / w, 2)]


def _dist(img: np.ndarray, color: np.ndarray) -> np.ndarray:
    return np.sqrt(((img.astype(np.float32) - color) ** 2).sum(axis=2))


def _lines(mask: np.ndarray) -> list[int]:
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
    masks: list[tuple[np.ndarray, tuple[int, int, int, int]] | None] = []
    out: list[dict] = []
    for it in items:
        y0, x0, y1, x1 = it["box"]
        bx0, by0 = int(x0 * W / 1000), int(y0 * H / 1000)
        bx1, by1 = max(bx0 + 2, int(x1 * W / 1000)), max(by0 + 2, int(y1 * H / 1000))
        bw, bh = bx1 - bx0, by1 - by0
        pad = int(max(6, 0.22 * max(bw, bh)))
        rx0, ry0, rx1, ry1 = max(0, bx0 - pad), max(0, by0 - pad), min(W, bx1 + pad), min(H, by1 + pad)
        reg = img[ry0:ry1, rx0:rx1]
        # zemin: kutunun biraz genişletilmiş alanındaki en yaygın renk (yazı alanın küçük bir kısmıdır)
        g = int(max(3, 0.08 * max(bw, bh)))
        near = img[max(0, by0 - g):min(H, by1 + g), max(0, bx0 - g):min(W, bx1 + g)].reshape(-1, 3).astype(np.float32)
        q = (near // 24).astype(np.int32)
        codes = q[:, 0] * 10000 + q[:, 1] * 100 + q[:, 2]
        vals, counts = np.unique(codes, return_counts=True)
        top = vals[counts.argmax()]
        bg = np.median(near[codes == top], axis=0)
        dn = np.sqrt(((near - bg) ** 2).sum(axis=1))
        plain = float((dn < 40).mean()) > 0.55
        box_px = near[dn < 40]
        tcol, scol = _bgr(it.get("color", "")), _bgr(it.get("stroke", ""))
        if plain:
            ink = _dist(reg, bg) > 70
        else:  # desenli zemin: modelin söylediği yazı/kontur rengine yakın pikseller
            ink = np.zeros(reg.shape[:2], bool)
            for c in (tcol, scol):
                if c is not None:
                    ink |= _dist(reg, c) < 60
        n, lab, stats, cent = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
        keep = np.zeros(n, bool)
        gx0, gy0, gx1, gy1 = bx0 - rx0 - bw * 0.1, by0 - ry0 - bh * 0.1, bx1 - rx0 + bw * 0.1, by1 - ry0 + bh * 0.1
        rh, rw = reg.shape[:2]
        for c in range(1, n):
            x, y, w, h, area = stats[c]
            cx, cy = cent[c]
            if not (gx0 <= cx <= gx1 and gy0 <= cy <= gy1):
                continue
            if plain and (x == 0 or y == 0 or x + w >= rw or y + h >= rh):
                continue  # bölgenin kenarına değen: balon çizgisi ya da çizim
            if area > 0.45 * rw * rh:
                continue
            keep[c] = True
        mask = keep[lab]
        o = {**it}
        if not mask.any():
            if plain:  # yazı bulunamadı: kutuyu zemin rengiyle kapat
                mask = np.zeros_like(ink)
                mask[by0 - ry0:by1 - ry0, bx0 - rx0:bx1 - rx0] = True
            else:
                o.update(area=_pct(bx0, by0, bx1, by1, W, H), fs=round(bh * 100 / H / max(1, int(it.get("lines") or 1)) * 0.8, 2),
                         color=_hex(tcol) if tcol is not None else "#ffffff", stroke=_hex(scol) if scol is not None else "#000000",
                         pi=-1)
                masks.append(None)
                out.append(o)
                continue
        ys, xs = np.nonzero(mask)
        ex0, ey0, ex1, ey1 = xs.min() + rx0, ys.min() + ry0, xs.max() + 1 + rx0, ys.max() + 1 + ry0
        # yazı boyu: satır şeritlerinden (büyük harf yüksekliği ≈ 0.72 em)
        runs = _lines(mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1])
        try:
            said = max(1, int(it.get("lines") or 1))
        except (TypeError, ValueError):
            said = 1
        lines = max(len(runs), said)
        if runs:
            fs_px = float(np.median(runs)) / 0.72
            fs_px = min(fs_px, (ey1 - ey0) / lines * 1.05)
        else:
            fs_px = (ey1 - ey0) / lines * 0.8
        # renk: düz zeminde ölçülür (mürekkebin en koyu/özlü kısmı), desenlide modelinki
        if plain:
            core = reg[mask & (_dist(reg, bg) > 120)]
            color = _hex(np.median(core.reshape(-1, 3), axis=0)) if len(core) else _hex(tcol if tcol is not None else [0, 0, 0])
            stroke = ""
        else:
            color = _hex(tcol) if tcol is not None else "#000000"
            stroke = _hex(scol) if scol is not None else ""
        k = max(2, int(round(fs_px * 0.12)))
        dil = cv2.dilate(mask.astype(np.uint8), np.ones((2 * k + 1, 2 * k + 1), np.uint8)) > 0
        full = np.zeros((H, W), bool)
        full[ry0:ry1, rx0:rx1] = dil
        masks.append((full, (ex0, ey0, ex1, ey1)))
        if plain and len(box_px) and float(np.std(box_px, axis=0).mean()) < 14:
            clean[full] = bg.astype(np.uint8)
        else:
            sub = (slice(ry0, ry1), slice(rx0, rx1))
            clean[sub] = cv2.inpaint(clean[sub], dil.astype(np.uint8) * 255, 3, cv2.INPAINT_TELEA)
        # Türkçenin alanı: balonun iç boşluğu (temizlenmiş görselde zemin rengiyle dolan bölge), yoksa yazının alanı
        area = (ex0, ey0, ex1, ey1)
        if plain and it.get("kind") in BUBBLE_KINDS:
            mx, my = int((ex1 - ex0) * 1.6) + 10, int((ey1 - ey0) * 1.6) + 10
            fx0, fy0, fx1, fy1 = max(0, ex0 - mx), max(0, ey0 - my), min(W, ex1 + mx), min(H, ey1 + my)
            sub = clean[fy0:fy1, fx0:fx1].copy()
            ffm = np.zeros((sub.shape[0] + 2, sub.shape[1] + 2), np.uint8)
            seed = ((ex0 + ex1) // 2 - fx0, (ey0 + ey1) // 2 - fy0)
            cv2.floodFill(sub, ffm, seed, (0, 0, 0), (18, 18, 18), (18, 18, 18),
                          4 | cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE | (255 << 8))
            fm = ffm[1:-1, 1:-1] > 0
            if fm.any():
                fys, fxs = np.nonzero(fm)
                ix0, iy0, ix1, iy1 = fxs.min(), fys.min(), fxs.max() + 1, fys.max() + 1
                touches = ix0 == 0 or iy0 == 0 or ix1 >= fm.shape[1] or iy1 >= fm.shape[0]
                if not touches:
                    shrink = 0.92 if it.get("kind") == "anlatim" else 0.78
                    cx, cy, hw, hh = (ix0 + ix1) / 2 + fx0, (iy0 + iy1) / 2 + fy0, (ix1 - ix0) * shrink / 2, (iy1 - iy0) * (shrink + 0.04) / 2
                    area = (int(min(ex0, cx - hw)), int(min(ey0, cy - hh)), int(max(ex1, cx + hw)), int(max(ey1, cy + hh)))
        if area == (ex0, ey0, ex1, ey1):
            gx, gy = int((ex1 - ex0) * 0.06) + 2, int((ey1 - ey0) * 0.06) + 2
            area = (max(0, ex0 - gx), max(0, ey0 - gy), min(W, ex1 + gx), min(H, ey1 + gy))
        o.update(area=_pct(*area, W, H), fs=round(fs_px * 100 / H, 3), color=color, stroke=stroke)
        out.append(o)
    # yamalar: bütün silmeler bittikten sonra kesilir (üst üste binen öğeler birbirini bozmasın)
    patches: list[bytes] = []
    for o, m in zip(out, masks):
        if m is None:
            continue
        full, _ = m
        ys, xs = np.nonzero(full)
        px0, py0, px1, py1 = max(0, xs.min() - 1), max(0, ys.min() - 1), min(W, xs.max() + 2), min(H, ys.max() + 2)
        ok, enc = cv2.imencode(".webp", clean[py0:py1, px0:px1], [cv2.IMWRITE_WEBP_QUALITY, quality])
        if not ok:
            o["pi"] = -1
            continue
        o["patch"] = _pct(px0, py0, px1, py1, W, H)
        o["pi"] = len(patches)
        patches.append(enc.tobytes())
    return out, patches, (W, H)
