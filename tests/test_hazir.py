"""Hazır Türkçe hayran çevirisi aktarımı: novelokutr kaynağı, aday seçimi, dış puanlar, sitede gösterim (ağsız)."""
import json

from bs4 import BeautifulSoup

from novel_epub import hazir, site
from novel_epub.sources import source_for
from novel_epub.sources.novelokutr import NovelOkuTR

LOREM = "Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt."
BASE = "https://novelokutr.net/novel/lorem-path/"

NOVEL = """<html><body><div class="post-title"><h1><span class="manga-title-badges">HOT</span> Lorem Yolu</h1></div>
<div class="summary_image"><img data-src="https://novelokutr.net/k.jpg" src="data:x"></div>
<div class="post-content_item"><div class="summary-heading"><h5>Diğer Adları</h5></div>
  <div class="summary-content">Lorem Path, 洛雷姆之路</div></div>
<div class="post-content_item"><div class="summary-heading"><h5>Yazar</h5></div><div class="summary-content">Ipsum</div></div>
<div class="post-content_item"><div class="summary-heading"><h5>Kategoriler</h5></div><div class="summary-content">Fantastik, Aksiyon</div></div>
<div class="post-content_item"><div class="summary-heading"><h5>Durumu</h5></div><div class="summary-content">Completed</div></div>
<div class="summary__content"><p>Lorem tanıtım.</p></div></body></html>"""

CHAPTERS = """<ul><li class="wp-manga-chapter"><a href="https://novelokutr.net/novel/lorem-path/bolum-3/">Bölüm 3</a></li>
<li class="wp-manga-chapter"><a href="https://novelokutr.net/novel/lorem-path/2/">2</a></li>
<li class="wp-manga-chapter"><a href="https://novelokutr.net/novel/lorem-path/bolum-1/">Bölüm 1</a></li>
<li class="wp-manga-chapter"><a href="https://novelokutr.net/novel/lorem-path/bolum-1/">Bölüm 1</a></li></ul>"""


def chapter_page(n):
    return (f'<html><body><h1 id="chapter-heading"> {n} </h1><div class="reading-content"><div class="text-left">'
            f"<p>{LOREM}</p><p>Lorem ikinci paragraf {n}.</p></div></div></body></html>")


class FakeFetcher:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def soup(self, url, **kw):
        self.calls.append((url, kw.get("data")))
        return BeautifulSoup(self.pages[url], "html.parser")

    def get(self, url, **kw):
        raise AssertionError("ağ yok: " + url)


def fake_site():
    pages = {BASE: NOVEL, BASE + "ajax/chapters/": CHAPTERS}
    for n, path in ((1, "bolum-1/"), (2, "2/"), (3, "bolum-3/")):
        pages[BASE + path] = chapter_page(n) if n != 2 else "<html><body><div class='reading-content'></div></body></html>"
    return FakeFetcher(pages)


def test_novelokutr_source_reads_info_sorted_chapters_and_text():
    ff = fake_site()
    src = source_for(BASE + "bolum-1/", ff)
    assert isinstance(src, NovelOkuTR)
    n = src.novel(BASE + "bolum-1/")
    assert (n.title, n.author, n.genres, n.cover_url) == ("Lorem Yolu", "Ipsum", "Fantastik, Aksiyon", "https://novelokutr.net/k.jpg")
    assert n.description == "Lorem tanıtım." and src.info["Durumu"] == "Completed"
    assert [(c.index, c.url.rsplit("/", 2)[-2]) for c in n.chapters] == [(1, "bolum-1"), (2, "2"), (3, "bolum-3")]
    assert (BASE + "ajax/chapters/", b"") in ff.calls  # bölüm listesi POST ile
    ch = src.chapter(n.chapters[0])
    assert ch.title == "Bölüm 1" and ch.paragraphs[0] == LOREM


def test_names_origin_and_popularity():
    assert hazir.split_names("序列的戰爭 (old) , 诡秘之主 (new)") == ["序列的戰爭", "诡秘之主"]
    assert hazir.origin_from(["诡秘之主"]) == "cin" and hazir.origin_from(["転生したら"]) == "japon"
    assert hazir.english_names("lorem-path", "Lorem Yolu", ["Lorem Path", "洛雷姆之路"]) == ["Lorem Path", "Lorem Yolu", "lorem path"]
    assert hazir._loose("Lord of the Mysteries") == hazir._loose("lord-of mysteries".replace("-", " "))
    big = {"en": {"score": 4.8, "count": 5000, "views": 9_000_000}}
    small = {"ja": {"score": 4.1, "count": 30, "fav": 100}}
    assert hazir.popularity(big) > hazir.popularity(small) > hazir.popularity({})
    assert hazir.rating_of({**big, **small}) == (4.8, 5000) and hazir.rating_of({}) == (None, 0)
    assert hazir.rating_of({"en": {"score": 5.0, "count": 3}}) == (None, 0)  # 3 oy: büyük ihtimal yanlış kopya


