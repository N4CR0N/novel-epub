"""Okuma sitesi (ağsız; uydurma kitaplık)."""
import json
import time

import pytest

from novel_epub import site


def _book(root, slug, title, total, translated, active=True):
    d = root / slug
    (d / "ceviri").mkdir(parents=True)
    chapters = [{"index": i, "title": f"Chapter {i}: Lorem", "url": f"u/{i}"} for i in range(1, total + 1)]
    genres = {"ornek-tamam": "Action, Romance", "ornek-suren": "Action, Xianxia", "ornek-sirada": "Comedy"}.get(slug, "")
    (d / "kitap.json").write_text(json.dumps({"url": f"https://ornek.test/{slug}", "title": title, "author": "Ipsum",
                                              "chapters": chapters, "description": "Lorem ipsum.", "genres": genres}))
    for i in range(1, translated + 1):
        (d / "ceviri" / f"{i:05d}.json").write_text(json.dumps(
            {"index": i, "title": f"Bölüm {i}: Lorem", "url": "", "paragraphs": [f"Lorem paragraf {i}.", "Dolor."]}))
    if not active:
        old = time.time() - 86400
        for f in (d / "ceviri").iterdir():
            import os
            os.utime(f, (old, old))


@pytest.fixture()
def client(tmp_path):
    lib = tmp_path / "kutuphane"
    _book(lib, "ornek-tamam", "Tamam Kitap", 3, 3, active=False)
    _book(lib, "ornek-suren", "Süren Kitap", 10, 4)
    _book(lib, "ornek-sirada", "Sıradaki Kitap", 5, 0)
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    app = site.create_app(lib, tmp_path / "veri")
    app.config["TESTING"] = True
    return app.test_client()


def login(c):
    return c.post("/giris", data={"ad": "okur", "sifre": "gizli-sifre"})


def test_everything_needs_login_and_is_hidden_from_search_engines(client):
    r = client.get("/")
    assert r.status_code == 302 and "/giris" in r.headers["Location"]
    assert client.get("/kitap/ornek-tamam/1").status_code == 302
    assert client.post("/api/ilerleme", json={}).status_code == 401
    assert "Disallow: /" in client.get("/robots.txt").get_data(as_text=True)
    assert "noindex" in client.get("/giris").headers["X-Robots-Tag"]
    assert client.post("/giris", data={"ad": "okur", "sifre": "yanlis"}).status_code == 200


def test_home_shows_progress_percent_and_status(client):
    login(client)
    html = client.get("/").get_data(as_text=True)
    assert "%40" in html and "%100" in html  # 4/10 ve 3/3
    assert "Çevriliyor" in html and "Çevirisi tamamlandı" in html and "Son güncellenenler" in html
    assert "Sırada bekleyenler" in html and "Sıradaki Kitap" in html
    assert html.index("Süren Kitap") < html.index("Tamam Kitap")  # süren üstte


def test_book_page_reader_and_progress(client):
    login(client)
    html = client.get("/kitap/ornek-suren").get_data(as_text=True)
    assert "<span class=\"num\">4</span>Lorem" in html and "Henüz çevrilmedi" in html and "4 / 10 bölüm" in html
    r = client.get("/kitap/ornek-suren/2")
    page = r.get_data(as_text=True)
    assert r.status_code == 200 and "Lorem paragraf 2." in page and "/kitap/ornek-suren/3" in page
    assert client.get("/kitap/ornek-suren/7").status_code == 404  # çevrilmemiş
    assert client.post("/api/ilerleme", json={"kitap": "ornek-suren", "bolum": 2, "konum": 0.5}).status_code == 200
    assert "Devam et: Bölüm 2" in client.get("/kitap/ornek-suren").get_data(as_text=True)
    assert "Devam: Bölüm 2" in client.get("/").get_data(as_text=True)
    assert [h["index"] for h in client.get("/api/ara/ornek-suren?q=3").get_json()] == [3]


def test_post_from_other_site_is_rejected(client):
    login(client)
    r = client.post("/api/ilerleme", json={"kitap": "ornek-suren", "bolum": 1},
                    headers={"Origin": "https://kotu.example"})
    assert r.status_code == 403


def test_prefix_middleware_and_placeholder_cover(client, tmp_path):
    login(client)
    r = client.get("/kapak/ornek-tamam")
    assert r.status_code == 200 and r.mimetype == "image/svg+xml"
    seen = {}

    def app(environ, start):
        seen.update(script=environ["SCRIPT_NAME"], path=environ["PATH_INFO"])
        start("200 OK", [])
        return [b""]

    site.PrefixMiddleware(app, "/kitap")({"PATH_INFO": "/kitap/kitap/x/1", "SCRIPT_NAME": ""}, lambda *a: None)
    assert seen == {"script": "/kitap", "path": "/kitap/x/1"}


