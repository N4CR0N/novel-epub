"""Hazır Türkçe hayran çevirilerini kitaplığa alma (kapalı okuma sitesi için).

Kaynak: novelokutr.net (Madara; bütün kitaplar site haritasında, bölüm listesi ajax ucunda). Bizim çeviri listemizde
(`kitaplar.txt` ve kitaplıktaki kitaplar) olmayanlar, dış kaynaklardaki popülerliğe göre sıralanıp indirilir:
- İngilizce okurlar: Webnovel (resmî İngilizce yayın) puanı, oy ve okunma sayısı,
- Çince özgün: Qidian (起点) toplam tıklanma ve haftalık öneri,
- Japonca özgün: Syosetu (小説家になろう) okur puanı ve yer imi sayısı.
Bölümler `kutuphane/novelokutr-<kitap>/ceviri/` altına yazılır (çeviri kuyruğu dokunmaz: listede değiller);
`kitap.json`'da `fan: true`, `origin`, `info`, `ext` (dış puanlar) ve `rating_url` (sitenin haftalık puan yenilemesi).

CLI: python -m novel_epub.hazir --kutuphane kutuphane liste|ekle [--en-cok 50]|guncelle
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import time
import urllib.parse
from pathlib import Path

from .fetcher import Fetcher
from .models import Novel
from .sources.novelokutr import NovelOkuTR

SITE = "https://novelokutr.net"
PREFIX = "novelokutr-"
EXT_MAX_AGE = 7 * 86400
MIN_FREE = 2 * 10**9  # diskte bundan az yer kalırsa indirme durur (çeviri kuyruğu ve site de aynı diski kullanıyor)


class DiskFull(RuntimeError):
    pass

_CJK = re.compile(r"[㐀-鿿]")
_KANA = re.compile(r"[぀-ヿ]")
_HANGUL = re.compile(r"[가-힯]")


def norm(s: str) -> str:
    """Karşılaştırma anahtarı: yalnız küçük Latin harf ve rakam ("Lord of the Mysteries" → "lordofthemysteries")."""
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def split_names(text: str) -> list[str]:
    parts = re.split(r"\s*[,;/|،、]\s*|\s+\(\w+\)\s*", text or "")
    return [p.strip(" ()") for p in parts if p and p.strip(" ()")]


def origin_from(names: list[str]) -> str:
    joined = " ".join(names)
    if _KANA.search(joined):
        return "japon"
    if _HANGUL.search(joined):
        return "kore"
    if _CJK.search(joined):
        return "cin"
    return ""


def english_names(slug: str, title: str, alts: list[str]) -> list[str]:
    """Webnovel'de aranacak İngilizce adlar: Latin harfli diğer adlar, başlık (Türkçe değilse) ve kitap adresi."""
    out = []
    for n in alts + [title, slug.replace("-", " ")]:
        if n and not re.search(r"[^\x00-\x7f’'–—]", n) and norm(n) and n not in out:
            out.append(n)
    return out


# --- dış kaynaklar ------------------------------------------------------------------------------------------------
def _loose(name: str) -> str:
    """"The/A" ve noktalama olmadan anahtar ("Lord of the Mysteries" ~ "Lord of Mysteries")."""
    return norm(re.sub(r"\b(the|a|an)\b", " ", (name or "").lower()))


def webnovel(f: Fetcher, names: list[str]) -> dict | None:
    """Webnovel'de aynı adlı kitap (birden çok kopya varsa oyu en çok olan, yani resmî yayın):
    {"url", "score", "count", "views"} (5 üzerinden)."""
    from .site import parse_rating

    keys = {_loose(n) for n in names if len(_loose(n)) >= 4}
    found: list[str] = []
    for name in names[:2]:
        if len(_loose(name)) < 4:
            continue
        html = f.get("https://www.webnovel.com/search?keywords=" + urllib.parse.quote(name)).text
        for slug, bid in dict.fromkeys(re.findall(r'href="/book/([a-z0-9-]+)_(\d{8,})"', html)):
            url = f"https://www.webnovel.com/book/{slug}_{bid}"
            if _loose(slug.replace("-", " ")) in keys and url not in found:
                found.append(url)
    best = None
    for url in found[:4]:
        page = f.get(url).text
        rate = parse_rating(page)
        pv = re.search(r'"pvNum"\s*:\s*"?(\d+)', page)
        got = {"url": url, "score": rate[0] if rate else None, "count": rate[1] if rate else 0,
               "views": int(pv.group(1)) if pv else 0}
        if not best or (got["count"], got["views"]) > (best["count"], best["views"]):
            best = got
    return best


