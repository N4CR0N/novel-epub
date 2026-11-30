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
    assert "4 / 10 bölüm" in html and "data-list-url" in html
    rows = client.get("/api/bolumler/ornek-suren").get_json()
    assert len(rows) == 10 and rows[3] == [4, "Lorem", 1] and rows[6] == [7, "", 0]
    r = client.get("/kitap/ornek-suren/2")
    page = r.get_data(as_text=True)
    assert r.status_code == 200 and "Lorem paragraf 2." in page and "/kitap/ornek-suren/3" in page
    assert page.count('class="chapter-nav') == 1 and 'class="read-dock"' in page and page.count("data-open-chapters") == 2
    assert "yorum-baslik" not in page and 'id="settings"' in page
    assert client.get("/kitap/ornek-suren/7").status_code == 404  # çevrilmemiş
    assert client.post("/api/ilerleme", json={"kitap": "ornek-suren", "bolum": 2, "konum": 0.5}).status_code == 200
    assert "Devam et: Bölüm 2" in client.get("/kitap/ornek-suren").get_data(as_text=True)
    assert "Kaldığın yerden devam et" in client.get("/").get_data(as_text=True)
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


def test_reading_statuses_and_profile_lists(client):
    login(client)
    assert client.post("/api/liste", json={"kitap": "ornek-tamam"}).get_json() == {"listed": True}  # eski uç: okuyacağım
    client.post("/api/ilerleme", json={"kitap": "ornek-suren", "bolum": 3, "konum": 0.2})
    assert client.get("/listem").headers["Location"].endswith("/profil/okur")
    html = client.get("/profil/okur").get_data(as_text=True)  # okumaya başlanan kitap kendiliğinden "Okuyorum"da
    assert "Okuyorum" in html and "Süren Kitap" in html and "Bölüm 3 / 4" in html and "bölümde %20" in html
    assert "Tamam Kitap" in client.get("/profil/okur?sekme=okuyacak").get_data(as_text=True)
    browse = client.get("/kitaplar").get_data(as_text=True)
    assert 'class="here-mark" href="/kitap/ornek-suren/3">Kaldığın yerden devam: Bölüm 3' in browse
    assert client.post("/api/durum", json={"kitap": "ornek-tamam", "durum": "bitirdi"}).get_json() == {"status": "bitirdi"}
    assert "Tamam Kitap" in client.get("/profil/okur?sekme=bitirdi").get_data(as_text=True)
    assert client.post("/api/durum", json={"kitap": "ornek-tamam", "durum": "uydurma"}).status_code == 400
    book = client.get("/kitap/ornek-tamam").get_data(as_text=True)
    assert 'data-value="bitirdi" aria-pressed="true"' in book


def test_reading_stats_streak_and_days():
    from datetime import datetime, timedelta, timezone
    tz = timezone.utc
    now = datetime(2026, 11, 30, 12, tzinfo=tz).timestamp()
    day = 86400
    reads = [("a", 1, now - 3 * day), ("a", 2, now - 2 * day), ("a", 3, now - day), ("b", 1, now - 60), ("b", 2, now - 30),
             ("a", 4, now - 10 * day)]
    books = {"a": {"genre_list": ["Aksiyon"]}, "b": {"genre_list": ["Aksiyon", "Komedi"]}}
    st = site.reading_stats(reads, books, tz="UTC", now=now)
    assert st["total"] == 6 and st["today"] == 2 and st["streak"] == 4 and st["best"] == 4
    assert st["last30"][-1]["n"] == 2 and st["genres"][0] == ("Aksiyon", 6) and st["books"][0] == ("a", 4)


