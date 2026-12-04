from novel_epub import typography as t
from novel_epub.cleaner import clean_output_paragraphs


def test_turkish_spelling_fixes_only_certain_errors():
    assert t.polish("Herşey yolunda, hiç bir şey olmadı.", "tr") == "Her şey yolunda, hiçbir şey olmadı."
    assert t.polish("Hiç bir araya gelmediler.", "tr") == "Hiç bir araya gelmediler."  # "hiç" + "bir araya"
    assert t.polish("Türkçe'de yazdı, İngilizce’den çevirdi.", "tr") == "Türkçede yazdı, İngilizceden çevirdi."
    assert t.polish("Meng Chuan'ın kılıcı.", "tr") == "Meng Chuan'ın kılıcı."  # kişi adının kesmesi kalır


def test_quotes_follow_target_language():
    assert t.polish('"Evet," dedi. "Hayır!"', "tr") == "“Evet,” dedi. “Hayır!”"
    assert t.polish('Er sagte: "Hallo." Und “ja”.', "de") == "Er sagte: „Hallo.“ Und „ja“."
    assert t.polish('Он сказал: "Привет".', "ru") == "Он сказал: «Привет»."
    assert t.polish('Il dit : "Bonjour !" Puis: quoi?', "fr") == "Il dit : « Bonjour ! » Puis : quoi ?"
    assert t.polish('"x"', None) == '"x"'


def test_output_cleanup_applies_typography_per_language():
    assert clean_output_paragraphs(['"Herşey" dedi.'], "tr") == ["“Her şey” dedi."]
    assert clean_output_paragraphs(['"Herşey" dedi.']) == ['"Herşey" dedi.']


def test_language_rules_reach_the_prompt():
    from novel_epub import translator

    tr = translator.Translator({"gemini": "x"}, "gemini-x", "de")
    cfg = tr._config({"type": "object"})
    assert "Präteritum" in cfg["system"]
    tr = translator.Translator({"gemini": "x"}, "gemini-x", "tr")
    assert "T10." in tr._config({"type": "object"})["system"]
