"""Türkçe dışındaki 17 hedef dil için çeviri kılavuzu ve kalıp ipuçları.

Türkçe için yapılanların (`turkish.GRAMMAR`, kalıp ipuçları, çeviri kokusu kuralları) diğer dillere uyarlaması:
- `LANG_GUIDE`: her dilde İngilizceden (ve Çince/Korece web romanlarının İngilizce çevirilerinden) yapılan çeviride en sık
  görülen çeviri kokusu ve yanlış dostlar, anlatım/diyalog dili, ünlemler. Modelin en iyi anladığı dil olduğu için
  İngilizce yazıldı; `translator.LANG_RULES`'taki dile özgü noktalama/zaman kurallarının yanına eklenir.
- `IDIOMS_EN`: web novel kalıplarının ve çok anlamlı kelimelerin anlamı (İngilizce açıklama). Hedef dil Türkçe değilse
  "phrase_hints" alanına bunlar gider; model karşılığı hedef dilde kendisi kurar (yalnız pakette geçenler).
"""
from __future__ import annotations

import re

_COMMON = ("Avoid translationese: do not copy English word order, possessive pronouns on body parts, chains of passives, "
           "or one-to-one word choices; pick the sense the context needs, not the first dictionary meaning. ")

LANG_GUIDE: dict[str, str] = {
    "en": ("If the source is a machine-like or Chinese-flavoured English draft, rewrite it into natural, idiomatic "
           "English prose: fix tense shifts, articles, run-on sentences and repeated 'this/that'. Keep cultivation "
           "terms consistent. Interjections: Hmph, Tsk, Hm. Numbers under 100 in words in narration."),
    "de": (_COMMON + "False friends: eventually = schließlich (not eventuell), actually = eigentlich/tatsächlich (not "
           "aktuell), realize = merken/begreifen (not realisieren), become = werden (not bekommen), sensible = "
           "vernünftig. 'Makes sense' = ergibt Sinn. Prefer active voice and verbal style over noun chains; comma before "
           "every subordinate clause; numbers up to twelve in words. Interjections: Hmph → Pah/Hmpf, Tsk → Tss. Insults "
           "and slang keep their strength (Mistkerl, Bengel)."),
    "fr": (_COMMON + "Faux amis: eventually = finalement (pas éventuellement), actually = en fait (pas actuellement), "
           "realize = se rendre compte, sensible = raisonnable, to ignore = ne pas tenir compte. Prefer 'on' or a "
           "pronominal verb to an English-style passive; vary 'dit-il' with incises (répliqua-t-il, souffla-t-elle). "
           "Do not translate 'his hand' as 'sa main' when 'la main' is natural. Interjections: Hmph → Hmpf/Peuh, Tsk → Tss."),
    "es": (_COMMON + "Falsos amigos: actually = en realidad (no actualmente), eventually = al final (no eventualmente), "
           "realize = darse cuenta (no realizar), embarrassed = avergonzado, sensible = sensato. Body parts with the "
           "article (levantó la mano). Avoid 'fue + participio' passives (use pasiva refleja or active), avoid the "
           "gerundio de posterioridad and stacked possessives. Interjections: Hmph → Hmf/Bah, Tsk → Tsk/Bah."),
    "it": (_COMMON + "Falsi amici: actually = in realtà (non attualmente), eventually = alla fine (non eventualmente), "
           "realize = rendersi conto (non realizzare), sensible = sensato. Body parts with the article (alzò la mano). "
           "Prefer the si passivante or active voice to 'venne/fu + participio' chains. Interjections: Hmph → Hmpf/Bah, "
           "Tsk → Tsk."),
    "pt": (_COMMON + "Use Brazilian Portuguese consistently. Falsos amigos: actually = na verdade (não atualmente), "
           "eventually = finalmente (não eventualmente), realize = perceber (não realizar), pretend = fingir (não "
           "pretender), push = empurrar. Body parts with the article (ergueu a mão). Avoid 'foi + particípio' chains "
           "and possessive overuse. Interjections: Hmph → Hunf/Hmpf, Tsk → Tsc."),
    "nl": (_COMMON + "Valse vrienden: eventually = uiteindelijk (niet eventueel), actually = eigenlijk (niet actueel), "
           "realize = beseffen (niet realiseren), sensible = verstandig. Respect V2 order and verb-final subclauses; "
           "avoid English-style passive chains. Interjections: Hmph → Pff/Hmpf, Tsk → Tss."),
    "pl": (_COMMON + "Fałszywi przyjaciele: actually = właściwie/w rzeczywistości (nie aktualnie), eventually = w końcu "
           "(nie ewentualnie), sympathetic = współczujący. Choose verb aspect deliberately (perfective for completed "
           "actions in narration); drop possessive pronouns where Polish omits them (podniósł rękę); prefer 'swój' "
           "for the subject's own things; avoid 'został + imiesłów' chains. Interjections: Hmph → Phi/Hmpf, Tsk → Tsk."),
    "ru": (_COMMON + "Ложные друзья: actually = на самом деле (не актуально), eventually = в конце концов (не "
           "эвентуально), realize = понять/осознать (не реализовать), sympathetic = сочувствующий. Drop его/её/свой "
           "where Russian omits them (поднял руку); avoid 'был + краткое причастие' chains and 'являться'; choose aspect "
           "carefully; vary 'сказал' (бросил, буркнул, усмехнулся). Interjections: Hmph → Хм/Хмф, Tsk → Тц."),
    "uk": (_COMMON + "Write standard Ukrainian, not Russian calques or surzhyk (avoid являтися, приймати участь → брати "
           "участь, на протязі → протягом). Drop possessives where Ukrainian omits them; avoid passive chains; vowel/"
           "consonant alternation у/в, і/й for euphony. Interjections: Hmph → Хм/Пхе, Tsk → Ц-ц."),
    "az": (_COMMON + "Write Azerbaijani, not Turkey Turkish: use ə, x, q and Azerbaijani vocabulary and suffixes "
           "(gəldi, deyir, çünki, həmçinin, çox, deyil, etmək), never Turkey-Turkish forms (yapmak, çok, değil, şimdi → indi). Narration in "
           "-dı/-di past tense, verb at the end, no '-maktadır'-style bureaucratic forms."),
    "ar": (_COMMON + "Use natural Modern Standard Arabic word order (verb-first in narration where natural); avoid "
           "calques like 'قام بـ' + verbal noun, overused 'كان', and 'من قبل' passives; vary connectors (فـ، ثم، بينما) "
           "instead of chaining 'و'. Keep one consistent transliteration per name."),
    "fa": (_COMMON + "Avoid 'توسط' passive calques and overused 'یک'; prefer active voice; avoid heavy Arabic loanwords "
           "where common Persian words exist; keep the half-space (نیم‌فاصله). Dialogue may be slightly colloquial if "
           "the character is, narration stays standard."),
    "id": (_COMMON + "Avoid overusing 'adalah', '-nya' and 'oleh'; the di- passive is natural Indonesian but do not copy "
           "English 'by' phrases; no plural reduplication after numbers (tiga orang, not tiga orang-orang). Dialogue "
           "may use informal forms (gue/lo only if the character is street-slangy). Interjections: Hmph → Hmph/Cih, "
           "Tsk → Ck."),
    "ja": (_COMMON + "Drop subjects and pronouns where Japanese omits them (avoid 彼/彼女 in every sentence); avoid "
           "〜によって passives and 〜される chains copied from English; give each character a consistent first-person "
           "pronoun and speech style (俺/僕/私/わし, sentence endings); use natural Japanese onomatopoeia (ドン, ゴゴゴ) "
           "and interjections (ふん, ちっ)."),
    "zh": (_COMMON + "Avoid 被 passives and long 的-chains copied from English; drop 他/她 where Chinese omits them; "
           "use idiomatic four-character expressions where they fit the scene; restore the standard Chinese form of "
           "cultivation terms (金丹, 元婴, 神识) when the English is a translation of them. Interjections: Hmph → 哼, "
           "Tsk → 啧."),
    "ko": (_COMMON + "Drop subjects and avoid 그/그녀 in every sentence; avoid '~에 의해' and double passives "
           "(되어지다); keep each character's speech level (반말/존댓말) consistent; use natural Korean onomatopoeia and "
           "interjections (흥, 쯧)."),
}

