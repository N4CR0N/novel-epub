"""Çeviride yazım hatası adayları (Türkçe): hunspell'in tanımadığı ve kitabın çevirisinde sık geçen bir kelimeye bir harf
uzaklıktaki nadir kelimeler ("koçup" → koşup, "çezti" → çekti, "reisiinin" → reisinin). Hunspell'in Türkçe sözlüğü
çekimli biçimlerin bir kısmını tanımadığından tek başına yetmez; kitabın kendi kelime sıklığıyla birlikte aday çıkarılır,
düzeltmeye model karar verir. hunspell + tr_TR sözlüğü yoksa (masaüstü uygulaması) hiçbir şey yapmaz."""

from __future__ import annotations

import collections
import re
import shutil
import subprocess
from pathlib import Path

WORD = re.compile(r"(?<![\w'’])[a-zçğıöşüâîûáéíóúñãõàèìòùäëïêôœß]{3,}(?![\w'’])")
_DICT_DIRS = ("/usr/share/hunspell", "/usr/share/myspell", "/usr/share/myspell/dicts")


def _find_dict(code: str) -> str | None:
    return next((f"{d}/{code}" for d in _DICT_DIRS if Path(f"{d}/{code}.dic").exists()), None)


# Zayıf modeller çeviriye başka dillerden kelime karıştırabiliyor ("plakayı erit comenzar etmişti")
FOREIGN_DICTS = ("es_ES", "pt_BR", "fr_FR", "it_IT", "de_DE")
_NON_TR_LETTERS = re.compile(r"[áéíóúñãõàèìòùäëïêôœß]")


class Speller:
    def __init__(self, lang: str = "tr"):
        code = {"tr": "tr_TR"}.get(lang)
        self.dict = _find_dict(code) if code else None
        self.ok = bool(self.dict and shutil.which("hunspell"))
        self.foreign = [d for d in (_find_dict(c) for c in FOREIGN_DICTS) if d] if self.ok else []
        self._known: dict[str, dict[str, bool]] = {}

    def _check(self, dic: str, words) -> set[str]:
        known = self._known.setdefault(dic, {})
        todo = sorted({w for w in words if w not in known})
        if todo:
            try:
                out = subprocess.run(["hunspell", "-d", dic, "-l"], input="\n".join(todo), capture_output=True,
                                     text=True, timeout=120).stdout.split()
            except (OSError, subprocess.SubprocessError):
                return set()
            bad = set(out)
            for w in todo:
                known[w] = w not in bad
        return {w for w in words if known.get(w) is False}

    def misspelled(self, words) -> set[str]:
        """Sözlüğün tanımadığı kelimeler (sonuçlar önbellekte)."""
        return self._check(self.dict, words) if self.ok else set()

    def foreign_words(self, words) -> set[str]:
        """Türkçe sözlükte olmayıp İspanyolca/Portekizce/Fransızca/İtalyanca/Almanca sözlükte olan ya da bu dillerin
        harflerini (á, ñ, ã, ê…) taşıyan kelimeler."""
        if not self.ok:
            return set()
        nottr = self.misspelled(words)
        out = {w for w in nottr if _NON_TR_LETTERS.search(w)}
        rest = nottr - out
        for dic in self.foreign:
            if not rest:
                break
            ok = rest - self._check(dic, rest)
            out |= ok
            rest -= ok
        return out


def word_counts(paragraph_lists) -> collections.Counter:
    c: collections.Counter = collections.Counter()
    for paras in paragraph_lists:
        for p in paras:
            c.update(WORD.findall(p))
    return c


def _neighbours(index: dict, w: str) -> set[str]:
    near = set(index.get(w, ()))
    for i in range(len(w)):
        near |= index.get(w[:i] + w[i + 1:], set())
    near.discard(w)
    return near


class TypoFinder:
    """Kitap çapında sıklık tablosuyla yazım hatası adayı bulur: kelime kitapta en çok `rare` kez geçer, sözlükte yok ve
    bir harf ekleme/silme/değiştirmeyle kitapta en az `common` kez geçen bir kelimeye dönüşür."""

    def __init__(self, counts: collections.Counter, speller: Speller | None = None, rare: int = 3, common: int = 20):
        self.counts, self.rare = counts, rare
        self.speller = speller or Speller()
        self._index: dict[str, set[str]] = collections.defaultdict(set)
        for w, c in counts.items():
            if c >= common:
                self._index[w].add(w)
                for i in range(len(w)):
                    self._index[w[:i] + w[i + 1:]].add(w)

    @property
    def ok(self) -> bool:
        return self.speller.ok

    def foreign(self, text: str, source: str = "") -> list[str]:
        """Çeviriye karışmış başka dilden kelimeler (kitapta nadir, kaynakta geçmiyor, 5+ harf)."""
        src = source.lower()
        words = {w for w in WORD.findall(text) if len(w) >= 5 and self.counts.get(w, 0) <= self.rare and w not in src}
        return sorted(self.speller.foreign_words(words))[:6]

    def suspects(self, text: str) -> dict[str, str]:
        """{şüpheli kelime: büyük olasılıkla kastedilen kelime}."""
        words = {w for w in WORD.findall(text) if self.counts.get(w, 0) <= self.rare}
        out = {}
        for w in self.speller.misspelled(words):
            near = _neighbours(self._index, w)
            if near:
                out[w] = max(near, key=lambda x: self.counts[x])
        return out