def test_guide_lists_glossary_and_characters(client, tmp_path):
    login(client)
    root = tmp_path / "kutuphane" / "ornek-suren"
    (root / "sozluk.json").write_text(json.dumps({"Lorem Sect": "Lorem Tarikatı", "Ipsum": "İpsum"}))
    (root / "hafiza.json").write_text(json.dumps({"characters": {"Lu Yin": "Lorem notu"}, "summary": "x"}))
    d = client.get("/api/rehber/ornek-suren").get_json()
    assert d["terms"] == [["Ipsum", "İpsum"], ["Lorem Sect", "Lorem Tarikatı"]] and d["characters"] == [["Lu Yin", "Lorem notu"]]
    assert 'id="rehber"' in client.get("/kitap/ornek-suren").get_data(as_text=True)


def test_comment_with_gif_and_emoji(client, tmp_path):
    import io
    login(client)
    gif = b"GIF89a" + b"\x00" * 40
    r = client.post("/kitap/ornek-suren/yorum", data={"metin": "Lorem 🔥", "resim": (io.BytesIO(gif), "a.gif")},
                    content_type="multipart/form-data")
    assert r.status_code == 302
    book = client.get("/kitap/ornek-suren").get_data(as_text=True)
    assert "Lorem 🔥" in book and 'class="comment-img"' in book
    name = book.split("/yorum-resim/")[1].split('"')[0]
    assert client.get(f"/yorum-resim/{name}").data == gif
    client.post("/kitap/ornek-suren/yorum", data={"metin": "", "resim": (io.BytesIO(b"<svg>"), "a.svg")},
                content_type="multipart/form-data")
    assert "Resim GIF, PNG, JPG ya da WEBP" in client.get("/kitap/ornek-suren").get_data(as_text=True)
    assert client.get("/yorum-resim/../veri.gif").status_code == 404


def test_new_chapter_notifications_and_web_push(tmp_path):
    pytest.importorskip("cryptography")
    lib = tmp_path / "kutuphane"
    _book(lib, "ornek-suren", "Süren Kitap", 10, 4)
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    sent = []
    app = site.create_app(lib, tmp_path / "veri", push_post=lambda url, headers: sent.append((url, headers)) or 201)
    c = app.test_client()
    login(c)
    c.post("/api/favori", json={"kitap": "ornek-suren"})
    key = c.get("/api/push/anahtar").get_json()["key"]
    assert len(key) > 80
    assert c.post("/api/push/abone", json={"endpoint": "http://127.0.0.1/x"}).status_code == 400  # yalnız bilinen servisler
    sub = {"endpoint": "https://fcm.googleapis.com/fcm/send/lorem", "keys": {"p256dh": "x", "auth": "y"}}
    assert c.post("/api/push/abone", json=sub).status_code == 200
    assert app.notify_round() == 0  # ilk tur: yalnız şimdiki durum kaydedilir
    for i in (5, 6):
        (lib / "ornek-suren" / "ceviri" / f"{i:05d}.json").write_text(json.dumps({"index": i, "title": "t", "paragraphs": ["p"]}))
    app.library._books = None  # kitap listesi 20 sn önbellekte
    assert app.notify_round() == 1 and sent[0][0] == sub["endpoint"]
    assert sent[0][1]["Authorization"].startswith("vapid t=") and sent[0][1]["TTL"]
    feed = c.get("/api/bildirimler").get_json()
    assert feed[0]["body"] == "2 yeni bölüm: Bölüm 5–6" and feed[0]["url"].endswith("/kitap/ornek-suren/5")
    assert 'class="bell-count">1<' in c.get("/").get_data(as_text=True)
    assert "Süren Kitap" in c.get("/bildirimler").get_data(as_text=True)
    assert 'class="bell-count"' not in c.get("/").get_data(as_text=True)  # sayfa açılınca okundu


def test_pwa_manifest_service_worker_and_offline_page(client):
    m = client.get("/manifest.webmanifest")  # girişsiz de alınır (tarayıcı çerezsiz ister)
    assert m.status_code == 200 and m.get_json()["display"] == "standalone"
    sw = client.get("/sw.js")
    assert sw.status_code == 200 and "__BASE__" not in sw.get_data(as_text=True)
    assert client.get("/cevrimdisi").status_code == 200
    login(client)
    page = client.get("/kitap/ornek-suren/2").get_data(as_text=True)
    assert "data-save-offline" in page and "/kitap/ornek-suren/3" in page and "data-tts-open" in page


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