def qidian(f: Fetcher, names: list[str]) -> dict | None:
    """Qidian'da (Çince özgün) aynı adlı kitap: {"url", "clicks", "recommend_week", "status"}. Puan yok, okunma var."""
    for name in [n for n in names if _CJK.search(n) and not _KANA.search(n)][:2]:
        html = f.get(f"https://m.qidian.com/so/{urllib.parse.quote(name)}.html").text
        for bid in list(dict.fromkeys(re.findall(r'"bid"\s*:\s*"?(\d{6,})', html)))[:3]:
            url = f"https://m.qidian.com/book/{bid}/"
            page = f.get(url).text
            i = page.find(f'"bookId":{bid}')
            win = page[max(0, i - 3000): i + 400] if i >= 0 else ""
            title = re.search(r'"bookName"\s*:\s*"([^"]+)"', win)
            if not title or title.group(1) != name:
                continue

            def num(k: str) -> int:
                m = re.search(rf'"{k}"\s*:\s*"?(\d+)', win)
                return int(m.group(1)) if m else 0

            st = re.search(r'"bookStatus"\s*:\s*"([^"]+)"', page)
            return {"url": url, "clicks": num("vipClickAll"), "recommend_week": num("recomWeek"),
                    "status": "Completed" if st and st.group(1) == "完本" else ""}
    return None


def syosetu(f: Fetcher, names: list[str]) -> dict | None:
    """Syosetu'da (Japonca özgün) aynı adlı eser: {"url", "score" (5 üzerinden), "count", "fav"}."""
    for name in [n for n in names if _KANA.search(n) or _CJK.search(n)][:2]:
        rows = f.get("https://api.syosetu.com/novelapi/api/?out=json&lim=5&title=1&of=t-n-ap-ahc-f&word="
                     + urllib.parse.quote(name)).json()
        for r in rows[1:]:
            if r.get("title") == name:
                n, total = int(r.get("all_hyoka_cnt") or 0), int(r.get("all_point") or 0)
                return {"url": f"https://ncode.syosetu.com/{(r.get('ncode') or '').lower()}/",
                        "score": round(total / n / 2, 2) if n else None, "count": n,
                        "fav": int(r.get("fav_novel_cnt") or 0)}
    return None


def popularity(ext: dict) -> float:
    """Dış kaynaklardaki okur ilgisinin tek sayıda özeti (sıralama için)."""
    en, zh, ja = ext.get("en") or {}, ext.get("zh") or {}, ext.get("ja") or {}
    readers = (en.get("views", 0) + 1000 * en.get("count", 0) + zh.get("clicks", 0)
               + 300 * zh.get("recommend_week", 0) + 2000 * ja.get("fav", 0))
    return round(math.log10(readers + 1), 3)


MIN_VOTES = 20  # daha az oylu puan (çoğu zaman aynı adlı başka bir kopya) gösterilmez


def rating_of(ext: dict) -> tuple[float | None, int]:
    """Gösterilecek dış puan (5 üzerinden) ve oy sayısı: oy sayısı en çok olan puanlı kaynak (en az MIN_VOTES oy)."""
    best = max((ext.get(k) or {} for k in ("en", "ja")), key=lambda d: d.get("count", 0) if d.get("score") else -1)
    ok = best.get("score") and best.get("count", 0) >= MIN_VOTES
    return (best["score"], best["count"]) if ok else (None, 0)


# --- katalog ---------------------------------------------------------------------------------------------------
def catalog(f: Fetcher) -> list[str]:
    xml = f.get(f"{SITE}/wp-manga-sitemap.xml").text
    return list(dict.fromkeys(u for u in re.findall(r"<loc>(https://novelokutr\.net/novel/[^<]+)</loc>", xml)
                              if u.rstrip("/").count("/") == 4))


