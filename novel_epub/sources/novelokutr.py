from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..models import Chapter, ChapterRef, Novel
from .base import Source

AJAX = {"X-Requested-With": "XMLHttpRequest"}


class NovelOkuTR(Source):
    """novelokutr.net (WordPress + Madara teması; hazır Türkçe hayran çevirileri).
    Bölüm listesi kitap sayfasında değil: `POST <kitap>/ajax/chapters/` uç noktası bütün listeyi (yeniden eskiye,
    cilt gruplarıyla) verir; numaraya göre sıralanır. Metin `.reading-content .text-left` içinde."""

    name = "novelokutr"
    domains = ("novelokutr.net",)
    min_delay = 1.0
    lang = "tr"

    @staticmethod
    def novel_url(url: str) -> str:
        m = re.match(r"(https?://[^/]+/novel/[^/?#]+)", url)
        return (m.group(1) if m else url.split("?")[0].rstrip("/")) + "/"

    @staticmethod
    def summary(soup: BeautifulSoup) -> dict[str, str]:
        """Künye satırları: {"Yazar": ..., "Diğer Adları": ..., "Kategoriler": ..., "Durumu": ...}."""
        out = {}
        for item in soup.select(".post-content_item"):
            h = item.select_one(".summary-heading")
            v = item.select_one(".summary-content")
            if h and v:
                out[h.get_text(" ", strip=True)] = " ".join(v.get_text(" ", strip=True).split())
        return out

    @staticmethod
    def number(text: str, url: str) -> float | None:
        m = re.search(r"(\d+(?:\.\d+)?)", text or "") or re.search(r"/(?:bolum-)?(\d+)/?$", url)
        return float(m.group(1)) if m else None

    def novel(self, url: str) -> Novel:
        url = self.novel_url(url)
        soup = self.f.soup(url)
        info = self.info = self.summary(soup)
        h1 = soup.select_one(".post-title h1") or soup.find("h1")
        for badge in (h1.select("span") if h1 else []):
            badge.decompose()
        title = h1.get_text(" ", strip=True) if h1 else self.meta(soup, "og:title")
        img = soup.select_one(".summary_image img")
        cover = ""
        if img:
            cover = img.get("data-src") or img.get("data-lazy-src") or img.get("src") or ""
        desc_el = soup.select_one(".summary__content") or soup.select_one(".manga-excerpt")
        desc = "\n".join(p.get_text(" ", strip=True) for p in desc_el.find_all("p")) if desc_el else ""
        if desc_el and not desc:
            desc = desc_el.get_text(" ", strip=True)
        lst = self.f.soup(url + "ajax/chapters/", headers=AJAX, referer=url, data=b"")
        seen, rows = set(), []
        for a in lst.select("li.wp-manga-chapter a[href]"):
            href = urljoin(url, a["href"])
            if href in seen:
                continue
            seen.add(href)
            text = " ".join(a.get_text(" ", strip=True).split())
            rows.append((self.number(text, href), text, href))
        # Liste yeniden eskiye ve cilt cilt gelir: numarası olanlar numaraya göre, olmayanlar sona (geliş sırası ters).
        rows.reverse()
        rows.sort(key=lambda r: (r[0] is None, r[0] or 0))
        chapters = [ChapterRef(i, t or f"Bölüm {i}", u) for i, (_, t, u) in enumerate(rows, 1)]
        return Novel(url=url, title=title or "", source=self.name, author=info.get("Yazar", ""),
                     description=desc, cover_url=cover, genres=info.get("Kategoriler", ""), chapters=chapters)

    def chapter(self, ref: ChapterRef) -> Chapter:
        soup = self.f.soup(ref.url)
        content = soup.select_one(".reading-content .text-left") or soup.select_one(".reading-content")
        head = soup.select_one("#chapter-heading")
        title = " ".join(head.get_text(" ", strip=True).split()) if head else ref.title
        if re.fullmatch(r"\d+(\.\d+)?", title or ""):
            title = f"Bölüm {title}"
        return self.build_chapter(ref, content, title=title)