def test_favorites_ratings_and_profile(client):
    login(client)
    assert client.post("/api/favori", json={"kitap": "ornek-tamam"}).get_json() == {"favorite": True, "count": 1}
    assert client.post("/api/puan", json={"kitap": "ornek-tamam", "puan": 4}).get_json()["avg"] == 4
    assert client.post("/api/puan", json={"kitap": "ornek-tamam", "puan": 9}).status_code == 400
    book = client.get("/kitap/ornek-tamam").get_data(as_text=True)
    assert "Favorilerde" in book and 'data-mine="4"' in book
    assert "Tamam Kitap" in client.get("/profil/okur?sekme=favoriler").get_data(as_text=True)
    client.post("/profil", data={"hakkinda": "Lorem okur"})
    assert "Lorem okur" in client.get("/profil/okur").get_data(as_text=True)
    assert client.get("/profil/yok-boyle").status_code == 404
    assert "4.0 <span class=\"muted\">(1 oy)" in client.get("/kitaplar?sira=puan").get_data(as_text=True)


def test_comments_live_on_the_book_page(client, tmp_path):
    login(client)
    r = client.post("/kitap/ornek-suren/yorum", data={"metin": "Lorem <b>yorum</b>", "bolum": "2"})
    assert r.headers["Location"].endswith("/kitap/ornek-suren#yorum-1")
    client.post("/kitap/ornek-suren/yorum", data={"metin": "Yanıt", "ust": "1"})
    client.post("/kitap/ornek-suren/yorum", data={"metin": "Gizli olay", "spoiler": "1"})
    book = client.get("/kitap/ornek-suren").get_data(as_text=True)
    assert "Lorem &lt;b&gt;yorum&lt;/b&gt;" in book and "Yanıt" in book and "Spoiler içeriyor" in book
    assert "yorum-baslik" not in client.get("/kitap/ornek-suren/2").get_data(as_text=True)
    assert client.post("/api/yorum/1/begen").get_json() == {"liked": True, "count": 1}
    assert client.post("/kitap/ornek-suren/yorum", data={"metin": "   "}).status_code == 302
    assert "Yorum boş olamaz" in client.get("/kitap/ornek-suren").get_data(as_text=True)
    client.post("/yorum/1/sil")  # yanıtı var: "silinmiş" diye kalır
    book = client.get("/kitap/ornek-suren").get_data(as_text=True)
    assert "Silinmiş yorum" in book and "Yanıt" in book
    assert "Son yorumlar" in client.get("/").get_data(as_text=True)


def test_avatar_upload_and_translators_pick(client, tmp_path):
    import io
    login(client)
    assert client.post("/profil/foto", data={"foto": (io.BytesIO(b"GIF89a"), "x.gif")}).status_code == 400
    jpg = b"\xff\xd8\xff\xe0" + b"0" * 100
    assert client.post("/profil/foto", data={"foto": (io.BytesIO(jpg), "x.jpg")}).status_code == 200
    assert client.get("/avatar/okur").data == jpg
    assert 'class="avatar photo' in client.get("/profil/okur").get_data(as_text=True)
    assert client.post("/kitap/ornek-tamam/secim", data={"ekle": "1"}).status_code == 403  # yönetici değil
    from novel_epub.community import Community
    Community(tmp_path / "veri" / "topluluk.db").set_admin("okur")
    client.post("/kitap/ornek-tamam/secim", data={"ekle": "1", "not": "Lorem öneri"})
    home = client.get("/").get_data(as_text=True)
    assert "Çevirmenin seçimi" in home and "Lorem öneri" in home
    assert "Çevirmenin seçimi" in client.get("/kitap/ornek-tamam").get_data(as_text=True)