def ours(root: Path, queue_file: Path | None) -> set[str]:
    """Bizim listemizdeki kitapların karşılaştırma anahtarları (adres sonu, başlık, diğer adlar)."""
    keys: set[str] = set()
    if queue_file and queue_file.exists():
        for u in queue_file.read_text("utf-8").split():
            keys.add(norm(u.rstrip("/").split("/")[-1].replace(".html", "")))
    ratings = {}
    rp = root.parent / "site-veri" / "kaynak-puan.json"
    if rp.exists():
        try:
            ratings = json.loads(rp.read_text("utf-8"))
        except ValueError:
            pass
    for k in root.glob("*/kitap.json"):
        if k.parent.name.startswith(PREFIX):
            continue
        try:
            m = json.loads(k.read_text("utf-8"))
        except ValueError:
            continue
        keys.add(norm(m.get("title", "")))
        keys.add(norm((m.get("url") or "").rstrip("/").split("/")[-1]))
        for a in ((ratings.get(k.parent.name) or {}).get("info") or {}).get("alt") or []:
            keys.add(norm(a))
    keys.discard("")
    return keys


def describe(f: Fetcher, url: str, src: NovelOkuTR | None = None, extra_names: list[str] = ()) -> dict:
    """Bir kitabın künyesi + dış kaynak puanları (bölümleri indirmeden). extra_names: modelin önerdiği İngilizce
    adlar (Türkçe başlıklı, diğer adı yalnız Korece/Çince olan kitaplar için)."""
    src = src or NovelOkuTR(f)
    novel = src.novel(url)
    soup_info = src.info
    slug = src.novel_url(url).rstrip("/").split("/")[-1]
    alts = split_names(soup_info.get("Diğer Adları", ""))
    names_en = english_names(slug, novel.title, list(extra_names) + alts)
    ext: dict = {}
    for key, fn, names in (("en", webnovel, names_en), ("zh", qidian, alts), ("ja", syosetu, alts)):
        try:
            got = fn(f, names)
        except Exception:  # noqa: BLE001 — bir dış kaynak açılmazsa ötekiler yeter
            got = None
        if got:
            ext[key] = got
    status = soup_info.get("Durumu", "")
    return {"slug": slug, "url": src.novel_url(url), "title": novel.title, "alts": alts, "names_en": names_en,
            "origin": origin_from(alts + [novel.author]), "status": status, "chapters": len(novel.chapters),
            "ext": ext, "pop": popularity(ext), "t": int(time.time()), "guess": list(extra_names)}


GUESS_PROMPT = (
    "Aşağıda web romanlarının Türkçe adları ve varsa özgün dildeki (Korece/Çince/Japonca) diğer adları var. Her biri "
    "için (satır başındaki kısa anahtarla) resmî ya da en yaygın İngilizce adını yaz (Webnovel ve NovelUpdates'te geçtiği gibi); emin olduğun bir-iki "
    "yazılış. Bilmiyorsan boş liste ver, uydurma. Yalnız JSON döndür: {\"<anahtar>\": [\"English Title\"]}\n\n")


def guess_english(items: list[dict], models: list[str], log=print, ledger=None) -> dict[str, list[str]]:
    """Dış kaynakta bulunamayan kitapların İngilizce adlarını modele sorar ({slug: [ad]}). Yanlış önerinin zararı
    yok: ad Webnovel'de birebir eşleşmezse kullanılmaz."""
    from . import llm
    from .providers import ENV_KEYS

    out: dict[str, list[str]] = {}
    for k in range(0, len(items), 60):
        part = items[k: k + 60]
        body = "\n".join(f"{d['slug']}: {d['title']}" + (f" ({', '.join(d['alts'][:4])})" if d["alts"] else "")
                         for d in part)
        for model in models:
            key = os.environ.get(ENV_KEYS.get(model.split("/", 1)[0] if "/" in model else "gemini", ""), "")
            try:
                r = llm.completion(model, [{"role": "user", "content": GUESS_PROMPT + body}], api_key=key or None,
                                   temperature=0.1, max_tokens=12000, response_format={"type": "json_object"})
                text = r.choices[0].message.content or ""
                got = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
                if ledger is not None and ledger.tracked(model):
                    u = getattr(r, "usage", None)
                    ledger.record(model, getattr(u, "prompt_tokens", 0) or 0, 0, getattr(u, "completion_tokens", 0) or 0,
                                  note="hazir-ad")
                break
            except Exception as e:  # noqa: BLE001 — sıradaki model
                log(f"  ad önerisi {model}: {type(e).__name__}")
                got = None
        for slug, names in (got or {}).items():
            names = [n for n in (names if isinstance(names, list) else [names]) if isinstance(n, str) and n.strip()]
            if names:
                out[slug] = [n.strip() for n in names[:2]]
    return out