def test_candidates_skip_our_books_and_download_writes_fan_book(tmp_path, monkeypatch):
    root = tmp_path / "kutuphane"
    (root / "freewebnovel-lorem-sea").mkdir(parents=True)
    (root / "freewebnovel-lorem-sea" / "kitap.json").write_text(json.dumps({"title": "Lorem Sea", "url": "https://x/novel/lorem-sea"}))
    queue = tmp_path / "kitaplar.txt"
    queue.write_text("https://freewebnovel.com/novel/dolor-sky\n")
    urls = [BASE, "https://novelokutr.net/novel/lorem-sea/", "https://novelokutr.net/novel/dolor-sky/",
            "https://novelokutr.net/novel/kisa/"]
    monkeypatch.setattr(hazir, "catalog", lambda f: urls)
    info = {"lorem-path": (40, 7.0), "lorem-sea": (500, 9.0), "dolor-sky": (500, 9.0), "kisa": (5, 9.5)}

    def describe(f, url):
        slug = url.rstrip("/").split("/")[-1]
        chapters, pop = info[slug]
        return {"slug": slug, "url": url, "title": slug.title(), "alts": [], "names_en": [slug.replace("-", " ")],
                "origin": "cin", "status": "Completed", "chapters": chapters, "pop": pop, "t": 9e12,
                "ext": {"en": {"url": "https://www.webnovel.com/book/x_1", "score": 4.5, "count": 40, "views": 99}}}

    monkeypatch.setattr(hazir, "describe", describe)
    cands = hazir.candidates(None, root, queue, tmp_path / "site-veri" / "aday.json", log=lambda *a: None)
    assert [d["slug"] for d in cands] == ["lorem-path"]  # bizimkiler ve 30 bölümden kısa olan elendi
    got = hazir.download(fake_site(), root, cands[0], log=lambda *a: None)
    assert got == 2  # boş gelen 2. bölüm atlandı (sonraki çalıştırmada yeniden denenir)
    m = json.loads((root / "novelokutr-lorem-path" / "kitap.json").read_text())
    assert m["fan"] and m["origin"] == "cin" and m["rating_url"] == "https://www.webnovel.com/book/x_1"
    assert m["ext_score"] == 4.5 and m["info"]["status"] == "Completed" and len(m["chapters"]) == 3
    assert sorted(p.name for p in (root / "novelokutr-lorem-path" / "ceviri").iterdir()) == ["00001.json", "00003.json"]

    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    app = site.create_app(root, tmp_path / "veri")
    c = app.test_client()
    c.post("/giris", data={"ad": "okur", "sifre": "gizli-sifre"})
    page = c.get("/kitap/novelokutr-lorem-path").get_data(as_text=True)
    assert "Hazır Türkçe hayran çevirisi" in page and "İngilizce okurlar: ★ 4.5 (40 oy)" in page
    assert "Tamamlandı" in page and "Çin romanı" in page  # künye (durum) ve köken kitap.json'dan
    assert "Hayran çevirisi" in c.get("/kitaplar").get_data(as_text=True)
    assert site.rating_url(m) == "https://www.webnovel.com/book/x_1" and site.rating_url({"fan": True, "url": "u"}) == ""
    assert (site.big_number(83_379_146), site.big_number(2_400_000), site.big_number(45_200)) == \
        ("83 milyon", "2,4 milyon", "45 bin")


def test_unknown_books_get_english_name_from_model_then_matched(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from novel_epub import llm

    root = tmp_path / "kutuphane"
    root.mkdir()
    url = "https://novelokutr.net/novel/yazarin-bakisi/"
    monkeypatch.setattr(hazir, "catalog", lambda f: [url])
    seen = []

    def describe(f, u, src=None, extra_names=()):
        seen.append(list(extra_names))
        ext = {"en": {"url": "https://www.webnovel.com/book/x_1", "score": 4.6, "count": 900, "views": 10**7}} \
            if "Lorem Author View" in extra_names else {}
        return {"slug": "yazarin-bakisi", "url": u, "title": "Yazarın Bakışı", "alts": ["작가 시점"], "names_en": [],
                "origin": "kore", "status": "", "chapters": 300, "ext": ext, "pop": hazir.popularity(ext),
                "t": 9e12, "guess": list(extra_names)}

    monkeypatch.setattr(hazir, "describe", describe)
    asked = []

    def fake_completion(model, messages, **kw):
        asked.append(model)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content='{"yazarin-bakisi": ["Lorem Author View"]}'))], usage=None)

    monkeypatch.setattr(llm, "completion", fake_completion)
    out = hazir.candidates(None, root, None, tmp_path / "site-veri" / "a.json", log=lambda *a: None, models=["m1"])
    assert asked == ["m1"] and seen == [[], ["Lorem Author View"]]
    assert out[0]["ext"]["en"]["count"] == 900 and out[0]["guessed"]
    hazir.candidates(None, root, None, tmp_path / "site-veri" / "a.json", log=lambda *a: None, models=["m1"])
    assert asked == ["m1"]  # bir kez sorulur (önbellekte)


def test_download_stops_when_disk_is_nearly_full(tmp_path, monkeypatch):
    import shutil

    import pytest

    monkeypatch.setattr(shutil, "disk_usage", lambda p: type("U", (), {"free": 10**8})())
    d = {"slug": "lorem-path", "url": BASE, "title": "Lorem", "ext": {}, "alts": []}
    with pytest.raises(hazir.DiskFull):
        hazir.download(fake_site(), tmp_path, d, log=lambda *a: None)