def test_synopsis_translation_is_cached_and_shown(tmp_path):
    class R:
        def __init__(self, text):
            self.choices = [type("C", (), {"message": type("M", (), {"content": text})()})()]

    store = site.Synopses(tmp_path / "tanitim.json")
    calls = []

    def fake(model, messages, **kw):
        calls.append(model)
        if model == "kotu":
            raise RuntimeError("kota")
        return R('{"ornek-tamam": "Lorem ipsum, Türkçe tanıtım metni burada."}')

    n = store.translate_missing([("ornek-tamam", "Tamam", "Lorem ipsum.")], ["kotu", "iyi"], complete=fake, log=lambda m: None)
    assert n == 1 and calls == ["kotu", "iyi"]
    assert store.text("ornek-tamam", "Lorem ipsum.").startswith("Lorem ipsum, Türkçe")
    assert store.text("ornek-tamam", "Değişti.") == ""  # tanıtım değişince eski çeviri kullanılmaz
    assert store.translate_missing([("ornek-tamam", "Tamam", "Lorem ipsum.")], ["iyi"], complete=fake) == 0


def test_comment_rate_limit(tmp_path):
    from novel_epub.community import Community, CommentError
    c = Community(tmp_path / "t.db")
    for i in range(5):
        c.add_comment("a", "k", 0, f"yorum {i}")
    with pytest.raises(CommentError):
        c.add_comment("a", "k", 0, "fazla")
    assert c.delete_comment(1, "b") is None  # başkasının yorumu silinmez


def test_reader_has_home_link_and_home_resumes_reading(client):
    login(client)
    page = client.get("/kitap/ornek-suren/2").get_data(as_text=True)
    assert 'class="brand" href="/" title="Ana sayfa"' in page
    client.post("/api/ilerleme", json={"kitap": "ornek-suren", "bolum": 2, "konum": 0.5})
    home = client.get("/").get_data(as_text=True)
    assert "Kaldığın yerden devam et" in home and "%50" in home and "/kitap/ornek-suren/2" in home


def test_same_site_form_posts_work_even_with_null_origin(client):
    login(client)
    ok = client.post("/kitap/ornek-suren/yorum", data={"metin": "Lorem"},
                     headers={"Origin": "null", "Sec-Fetch-Site": "same-origin"})
    assert ok.status_code == 302
    bad = client.post("/kitap/ornek-suren/yorum", data={"metin": "Lorem"}, headers={"Sec-Fetch-Site": "cross-site"})
    assert bad.status_code == 403
    assert client.post("/cikis", headers={"Origin": "null", "Sec-Fetch-Site": "same-origin"}).status_code == 302


def test_finished_chapter_points_to_next_on_home(client):
    login(client)
    client.post("/api/ilerleme", json={"kitap": "ornek-suren", "bolum": 2, "konum": 1.0})
    home = client.get("/").get_data(as_text=True)
    assert "Sonraki bölüme geç" in home and "/kitap/ornek-suren/3" in home


FWN_PAGE = """<script type="application/ld+json">{"@type":"Book","aggregateRating":{"@type":"AggregateRating",
"ratingValue":4,"bestRating":5,"ratingCount":523}}</script>
<span class="glyphicon" title="Alternative names"></span> <div class="right"> <span class="s1">Lorem One, 洛伦</span> </div>
<span class="glyphicon" title="Author"></span> <div class="right"><a>Ipsum Dolor</a>, <a>伊普</a></div>
<span class="glyphicon" title="Status"></span> <div class="right"> <span><a>OnGoing</a></span> </div>
<span class="glyphicon" title="Original Language"></span> <div class="right"><a>Chinese Novel</a></div>"""
NF_PAGE = """<div><h3>Author:</h3><a>Lorem</a></div><div><h3>Alternative names:</h3>LI, 洛伦</div>
<input type="hidden" id="rateVal" value="8.6"> <em>Rating: <strong><span>8.6</span></strong>/<span>10</span> from
 <strong><span>16988</span> ratings</strong></em>"""