def candidates(f: Fetcher, root: Path, queue_file: Path | None, cache: Path, log=print,
               min_chapters: int = 30, models: list[str] = (), ledger=None) -> list[dict]:
    """Bizim listede olmayan kitaplar, dış popülerliğe göre (önbellek `cache`, bir hafta geçerli)."""
    have = ours(root, queue_file)
    try:
        known = json.loads(cache.read_text("utf-8"))
    except (OSError, ValueError):
        known = {}
    urls = catalog(f)
    log(f"Sitede {len(urls)} kitap; bizim listede {len(have)} anahtar.")
    for k, url in enumerate(urls, 1):
        slug = url.rstrip("/").split("/")[-1]
        hit = known.get(slug)
        if hit and time.time() - hit.get("t", 0) < EXT_MAX_AGE:
            continue
        try:
            known[slug] = describe(f, url)
        except Exception as e:  # noqa: BLE001
            log(f"  {slug}: {type(e).__name__}")
            continue
        if k % 10 == 0:
            log(f"  {k}/{len(urls)}")
            _write(cache, known)
    _write(cache, known)
    todo = [d for d in known.values() if not d["ext"] and not d.get("guessed")]
    if models and todo:
        log(f"Dış kaynakta bulunamayan {len(todo)} kitabın İngilizce adı modele soruluyor.")
        guesses = guess_english(todo, list(models), log, ledger)
        for d in todo:
            names = guesses.get(d["slug"]) or []
            if names:
                try:
                    known[d["slug"]] = {**describe(f, d["url"], extra_names=names), "guessed": True}
                    continue
                except Exception as e:  # noqa: BLE001
                    log(f"  {d['slug']}: {type(e).__name__}")
            d["guessed"] = True
        _write(cache, known)
    out = []
    for d in known.values():
        names = {norm(n) for n in d["names_en"] + d["alts"] + [d["title"], d["slug"].replace("-", " ")]}
        if names & have or d["chapters"] < min_chapters:
            continue
        out.append(d)
    out.sort(key=lambda d: -d["pop"])
    return out


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, path)


# --- indirme ---------------------------------------------------------------------------------------------------
def book_meta(novel: Novel, d: dict) -> dict:
    m = novel.to_dict()
    score, count = rating_of(d.get("ext") or {})
    status = d.get("status") or (d.get("ext", {}).get("zh") or {}).get("status", "")
    m.update({"fan": True, "origin": d.get("origin", ""), "ext": d.get("ext") or {}, "ext_t": d.get("t", 0),
              "names_guess": d.get("guess") or [],
              "pop": d.get("pop", 0),
              "info": {"alt": [a for a in d.get("alts", []) if a != novel.title][:8],
                       "status": "Completed" if re.search(r"complet|tamam", status, re.I) else status},
              "ext_score": score, "ext_count": count})
    en = (d.get("ext") or {}).get("en") or {}
    if en.get("url") and en.get("score") and en.get("count", 0) >= MIN_VOTES:
        m["rating_url"] = en["url"]
    return m


