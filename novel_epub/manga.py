"""Manga: MangaDex'ten bilgi ve bölüm listesi, sayfa görsellerinin yapay zekâyla (görsel okuyan model) çevirisi.

Görseller sunucuda saklanmaz (disk): okuyucu sayfaları MangaDex'in görsel sunucusundan açar; burada yalnız her sayfadaki
konuşma balonlarının yeri (0–1000 ölçeğinde kutu) ve Türkçesi tutulur. Okuyucu Türkçeyi balonun üstüne yazar.

Klasör (kitaplık klasörünün yanında `kutuphane-manga/`):
  <slug>/manga.json     bilgi + bölümler [{index, number, title, id, pages}]
  <slug>/kapak.jpg      kapak
  <slug>/sozluk.json    adlar/terimler (İngilizce → Türkçe), çeviri boyunca büyür
  <slug>/ceviri/00012.json  {index, number, chapter_id, pages: [{file, bubbles: [{box, text, tr, kind}]}], model, t}

CLI: python -m novel_epub.manga populer | ekle <mangadex linki> | cevir <slug> [--ilk N --son M --en-cok K] | guncelle
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.mangadex.org"
UA = "Kitaplik/1.0 (kisisel okuma; github.com/N4CR0N/novel-epub)"
RATINGS = ("safe", "suggestive")
PAGES_PER_REQUEST = 4
DEFAULT_MODELS = "gemini-3.5-flash-lite, gemini-3.1-flash-lite"


def _get(url: str, params: list[tuple[str, str]] | None = None, raw: bool = False, retries: int = 3):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    last: Exception | None = None
    for k in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=40) as r:
                body = r.read()
            time.sleep(0.25)  # MangaDex: saniyede en çok ~5 istek
            return body if raw else json.loads(body)
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429 or e.code >= 500:
                time.sleep(5 * (k + 1))
                continue
            raise
        except OSError as e:
            last = e
            time.sleep(3 * (k + 1))
    raise last or RuntimeError(url)


def manga_id(text: str) -> str:
    m = re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", text or "")
    if not m:
        raise ValueError("MangaDex manga linki ya da kimliği bekleniyor")
    return m.group(0)


def slugify(title: str, mid: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60]
    return s or mid[:8]


def _title(attrs: dict) -> str:
    t = attrs.get("title") or {}
    if t.get("en"):
        return t["en"]
    for alt in attrs.get("altTitles") or []:
        if alt.get("en"):
            return alt["en"]
    return next(iter(t.values()), "")


def fetch_info(mid: str) -> dict:
    d = _get(f"{API}/manga/{mid}", [("includes[]", "cover_art"), ("includes[]", "author"), ("includes[]", "artist")])["data"]
    a = d["attributes"]
    rel = d.get("relationships") or []
    cover = next((r["attributes"]["fileName"] for r in rel if r["type"] == "cover_art" and r.get("attributes")), "")
    people = []
    for r in rel:
        if r["type"] in ("author", "artist") and r.get("attributes") and r["attributes"].get("name") not in people:
            people.append(r["attributes"]["name"])
    alts = []
    for alt in a.get("altTitles") or []:
        for lang, v in alt.items():
            if lang in ("en", "ja", "ja-ro", "ko", "zh", "tr") and v not in alts:
                alts.append(v)
    return {"id": mid, "url": f"https://mangadex.org/title/{mid}", "title": _title(a), "alt": alts[:6],
            "description": (a.get("description") or {}).get("en", ""), "status": a.get("status") or "",
            "year": a.get("year"), "lang": a.get("originalLanguage") or "", "authors": people,
            "genres": [t["attributes"]["name"].get("en", "") for t in a.get("tags") or []
                       if t["attributes"].get("group") in ("genre", "theme")],
            "cover_url": f"https://uploads.mangadex.org/covers/{mid}/{cover}.512.jpg" if cover else "",
            "content_rating": a.get("contentRating") or ""}


def fetch_chapters(mid: str) -> list[dict]:
    """İngilizce bölümler, numara sırasıyla; aynı numaranın birden çok çevirisinden en çok sayfalısı."""
    best: dict[str, dict] = {}
    offset = 0
    while True:
        d = _get(f"{API}/manga/{mid}/feed", [("translatedLanguage[]", "en"), ("limit", "500"), ("offset", str(offset)),
                                             ("order[chapter]", "asc"), ("includeExternalUrl", "0")]
                 + [("contentRating[]", r) for r in RATINGS + ("erotica",)])
        for c in d.get("data") or []:
            a = c["attributes"]
            if a.get("externalUrl") or not a.get("pages"):
                continue
            num = a.get("chapter") or "0"
            if num not in best or a["pages"] > best[num]["pages"]:
                best[num] = {"number": num, "title": a.get("title") or "", "id": c["id"], "pages": a["pages"]}
        offset += 500
        if offset >= d.get("total", 0):
            break

    def key(num: str) -> float:
        try:
            return float(num)
        except ValueError:
            return 1e9

    out = sorted(best.values(), key=lambda c: key(c["number"]))
    for i, c in enumerate(out, 1):
        c["index"] = i
    return out


def at_home(chapter_id: str) -> dict:
    """Sayfa görsellerinin adresleri (yaklaşık 15 dakika geçerli)."""
    d = _get(f"{API}/at-home/server/{chapter_id}")
    base, ch = d["baseUrl"], d["chapter"]
    return {"files": ch["data"], "full": [f"{base}/data/{ch['hash']}/{f}" for f in ch["data"]],
            "saver": [f"{base}/data-saver/{ch['hash']}/{f}" for f in ch["dataSaver"]]}


def popular(limit: int = 40) -> list[dict]:
    d = _get(f"{API}/manga", [("limit", str(limit)), ("order[followedCount]", "desc"), ("availableTranslatedLanguage[]", "en"),
                              ("hasAvailableChapters", "true")] + [("contentRating[]", r) for r in RATINGS])
    return [{"id": m["id"], "title": _title(m["attributes"]), "status": m["attributes"].get("status"),
             "lang": m["attributes"].get("originalLanguage")} for m in d.get("data") or []]


# --- depo ---------------------------------------------------------------------------------------------------------
class MangaStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def slugs(self) -> list[str]:
        return sorted(p.parent.name for p in self.root.glob("*/manga.json")) if self.root.exists() else []

    def meta(self, slug: str) -> dict | None:
        try:
            return json.loads((self.root / slug / "manga.json").read_text("utf-8"))
        except (OSError, ValueError):
            return None

    def save_meta(self, slug: str, meta: dict) -> None:
        d = self.root / slug
        d.mkdir(parents=True, exist_ok=True)
        (d / "manga.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")

    def translated(self, slug: str) -> set[int]:
        d = self.root / slug / "ceviri"
        return {int(p.stem) for p in d.glob("*.json") if p.stem.isdigit()} if d.exists() else set()

    def load(self, slug: str, index: int) -> dict | None:
        try:
            return json.loads((self.root / slug / "ceviri" / f"{index:05d}.json").read_text("utf-8"))
        except (OSError, ValueError):
            return None

    def save(self, slug: str, data: dict) -> None:
        d = self.root / slug / "ceviri"
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f".{data['index']:05d}.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        os.replace(tmp, d / f"{data['index']:05d}.json")

    def glossary(self, slug: str) -> dict:
        try:
            return json.loads((self.root / slug / "sozluk.json").read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def save_glossary(self, slug: str, g: dict) -> None:
        (self.root / slug / "sozluk.json").write_text(json.dumps(g, ensure_ascii=False, indent=1), "utf-8")


def add(store: MangaStore, link: str) -> str:
    mid = manga_id(link)
    for slug in store.slugs():
        if (store.meta(slug) or {}).get("id") == mid:
            break
    else:
        slug = None
    info = fetch_info(mid)
    slug = slug or slugify(info["title"], mid)
    info["chapters"] = fetch_chapters(mid)
    info["updated"] = int(time.time())
    store.save_meta(slug, info)
    if info["cover_url"] and not (store.root / slug / "kapak.jpg").exists():
        try:
            (store.root / slug / "kapak.jpg").write_bytes(_get(info["cover_url"], raw=True))
        except Exception:  # kapak yoksa sitede yer tutucu çizilir
            pass
    return slug


# --- çeviri -------------------------------------------------------------------------------------------------------
PROMPT = """Sen deneyimli bir manga çevirmenisin. Sana bir mangadan sırayla {n} sayfa veriliyor (sayfa 1–{n}).
Her sayfada okunması gereken bütün yazıları bul: konuşma balonları, düşünce balonları, anlatım kutuları, tabela ve
not gibi önemli yazılar. Çok küçük ses efektlerini (ör. "BAM", "*shff*") yalnız sahne için önemliyse al.
Her yazı için:
- "box": yazının (balonun iç alanının) sayfadaki yeri, [ymin, xmin, ymax, xmax], 0–1000 ölçeğinde tam sayılar
- "text": görseldeki özgün (İngilizce) metin
- "tr": Türkçe çevirisi: doğal, gündelik konuşma dili; kısa ve balona sığacak uzunlukta; karakterin konuşma tarzını koru
- "kind": "balon", "anlatim", "yazi" ya da "efekt"
Okuma sırasını koru (Japon mangasında sağdan sola, yukarıdan aşağı; webtoon/manhwada yukarıdan aşağı).
Adları ve terimleri aşağıdaki sözlükle tutarlı çevir; yeni karakter, yer ya da teknik adı geçerse "terms" alanına ekle.
Sözlük: {glossary}
Bir önceki sayfaların son satırları (bağlam): {context}
Yalnız JSON döndür: {{"pages": [{{"page": 1, "items": [{{"box": [0,0,0,0], "text": "...", "tr": "...", "kind": "balon"}}]}}],
"terms": [{{"src": "...", "tr": "..."}}]}}"""


def _clean_box(box) -> list[int] | None:
    try:
        y0, x0, y1, x1 = (max(0, min(1000, int(round(float(v))))) for v in box)
    except (TypeError, ValueError):
        return None
    if y1 <= y0 or x1 <= x0:
        return None
    return [y0, x0, y1, x1]


def translate_pages(images: list[tuple[bytes, str]], glossary: dict, context: list[str], models: list[str],
                    complete=None, log=print) -> tuple[list[list[dict]], dict]:
    """images: [(bayt, mime)] → (sayfa başına öğeler, yeni terimler). Kota/bağlantı hatasında sıradaki model denenir."""
    from . import llm, providers

    parts = [{"type": "text", "text": PROMPT.format(n=len(images), glossary=json.dumps(glossary, ensure_ascii=False)[:4000],
                                                    context=json.dumps(context[-6:], ensure_ascii=False))}]
    for k, (blob, mime) in enumerate(images, 1):
        parts.append({"type": "text", "text": f"Sayfa {k}:"})
        parts.append({"type": "image", "mime": mime, "data": base64.b64encode(blob).decode("ascii")})
    last = None
    for model in models:
        pid, _ = llm.split(model)
        key = os.environ.get(providers.ENV_KEYS.get(pid, ""), "") or None
        data = None
        for attempt in range(4):
            try:
                r = (complete or llm.completion)(model, [{"role": "user", "content": parts}], api_key=key,
                                                 temperature=0.4, max_tokens=8192,
                                                 response_format={"type": "json_object"},
                                                 reasoning_effort="low" if pid == "gemini" else None)
                raw = re.sub(r"^```(?:json)?|```$", "", (r.choices[0].message.content or "").strip()).strip()
                data = json.loads(raw)
                break
            except Exception as e:
                last = e
                code = getattr(e, "status_code", 0) or 0
                text = str(e)
                log(f"  {model}: {type(e).__name__}: {text[:120]}")
                quota = code == 429 and ("quota" in text.lower() or "exhausted" in text.lower())
                if quota or code in (400, 401, 403, 404):
                    break  # bu model olmaz: sıradakine geç
                time.sleep(15 * (attempt + 1))  # yoğunluk (503) / geçici hata: biraz bekleyip yeniden
        if data is None:
            continue
        pages: list[list[dict]] = [[] for _ in images]
        for page in data.get("pages") or []:
            try:
                i = int(page.get("page")) - 1
            except (TypeError, ValueError):
                continue
            if not 0 <= i < len(images):
                continue
            for it in page.get("items") or []:
                box = _clean_box(it.get("box"))
                tr = str(it.get("tr") or "").strip()
                if box and tr:
                    pages[i].append({"box": box, "text": str(it.get("text") or "")[:400], "tr": tr[:500],
                                     "kind": str(it.get("kind") or "balon")[:10]})
        terms = {str(t.get("src")): str(t.get("tr")) for t in data.get("terms") or []
                 if isinstance(t, dict) and t.get("src") and t.get("tr")}
        return pages, {"model": model, **{"terms": terms}}
    raise RuntimeError(f"Hiçbir model çeviremedi: {last}")


def translate_chapter(store: MangaStore, slug: str, chapter: dict, models: list[str], complete=None, fetch=None,
                      log=print) -> dict:
    links = (fetch or at_home)(chapter["id"])
    glossary = store.glossary(slug)
    prev = store.load(slug, chapter["index"] - 1) or {}
    context = [b["tr"] for p in (prev.get("pages") or [])[-2:] for b in p.get("bubbles", [])]
    out_pages: list[dict] = []
    model = ""
    for k in range(0, len(links["saver"]), PAGES_PER_REQUEST):
        urls = links["saver"][k:k + PAGES_PER_REQUEST]
        images = []
        for u in urls:
            blob = _get(u, raw=True)
            mime = "image/png" if blob[:4] == b"\x89PNG" else "image/webp" if blob[:4] == b"RIFF" else "image/jpeg"
            images.append((blob, mime))
        pages, extra = translate_pages(images, glossary, context, models, complete, log)
        model = extra["model"]
        new = {s: t for s, t in extra["terms"].items() if s not in glossary}
        if new:
            glossary.update(new)
            store.save_glossary(slug, glossary)
        for j, items in enumerate(pages):
            out_pages.append({"file": links["files"][k + j], "bubbles": items})
            context.extend(b["tr"] for b in items)
    data = {"index": chapter["index"], "number": chapter["number"], "chapter_id": chapter["id"],
            "title": chapter.get("title") or "", "pages": out_pages, "model": model, "t": int(time.time())}
    store.save(slug, data)
    return data


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m novel_epub.manga", description="Manga ekleme ve çevirme")
    ap.add_argument("--klasor", default="kutuphane-manga")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("populer", help="MangaDex'te en çok takip edilen ve İngilizce bölümü olanlar")
    e = sub.add_parser("ekle", help="mangayı ekler ya da bölüm listesini yeniler")
    e.add_argument("link")
    c = sub.add_parser("cevir", help="çevrilmemiş bölümleri çevirir")
    c.add_argument("slug")
    c.add_argument("--ilk", type=int, default=1)
    c.add_argument("--son", type=int, default=0)
    c.add_argument("--en-cok", type=int, default=0, help="bu çalıştırmada en çok kaç bölüm")
    c.add_argument("--model", default=os.environ.get("NOVEL_EPUB_MANGA_MODELS", DEFAULT_MODELS))
    sub.add_parser("guncelle", help="bütün mangaların bölüm listesini yeniler")
    a = ap.parse_args(argv)
    store = MangaStore(Path(a.klasor))
    if a.cmd == "populer":
        for m in popular():
            print(f"{m['title'][:50]:50} {m['status'] or '':10} {m['lang']:3} https://mangadex.org/title/{m['id']}")
    elif a.cmd == "ekle":
        slug = add(store, a.link)
        meta = store.meta(slug)
        print(f"{slug}: {meta['title']} — {len(meta['chapters'])} İngilizce bölüm")
    elif a.cmd == "guncelle":
        for slug in store.slugs():
            add(store, store.meta(slug)["id"])
            print(slug, len(store.meta(slug)["chapters"]))
    else:
        meta = store.meta(a.slug)
        if not meta:
            raise SystemExit(f"{a.slug} yok")
        done = store.translated(a.slug)
        todo = [ch for ch in meta["chapters"] if ch["index"] >= a.ilk and (not a.son or ch["index"] <= a.son)
                and ch["index"] not in done]
        if a.en_cok:
            todo = todo[:a.en_cok]
        models = [m.strip() for m in a.model.split(",") if m.strip()]
        for ch in todo:
            t0 = time.time()
            try:
                data = translate_chapter(store, a.slug, ch, models)
            except RuntimeError as e:
                print(f"Bölüm {ch['number']}: durdu ({e})")
                break
            n = sum(len(p["bubbles"]) for p in data["pages"])
            print(f"Bölüm {ch['number']}: {len(data['pages'])} sayfa, {n} yazı ({data['model']}, {time.time() - t0:.0f} sn)")


if __name__ == "__main__":
    main()