def test_source_rating_and_info_parsers():
    assert site.parse_rating(FWN_PAGE) == (4.0, 523)
    assert site.parse_rating(NF_PAGE) == (4.3, 16988)
    assert site.parse_rating("<html></html>") is None
    info = site.parse_info(FWN_PAGE)
    assert info["alt"] == ["Lorem One", "洛伦"] and info["authors"] == ["Ipsum Dolor", "伊普"]
    assert info["status"] == "OnGoing" and info["lang"] == "Chinese Novel"
    assert site.parse_info(NF_PAGE)["alt"] == ["LI", "洛伦"]


def test_source_ratings_feed_scores_popularity_and_book_facts(tmp_path):
    lib = tmp_path / "kutuphane"
    _book(lib, "ornek-tamam", "Tamam Kitap", 3, 3, active=False)
    _book(lib, "ornek-suren", "Süren Kitap", 10, 4)
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    pages = {"https://ornek.test/ornek-tamam": FWN_PAGE, "https://ornek.test/ornek-suren": NF_PAGE}
    store = site.SourceRatings(tmp_path / "veri" / "kaynak-puan.json", pages.get)
    store.refresh([("ornek-tamam", "https://ornek.test/ornek-tamam"), ("ornek-suren", "https://ornek.test/ornek-suren")],
                  wait=0)
    assert store.get()["ornek-suren"]["count"] == 16988
    app = site.create_app(lib, tmp_path / "veri")
    c = app.test_client()
    login(c)
    home = c.get("/").get_data(as_text=True)
    assert "En popüler" in home and "En yüksek puanlılar" in home
    assert home.index("Süren Kitap", home.index("En popüler")) < home.index("Tamam Kitap", home.index("En popüler"))
    book = c.get("/kitap/ornek-tamam").get_data(as_text=True)
    assert "Diğer adları" in book and "Lorem One" in book and "Yazılmaya devam ediyor" in book and "Çince" in book
    assert "ornek.test" not in book and "Kaynak" not in book
    assert "Tanıtım" in book and "Lorem ipsum." in book and "<details class=\"about\"" not in book
    browse = c.get("/kitaplar?sira=populer").get_data(as_text=True)
    assert browse.index("Süren Kitap") < browse.index("Tamam Kitap")


def test_profile_lists_can_be_filtered_by_genre(client):
    login(client)
    for slug in ("ornek-tamam", "ornek-suren"):
        client.post("/api/favori", json={"kitap": slug})
    html = client.get("/profil/okur?sekme=favoriler&tur=Romantik").get_data(as_text=True)
    assert "Filtrele" in html and "Tamam Kitap" in html and "Süren Kitap" not in html
    html = client.get("/profil/okur?sekme=favoriler&tur=Xianxia&tur=Romantik").get_data(as_text=True)
    assert "Bu filtreye uyan kitap yok" in html


def test_author_finished_books_get_a_completed_badge(tmp_path):
    lib = tmp_path / "kutuphane"
    _book(lib, "ornek-tamam", "Tamam Kitap", 3, 3, active=False)
    _book(lib, "ornek-suren", "Süren Kitap", 10, 4)
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    (tmp_path / "veri" / "kaynak-puan.json").write_text(json.dumps(
        {"ornek-suren": {"t": 9e9, "info": {"status": "Completed"}}, "ornek-tamam": {"t": 9e9, "info": {"status": "OnGoing"}}}))
    c = site.create_app(lib, tmp_path / "veri").test_client()
    login(c)
    html = c.get("/kitaplar").get_data(as_text=True)
    assert html.count('class="done-badge"') == 1  # yalnız yazarın bitirdiği (çevirimiz yarım olsa da)
    assert 'class="done-badge"' in c.get("/kitap/ornek-suren").get_data(as_text=True)