def download(f: Fetcher, root: Path, d: dict, log=print, stop_after: int = 0) -> int:
    """Kitabı (yalnız eksik bölümleri) indirir; indirilen bölüm sayısı. Boş gelen bölüm atlanır, sonra yeniden denenir."""
    src = NovelOkuTR(f)
    novel = src.novel(d["url"])
    book = root / (PREFIX + d["slug"])
    out = book / "ceviri"
    out.mkdir(parents=True, exist_ok=True)
    _write(book / "kitap.json", book_meta(novel, d))
    got = 0
    for ref in novel.chapters:
        p = out / f"{ref.index:05d}.json"
        if p.exists():
            continue
        if got % 50 == 0 and shutil.disk_usage(root).free < MIN_FREE:
            raise DiskFull(f"Diskte {MIN_FREE // 10**9} GB'tan az yer kaldı; aktarım durdu.")
        try:
            ch = src.chapter(ref)
        except Exception as e:  # noqa: BLE001
            log(f"  {d['slug']} {ref.index}: {type(e).__name__}")
            continue
        if not ch.paragraphs:
            continue
        _write(p, ch.to_dict())
        got += 1
        if stop_after and got >= stop_after:
            break
    return got


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m novel_epub.hazir", description="Hazır Türkçe hayran çevirileri")
    ap.add_argument("--kutuphane", default="kutuphane")
    ap.add_argument("--sira", default="kitaplar.txt", help="bizim çeviri listemiz (bunlar alınmaz)")
    ap.add_argument("--bekle", type=float, default=1.2, help="istekler arası bekleme (sn)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ap.add_argument("--model", default="gemini-3.5-flash-lite, gemini-3.1-flash-lite, commandcode/deepseek/deepseek-v4.1-flash",
                    help="dış kaynakta bulunamayan kitapların İngilizce adını önerecek modeller (anahtar ortamdan; boş = sorma)")
    sub.add_parser("liste", help="aday kitaplar (dış popülerliğe göre)")
    e = sub.add_parser("ekle", help="en popüler adayları indir")
    e.add_argument("--en-cok", type=int, default=50)
    e.add_argument("--en-az-bolum", type=int, default=30)
    sub.add_parser("guncelle", help="alınmış kitaplara yeni bölümler + dış puanları yenile")
    a = ap.parse_args(argv)
    root = Path(a.kutuphane)
    f = Fetcher(delay=a.bekle)
    cache = root.parent / "site-veri" / "hazir-aday.json"
    log = lambda *x: print(*x, flush=True)  # noqa: E731
    # Aynı anda iki çalıştırma aynı bölümleri indirmesin: günlük güncelleme, süren bir aktarım varsa bekler değil atlar.
    import fcntl

    cache.parent.mkdir(parents=True, exist_ok=True)
    lock = open(cache.parent / "hazir.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | (fcntl.LOCK_NB if a.cmd == "guncelle" else 0))
    except BlockingIOError:
        log("Başka bir aktarım sürüyor; bu sefer atlandı.")
        return
    from .usage import from_env

    ledger = from_env(root.parent / "kullanim.jsonl")
    models = [m.strip() for m in (a.model or "").split(",") if m.strip()]
    if a.cmd in ("liste", "ekle"):
        cands = candidates(f, root, Path(a.sira), cache, log, getattr(a, "en_az_bolum", 30), models, ledger)
        if a.cmd == "liste":
            for k, d in enumerate(cands[:80], 1):
                score, count = rating_of(d["ext"])
                log(f"{k:3}. {d['title'][:48]:48} {d['chapters']:5} bölüm  pop {d['pop']:5.2f}  "
                    f"puan {score or '-'} ({count})  {'/'.join(sorted(d['ext']))}")
            return
        pick = cands[: a.en_cok]
        log(f"{len(pick)} kitap indirilecek.")
        for k, d in enumerate(pick, 1):
            n = download(f, root, d, log)
            log(f"{k}. {d['title']}: {n} yeni bölüm")
        return
    for book in sorted(root.glob(PREFIX + "*/kitap.json")):
        m = json.loads(book.read_text("utf-8"))
        slug = book.parent.name[len(PREFIX):]
        d = {"slug": slug, "url": m["url"], "title": m["title"], "alts": (m.get("info") or {}).get("alt", []),
             "origin": m.get("origin", ""), "status": (m.get("info") or {}).get("status", ""), "ext": m.get("ext") or {},
             "t": m.get("ext_t", 0), "pop": m.get("pop", 0), "guess": m.get("names_guess") or []}
        if time.time() - d["t"] > EXT_MAX_AGE:
            try:
                d = {**d, **describe(f, m["url"], extra_names=m.get("names_guess") or [])}
            except Exception as e:  # noqa: BLE001
                log(f"  {slug} künye: {type(e).__name__}")
        n = download(f, root, d, log)
        log(f"{m['title']}: {n} yeni bölüm")


if __name__ == "__main__":
    main()