def test_login_redirect_keeps_subpath_prefix(tmp_path):
    lib = tmp_path / "kutuphane"
    _book(lib, "ornek-suren", "Süren Kitap", 10, 4)
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    app = site.create_app(lib, tmp_path / "veri")
    c = app.test_client()
    r = c.get("/kitap/ornek-suren", base_url="http://localhost/kitap")
    assert r.status_code == 302
    r = c.post("/giris?next=/kitap/ornek-suren", data={"ad": "okur", "sifre": "gizli-sifre"},
               base_url="http://localhost/kitap")
    assert r.headers["Location"].endswith("/kitap/kitap/ornek-suren")


def test_cached_cover_served_with_relative_data_dir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _book(tmp_path / "kutuphane", "ornek-suren", "Süren Kitap", 2, 1)
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    meta = tmp_path / "kutuphane" / "ornek-suren" / "kitap.json"
    d = json.loads(meta.read_text())
    d["cover_url"] = "https://ornek.test/k.jpg"
    meta.write_text(json.dumps(d))
    app = site.create_app("kutuphane", "veri", fetch_cover=lambda u: b"\xff\xd8\xff" + b"0" * 20)
    c = app.test_client()
    login(c)
    r = c.get("/kapak/ornek-suren")
    assert r.status_code == 200 and r.mimetype == "image/jpeg"


def test_browse_filters_by_status_genre_origin_and_sorts(client):
    login(client)
    html = client.get("/kitaplar?durum=tamam").get_data(as_text=True)
    assert "1 kitap" in html and "Tamam Kitap" in html and "Süren Kitap" not in html.split("results")[1]
    html = client.get("/kitaplar?tur=Aksiyon&tur=Romantik").get_data(as_text=True)
    assert "1 kitap" in html and "Tamam Kitap" in html
    html = client.get("/kitaplar?koken=cin").get_data(as_text=True)  # Xianxia türünden Çin romanı
    assert "1 kitap" in html and "Süren Kitap" in html
    html = client.get("/kitaplar?sira=bolum").get_data(as_text=True)
    assert html.index("Süren Kitap") < html.index("Sıradaki Kitap") < html.index("Tamam Kitap")
    html = client.get("/kitaplar?q=s%C3%BCren").get_data(as_text=True)
    assert "1 kitap" in html and "Süren Kitap" in html


def test_reading_list_toggle_and_my_list_page(client):
    login(client)
    assert client.post("/api/liste", json={"kitap": "ornek-tamam"}).get_json() == {"listed": True}
    client.post("/api/ilerleme", json={"kitap": "ornek-suren", "bolum": 3, "konum": 0.2})
    html = client.get("/listem").get_data(as_text=True)
    assert "Okuyacaklarım" in html and "Tamam Kitap" in html and "Bölüm 3 / 10" in html
    assert "Listemde" in client.get("/kitap/ornek-tamam").get_data(as_text=True)
    assert client.post("/api/liste", json={"kitap": "ornek-tamam"}).get_json() == {"listed": False}


def test_genre_names_and_origin_guess():
    assert site.genres_of({"genres": "Action, Martial Arts, Sci-fi, Weird"}) == ["Aksiyon", "Dövüş Sanatları",
                                                                              "Bilim Kurgu", "Weird"]
    assert site.origin_of({"author": "Gu Zhen Ren, 蛊真人"}) == "cin"
    assert site.origin_of({"source": "syosetu"}) == "japon"
    assert site.origin_of({"author": "싱숑"}) == "kore"
    assert site.origin_of({"author": "Someone", "genres": "Fantasy"}) == ""


def test_daily_new_chapter_count_comes_from_count_history_not_file_times(tmp_path):
    lib_dir = tmp_path / "kutuphane"
    _book(lib_dir, "ornek-suren", "Süren Kitap", 10, 4)
    hist = tmp_path / "sayim.json"
    hist.write_text(json.dumps({"ornek-suren": [[int(time.time()) - 90000, 1], [int(time.time()) - 3600, 3]]}))
    lib = site.Library(lib_dir, history_file=hist)
    b = lib.book("ornek-suren")
    assert b["day"] == 3 and b["top"] == 4  # 25 saat önce 1, şimdi 4
    assert lib.recent()[0]["index"] == 4 and lib.recent()[0]["title"] == "Bölüm 4: Lorem"


def test_static_files_are_versioned_so_browsers_do_not_keep_old_css(client):
    html = client.get("/giris").get_data(as_text=True)
    assert "site.css?v=" in html and "login.js?v=" in html
