"""Türkçe dil bilgisi başvurusu, kalıp ipuçları, kelimesi kelimesine çeviri denetimi ve bitişik bağlaç denetimi."""
from novel_epub import quality, turkish, translator
from novel_epub.models import Chapter


def test_phrase_hints_pick_only_idioms_in_source():
    src = ('"Hmph! You are courting death!" He cupped his fists. His scalp went numb, and the next moment he '
           "couldn't help but laugh.")
    hints = turkish.phrase_hints(src)
    joined = " ".join(hints)
    assert "Canına mı susadın" in joined and "Hıh" in joined and "tüyleri diken diken" in joined
    assert "selam verdi" in joined and "hemen ardından" in joined and "kendini" in joined
    assert "kuğu" not in joined  # kaynakta olmayan kalıp gelmez
    assert turkish.phrase_hints("He walked home.") == []
    assert len(turkish.phrase_hints(src, limit=2)) == 2


def test_turkish_grammar_reaches_turkish_prompts_only():
    tr = translator.Translator({"gemini": "x"}, "gemini-x", "tr")
    system = tr._config({"type": "object"})["system"]
    assert "D3." in system and "26. \"phrase_hints\"" in system and "T13." not in system
    edit = tr._config({"type": "object"}, translator.POLISH_PROMPT)["system"]
    assert "phrase_hints" in edit and "D3." not in edit and "Dil bilgisi:" in edit
    assert tr.hints("You are courting death") == {"phrase_hints": [turkish.phrase_hints("courting death")[0]]}
    de = translator.Translator({"gemini": "x"}, "gemini-x", "de")
    assert "D3." not in de._config({"type": "object"})["system"]
    assert "Canına" not in de.hints("courting death")["phrase_hints"][0]  # Türkçe karşılık değil, anlam açıklaması


def test_phrase_hints_go_into_translation_payload():
    tr = translator.Translator({"gemini": "x"}, "gemini-x", "tr")
    sent = []

    def fake_call(payload, *a, **k):
        sent.append(payload)
        return {"paragraphs": ["Canına mı susadın?"], "title": "Bölüm 1", "new_terms": []}

    tr._call = fake_call
    tr.translate_chapter(Chapter(1, "Chapter 1", "u", ["You are courting death!"]), {}, [])
    assert "phrase_hints" in sent[0] and "Canına" in sent[0]["phrase_hints"][0]


def test_calques_are_flagged_for_review():
    assert quality.calques("Bir sonraki anda kılıç indi.")
    assert quality.calques("Yüzü çirkinleşti ve kafa derisi uyuştu.")[1].startswith("'kafa derisi")
    assert quality.calques("Hemen ardından kılıç indi.") == []
    src = Chapter(1, "Chapter 1", "u", ["The next moment, the sword fell."])
    out = Chapter(1, "Bölüm 1", "u", ["Bir sonraki an kılıç indi."])
    found, _ = quality.paragraph_issues(src, out, "tr", {}, set())
    assert any("kelimesi kelimesine" in x for x in found[0][1])


class _FakeMorph:
    """Zeyrek yerine: listedeki kelimeleri çözümler."""
    known = {"yorulmuş", "oğluna", "geldin", "evdeki", "kitapta", "geldiğinde", "koşup"}

    class P:
        def __init__(self, pos):
            self.pos = pos

    def analyze(self, w):
        return [[self.P("Noun" if w in self.known else "Unk")]]


def test_joined_particles_with_morphology(monkeypatch):
    from novel_epub import spelling

    monkeypatch.setattr(spelling, "_MORPH", _FakeMorph())
    sp = spelling.Speller("tr")
    assert sp.ok
    got = sp.joined_particles({"yorulmuşki", "oğlunada", "geldinmi", "evdeki", "kitapta", "xyzde"})
    assert got == {"yorulmuşki": "yorulmuş ki", "oğlunada": "oğluna da", "geldinmi": "geldin mi"}
    # zeyrek'in tanıdığı çekimli biçim yazım hatası adayı sayılmaz
    sp.hunspell = False
    assert sp.misspelled({"geldiğinde", "koçup"}) == {"koçup"}
    import collections

    tf = spelling.TypoFinder(collections.Counter({"koşup": 40}), sp)
    assert tf.suspects("koçup gitti") == {"koçup": "koşup"} and tf.particles("Demek yorulmuşki.") == {
        "yorulmuşki": "yorulmuş ki"}


def test_no_morphology_means_no_particle_check(monkeypatch):
    from novel_epub import spelling

    monkeypatch.setattr(spelling, "_MORPH", False)
    assert spelling.Speller("tr").joined_particles({"yorulmuşki"}) == {}


def test_professional_practices_in_prompts():
    tr = translator.Translator({"gemini": "x"}, "gemini-x", "tr")
    tr.self_edit = True
    system = tr._config({"type": "object"})["system"]
    assert "22." in system and "24." in system and "sesli okuyormuş gibi" in system and "{target}" not in system
    assert "D19." in system
    edit = tr._config({"type": "object"}, translator.EDIT_PROMPT)["system"]
    assert "13. Çalışma sırası" in edit
    hints = " ".join(turkish.phrase_hints("A figure appeared. The expert broke the seal. Heavens! You trash!"))
    assert "silüet" in hints and "mühür" in hints and "gökler" in hints and "işe yaramaz" in hints
    assert "işe yaramaz" not in " ".join(turkish.phrase_hints("Don't waste time."))


def test_other_languages_get_guide_and_meaning_hints():
    from novel_epub import styleguide

    assert set(styleguide.LANG_GUIDE) == set(translator.LANG_RULES)
    de = translator.Translator({"gemini": "x"}, "gemini-x", "de")
    system = de._config({"type": "object"})["system"]
    assert "eventuell" in system and "26. " in system and "D3." not in system
    polish = de._config({"type": "object"}, translator.POLISH_PROMPT)["system"]
    assert "phrase_hints" in polish and "eventuell" in polish
    h = de.hints("You are courting death! He cupped his fists. A figure appeared.")["phrase_hints"]
    assert any("death wish" in x for x in h) and any("salute" in x for x in h) and any("silhouette" in x for x in h)
    assert de.hints("He walked home.") == {}


def test_broken_question_mark_in_other_languages():
    src = Chapter(1, "Chapter 1", "u", ["The other ? disappeared."])
    for lang, text in (("de", "Das andere ? verschwand."), ("ru", "Другая ? исчезла.")):
        out = Chapter(1, "Kapitel 1", "u", [text])
        found, _ = quality.paragraph_issues(src, out, lang, {}, set())
        assert any("'?'" in x for x in found[0][1]), lang
    ok = Chapter(1, "Chapitre 1", "u", ["Tu viens ? demanda-t-il."])
    found, _ = quality.paragraph_issues(Chapter(1, "Chapter 1", "u", ["Coming? he asked."]), ok, "fr", {}, set())
    assert not any("'?'" in x for f in found for x in f[1])


def test_typo_check_skips_words_found_in_source():
    class Typos:
        speller = object()

        def suspects(self, text):
            return {"zhi": "hiç", "mühri": "mühür"}

    src = Chapter(1, "Chapter 1", "u", ["Zhi took the seal."])
    out = Chapter(1, "Bölüm 1", "u", ["Zhi mühri aldı."])
    found, _ = quality.paragraph_issues(src, out, "tr", {}, set(), typos=Typos())
    issue = next(x for x in found[0][1] if x.startswith("yazım hatası"))
    assert "mühri" in issue and "zhi" not in issue
