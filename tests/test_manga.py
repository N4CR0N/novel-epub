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


def test_translate_chapter_keeps_boxes_glossary_and_skips_bad_models(tmp_path, monkeypatch):
    store = manga.MangaStore(tmp_path)
    store.save_meta("lorem", {"id": MID, "title": "Lorem", "chapters": []})
    monkeypatch.setattr(manga, "_get", lambda url, *a, **k: b"\xff\xd8\xff" + b"0" * 10)
    calls = []

    class Quota(Exception):
        status_code = 429

    def complete(model, messages, **kw):
        calls.append(model)
        if model == "gemini/bitti":
            raise Quota("quota exhausted")
        n = sum(1 for p in messages[0]["content"] if p["type"] == "image")
        return _reply({"pages": [{"page": i + 1, "items": [{"box": [100, 100, 200, 300], "text": "Lorem",
                                                            "tr": f"Türkçe {i}", "kind": "balon"},
                                                           {"box": [5, 5, 1, 1], "text": "x", "tr": "bozuk"}]}
                                 for i in range(n)],
                       "terms": [{"src": "Ipsum", "tr": "İpsum"}]})

    links = {"files": [f"{i}.jpg" for i in range(6)], "saver": [f"https://ornek.test/s/{i}.jpg" for i in range(6)],
             "full": []}
    data = manga.translate_chapter(store, "lorem", {"index": 1, "number": "1", "id": "ch-1"},
                                   ["gemini/bitti", "gemini/iyi"], complete=complete, fetch=lambda cid: links,
                                   log=lambda *a: None)
    assert [p["file"] for p in data["pages"]] == links["files"]
    assert all(len(p["bubbles"]) == 1 and p["bubbles"][0]["box"] == [100, 100, 200, 300] for p in data["pages"])
    assert data["model"] == "gemini/iyi" and store.translated("lorem") == {1}
    assert store.glossary("lorem") == {"Ipsum": "İpsum"}
    assert calls.count("gemini/bitti") == 2  # kota: her pakette tek deneme, beklemeden sıradakine


@pytest.fixture()
def client(tmp_path):
    lib = tmp_path / "kutuphane"
    lib.mkdir()
    store = manga.MangaStore(tmp_path / "kutuphane-manga")
    chapters = [{"index": i, "number": str(i), "id": f"ch-{i}", "title": ""} for i in range(1, 4)]
    store.save_meta("lorem-manga", {"id": MID, "title": "Lorem Manga", "authors": ["Ipsum"], "status": "ongoing",
                                    "genres": ["Action"], "description": "Lorem ipsum.", "chapters": chapters})
    for i in (1, 2):
        store.save("lorem-manga", {"index": i, "number": str(i), "chapter_id": f"ch-{i}", "title": "",
                                   "pages": [{"file": "a.jpg", "bubbles": [{"box": [100, 200, 150, 400],
                                                                             "text": "Lorem", "tr": "Merhaba",
                                                                             "kind": "balon"}]}]})
    site.Users(tmp_path / "veri" / "kullanicilar.json").add("okur", "gizli-sifre")
    pages = lambda cid: {"files": ["a.jpg"], "full": [f"https://uploads.mangadex.org/data/{cid}/a.jpg"]}
    app = site.create_app(lib, tmp_path / "veri", manga_pages=pages)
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
    assert "/manga/lorem-manga/2" in html  # sonraki çevrilmiş bölüm
    assert client.get("/manga/lorem-manga/3").status_code == 404  # çevrilmemiş
    assert client.get("/manga/yok").status_code == 404
    assert client.post("/api/manga-ilerleme", json={"manga": "lorem-manga", "bolum": 2}).status_code == 200
    assert client.post("/api/manga-ilerleme", json={"manga": "yok", "bolum": 2}).status_code == 400
    assert "/manga/lorem-manga/2" in client.get("/manga").get_data(as_text=True)  # kaldığın yer
    assert client.get("/manga-kapak/lorem-manga").mimetype == "image/svg+xml"