def test_error_reports_feedback_and_admin(client, tmp_path):
    login(client)
    r = client.post("/api/hata", json={"kitap": "ornek-suren", "bolum": 2, "paragraf": 1, "tur": "ceviri",
                                       "alinti": "Lorem paragraf 2.", "not": "Ağabey olmalı"})
    assert r.get_json() == {"ok": True}
    assert client.post("/api/hata", json={"kitap": "ornek-suren", "bolum": 2, "tur": "yok"}).status_code == 400
    assert 'id="p1"' in client.get("/kitap/ornek-suren/2").get_data(as_text=True)
    page = client.post("/geri-bildirim", data={"konu": "kitap", "mesaj": "Lorem kitabını çevirin"}).get_data(as_text=True)
    assert "Mesajın ulaştı" in page and "Lorem kitabını çevirin" in page and "Bekliyor" in page
    assert client.get("/yonetim").status_code == 403  # yönetici değil
    from novel_epub.community import Community
    Community(tmp_path / "veri" / "topluluk.db").set_admin("okur")
    admin = client.get("/yonetim").get_data(as_text=True)
    assert "Ağabey olmalı" in admin and "Lorem paragraf 2." in admin and 'class="nav-count">2<' in admin
    fid = Community(tmp_path / "veri" / "topluluk.db").feedback()[0]["id"]
    client.post(f"/yonetim/geri/{fid}", data={"yanit": "Sıraya ekledim"})
    assert "Sıraya ekledim" in client.get("/geri-bildirim").get_data(as_text=True)
    client.post("/yonetim/kullanici", data={"ad": "arkadas"})
    page = client.get("/yonetim?sekme=kullanicilar").get_data(as_text=True)
    assert "arkadas</strong> eklendi" in page
    pw = page.split("<code>")[1].split("</code>")[0]
    assert site.Users(tmp_path / "veri" / "kullanicilar.json").check("arkadas", pw)


def test_author_page_and_error_pages(tmp_path):
    lib = tmp_path / "kutuphane"
    _book(lib, "ornek-tamam", "Tamam Kitap", 3, 3, active=False)
    _book(lib, "ornek-suren", "Süren Kitap", 10, 4)
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    (tmp_path / "veri" / "kaynak-puan.json").write_text(json.dumps({"ornek-tamam": {"t": 9e9, "v": 9, "info": {
        "authors": ["Ipsum", "伊普"], "status": "Completed", "updated_year": 2021, "more": ["Tamam Kitap", "Başka Lorem"]}}}))
    c = site.create_app(lib, tmp_path / "veri").test_client()
    login(c)
    book = c.get("/kitap/ornek-tamam").get_data(as_text=True)
    assert 'href="/yazar/Ipsum"' in book and "2021 civarında" in book
    page = c.get("/yazar/Ipsum").get_data(as_text=True)
    assert "Tamam Kitap" in page and "Süren Kitap" in page and "Başka Lorem" in page  # ikisi de Ipsum'un
    assert c.get("/yazar/Yok").status_code == 404
    nf = c.get("/olmayan-sayfa")
    assert nf.status_code == 404 and "Burada bir şey yok" in nf.get_data(as_text=True)
    assert c.get("/api/olmayan").get_json() == {"error": 404}


def test_parse_info_more_books_and_year():
    html = ('<h3 class="tit">Same Author</h3> </div> <ul class="ul-list6"><li><a href="/novel/a" class="con" title="Lorem A">'
            'Lorem A</a></li><li><a href="/novel/b" class="con" title="Lorem B">Lorem B</a></li></ul>'
            '<span class="lastupdate">[ Updated 5 years ago ]</span>')
    info = site.parse_info(html)
    assert info["more"] == ["Lorem A", "Lorem B"] and info["updated_year"] <= 2022
    nf = '<h4>More From Author</h4></div> <div class="row"><h3> <a href="/x.html" title="Lorem X">Lorem X</a> </h3></div><div class="list list-side">'
    assert site.parse_info(nf)["more"] == ["Lorem X"]