# (kaynakta aranacak kalıp, anlam açıklaması) — hedef dil Türkçe değilse "phrase_hints"e gider.
IDIOMS_EN: list[tuple[str, str]] = [
    (r"\b(court(s|ed|ing)?|seek(s|ing)?|ask(s|ing)? for) death\b", "courting death = provoking someone far stronger, a threat like 'You have a death wish?' — not literally looking for death"),
    (r"\btoad\b.{0,40}\bswan\b", "a toad lusting after swan meat = a lowly person aiming far above their station (render with a natural idiom or plainly)"),
    (r"\bheight of (the )?heavens? and (the )?(depth|thickness) of (the )?earth\b", "not knowing the height of heaven and depth of earth = being arrogant and not knowing one's place"),
    (r"\beyes? (are |is |were |was )?(grown |placed )?(on|above|atop) (the top of )?(his|her|their) heads?\b", "eyes above one's head = arrogant, looking down on everyone"),
    (r"\bface[- ]slap(ping)?\b|\bslap(ped|ping)? (\w+ )?in the face\b", "face-slapping (figurative) = humiliating someone who looked down on you; not a physical slap unless the scene says so"),
    (r"\b(lose|lost|losing|save|saved|saving|give|gave|giving) (some )?face\b", "lose/save/give face = lose/protect/show prestige or respect; use the target language's natural expression"),
    (r"\bcup(ped|s|ping)? (his|her|their|one'?s)? ?(fists?|hands)\b|\bfist[- ]and[- ]palm salute\b", "cupped his fists = a martial salute: one fist pressed into the other palm, raised in greeting"),
    (r"\bkowtow(ed|ing|s)?\b", "kowtow = kneeling and touching the forehead to the ground"),
    (r"\b(incense stick|stick of incense)('s)?\b", "an incense stick's time = roughly half an hour"),
    (r"\bcup of tea'?s? time\b", "a cup of tea's time = a few minutes"),
    (r"\bscalp(s)? (went |turned |grew )?numb\b", "his scalp went numb = his hair stood on end in fear"),
    (r"\bpupils? (shrank|contracted|constricted)\b", "his pupils shrank = sudden shock or fear"),
    (r"\bsucked in a (sharp |cold )?breath\b|\bcold air\b", "sucked in a cold breath = gasped in shock"),
    (r"\bspat out (a mouthful of )?(spiritual energy|qi|mist|breath|light)\b", "spat out a mouthful of qi/mist = breathed out or blew a stream of qi from the mouth; energy is not 'spat'"),
    (r"\bfrog (at|in) the bottom of (a|the) well\b", "a frog at the bottom of a well = a narrow-minded person who thinks their small world is everything"),
    (r"\b(is|are|was|were) (just|merely|only) (an? )?ants?\b", "just an ant = insignificant, easily crushed (a common contemptuous metaphor)"),
    (r"\b(this|the) (young master|lord|king|emperor|venerable|seat)\b(?= (will|is|has|shall|won'?t|wants?|am|was))", "'this young master/king will…' = the speaker refers to himself in the third person out of arrogance; keep it consistent"),
    (r"\bjunior (brother|sister)\b|\bsenior (brother|sister)\b", "senior/junior brother/sister = fellow disciples of the same sect by seniority, not blood relatives"),
    (r"\b(daoist|fellow daoist)\b", "fellow Daoist = polite address between cultivators of similar standing"),
    (r"\b(old|young) (fox|monster|freak)\b", "old monster = an extremely old, extremely powerful cultivator (respectful fear, not a beast)"),
    (r"\bdragon (in|among) (men|humans)\b", "a dragon among men = an outstanding person"),
    (r"\bthe next moment\b", "the next moment = immediately after (avoid a literal 'next moment' if unnatural)"),
    (r"\bcouldn'?t help but\b|\bcould not help but\b", "couldn't help but X = involuntarily X; never translate 'help' literally"),
    (r"\b(an? |the |powerful |peak |top )?experts?\b", "expert (in cultivation novels) = a powerful fighter/cultivator, not a specialist"),
    (r"\b(a|the) (blurry |dark |black )?figure\b|\bfigures? (appeared|emerged|flashed)\b", "figure = a person's silhouette, not a statue or number"),
    (r"\bbroke the seal\b|\b(seal|seals|sealing) (formation|technique|array)\b", "seal = a magical seal or sealing (not the animal)"),
    (r"\bfortuitous encounters?\b", "fortuitous encounter = a lucky, destiny-given opportunity (treasure, inheritance, insight)"),
    (r"\b(cultivation |higher |next )realms?\b", "realm (cultivation) = stage/level of cultivation, not a kingdom"),
    (r"\b(divine|spiritual|godly|immortal) senses?\b", "divine/spiritual sense = a cultivator's mental perception that scans the surroundings"),
    (r"\beveryone present\b", "everyone present = everyone who was there"),
    (r"\bpowerhouses?\b", "powerhouse = a very strong person, not a building or engine"),
    (r"\b(you|this|a|little|useless) (trash|waste|cripple)\b", "trash/waste/cripple = an insult for someone talentless at cultivation"),
    (r"\b(sword|killing|slaughter) intent\b", "sword/killing intent = an aura of will or murderous intent that others can feel"),
]

_EN_RX = [(re.compile(p, re.I), t) for p, t in IDIOMS_EN]


def phrase_hints_en(text: str, limit: int = 24) -> list[str]:
    """Kaynakta geçen kalıpların anlam açıklamaları (Türkçe dışındaki hedef diller için)."""
    if not text:
        return []
    found = sorted((m.start(), t) for rx, t in _EN_RX if (m := rx.search(text)))
    out: list[str] = []
    for _, t in found:
        if t not in out:
            out.append(t)
    return out[:limit]
