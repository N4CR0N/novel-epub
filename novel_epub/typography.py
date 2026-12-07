"""Çıktı dizgisi: dile göre tırnak işaretleri, Fransızcada noktalama öncesi ince boşluk ve Türkçede kesin yazım
düzeltmeleri. Model aynı kitapta bazen düz ("), bazen kıvrık (“ ”) tırnak kullanıyordu; EPUB'a ve sitede okuyucuya
giden metin tek biçime getirilir. Yalnız anlamı değiştirmeyen, kuralı kesin düzeltmeler yapılır."""

from __future__ import annotations

import re

# Dil → (açılış, kapanış) çift tırnak
QUOTES = {
    "tr": ("“", "”"), "en": ("“", "”"), "pt": ("“", "”"), "nl": ("“", "”"), "id": ("“", "”"),
    "zh": ("“", "”"), "ko": ("“", "”"),
    "de": ("„", "“"), "pl": ("„", "”"),
    "fr": ("« ", " »"), "es": ("«", "»"), "it": ("«", "»"), "ru": ("«", "»"), "uk": ("«", "»"),
    "az": ("«", "»"), "ar": ("«", "»"), "fa": ("«", "»"),
    "ja": ("「", "」"),
}

_Q = '"“”„«»「」'
_OPENERS = " \t\n([{—–-/«„“‘'…"


def quotes(text: str, lang: str) -> str:
    """Çift tırnakları dilin biçimine çevirir. Açılış mı kapanış mı olduğu konumdan anlaşılır (önünde boşluk ya da
    açılış işareti varsa açılış), böylece hangi biçimde gelmiş olursa olsun (" “ ” „ « ») doğru eşlenir."""
    pair = QUOTES.get(lang)
    if not pair or not any(c in text for c in _Q):
        return text
    op, cl = pair
    out, depth = [], 0
    for i, ch in enumerate(text):
        if ch not in _Q:
            out.append(ch)
            continue
        if ch in "«„「":
            opening = True
        elif ch in "»」":
            opening = False
        else:
            prev = text[i - 1] if i else " "
            nxt = text[i + 1] if i + 1 < len(text) else " "
            if prev in _OPENERS and not nxt.isspace():
                opening = True
            elif nxt.isspace() or nxt in ".,;:!?)]}…—–" or i + 1 == len(text):
                opening = False
            else:
                opening = depth == 0
        depth = depth + 1 if opening else max(0, depth - 1)
        out.append(op if opening else cl)
    s = "".join(out)
    if lang == "fr":  # boşluk iki kez yazılmasın
        s = re.sub(r"«[  ]+", "« ", s)
        s = re.sub(r"[  ]+»", " »", s)
    return s


def french_spacing(text: str) -> str:
    """Fransız dizgisi: ; ! ? önünde ince bölünmez boşluk, : önünde bölünmez boşluk."""
    text = re.sub(r"(?<=\S)[   ]*([;!?])", " \\1", text)
    text = re.sub(r"(?<=[^\s\d])[   ]*(:)(?=\s|$)", " \\1", text)
    return re.sub(r" ([;!?])(?=[;!?])", r"\1", text)  # "?!" arası boşluk yok


# Türkçe: yazımı kesin olan, anlamı değiştirmeyen düzeltmeler (TDK). Büyük harfle başlayan biçim de düzeltilir.
_TR_FIX = [
    (r"herşey", "her şey"), (r"birşey", "bir şey"), (r"hiçkimse", "hiç kimse"), (r"bir kaç", "birkaç"),
    (r"her hangi", "herhangi"), (r"pekçok", "pek çok"), (r"şuan", "şu an"), (r"malesef", "maalesef"),
    (r"yanlız", "yalnız"), (r"yalnış", "yanlış"), (r"herkez", "herkes"), (r"orjinal", "orijinal"),
    (r"birdaha", "bir daha"), (r"hergün", "her gün"), (r"herzaman", "her zaman"), (r"birsürü", "bir sürü"),
    (r"birden bire", "birdenbire"), (r"herbiri", "her biri"), (r"herbir", "her bir"), (r"tabiki", "tabii ki"),
    (r"tabi ki", "tabii ki"), (r"hiçbirşey", "hiçbir şey"), (r"herşeyi", "her şeyi"), (r"birşeyi", "bir şeyi"),
    (r"demekki", "demek ki"), (r"kaldıki", "kaldı ki"), (r"yeterki", "yeter ki"), (r"bilmemki", "bilmem ki"),
    # "hiç bir araya/arada" doğru ("hiç" + "bir araya"); öteki "hiç bir" kullanımları "hiçbir"
    ("hiç bir(?! ara(?:ya|da)(?![\\wçğıöşü]))", "hiçbir"),
]


def _tr_rx(wrong: str) -> re.Pattern:
    first, rest = wrong[0], wrong[1:]
    body = rest if "(?" in rest else re.escape(rest)
    return re.compile(r"(?<![\wçğıöşüÇĞİÖŞÜ])([" + first + _upper_tr(first) + "])" + body + r"(?![\wçğıöşü])")


_TR_RX = None  # ilk kullanımda kurulur (_upper_tr aşağıda tanımlı)
# Dil adları yapım ekiyle kurulur, ekleri kesmeyle ayrılmaz (TDK): Türkçe'de → Türkçede
_LANG_APOS = re.compile(r"\b((?:Türk|İngiliz|Çin|Japon|Kore|Alman|Fransız|Rus|Arap|Fars|İspanyol|İtalyan|Latin)"
                        r"(?:ce|ca|çe|ça))['’]([a-zçğıöşü]+)")


def _upper_tr(c: str) -> str:
    return {"i": "İ", "ı": "I"}.get(c, c.upper())


def turkish_spelling(text: str) -> str:
    global _TR_RX
    if _TR_RX is None:
        _TR_RX = [(_tr_rx(a), b) for a, b in _TR_FIX]
    for rx, good in _TR_RX:
        text = rx.sub(lambda m, g=good: (_upper_tr(g[0]) if m.group(1).isupper() else g[0]) + g[1:], text)
    return _LANG_APOS.sub(r"\1\2", text)


def polish(text: str, lang: str | None) -> str:
    """EPUB'a ve okuyucuya giden paragrafın son dizgisi."""
    if not lang or not text:
        return text
    if lang == "tr":
        text = turkish_spelling(text)
    text = quotes(text, lang)
    if lang == "fr":
        text = french_spacing(text)
    return text
