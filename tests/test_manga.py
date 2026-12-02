"""Manga bölümü (ağsız; uydurma MangaDex yanıtları)."""
import json
from types import SimpleNamespace

import pytest

from novel_epub import llm, manga, site

MID = "0123abcd-0000-4000-8000-00000000beef"


def _reply(obj):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(obj)))])


def test_manga_id_slug_and_box_cleanup():
    assert manga.manga_id(f"https://mangadex.org/title/{MID}/lorem-ipsum") == MID
    with pytest.raises(ValueError):
        manga.manga_id("https://ornek.test/lorem")
    assert manga.slugify("Lorem Ipsum: Dolor!", MID) == "lorem-ipsum-dolor"
    assert manga.slugify("ロレム", MID) == MID[:8]
    assert manga._clean_box([10, 20, 300.4, 1200]) == [10, 20, 300, 1000]
    assert manga._clean_box([300, 20, 10, 40]) is None and manga._clean_box("x") is None


def test_multimodal_message_parts_for_each_provider():
    content = [{"type": "text", "text": "Lorem"}, {"type": "image", "mime": "image/jpeg", "data": "QUJD"}]
    assert llm._parts(content, "gemini")[1] == {"inline_data": {"mime_type": "image/jpeg", "data": "QUJD"}}
    assert llm._parts(content, "anthropic")[1]["source"]["data"] == "QUJD"
    assert llm._parts(content, "openai")[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_translate_chapter_keeps_boxes_glossary_and_skips_bad_models(tmp_path):
    store = manga.MangaStore(tmp_path)
    store.save_meta("lorem", {"id": MID, "title": "Lorem", "chapters": []})
    calls = []

    class Quota(Exception):
        status_code = 429

    def complete(model, messages, **kw):
        calls.append(model)
        if model == "gemini/bitti":
            raise Quota("quota exhausted")
        n = sum(1 for p in messages[0]["content"] if p["type"] == "image")
        return _reply({"pages": [{"page": i + 1, "skip": i == 0, "items": [
            {"box": [100, 100, 200, 300], "text": "Lorem", "tr": f"Türkçe {i}", "kind": "balon", "color": "#000000",
             "italic": True, "angle": 99},
            {"box": [5, 5, 1, 1], "text": "x", "tr": "bozuk"},
            {"box": [900, 100, 950, 300], "text": "discord.gg/lorem", "tr": "", "kind": "kredi"}]} for i in range(n)],
            "terms": [{"src": "Ipsum", "tr": "İpsum"}]})

    links = {"files": [f"{i}.jpg" for i in range(6)], "saver": [f"https://ornek.test/s/{i}.jpg" for i in range(6)],
             "full": [f"https://ornek.test/f/{i}.jpg" for i in range(6)]}
    data = manga.translate_chapter(store, "lorem", {"index": 1, "number": "1", "id": "ch-1"},
                                   ["gemini/bitti", "gemini/iyi"], complete=complete, fetch=lambda cid: links,
                                   log=lambda *a: None, get=lambda u: b"\xff\xd8\xff" + b"0" * 10)
    assert [p["file"] for p in data["pages"]] == links["files"]
    assert data["pages"][0]["skip"] and data["pages"][4]["skip"] and not data["pages"][1]["skip"]
    items = data["pages"][1]["items"]
    assert [it["kind"] for it in items] == ["balon", "kredi"]  # bozuk kutu atıldı, künye silinmek üzere tutuldu
    assert items[0]["box"] == [100, 100, 200, 300] and items[0]["italic"] and items[0]["angle"] == 60
    assert items[0]["area"] == [10, 10, 10, 20] and items[1]["tr"] == ""
    assert data["model"] == "gemini/iyi" and data["v"] == 2 and store.translated("lorem") == {1}
    assert store.glossary("lorem") == {"Ipsum": "İpsum"}
    assert calls.count("gemini/bitti") == 2  # kota: her pakette tek deneme, beklemeden sıradakine


def test_ready_made_turkish_chapter_passes_or_fails_quality_check(tmp_path):
    store = manga.MangaStore(tmp_path)
    store.save_meta("lorem", {"id": MID, "title": "Lorem", "chapters": []})
    links = {"files": [f"{i}.jpg" for i in range(8)], "saver": [f"s/{i}" for i in range(8)], "full": []}
    ch = {"index": 3, "number": "3", "id": "en-3", "tr_id": "tr-3"}
    get = lambda u: b"\xff\xd8\xff0"
    good = lambda model, messages, **kw: _reply({"turkish": True, "score": 4, "credit_pages": [1, 5], "note": "iyi"})
    data = manga.process_chapter(store, "lorem", ch, ["gemini/x"], log=lambda *a: None, complete=good,
                                 fetch=lambda cid: links, get=get)
    assert data["source"] == "tr" and data["chapter_id"] == "tr-3" and data["qc"]["score"] == 4
    assert [p["skip"] for p in data["pages"]] == [True] + [False] * 6 + [True]  # örnek 1 = sayfa 0, örnek 5 = son sayfa

    seen = []

    def bad(model, messages, **kw):
        seen.append(len([p for p in messages[0]["content"] if p["type"] == "image"]))
        if len(seen) == 1:
            return _reply({"turkish": True, "score": 2, "note": "çok hatalı"})
        return _reply({"pages": [], "terms": []})

    data = manga.process_chapter(store, "lorem", ch, ["gemini/x"], log=lambda *a: None, complete=bad,
                                 fetch=lambda cid: links, get=get)
    assert data.get("source") is None and data["chapter_id"] == "en-3"  # geçmedi: İngilizcesinden çevrildi


def test_clean_page_erases_bubble_text_and_measures_style():
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    from novel_epub import manga_clean

    img = np.full((600, 400, 3), 150, np.uint8)
    cv2.randn(img, 150, 30)
    cv2.ellipse(img, (200, 200), (120, 80), 0, 0, 360, (255, 255, 255), -1)
    cv2.ellipse(img, (200, 200), (120, 80), 0, 0, 360, (0, 0, 0), 3)
    cv2.putText(img, "LOREM", (130, 190), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 3)
    cv2.putText(img, "IPSUM", (130, 230), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 3)
    cv2.putText(img, "BAM", (150, 450), cv2.FONT_HERSHEY_SIMPLEX, 2, (20, 20, 220), 5)
    blob = cv2.imencode(".png", img)[1].tobytes()
    # model kutusu kayık (balonun sol üstüne doğru) + aynı balona ikinci parça + ses efekti + çizim üstü yazı
    cv2.rectangle(img, (40, 520), (360, 590), (90, 60, 30), -1)
    cv2.putText(img, "SIGN", (150, 570), cv2.FONT_HERSHEY_SIMPLEX, 1, (250, 250, 250), 3)
    blob = cv2.imencode(".png", img)[1].tobytes()
    items = [{"box": [255, 260, 370, 640], "kind": "balon", "tr": "Merhaba", "lines": 2},
             {"box": [350, 320, 390, 600], "kind": "balon", "tr": "dünya", "lines": 1},
             {"box": [680, 350, 770, 620], "kind": "efekt", "color": "#dc1414", "tr": "GÜM"},
             {"box": [900, 330, 960, 640], "kind": "yazi", "color": "#fafafa", "tr": "TABELA"},
             {"box": [100, 100, 130, 200], "kind": "balon", "tr": "hayalet"}]
    out, patches, size = manga_clean.process_page(blob, items)
    assert size == (400, 600) and len(patches) == 2
    bal, part, efe, sign, ghost = out
    assert bal["tr"] == "Merhaba dünya" and part["skip"] and part["merged"]  # aynı balon: tek metin
    assert bal["lines"] == 2 and bal["color"] == "#000000" and 3.5 < bal["fs"] < 6.5 and not bal["card"]
    t, l, h, w = bal["area"]  # Türkçenin alanı balonun içinde, yazının alanından geniş
    assert 20 < t and t + h < 47 and 20 < l and l + w < 80 and w > 40
    mt, ml, mh, mw = bal["max"]
    assert mt <= t and ml <= l and mh >= h and mw >= w and mt + mh < 48
    patch = cv2.imdecode(np.frombuffer(patches[0], np.uint8), cv2.IMREAD_COLOR)
    assert patch.min() > 200  # yazı silindi, balon beyazı kaldı
    assert efe["skip"] and efe["pi"] == -1  # ses efekti çizimde kalır
    assert not sign.get("skip") and sign["pi"] == 1 and int(sign["color"][1:3], 16) > 200  # koyu tabelada açık yazı
    assert ghost["skip"]  # kutusunda yazı yok: yanlış yere yazılmaz


@pytest.fixture()
def client(tmp_path):
    lib = tmp_path / "kutuphane"
    lib.mkdir()
    store = manga.MangaStore(tmp_path / "kutuphane-manga")
    chapters = [{"index": i, "number": str(i), "id": f"ch-{i}", "title": ""} for i in range(1, 4)]
    store.save_meta("lorem-manga", {"id": MID, "title": "Lorem Manga", "authors": ["Ipsum"], "status": "ongoing",
                                    "genres": ["Action"], "description": "Lorem ipsum.", "chapters": chapters})
    store.save("lorem-manga", {"index": 1, "number": "1", "chapter_id": "ch-1", "title": "", "v": 2, "pages": [
        {"file": "k.jpg", "skip": True, "items": []},
        {"file": "a.jpg", "items": [{"box": [100, 200, 150, 400], "text": "Lorem", "tr": "Merhaba", "kind": "balon",
                                     "area": [9, 19, 7, 22], "fs": 1.4, "color": "#111111", "patch": [10, 20, 5, 20],
                                     "patch_file": "001-00.webp", "angle": 5}]}]})
    (tmp_path / "kutuphane-manga" / "lorem-manga" / "yama" / "00001").mkdir(parents=True)
    (tmp_path / "kutuphane-manga" / "lorem-manga" / "yama" / "00001" / "001-00.webp").write_bytes(b"RIFF0000WEBP")
    store.save("lorem-manga", {"index": 2, "number": "2", "chapter_id": "ch-2", "title": "",
                               "pages": [{"file": "a.jpg", "bubbles": [{"box": [100, 200, 150, 400],
                                                                         "text": "Lorem", "tr": "Eski", "kind": "balon"}]}]})
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    pages = lambda cid: {"files": ["k.jpg", "a.jpg"], "full": [f"https://uploads.mangadex.org/data/{cid}/{f}" for f in ("k.jpg", "a.jpg")]}
    got = lambda urls: (b"\xff\xd8lorem", "image/jpeg") if urls and urls[0].endswith("/a.jpg") else (_ for _ in ()).throw(OSError())
    app = site.create_app(lib, tmp_path / "veri", manga_pages=pages, manga_image_get=got)
    app.config["TESTING"] = True
    c = app.test_client()
    c.post("/giris", data={"ad": "okur", "sifre": "gizli-sifre"})
    return c


def test_manga_pages_need_login(tmp_path):
    (tmp_path / "kutuphane").mkdir()
    c = site.create_app(tmp_path / "kutuphane", tmp_path / "veri").test_client()
    assert c.get("/manga").status_code == 302


def test_manga_home_book_and_reader(client):
    home = client.get("/manga").get_data(as_text=True)
    assert "Lorem Manga" in home and "Noveller" in home  # manga modunda novel'e dönüş
    assert "Mangalar" in client.get("/").get_data(as_text=True)
    book = client.get("/manga/lorem-manga").get_data(as_text=True)
    assert "Lorem ipsum." in book and "/manga/lorem-manga/1" in book
    r = client.get("/manga/lorem-manga/1")
    html = r.get_data(as_text=True)
    assert "uploads.mangadex.org" in r.headers["Content-Security-Policy"]
    assert "https://uploads.mangadex.org/data/ch-1/a.jpg" in html and "Merhaba" in html
    assert "ch-1/k.jpg" not in html  # künye sayfası gizli
    assert "--c: #111111" in html and "--a: 5deg" in html and "/manga-yama/lorem-manga/1/001-00.webp" in html
    assert "/manga/lorem-manga/2" in html and "data-open-chapters" in html  # sonraki bölüm, bölüm seçici
    assert client.get("/manga-yama/lorem-manga/1/001-00.webp").mimetype == "image/webp"
    assert client.get("/manga-yama/lorem-manga/1/..%2Fx.webp").status_code == 404
    assert "Eski" in client.get("/manga/lorem-manga/2").get_data(as_text=True)  # eski biçim de açılır
    assert html.count('class="chapter-nav') == 1  # üstte bölüm çubuğu yok, yalnız sonda (+ yüzen çubuk)
    fresh = client.get("/api/manga-sayfalar/lorem-manga/1").get_json()
    assert fresh["a.jpg"]["full"].endswith("/ch-1/a.jpg")
    assert client.get("/api/manga-sayfalar/lorem-manga/9").status_code == 404
    # okurun ağı MangaDex'i açamazsa görsel sunucu üzerinden (yalnız bölümün kendi sayfaları)
    assert 'data-proxy="/manga-gorsel/lorem-manga/1/"' in html
    assert fresh["a.jpg"]["proxy"] == "/manga-gorsel/lorem-manga/1/a.jpg"
    img = client.get("/manga-gorsel/lorem-manga/1/a.jpg")
    assert img.status_code == 200 and img.mimetype == "image/jpeg" and "private" in img.headers["Cache-Control"]
    assert client.get("/manga-gorsel/lorem-manga/1/b.jpg").status_code == 404
    assert client.get("/manga-gorsel/lorem-manga/1/k.jpg").status_code == 502
    rows = client.get("/api/manga-bolumler/lorem-manga").get_json()
    assert rows[0] == [1, "Bölüm 1", 1] and rows[2] == [3, "Bölüm 3", 0]
    assert client.get("/manga/lorem-manga/3").status_code == 404  # çevrilmemiş
    assert client.get("/manga/yok").status_code == 404
    assert client.post("/api/manga-ilerleme", json={"manga": "lorem-manga", "bolum": 2}).status_code == 200
    assert client.post("/api/manga-ilerleme", json={"manga": "yok", "bolum": 2}).status_code == 400
    assert "/manga/lorem-manga/2" in client.get("/manga").get_data(as_text=True)  # kaldığın yer
    assert client.get("/manga-kapak/lorem-manga").mimetype == "image/svg+xml"


def test_import_popular_turkish_manga_without_translating(tmp_path, monkeypatch):
    store = manga.MangaStore(tmp_path)
    ids = [f"0123abcd-0000-4000-8000-00000000000{i}" for i in range(4)]
    monkeypatch.setattr(manga, "popular", lambda limit, lang="en", offset=0, status="": [
        {"id": i, "title": f"Lorem {k}", "status": "ongoing", "lang": "ja"} for k, i in enumerate(ids)] if offset == 0 else [])
    monkeypatch.setattr(manga, "turkish_count", lambda mid: 1 if mid == ids[1] else 20)
    monkeypatch.setattr(manga, "follows", lambda mids: {m: 100 - k for k, m in enumerate(mids)})

    def fake_add(st, mid):
        slug = "lorem-" + mid[-1]
        st.save_meta(slug, {"id": mid, "title": "Lorem " + mid[-1], "chapters": [
            {"index": 1, "number": "1", "id": "e1", "tr_id": "t1", "title": ""},
            {"index": 2, "number": "2", "id": "e2", "title": ""},
            {"index": 3, "number": "3", "id": "", "tr_id": "t3", "title": ""}]})
        return slug

    monkeypatch.setattr(manga, "add", fake_add)
    qc = {"lorem-0": 4, "lorem-2": 2, "lorem-3": 5}
    monkeypatch.setattr(manga, "qc_manga", lambda st, slug, models, log=print: (
        st.save_meta(slug, {**st.meta(slug), "tr_qc": {"score": qc[slug]}}) or {"score": qc[slug]}))
    added = manga.import_turkish(store, 2, models=["gemini/x"], log=lambda *a: None)
    assert added == ["lorem-0", "lorem-2"]  # az bölümlü atlandı, 2'de durdu
    assert store.translated("lorem-0") == {1, 3} and store.load("lorem-0", 3)["chapter_id"] == "t3"
    assert store.meta("lorem-0")["rank"] == 1 and store.meta("lorem-2")["tr_qc"]["score"] == 2
    assert store.meta("lorem-0")["follows"] == 100
    assert manga.mark_turkish(store, "lorem-0") == 0  # ikinci kez yazmaz

    (tmp_path / "veri").mkdir()
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    (tmp_path / "kutuphane").mkdir()
    app = site.create_app(tmp_path / "kutuphane", tmp_path / "veri", manga_root=tmp_path,
                          manga_pages=lambda cid: {"files": ["a.jpg", "b.jpg"], "full": [f"https://uploads.mangadex.org/{cid}/{f}" for f in ("a.jpg", "b.jpg")]})
    c = app.test_client()
    c.post("/giris", data={"ad": "okur", "sifre": "gizli-sifre"})
    home = c.get("/manga").get_data(as_text=True)
    assert "Lorem 0" in home and "Lorem 2" not in home  # denetimden geçmeyen gizli
    html = c.get("/manga/lorem-0/3").get_data(as_text=True)
    assert "uploads.mangadex.org/t3/a.jpg" in html and "uploads.mangadex.org/t3/b.jpg" in html and "hazır bir Türkçe" in html


def test_completed_import_needs_most_chapters_in_turkish_and_site_filters_by_status(tmp_path, monkeypatch):
    store = manga.MangaStore(tmp_path / "kutuphane-manga")
    ids = ["0123abcd-0000-4000-8000-0000000000a1", "0123abcd-0000-4000-8000-0000000000a2"]
    asked = []

    def pop(limit, lang="en", offset=0, status=""):
        asked.append(status)
        return [{"id": i, "title": i[-2:], "status": "completed", "lang": "ja"} for i in ids] if offset == 0 else []

    monkeypatch.setattr(manga, "popular", pop)
    monkeypatch.setattr(manga, "follows", lambda mids: {m: 50 for m in mids})
    monkeypatch.setattr(manga, "turkish_count", lambda mid: 40)
    monkeypatch.setattr(manga, "chapter_count", lambda mid, lang="": 45 if mid == ids[0] else 200)

    def fake_add(st, mid):
        slug = "seri-" + mid[-2:]
        st.save_meta(slug, {"id": mid, "title": "Seri " + mid[-2:], "status": "completed",
                            "chapters": [{"index": 1, "number": "1", "id": "", "tr_id": "t1", "title": ""}]})
        return slug

    monkeypatch.setattr(manga, "add", fake_add)
    added = manga.import_turkish(store, 5, status="completed", min_ratio=0.8, log=lambda *a: None)
    assert added == ["seri-a1"] and set(asked) == {"completed"}  # 40/200 Türkçe olan alınmadı
    assert "rank" not in store.meta("seri-a1")
    store.save_meta("devam", {"id": "x", "title": "Devam Serisi", "status": "ongoing",
                              "chapters": [{"index": 1, "number": "1", "id": "e1", "tr_id": "t9", "title": ""}]})
    manga.mark_turkish(store, "devam")
    (tmp_path / "kutuphane").mkdir()
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    c = site.create_app(tmp_path / "kutuphane", tmp_path / "veri", manga_root=store.root).test_client()
    c.post("/giris", data={"ad": "okur", "sifre": "gizli-sifre"})
    done = c.get("/manga?durum=tamamlanan").get_data(as_text=True)
    assert "Seri a1" in done and "Devam Serisi" not in done and "Tamamlananlar (1)" in done
    assert "Devam Serisi" in c.get("/manga?durum=devam").get_data(as_text=True)


def test_update_keeps_quality_check_and_follower_count(tmp_path, monkeypatch):
    store = manga.MangaStore(tmp_path / "kutuphane-manga")
    mid = "0123abcd-0000-4000-8000-0000000000b1"
    monkeypatch.setattr(manga, "fetch_info", lambda m: {"id": m, "title": "Lorem Seri", "status": "completed", "cover_url": ""})
    monkeypatch.setattr(manga, "fetch_chapters", lambda m: [{"index": 1, "number": "1", "id": "e1", "tr_id": "t1", "title": ""}])
    slug = manga.add(store, mid)
    meta = store.meta(slug)
    meta.update({"tr_qc": {"score": 4}, "follows": 1234, "rank": 7})
    store.save_meta(slug, meta)
    assert manga.add(store, mid) == slug  # günlük güncelleme
    after = store.meta(slug)
    assert after["tr_qc"] == {"score": 4} and after["follows"] == 1234 and after["rank"] == 7


def test_quality_answer_given_as_list_is_read():
    assert manga._obj([{"turkish": True, "score": 4}]) == {"turkish": True, "score": 4}
    assert manga._obj("x") == {} and manga._obj([]) == {} and manga._obj({"a": 1}) == {"a": 1}


def test_original_length_and_partial_turkish_shown_honestly(tmp_path, monkeypatch):
    agg = {"volumes": {"1": {"chapters": {"1": {}, "2": {}, "2.5": {}}}, "none": {"chapters": {"204": {}, "Extra": {}}}, "2": {"chapters": [{"chapter": "150"}, {"chapter": None}]}}}
    monkeypatch.setattr(manga, "_get", lambda url, params=None, **k: agg)
    assert manga.original_length("x", "205") == 205 and manga.original_length("x", "") == 204
    store = manga.MangaStore(tmp_path / "kutuphane-manga")
    ch = [{"index": i, "number": str(i), "id": "", "tr_id": f"t{i}", "title": ""} for i in (1, 2)]
    store.save_meta("lorem", {"id": "x", "title": "Lorem Klasik", "status": "completed", "chapters": ch, "original": 205})
    store.save_meta("gizli", {"id": "y", "title": "Lorem Gizli", "status": "ongoing", "chapters": ch, "tr_qc": {"score": 0}, "show": True})
    store.save_meta("bos", {"id": "z", "title": "Lorem Bos", "status": "ongoing",
                            "chapters": [{"index": 1, "number": "1", "id": "e1", "title": ""}]})
    for slug in ("lorem", "gizli"):
        manga.mark_turkish(store, slug)
    (tmp_path / "kutuphane").mkdir()
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    c = site.create_app(tmp_path / "kutuphane", tmp_path / "veri", manga_root=store.root).test_client()
    c.post("/giris", data={"ad": "okur", "sifre": "gizli-sifre"})
    home = c.get("/manga").get_data(as_text=True)
    assert "2 / 205 bölüm Türkçe" in home and "Lorem Gizli" in home and "Lorem Bos" not in home
    assert "Serinin aslı yaklaşık 205 bölüm" in c.get("/manga/lorem").get_data(as_text=True)


def test_model_json_with_bad_escapes_and_png_detection():
    assert manga._loads('{"tr": "Ha\\ş!", "a": [1, 2,],}') == {"tr": "Ha\\ş!", "a": [1, 2]}
    assert manga._mime(b"\x89PNG\r\n\x1a\n") == "image/png" and manga._mime(b"\xff\xd8\xff") == "image/jpeg"


def test_turkish_soft_hyphens_split_long_words_at_syllables():
    shy = "\u00ad"
    assert site.tr_hyphenate("Ortaokuldaki kızlar") == f"Or{shy}ta{shy}o{shy}kul{shy}da{shy}ki kızlar"
    assert site.tr_hyphenate("Tebrikler HANAMICHI!") == f"Teb{shy}rik{shy}ler HA{shy}NA{shy}MI{shy}CHI!"
    assert site.tr_hyphenate("evet 50") == "evet 50"


def test_text_over_artwork_gets_a_plain_card():
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    from novel_epub import manga_clean

    img = np.zeros((400, 400, 3), np.uint8)
    cv2.randu(img, 0, 255)
    cv2.putText(img, "LOREM", (100, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (255, 255, 255), 9)
    cv2.putText(img, "LOREM", (100, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 0, 0), 3)
    blob = cv2.imencode(".png", img)[1].tobytes()
    out, patches, _ = manga_clean.process_page(blob, [{"box": [420, 240, 520, 760], "kind": "anlatim", "tr": "Merhaba",
                                                        "color": "#000000", "stroke": "#ffffff"}])
    assert out[0]["card"] and len(patches) == 1 and out[0]["color"] in ("#111111", "#ffffff")


def test_marked_pages_put_turkish_exactly_on_detected_bubbles(tmp_path):
    cv2 = pytest.importorskip("cv2")
    import numpy as np

    img = np.full((800, 600, 3), 90, np.uint8)
    cv2.randn(img, 90, 25)
    for cx, cy in ((170, 200), (420, 560)):
        cv2.ellipse(img, (cx, cy), (120, 70), 0, 0, 360, (255, 255, 255), -1)
        cv2.ellipse(img, (cx, cy), (120, 70), 0, 0, 360, (0, 0, 0), 3)
        cv2.putText(img, "LOREM", (cx - 70, cy - 5), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 3)
        cv2.putText(img, "IPSUM", (cx - 70, cy + 35), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 3)
    blob = cv2.imencode(".png", img)[1].tobytes()
    store = manga.MangaStore(tmp_path)
    store.save_meta("lorem", {"id": MID, "title": "Lorem", "chapters": []})
    seen = {}

    def complete(model, messages, **kw):
        seen["prompt"] = messages[0]["content"][0]["text"]
        return _reply({"pages": [{"page": 1, "marks": [{"id": 2, "text": "LOREM IPSUM", "tr": "Merhaba dünya"},
                                                       {"id": 1, "text": "LOREM IPSUM", "tr": "Selam"}],
                                  "extra": [{"box": [10, 10, 20, 20], "text": "BAM", "tr": "GÜM", "kind": "efekt"}]}]})

    links = {"files": ["a.png"], "saver": ["s/a"], "full": ["f/a"]}
    data = manga.translate_chapter(store, "lorem", {"index": 1, "number": "1", "id": "ch-1"}, ["gemini/iyi"],
                                   complete=complete, fetch=lambda cid: links, log=lambda *a: None, get=lambda u: blob)
    assert "sayfa 1: 2" in seen["prompt"]  # iki balon bulundu ve numaralandı
    items = {it["tr"]: it for it in data["pages"][0]["items"]}
    assert set(items) == {"Selam", "Merhaba dünya"}  # ses efekti "extra"dan alınmadı
    for tr, (cx, cy) in (("Selam", (170, 200)), ("Merhaba dünya", (420, 560))):
        t, l, h, w = items[tr]["area"]
        assert abs((l + w / 2) * 6 - cx) < 25 and abs((t + h / 2) * 8 - cy) < 25  # balonun ortasında
        assert items[tr]["mark_box"] and items[tr].get("patch_file")


def test_bubble_detection_separates_text_from_artwork_and_finds_dark_boxes():
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    from novel_epub import manga_clean

    img = np.full((800, 600, 3), 255, np.uint8)
    cv2.rectangle(img, (20, 20), (580, 420), (0, 0, 0), 3)  # açık zeminli panel
    cv2.ellipse(img, (420, 250), (90, 140), 0, 0, 360, (40, 40, 40), -1)  # çizim (kişi)
    cv2.putText(img, "LOREM IPSUM", (50, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
    cv2.putText(img, "DOLOR SIT", (50, 125), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
    cv2.putText(img, "AMET", (60, 360), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
    cv2.rectangle(img, (60, 500), (360, 600), (10, 10, 10), -1)  # siyah anlatım kutusu
    cv2.putText(img, "NARRATION", (90, 560), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
    cands = manga_clean.page_bubbles(img)
    boxes = sorted(c["text_bbox"] for c in cands)
    assert len(cands) == 3  # iki ayrı anlatım kümesi + siyah kutu; çizim aday değil
    assert all(b[2] < 330 for b in boxes)  # hiçbiri kişinin üstüne taşmıyor
    top = [c for c in cands if c["text_bbox"][1] < 150][0]
    assert not top["shape"][230:270, 380 - top["bbox"][0]:460 - top["bbox"][0]].any()  # Türkçenin alanı çizime girmez


def test_marked_requests_cover_a_chapter_in_few_balanced_packets():
    assert manga.mark_groups([8] * 20) == [list(range(10)), list(range(10, 20))]  # 20 sayfa: 2 istek (eskiden 5)
    assert [len(g) for g in manga.mark_groups([8] * 35)] == [12, 12, 11]
    assert [len(g) for g in manga.mark_groups([100] * 12)] == [4, 4, 4]  # işaret sınırı
    assert manga.mark_groups([]) == [] and manga.mark_groups([0, 0]) == [[0, 1]]


def test_cut_off_answer_asks_missing_pages_again():
    cand = {"text_bbox": (10, 10, 50, 30)}
    asked = []

    def complete(model, messages, **kw):
        n = sum(1 for p in messages[0]["content"] if p["type"] == "image")
        asked.append(n)
        upto = 2 if len(asked) == 1 else n  # ilk yanıt yarıda kesildi
        return _reply({"pages": [{"page": i + 1, "marks": [{"id": 1, "text": "Lorem", "tr": f"Türkçe {i}"}]}
                                 for i in range(upto)]})

    images = [(b"x", "image/jpeg")] * 4
    pages, _ = manga.translate_marked(images, [[cand]] * 4, [(100, 100)] * 4, {}, [], ["gemini/iyi"],
                                      complete=complete, log=lambda *a: None)
    assert asked == [4, 1, 1] and all(p["items"] for p in pages)


def test_daily_budget_stops_manga_and_skips_overload_errors(tmp_path, monkeypatch):
    budget = manga.DailyBudget(tmp_path / "sayac.json", 2)
    monkeypatch.setattr(manga, "BUDGET", budget)
    monkeypatch.setattr(manga.time, "sleep", lambda s: None)

    class Busy(Exception):
        status_code = 503

    calls = []

    def complete(model, messages, **kw):
        calls.append(model)
        if len(calls) == 1:
            raise Busy("overloaded")  # yoğunluk kotadan düşmez, sayılmaz
        return _reply({"ok": True})

    parts = [{"type": "text", "text": "Lorem"}]
    assert manga._ask(parts, ["gemini/iyi"], complete, log=lambda *a: None)[0] == {"ok": True}
    assert budget.used() == 1
    manga._ask(parts, ["gemini/iyi"], complete, log=lambda *a: None)
    with pytest.raises(manga.BudgetExhausted):
        manga._ask(parts, ["gemini/iyi"], complete, log=lambda *a: None)
    assert len(calls) == 3 and budget.used() == 2


def test_ocr_text_is_translated_in_one_request_with_series_memory():
    cand = {"text_bbox": (100, 100, 300, 200)}
    blocks = [[{"text": "LOREM IPSUM", "bbox": (110, 110, 290, 190), "conf": 0.97, "lines": 2, "cand": 0},
               {"text": "DOLOR", "bbox": (500, 600, 600, 640), "conf": 0.95, "lines": 1, "cand": None},
               {"text": "12", "bbox": (10, 980, 30, 995), "conf": 0.99, "lines": 1, "cand": None}],
              [{"text": "SIT AMET", "bbox": (50, 50, 150, 80), "conf": 0.9, "lines": 1, "cand": None}]]
    seen = {}

    def complete(model, messages, **kw):
        seen["prompt"] = messages[0]["content"][0]["text"]
        seen["images"] = sum(1 for p in messages[0]["content"] if p["type"] == "image")
        return _reply({"items": [{"id": "s1-1", "tr": "Selam", "kind": "balon"},
                                 {"id": "s1-2", "tr": "Acı", "kind": "anlatim"},
                                 {"id": "s1-3", "tr": "", "kind": "cop"},
                                 {"id": "s2-1", "tr": "", "kind": "kredi"}],
                       "skip_pages": [2], "terms": [{"src": "Lorem", "tr": "Lorem"}],
                       "address": [{"from": "Lorem", "to": "Ipsum", "form": "siz"}],
                       "memory": {"summary": "Lorem ipsum ile tanışır.", "characters": [{"name": "Lorem", "note": "kahraman"}]}})

    pages, extra = manga.translate_ocr(blocks, [[cand], []], [b"x", b"y"], [(1000, 1000), (1000, 1000)], "Lorem",
                                       {"Lorem": "Lorem", "Kaput": "Kaput"}, {"summary": "", "characters": [], "address": []},
                                       ["önceki satır"], "", ["gemini/iyi"], complete=complete, log=lambda *a: None)
    assert seen["images"] == 2 and "s1-2 [serbest, orta-orta]: DOLOR" in seen["prompt"]
    assert '"Kaput"' not in seen["prompt"]  # sözlükten yalnız bölümde geçen terimler gider
    first = pages[0]["items"]
    assert [it["tr"] for it in first] == ["Selam", "Acı"]  # sayfa numarası (cop) dizilmez
    assert first[0]["mark_box"] == [10.0, 10.0, 10.0, 20.0] and "mark_box" not in first[1] and first[1]["ocr"]
    assert pages[1]["skip"] and not pages[1]["items"]  # balonsuz künyeye dokunulmaz
    mem = manga.merge_memory({"summary": "", "characters": [], "address": [{"from": "Lorem", "to": "Ipsum", "form": "sen"}]},
                             extra["memory"], extra["address"])
    assert mem["address"] == [{"from": "Lorem", "to": "Ipsum", "form": "sen"}]  # hitap ilk kayıtta sabit
    assert mem["summary"].startswith("Lorem") and mem["characters"][0]["note"] == "kahraman"


def test_ocr_lines_join_inside_bubbles_and_cluster_free_text():
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    from novel_epub import manga_clean

    img = np.full((800, 600, 3), 90, np.uint8)
    cv2.ellipse(img, (300, 200), (160, 90), 0, 0, 360, (255, 255, 255), -1)
    cv2.ellipse(img, (300, 200), (160, 90), 0, 0, 360, (0, 0, 0), 3)
    cv2.putText(img, "LOREM", (220, 195), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 3)
    cv2.putText(img, "IPSUM", (220, 235), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 3)
    cands = manga_clean.page_bubbles(img)
    lines = [{"x0": 218, "y0": 170, "x1": 330, "y1": 198, "t": "LOR-", "c": 0.97},
             {"x0": 218, "y0": 210, "x1": 330, "y1": 238, "t": "EM IPSUM", "c": 0.96},
             {"x0": 60, "y0": 600, "x1": 200, "y1": 625, "t": "DOLOR SIT", "c": 0.93},
             {"x0": 60, "y0": 630, "x1": 160, "y1": 655, "t": "AMET", "c": 0.92},
             {"x0": 560, "y0": 770, "x1": 585, "y1": 790, "t": "12", "c": 0.99}]
    blocks = manga_clean.ocr_blocks(img, cands, lines)
    texts = {b["text"]: b for b in blocks}
    assert set(texts) == {"LOREM IPSUM", "DOLOR SIT AMET"}  # bölünmüş kelime birleşti, sayfa no atıldı
    assert texts["LOREM IPSUM"]["cand"] is not None and texts["DOLOR SIT AMET"]["cand"] is None
    assert texts["DOLOR SIT AMET"]["lines"] == 2


def test_ocr_never_hides_a_wordless_story_page_and_keeps_capitals():
    blocks = [[], [{"text": "LOREM IPSUM", "bbox": (10, 10, 90, 40), "conf": 0.9, "lines": 1, "cand": None}]]

    def complete(model, messages, **kw):
        return _reply({"items": [{"id": "s2-1", "tr": "Selam", "kind": "anlatim"}], "skip_pages": [1, 2]})

    pages, _ = manga.translate_ocr(blocks, [[], []], [b"x", b"y"], [(100, 100)] * 2, "Lorem", {},
                                   {"summary": "", "characters": [], "address": []}, [], "", ["gemini/iyi"],
                                   complete=complete, log=lambda *a: None)
    assert not pages[0]["skip"] and not pages[1]["skip"]  # künyesi olmayan sayfa gizlenmez
    assert pages[1]["items"][0]["caps"] is True


def test_daily_translates_series_in_order_and_stops_when_the_share_is_used(tmp_path):
    store = manga.MangaStore(tmp_path)
    ids = ["801513ba-a712-498c-8f57-cae55b38cc92", "319df2e2-e6a6-4e3a-a31c-68539c140a84"]

    def add_fn(st, link):
        slug = "seri-" + link[-4:]
        (tmp_path / slug).mkdir()
        st.save_meta(slug, {"id": manga.manga_id(link), "title": slug,
                            "chapters": [{"index": i, "number": str(i), "id": f"c{i}"} for i in (1, 2, 3)]})
        return slug

    calls = []

    def process(st, slug, ch, models, mode):
        if len(calls) == 4:
            raise manga.BudgetExhausted("pay doldu")
        calls.append((slug, ch["index"], mode))
        return {"pages": [{"items": [{}]}]}

    logs = []
    n = manga.daily(store, [f"https://mangadex.org/title/{i}" for i in ids], ["gemini/iyi"], "ocr",
                    log=logs.append, add_fn=add_fn, process=process)
    assert n == 4 and [c[:2] for c in calls] == [("seri-cc92", 1), ("seri-cc92", 2), ("seri-cc92", 3), ("seri-0a84", 1)]
    assert any("durdu" in m for m in logs)


def test_chapter_subprocess_reports_used_up_share_and_failures(tmp_path, monkeypatch):
    import subprocess

    store = manga.MangaStore(tmp_path)
    outs = iter(["Günlük manga isteği: 200 / 200\nBölüm 4: durdu (mangaya ayrılan günlük 200 istek doldu)\n",
                 "Bölüm 4: durdu (Hiçbir model yanıt veremedi)\n"])
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, next(outs), ""))
    with pytest.raises(manga.BudgetExhausted):
        manga.chapter_in_subprocess(store, "lorem", {"index": 4}, ["gemini/iyi"])
    with pytest.raises(RuntimeError, match="yanıt veremedi"):
        manga.chapter_in_subprocess(store, "lorem", {"index": 4}, ["gemini/iyi"])


def test_ocr_runs_on_a_scaled_down_copy_of_huge_pages():
    np = pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    from novel_epub import manga_clean

    seen = {}

    def engine(img, use_cls=False):
        seen["shape"] = img.shape
        return [[[[90, 45], [180, 45], [180, 90], [90, 90]], "LOREM", 0.95]], None

    lines = manga_clean.ocr_lines(np.zeros((3600, 2400, 3), np.uint8), engine)
    assert max(seen["shape"][:2]) == 1800
    assert (lines[0]["x0"], lines[0]["y1"]) == (180, 180)  # özgün boya geri ölçeklendi