def test_server_voices_read_chapter_in_chunks_and_fall_back_when_quota_ends(tmp_path):
    from novel_epub import tts

    lib = tmp_path / "kutuphane"
    _book(lib, "ornek-suren", "Süren Kitap", 10, 4)
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    said = []

    class FakeSpeech:
        def available(self):
            return [{"id": "gemini-kore", "label": "Kore", "kind": "gemini", "ok": True},
                    {"id": "piper-fettah", "label": "Fettah", "kind": "piper", "ok": True}]

        def voice(self, vid):
            return tts.VOICES.get(vid)

        def chunk_size(self, voice):
            return tts.CHUNK[tts.VOICES[voice][0]]

        def audio(self, voice, text):
            said.append((voice, text))
            if voice == "gemini-kore" and len(said) > 1:
                raise tts.QuotaError("doldu")
            return b"ID3fake"

    c = site.create_app(lib, tmp_path / "veri", speech=FakeSpeech()).test_client()
    c.post("/giris", data={"ad": "okur", "sifre": "gizli-sifre"})
    assert [v["id"] for v in c.get("/api/sesler").get_json()] == ["gemini-kore", "piper-fettah"]
    html = c.get("/kitap/ornek-suren/2").get_data(as_text=True)
    assert 'data-ses="/api/ses/ornek-suren/2"' in html
    r = c.get("/api/ses/ornek-suren/2/0?ses=gemini-kore")
    assert r.mimetype == "audio/mpeg" and r.headers["X-Ses"] == "gemini-kore" and r.headers["X-Son"] == "2"
    assert said[0][1].startswith("Bölüm 2") and "Dolor." in said[0][1]  # başlık + iki paragraf tek parçada
    r = c.get("/api/ses/ornek-suren/2/1?ses=gemini-kore")  # kota doldu: sınırsız sese düşer, tek paragraf
    assert r.headers["X-Ses"] == "piper-fettah" and r.headers["X-Son"] == "1"
    assert c.get("/api/ses/ornek-suren/2/9?ses=gemini-kore").status_code == 404
    assert c.get("/api/ses/ornek-suren/2/2?ses=piper-fettah&ilk=1").headers["X-Son"] == "2"
    assert c.get("/api/ses/ornek-suren/2/0?ses=yok").status_code == 404
    assert "media-src 'self' blob:" in r.headers["Content-Security-Policy"]


def test_chunking_keeps_whole_paragraphs():
    from novel_epub.tts import chunk

    texts = ["a" * 500, "b" * 500, "c" * 500, "d"]
    assert chunk(texts, 0, 1100) == (1, "a" * 500 + "\n\n" + "b" * 500)
    assert chunk(texts, 0, 1)[0] == 0 and chunk(texts, 3, 1400) == (3, "d")


def test_google_and_azure_voices_appear_only_with_keys(tmp_path, monkeypatch):
    from novel_epub import tts

    monkeypatch.chdir(tmp_path)
    for k in ("GEMINI_API_KEY", "GOOGLE_TTS_KEY", "AZURE_TTS_KEY"):
        monkeypatch.delenv(k, raising=False)
    sp = tts.Speech(tmp_path / "ses", piper_dir=tmp_path)
    assert sp.available() == []
    (tmp_path / ".azure_tts_key").write_text("uydurma-anahtar\nnortheurope\n")
    assert [v["id"] for v in sp.available()] == ["azure-emel", "azure-ahmet"]
    assert sp.azure_key() == ("uydurma-anahtar", "northeurope") and sp.chunk_size("azure-emel") == 1400
    sp._google_list = (__import__("time").time(), {"google-tr-TR-Chirp3-HD-Kore": ("google", "tr-TR-Chirp3-HD-Kore", "Kore")})
    monkeypatch.setenv("GOOGLE_TTS_KEY", "uydurma")
    assert sp.available()[0]["id"] == "google-tr-TR-Chirp3-HD-Kore"
