# novel-epub — WebNovel Downloader & Translator (masaüstü uygulaması)

Kullanıcıyla Türkçe konuş. Sıcak, doğrudan, somut ol; kendi gerekçeli görüşünü söyle. Kullanıcı kod yazmaz:
istediği değişikliği sen yap, sına, commit'le, `main`'e push et; exe'yi GitHub Actions derler.

## Ne yapar
Web novel linki ya da dosya (EPUB/PDF/DOCX/TXT/MD/HTML) → bölümleri ayır/indir → denetle → (isteğe bağlı) kendi hafif istemcimizle
(`llm.py`; Gemini, OpenAI, Claude, DeepSeek, OpenRouter, Groq, xAI, Mistral, Ollama…) seçilen dile çevir (+ redaksiyon) → tek EPUB. Arayüz yerel Flask sunucusu; masaüstünde pywebview penceresinde açılır
(tarayıcı/konsol yok). Aynı Wi‑Fi'deki telefon arayüzü açıp **yalnız** hazır EPUB'ları görüp indirebilir.
Depo herkese açık (MIT lisansı): gizli bilgi, kişisel bilgi, sunucu adresi asla commit'lenmez (testlerde uydurma anahtar).

## Çalıştırma (geliştirici)
- `gelistir.bat` (Windows): .venv kurar, uygulamayı **kaynak koddan** pencerede açar. Kod değişince pencereyi kapat-aç.
- Elle: `python -m venv .venv && .venv\Scripts\pip install -r requirements.txt pywebview pytest`, sonra
  `.venv\Scripts\python uygulama.py` (pencere) ya da `python -m novel_epub` (tarayıcıda, 127.0.0.1:5000).
- Testler: `.venv\Scripts\python -m pytest -q` (ağsız; şu an 226 test; `tests/conftest.py` istemciye erişim anahtarını ekler). Her değişiklikte çalıştır, kırmızıyla push etme.
- Veri klasörü: exe/kaynak klasöründe `kutuphane/` varsa orası; yoksa `Belgeler\Novel EPUB` (eski sürüm) varsa o, yoksa
  `Belgeler\WebNovel Downloader & Translator` (`NOVEL_EPUB_HOME` ile değişir).
  İçinde: `kutuphane/<kaynak>-<kitap>/` (ham/, ceviri[-dil]/, ceviri_eski/, sozluk[-dil].json, hafiza[-dil].json,
  talimat[-dil].txt), `cikti/*.epub`, `ayarlar.json`, `uygulama.log`, `yuklenen/`, `telefon-gecmis/`.

## Yayın
`main`'e push → `.github/workflows/windows-uygulama.yml` (windows-latest): `requirements-ci.txt` (hash kilitli) → pytest → PyInstaller `uygulama.spec` (UPX yok: antivirüs yanlış alarmı)
(tek dosya, pencereli, simge `assets/icon.ico`; kullanılmayan paketler, UCRT ve x64 dışı WebView2Loader dışlanır) →
`--oz-test` (pencere açmadan arayüz/sunucu/kasa/erişim anahtarı + `llm` sahte yanıt denetimi) → boyut dökümü (PYZ paket paket) + SHA-256 sürüm notuna →
her main yayını ayrı sürüm: `VERSION` dosyası (ör. `1.2`) + sıradaki yama no → `v1.2.0` etiketi, İngilizce sürüm notu;
değişiklik listesi commit başlıklarından (yalnız .github/, CLAUDE.md, README'ye dokunan commit'ler hariç) → **commit
başlıklarını İngilizce ve kullanıcıya dönük yaz**; yalnız CI değişikliğinde `[skip ci]`; exe içine `novel_epub/_surum.py` yazılır (arayüzde adın altında görünür).
Yeni özellikte `VERSION`'ı artır (1.2 → v1.2.0), büyük değişiklikte 2.0. Push'tan sonra Actions sonucunu kontrol et;
kullanıcıya sürüm linkini ver (https://github.com/N4CR0N/novel-epub/releases/latest). Eski derlemeler
(silinen) `eski-surumler.yml` ile v0.1.0–v1.1.1 olarak yayımlandı (etiket commit'leri eski kaynak + main'in workflow'ları:
GitHub, Actions anahtarına workflow'u farklı commit'e etiket koydurmuyor; oturumdan etiket push'u ve sürüm
oluşturma/düzenleme kapalı — sürüm işleri yalnız Actions workflow'larıyla). Exe imzasız: kullanıcı "Özellikler → Engellemeyi kaldır" yapar.
Commit kimliği `N4CR0N <158514419+N4CR0N@users.noreply.github.com>`; commit'e imza/ortak yazar satırı eklenmez (kullanıcı geçmişi yeniden yazdı).
**Her başarısız Actions çalıştırması kullanıcıya mail atar** (istemiyor): bilerek başarısız derleme tetikleme,
workflow betiklerini önce yerelde dene, emin olmadığın şeyi dal + `workflow run` ile tek seferde doğrula. Öz-test
(`--oz-test`) pencerenin WinForms/WebView2 tarafını da yükler (WebView2Loader'ın 3 mimari kopyası da pakette kalmalı).
Action'lar commit SHA'sına sabit (yorumda sürüm), izinler iş başına. Yeni bir Python paketi eklersen `requirements.txt`'e, gerekiyorsa `uygulama.spec`'e ekle ve kilidi yenile: `(cat requirements.txt; printf 'pywebview\npyinstaller\npytest\n') > /tmp/ci.in && uv pip compile /tmp/ci.in --python-platform windows --python-version 3.12 --generate-hashes -o requirements-ci.txt` (CI `--require-hashes --no-deps` ile kurar). Android pip sürümleri `android/app/build.gradle.kts`'te sabit. Boyut önemli (107 MB → ~18 MB;
hedef ≤10 MB): ağır paket ekleme (LiteLLM, lxml, EbookLib, python-docx bu yüzden çıkarıldı). Dal push'ları Actions'ı
tetiklemez: `gh workflow run windows-uygulama.yml --ref <dal>` (sürüm yalnız main'den yayımlanır).

## Mimari (novel_epub/)
- `sources/` site eklentileri: `base.Source` (`novel(url)→Novel`, `chapter(ref)→Chapter`), `freewebnovel`
  (`?ajax=chapters`; libread.com aynı motor), `readwn` (fanmtl/readwn/wuxiabox; `/e/extend/fy.php?page=N`),
  `novelbuddy` (liste JS → 1. bölümden follow_next), `wattpad` (API v3 + `apiv2/?m=storytext`), `novelbin` (sınanmadı: bulut IP'sine 503), `novelfull` (novelfull.com, readnovelfull.com,
  allnovelfull.net/novgo.net, novelfull.net — 3 düzen), `royalroad` (CSS ile gizlenen korsanlık karşıtı satırlar
  atılır), `syosetu` (ncode.syosetu.com; içindekiler `?p=N` sayfalı, 前書き/後書き ve ruby atılır; R18 alt alanı yok),
  `kakuyomu` (`__NEXT_DATA__` Apollo durumu `tableOfContentsV2`), `generic` (içindekiler bağlantıları ya da "Sonraki" ile
  gezme). Kayıt: `sources/__init__.py` → `SOURCES`. `Source.min_delay` siteye özel en az bekleme (Japon siteleri 2 sn),
  `Source.strip_ruby` okunuşları atar. Çince ham: `piaotia` (GBK, içindekiler tek sayfa, metin H1 sonrası tablodan sonra
  `<br />` satırları — dilimlenir), `ixdzs` (bölümler /read/<id>/p<N>.html sıralı; en yüksek N'den liste). 69shuba bölüm
  sayfaları bot korumalı (eklenmedi); Korece korsanlar alan adı değiştiriyor/erişilemiyor, resmîler (Kakao/Naver/Munpia) ücretli.
- `fetcher.py` curl_cffi (Chrome taklidi; basit Cloudflare'i geçer), istek arası bekleme, yeniden deneme.
- `cleaner.py` paragraf çıkarma/temizlik (reklam, filigran, süslü Unicode filigran NFKC, "End of b1c13", tek "."),
  bölüm denetimi (kısa/boş/engel/kopya/eksik numara); `clean_output_paragraphs` EPUB öncesi çıktı temizliği.
- `files.py` dosya okuyucular; bölüm ayırma: EPUB spine/TOC, PDF yer imi → başlık → ~3000 kelimelik parça
  (satır birleştirme, sayfa no ve tekrarlanan üst/alt bilgi atılır), DOCX başlık stilleri.
- `providers.py` sağlayıcı kaydı: anahtar biçiminden tanıma (`guess`/`detect`, belirsizse liste uçları denenir),
  model listeleme (sohbet dışı modeller elenir), `rank` (sürüm×4 + sınıf puanı; sağlayıcı sırası korunur), `ENV_KEYS`.
- `llm.py` LiteLLM yerine kendi istemcimiz (curl_cffi): OpenAI uyumlu uçlar, Gemini `generateContent` (responseSchema,
  thinkingLevel), Anthropic messages; LiteLLM biçiminde yanıt (`choices[0].message`, `usage.completion_tokens`) ve hata
  sınıfları (`status_code`). Model adı `sağlayıcı/model`; öneksiz ad Gemini sayılır.
- `usage.py` kotalı/abonelikli sağlayıcıda harcama defteri (`kullanim.jsonl`, veri klasöründe; istek başına token + tahmini dolar, `PRICES` yoğun/yoğun-dışı saat) ve pencere sınırı (`NOVEL_EPUB_SPEND_LIMITS="commandcode:5h=3,7d=10"`): sınır aşılınca o sağlayıcının modelleri kota dolmuş gibi zincirden çıkar (402 → QuotaExhausted, saat başı yeniden bakılır); çalıştırma sonunda harcama özeti loglanır. Arayüzde ayarı yok (yalnız ortam değişkeni). Command Code (`commandcode/…`, OpenAI uyumlu `api.commandcode.ai/provider/v1`, anahtar `user_…`): paylaşılan bir GOAT aboneliği (5 sa $20 / hafta $50 / ay $100, başka işlerde de kullanıyor) — sunucuda paylaşımı küçük tut.
- `translator.py` `Translator` (eski ad `GeminiTranslator`), `llm.completion` (`self.complete` testte sahtelenir):
  JSON şema (desteklemeyen modelde şema talimata yazılır + json_object), `_classify` hata eşleme (auth→sağlayıcı
  zincirden çıkar, 404→model çıkar, günlük kota→1 saat sonra en iyiden yeniden dene, 402/insufficient_quota→kota); bölüm paketleme (kelime sayısından token tahmini,
  gerçek kullanımdan öğrenme, kesik yanıtta bütçe küçülür); model zinciri (günlük kota/404 → sıradaki model);
  geçici hatada en çok 60 sn bekleyip 10 deneme; hikâye hafızası (özet, karakter notları, **kalıcı sen/siz hitap
  tablosu**), sonraki bölümün ilk 3 paragrafı (`next_context`), redaksiyon (`edit_batch`, EDIT_PROMPT),
  türe göre hazır istem (`STYLE_PRESETS`: kultivasyon, sistem, romantik, gizem, bilimkurgu, fantastik, gundelik; `pick_style` kitabın türünden, ilk eşleşen; seçim `tur-istemi[-dil].txt`: boş = otomatik, `yok` = kapalı; Kitaplık → Çeviri talimatı; kitaba özel talimat bunun üstünde);
  İngilizce kalmış kelime tespiti; `untranslated_paragraphs` (kaynakla aynı / İngilizce durak kelimesi oranı / CJK
  kalmış paragraf) + `repair()` yalnız bozuk paragrafları yeniden çevirir; redaksiyon çeviriyi bozarsa taslak kalır. `LANGUAGES` 18 hedef dil; `TURKISH_RULES` yalnız Türkçede eklenir.
- `quality.py` kalite denetimi (her çevrilen paket + Kitaplık "Çeviriyi denetle ve düzelt" = `Options.audit`, CLI
  `--denetle`): kodla `normalize_title` ("Chapter N X" → "Bölüm N: X"; kaynakta yoksa "Cilt" yok) ve `fix_levels`
  ("Lv./Sv./Level N" → "Seviye N"); `align` (Gale–Church benzeri, uzunluk + sayı/ad çapası; 1–1, 2–1, 1–2, atlama)
  ile paragraf eşleme → `paragraph_issues`: atlanmış kaynak paragrafı (`missing`, ardına eklenir), kaynakta olmayan
  tekrar/uydurma (boş dönerse silinir), kaynak dilde kalan kelime (`COMMON_EN` unvan/ad kelimeleri ya da kaynakta
  küçük harfle geçen; adlar ve `TR_SAME` hariç), sözlüğe uymama (çekim ekinden bağımsız kök), eski/ağdalı kelime
  (`ARCHAIC_TR`; CLI `--agdali` = yalnız bu kelimelerin geçtiği bölümleri denetler, sözlüğe dokunmaz), uyuşmayan sayı, %60'tan kısa paragraf. `Translator.review` ("atlanmış" diye eklenen çeviri komşu paragraflarda zaten varsa — `covered_by` — eklenmez: tekrar paragrafların ana kaynağı eşleme kaymasıyla yapılan bu eklemeydi) sorunlu paragrafları POLISH_PROMPT ile
  40'arlı istekte onarır, `checked = QUALITY_VERSION` yazar (kurallar değişince artır). `fix_glossary`: karşılığında
  İngilizce ya da eski kelime kalan sözlük kayıtları (`suspicious_glossary`). Denetimde eski kelime yoğunluğu
  >4/1000 olan bölüm baştan redakte edilir. Tekrar temizliği modelsiz ve kesin kuralla (EPUB öncesi her çalıştırmada +
  `fix_chapter`): `drop_repeats` (≤3 paragraf arayla aynısı/içeriği, kısa olan ≥12 kelime; ya da aynı kaynağın farklı kelimelerle ikinci
  çevirisi: içerik kelimelerinin ilk 5 harfi önceki 1–3 paragrafla ≥%75/%60 örtüşüyor, ya da hemen öncekiyle ≥%80 (önceki daha uzun olabilir); ya da kısa paragraf (≥8 kök) 1–2 paragraf ötedekinde ≥%85 var ve kaynakta eşi yok; ya da benzer uzunlukta iki yakın paragraf (≥10 kök) ≥%70 örtüşüyor ve birinin kaynakta eşi yok — eş anlamlı kelimelerle ikinci çeviri, Renegade 669; kaynakta komşu benzer paragraf varsa, paragraf sayısı kaynaktan 8'den çok sapıyorsa ya da atılanda başka yerde olmayan içerik >%30 ise dokunmaz (2026-12-23: 40.764 bölümde 108); kaynakta da tekrar varsa dokunmaz; denetim paketinden sonra kaydetmeden önce de çalışır),
  `drop_boundary_repeat` (bölüm sonuna eklenmiş sonraki bölüm başı), `drop_next_chapter_copy` (site 742. sayfaya 743'ü de
  koymuşsa). Eski kural (kaynakta herhangi bir tekrar varsa denetimi atlıyordu, silmeyi modele bırakıyordu) yetmiyordu. Kök neden (2026-11): istemdeki "edebi/yayınevi kalitesinde" ağdalı dile
  itiyordu → "çağdaş, sade"; T3 "Book N Chapter M → Cilt" kuralı "Chapter N"i "Cilt N" yaptırıyordu;
  `untranslated_suspects` sözlüğün kaynak tarafındaki kelimeleri serbest sayıyordu ("Dean" yakalanmıyordu).
- Toplu sözlük (kitap başında bir kez, `sozluk-hazir[-dil].json` işareti): `quality.term_candidates` kitabın tamamından
  büyük harfli ad öbeklerini çıkarır (≥3 kez, ≥2'si cümle ortasında; iyelik/kısaltma/çoğul ayıklanır, küçük harfle de sık geçen
  tek kelimeler elenir; en çok 600), `Translator.build_glossary` BUILD_GLOSSARY_PROMPT ile 200'erli istekte zincirin en iyi
  kullanılabilir modeliyle çevirir (CJK kaynakta ilk ~40 bin karakterden model çıkarır); mevcut kayıtlara dokunmaz.
- Sözlük denetimi (kitap bitince bir kez, `sozluk-denetim[-dil].json`, `quality.GLOSSARY_AUDIT_VERSION`; "denetle"de her
  seferinde): `quality.glossary_audit_items` en sık ~150 terimi (kaynakta sıklık + hizalanmış 2 örnek) çıkarır,
  `Translator.audit_glossary` (GLOSSARY_AUDIT_PROMPT, 50'şerli) yanlış/yarım/tutarsız karşılıkları ve çeviride geçen yanlış
  biçimleri ("Detsizlik") döndürür; `Job._glossary_audit` sözlüğü (türetilmiş kayıtlar dahil) ve terimin kaynağında geçtiği
  bölümleri `quality.replace_term` (Türkçe ek uyumu `tr_harmonize`: Tribün'ün → Felaket'in) ile düzeltir; biçim metinde
  kaynaktan çok sıksa (>2×+5) ya da yeni karşılığın içindeyse metne dokunmaz. Yapılanlar işaret dosyasına yazılır (`chapters`: o anki bölüm sayısı; süren kitapta 100+ yeni bölüm çevrilince denetim yeniden yapılır — Archean Eon Art 600+ bölümlerinde terimler kayıyordu). Denetimden önce `Job._english_left`: aynen bırakılmış ama kelimelerinin yarıdan fazlası kaynakta sıradan kelime olan kayıt ad değil unvandır (`suspicious_glossary`, "Celestial Thearch Myriad Star") ve çeviride İngilizce kalmış unvan/terim öbekleri (`quality.english_left_terms`: 2+ kelime, kaynakta aynen, en az bir kelimesi sıradan İngilizce/unvan, bütün kelimeleri pinyin hecelerine bölünen Çince adlar hariç (`is_pinyin`); "Lord Starquix") `build_glossary(cands=…)` ile Türkçeleştirilir ve `Job._apply_terms` ile bölümlerde çekim ekiyle değiştirilir ("--denetle"de de). Kişi adları (kullanıcı kararı 2026-12-04): İngilizce çevirmenin anlamıyla aktardığı adlar da (Myriad Star, Coldmoon, Red Rain) aynen kalır, yalnız unvan çevrilir ("Göksel Hükümdar Myriad Star"); yere bağlı unvan (Marquis West Sea → Batı Denizi Markisi) çevrilir. Model sorulunca aynen bıraktığı ad `adlar[-dil].json`'a (`BookStore.load_names`, `Translator.kept_names`) yazılır; `suspicious_glossary`/`english_left_terms`/`leftover_english(phrases=kept_names(...))` onu bir daha İngilizce kalmış saymaz. İngilizce kalmış hitap unvanları (Brother, Sister, Daoist, Fellow, Monarch, Thearch…) `COMMON_EN`'de: "Brother White Avian" yakalanır (Türkçesi "Kardeş X"). `quality.breaks_names`: `_english_left`/`fix_glossary` korunan adı çeviren ("Lord Bin Entrika") ya da İngilizce hitabı bırakan ("Daoist Altın Yılan") karşılığı uygulamaz (flash-lite adları yine çeviriyordu). TURKISH_RULES T7: Daoist X → Daocu X, Brother X → Kardeş X, Progenitor → Ata. Archean'da 2026-12-04 elle: ~45 kişi adı İngilizceye döndürüldü (sunucuda `/var/tmp/ad_varyant.py` adayları + modelin gördüğü Türkçe biçimler, `/var/tmp/archean_adlar3.py` uygular: `X Kralı` → `Kral X`, okunuşa göre ek `Fiend Eye'ın`). Zincirin başındaki sağlayıcı (ör. Gemini) tükenip yedek sağlayıcıya (OpenRouter) düşülmüşse denetim ertelenir (`Translator.audit_ready`).
- `pipeline.py` iş akışı (`Options`, `Job`): indir/oku → denetle → çevir (+redaksiyon, eski çevirileri de redakte
  eder) → EPUB. Çeviri sonrası denetim `REVIEW_EVERY` (10) bölüm birikince tek seferde (2026-12-01: paket başına denetim isteklerin ~%40'ıydı); paket bütçesi, çıktı oranı ve düşünme payı model başına (`Translator.budget`/`ratio`/`thought_tokens` özellikleri; `paket-ogrenme.json` veri klasöründe, çalıştırmalar arası korunur): DeepSeek düşünmesiyle bölüm başına ~14 bin token yazıyor, ortak oranla 2–3 bölüm konup 32 bin tavanında kesiliyordu (853 isteğin 99'u). Başta eski çevirilerde yarım kalmış paragraf denetimi, sonda başarısız bölümler için bir tur daha. Paket denetimi kota bitince ya da süreç yeniden başlayınca kaçıyordu (2026-12-10: Renegade'de 2090 bölümün 1793'ü, Super Gene'nin tamamı `checked < QUALITY_VERSION`; kullanıcı eski çeviriyi okuyup hataları gösterdi): `Options.review_backlog` (varsayılan 150, CLI `--eski-denetim`) çeviri bitince ve kota varken her çalıştırmada o kadar denetlenmemiş bölümü 30'arlı denetler; sunucuda `tamam.py` denetlenmemiş bölümü olan kitabı eksik sayar.
  Kota bitince kısmi EPUB; olmayan bölüm "[Çevrilemedi]" ile orijinal kalır; "ilk 20'de dur".
- `typography.py` son dizgi (2026-12-04): `clean_output_paragraphs(paras, lang)` → `polish` (EPUB'da `o.lang`, sitede "tr"): çift tırnaklar dilin biçimine (tr/en “ ”, de „ “, fr « » + ince bölünmez boşluk ; : ! ? önünde, ru/uk/es/it « », ja 「」; açılış/kapanış konumdan), Türkçede kesin yazım düzeltmeleri (herşey, hiç bir [ama "hiç bir araya" değil], bilmemki, Türkçe'de → Türkçede). Kitaplarda düz ve kıvrık tırnak karışıktı (3067 bölümde 103 bin düz, 50 bin kıvrık). `translator.LANG_RULES`: Türkçe dışındaki 17 dilin üslup/noktalama/hitap kuralları (çeviri, redaksiyon, onarım istemine); TURKISH_RULES T8 yazım (TDK kesme, de/da/ki/mi), T9 noktalama, T10 çeviri kokusu (gereksiz bir/onun/tarafından).
- `spelling.py` (2026-12-07): `TypoFinder` = kitabın çeviri kelime sıklığı + hunspell tr_TR (yalnız sunucuda kurulu: `apt install hunspell hunspell-tr`; yoksa kapalı): nadir (≤3), sözlükte yok ve sık (≥20) bir kelimeye 1 harf uzaklıkta → `paragraph_issues(typos=)` "yazım hatası olabilir: koçup (koşup?)" → POLISH onarır (pipeline `tr.typos`). Hunspell'in Türkçe sözlüğü çekimli biçimleri tanımadığından tek başına kullanılamaz (%30 isabet). Başka dilden karışan kelime ("plakayı erit comenzar etmişti"): `Speller.foreign_words` = tr_TR'de yok ama es/pt/fr/it/de sözlüğünde var ya da á/ñ/ã/ê… taşıyor (sunucuda `hunspell-es hunspell-pt-br hunspell-fr hunspell-it hunspell-de-de`); `TypoFinder.foreign` kitapta nadir + kaynakta yok + 5+ harf → "çeviriye başka dilden kelime karışmış" (21 bin bölümde 321 kelime). `quality.stray_cjk` + `untranslated_paragraphs` (d): Latin kaynaklı kitapta çeviriye kaynakta olmayan Çince yazı karışmışsa ("Mid不高") paragraf yeniden çevrilir (2026-12-07 taraması: 368 bölümde 522 paragraf).
- `turkish.py` (2026-12-07, araştırma: bağlam içi deyim örneği + terim en çok kazandıran yöntem; GECTurk/TDK yazım kuralı sınıfları): `GRAMMAR` (D1–D18: okunuşa göre ek uyumu, kesme, de/da/ki/mi, yardımcı/birleşik fiil yazımı, bitişik-ayrı listesi, sayılar, çokluk, büyük harf, söz dizimi, anlatım bozuklukları, ünlem/yansıma sesler, hitap, dolgu sözcükler) çeviri istemine (~1,7 bin token), `GRAMMAR_SHORT` redaksiyon/onarım istemine; `IDIOMS` ~95 web novel kalıbı (courting death, cupped his fists, scalp went numb…) → `phrase_hints(kaynak)` yalnız pakette geçenleri `"phrase_hints"` alanıyla gönderir (`Translator.hints`; çeviri, toplu çeviri, onarım, denetim, redaksiyon), T13 kuralı. `quality.CALQUES`/`calques`: kitaplarda sayılan kelimesi kelimesine kalıplar ("bir sonraki an" 1270, "ifadesi büyük ölçüde değişti" 496, "yüzü çirkinleşti", "kafa derisi uyuştu", "ölüm arıyorsun"…) denetimde sorun sayılır. Zeyrek (Zemberek biçimbilim, `pip install zeyrek`, yalnız sunucu `.venv`'inde; exe'ye girmez): `spelling.morph()`; çözümlediği biçim yazım hatası adayı olmaz, bitişik bağlaç/soru eki (`joined_particles`: yorulmuşki, oğlunada, geldinmi) denetimde sorun.
- Profesyonel çevirmen pratikleri (2026-12-07 araştırması: Booker/Lithub/ATA çevirmen söyleşileri, Zeynep Rona–Ayla Ortaç–Celâl Üster söyleşisi, Berman'ın biçim bozucu eğilimleri, Wuxiaworld çevirmen söyleşileri): SYSTEM_PROMPT 22 (açımlama/ekleme/soylulaştırma/kabalığı yumuşatma/imgeyi sönükleştirme yok, bağlamdaki anlam), 23 (ritim: kısa sahne cümleleri kısa; karakter sesi), 24 (Doğu Asya ortamına "Allah/inşallah" gibi yerel-dinî ifade sokma; kitaplarda nadir: 13); karakter notu konuşma sesini kural olarak yazar; SELF_EDIT_RULES: önce bütün paketi oku → taslak → kaynağa göre denetim → kaynağı bırakıp yalnız okur gözüyle "sesli okur gibi" son okuma; EDIT_PROMPT 13 aynı sıra; `turkish.GRAMMAR` D19 (anlatı sade, diyalogda karakter sesi, küfür aynı sertlikte); `IDIOMS`'a ~25 çok anlamlı kelime ("ilk sözlük anlamı" hatası: expert → usta, figure → silüet, seal → mühür, realm → aşama, divine sense → ilahi algı…). Gerçek bölümlerde bölüm başına ortanca 7, en çok 17 ipucu.
- 2026-12-23 (Renegade 669): `CALQUES`'a "bir ifade/gülümseme/bakış sergiledi" ve kişi için "figür"; `leftover_english` kaynakta yalnız çoğulu geçen kelimeyi de yakalar ("tokens" → "token'ları"; `_PLURAL_SAME` Türkçede de olanlar); "fellow cultivator" → "kültivatör dostum" / adla "Kültivatör X" ("Tarikatdaş" yanlış: aynı tarikattan değiller). `QUALITY_VERSION` artırılmadı (45 bin bölüm yeniden denetlenirdi, ~3 günlük kota).
- Diğer diller (2026-12-08, Türkçe iyileştirmelerin uyarlaması): `styleguide.py` `LANG_GUIDE` (17 dilin her biri için İngilizce yazılmış çeviri kokusu/yanlış dost/edilgen/iyelik/ünlem kılavuzu; Azericede Türkiye Türkçesi karışmasın) `LANG_RULES`'un yanına çeviri, redaksiyon ve onarım istemine eklenir; `IDIOMS_EN` (~33 web novel kalıbı ve çok anlamlı kelimenin anlam açıklaması) → Türkçe dışında `Translator.hints` bunları gönderir (Türkçede `turkish.phrase_hints`). Genel kurallar SYSTEM_PROMPT 25 (bozuk "?", eski T12) ve 26 ("phrase_hints", eski T13). `quality._BROKEN_Q` Latin/Kiril küçük harfleriyle her dilde; Fransızcada "?" önü boşluk olağan olduğundan `_BROKEN_Q_FR` yalnız yapışık biçim. Türkçeye özgü kalanlar: GRAMMAR, CALQUES, Zeyrek/hunspell yazım denetimi (sunucu yalnız Türkçe çeviriyor).
- Görünürlük (2026-12-08): depo açıklaması/konuları boştu, yıldız 1; oturum depo ayarlarını değiştiremiyor (proxy 403) → kullanıcı elle ekler. `docs/index.html` (GitHub Pages) anahtar kelimeli başlık/açıklama, OG/Twitter, JSON-LD SoftwareApplication, özellik listesi; `docs/sitemap.xml`, `docs/social-preview.png` (1280×640, ayarlarda Social preview'a da yüklenmeli). Google Search Console/Bing doğrulaması kullanıcıdan kod gelirse `docs/`'a eklenir.
- Kalıp/işaret sorunları (2026-12-07): TURKISH_RULES T11 ("spat out a mouthful of qi" → "ağzından … üfledi"; enerji/nefes/sis tükürülmez) + `quality._LITERAL_SPIT`; T12 + `quality._BROKEN_Q`: freewebnovel kesirleri (⅓, ½…) "?" yapıyor ("the other ? disappeared"); sunucuda `/var/tmp/soru_onar.py <kitap> <novelfull linki> yaz` kaynak paragrafı novelfull'dan onarıp bölümü yeniden çeviriye alır (Renegade Immortal).
- `exporters.py` çıktı biçimleri (`FORMATS`): epub (varsayılan, `epub_builder`), docx (zipfile; Title/Heading1
  stilleri, her bölüm yeni sayfa), tek dosya html (kapak gömülü), txt, md; yazmadan önce XML'de yasak denetim
  karakterleri atılır. Seçim İndir ve çevir formunda Hedef dil'in yanında (varsayılan EPUB,
  `output_format` ayarında hatırlanır; işte `format` alanı ezer; CLI `--bicim`), `Options.fmt`.
- `store.py` kitap önbelleği (dil başına ayrı; Türkçe eski adları korur), yedekle/geri dön.
- `web.py` Flask uçları + ayarlar: anahtarlar kasada `<sağlayıcı>_api_key` (Gemini'nin eski adı aynı), `ayarlar.json`'da
  `models` (`sağlayıcı/model` adları, sıralı), `theme` (light/dark/system), `ui_lang` ve `providers.<id>.models` (erişilen liste); `/api/keys` (ekle/sil/yenile),
  `/api/models`, `/api/sources`. `_guard` (before_request): Host yalnız IP/localhost (DNS rebinding), GET dışı istekte
Origin aynı host olmalı (CSRF); tam erişim yalnız `_trusted()` = 127.0.0.1 + `X-Token: API_TOKEN` (her açılışta yeni;
pencere `local_url()` = `#t=` ile açılır, JS sessionStorage'a alıp her isteğe ekler; Android'de `android_main.token()`).
Anahtarsız istek (başka yerel program, ağdaki telefon) yalnız `/`, `/api/info|books|languages|settings` (ipucusuz) ve
`/indir/*`, `/api/read/*` GET (kullanıcı kararı: ağ paylaşımı hep açık, anahtar yok; `start_server(port, lan=True)`
masaüstünde 0.0.0.0, Android 127.0.0.1). `/oauth2cb` yalnız 127.0.0.1'den anahtarsız (state ile doğrulanır).
Okuyucu: `reader.py` (EPUB içindekiler + tek bölüm, önbellek; `okuma.json` kaldığın yer) + `templates/reader.html`
(tam ekran, sayfa=CSS sütunları, geniş ekranda 2 sütun; tema/boyut/aralık/kenar/yazı tipi localStorage'da).
Drive: `drive.py` (PKCE + 127.0.0.1 dönüşlü masaüstü istemcisi, Android'de de aynı akış Chrome'da; `drive.file`;
klasör "WebNovel Downloader & Translator"; resumable yükleme, PATCH yerine POST + X-HTTP-Method-Override).
Yenileme anahtarı kasada `google_drive_refresh` (yoksa ayarlar.json `drive.refresh`; `drive` arayüze asla gitmez).
İstemci kimliği CI'da `GOOGLE_DESKTOP_CLIENT_ID/SECRET` gizlilerinden `novel_epub/_google.py`'ye yazılır (gitignore;
geliştirmede `NOVEL_EPUB_GOOGLE_ID/SECRET`). Biten iş otomatik yüklenir (`_run_job`, `drive.auto`). Yeni uçta
endpoint içi kontrol `_trusted()` olsun. `Fetcher` yalnız http/https ve yerel ağ dışı adresleri açar (`check_url`;
198.18/15 fake-ip serbest), Retry-After ≤120 sn, Durdur beklemeyi keser. `/api/keys`: biçimi tanınmayan anahtar
hiçbir sağlayıcıya gönderilmez (`UnknownFormat` → arayüz sağlayıcı seçtirir). Kitap klasörü `store.book_dirname`
(eski ad korunur; çakışma/kesik/Latin dışı başlıkta URL özeti eki). Yüklemeler içerik özetiyle adlanır, 7 günde silinir.
Aynı kitaba ikinci iş açılmaz (409 + süren işin id'si; `pipeline._ACTIVE_BOOKS`); sayfa yenilenince `/api/jobs` ile bağlanır. `templates/index.html`: sol menülü tek sayfa (İndir ve çevir, Kitaplık, Yapay zekâ,
  Site bul); açık mavi palet, sağ üstte tema (açık/koyu/sistem) ve arayüz dili (tr/en/de/es/ru; varsayılan cihaz dili;
  `templates/i18n.js`, `T()` ile; anahtarlar Türkçe metinler), geniş ekranda iki sütun, mobil uyumlu. Pencere açılışta
  büyütülür, boyutu `pencere.json`'da hatırlanır. README.md İngilizce (ana), README.tr.md Türkçe. `app.py` masaüstü penceresi + `--oz-test`. `history.py` PC tarayıcı geçmişi/yer işaretlerinden
  ve root'lu Android'den (adb + su) novel sitelerini bulma (yalnız yerel).

## Okuma sitesi (sunucu)
- `site.py` + `templates/site/`, `static/site/`: kitaplık klasörünü girişli bir web sitesi olarak sunar (kitaplık, çeviri
  yüzdesi/durumu, kitap sayfası + 100'lük bölüm sayfaları + arama, okuyucu: tema/yazı boyutu/satır aralığı, kaldığın yer
  sunucuda `site-veri/ilerleme.json`). **Herkese açık yapılmaz** (telifli eserlerin çevirisi; kullanıcı istedi, reddedildi):
  2026-11-30'da yeniden istendi (offshore/DMCA'yı tanımayan sunucu, kimliksiz alan adı, kripto ödeme, reklam geliri, manga bölümü): yine reddedildi; kapalı/girişli kalır, izinli eserlerle meşru yol önerildi. her sayfa giriş ister, robots.txt + X-Robots-Tag noindex, CSP, giriş denemesi sınırı (IP başına 15 dk'da 8). Kullanıcı:
  `python -m novel_epub.site kullanici-ekle <ad>`; çalıştırma `... calistir --onek /kitap --guvenli --sira kitaplar.txt`.
  Keşfet `/kitaplar` (çeviri durumu, köken tahmini `origin_of`, türler `GENRES_TR` Türkçe adlarla, çoklu seçim VE;
  sıralama güncel/oran/bölüm/ad/yeni; arama), `/listem` (okunanlar + `site-veri/liste.json` okuyacaklarım), ana sayfada
  son güncellenenler (kitap başına son bölüm + 24 saatte eklenen), türler, çevirisi sürenler/tamamlananlar.
  Okura gösterilen ad: kitap.json `display_title` (ör. novelfull'daki "I Alone Level-Up" → "Solo Leveling"; kaynaktaki ad `orig_title` olarak aramada bulunur); `BookStore` kitap.json'u yeniden yazarken elle eklenen alanları korur.
  Kapaklar ilk istekte `site-veri/kapak/`'a indirilir, yoksa SVG yer tutucu.
  Topluluk (`community.py`, `site-veri/topluluk.db` SQLite): favoriler, 1–5 puan, kitap ve bölüm yorumları (tek seviye
  yanıt, beğeni, spoiler, sahibi siler; dakikada 5/günde 150), okunan bölümler, profil (`/profil/<ad>`: okudukları,
  favoriler, okuyacakları, yorumlar, hakkında). `/listem` profile yönlenir. Ana sayfa okur ilerlemesi varsa "Kaldığın
  yerden devam et" (bölümü bitirdiyse sonrakine). Okuyucu konumu yalnız metne göre (yorumlar hariç); üstte Ana sayfa bağlantısı.
  Kaynak puanı/künye: `SourceRatings` (`site-veri/kaynak-puan.json`, haftada bir, 10 dk'da bir eskiye bakar, istek arası
  3 sn) kitabın indirildiği sayfadan `parse_rating` (schema.org aggregateRating ya da novelfull 10'luk) + `parse_info`
  (diğer adlar, yazarlar, orijinal dil/durum, İngilizce çeviren). Birleşik puan: kaynak puanı 20 oy ağırlığında + buradaki
  oylar; `popularity` (kaynak oy sayısı log + okur/favori/oy/yorum). Ana sayfa: En popüler, En yüksek puanlılar; profil
  listelerinde tür/durum filtresi. Okuyucu kaldığın yere yazı tipleri yüklenince kayarak iner; fare tekerleğinde yumuşak kayma (theme.js).
  Kullanıcı isteğiyle (2026-11-30): kaynak site adı hiçbir yerde gösterilmez (puan yalnız "★ 4.3 (902 oy)"); yorumlar yalnız
  kitap sayfasında (eski bölüm yorumları "Bölüm N" etiketiyle orada); okuyucuda üstte ve altta Önceki / Bölüm seçici
  (`<dialog>`, `/api/bolumler/<slug>` → [[no, başlık, hazır]], `chapters.js`) / Sonraki; kitap sayfasında bütün bölümler
  sabit yükseklikte kendi içinde kayan kutuda (sayfa kaymaz, `overscroll-behavior: contain`), sağ üstte sıralama düğmesi.
  Türkçe tanıtım: `Synopses` (`site-veri/tanitim.json`, özgün metnin özetiyle; değişince yeniden), CLI
  `python -m novel_epub.site tanitim --model "..."` (anahtar ortamdan; sunucuda şimdilik elle — günlük zamanlayıcı için kullanıcı onayı gerekli).
  Profil fotoğrafı: tarayıcıda 256 px kare JPG'ye küçültülüp `/profil/foto` (yalnız JPG, ≤400 KB) → `site-veri/avatar/`.
  Çevirmenin seçimi: yönetici (`python -m novel_epub.site yonetici-ekle <ad>`, `topluluk.db` admins) kitap sayfasından
  seçer + not; ana sayfada kartlar. Simge `static/site/logo.svg` (+ `_logo.html`, `assets/icon.ico|png` aynı çizim): yeşil zemin, kanatları yukarı açık kitap + zinober ayraç. `docs/icon.png` (Google OAuth marka sayfası) değiştirilmedi.
  Okuyucu: üst çubuk (sitedeki başlıkla aynı yerde logo + kitap / bölüm + "Aa" ayarlar) ve alttaki yüzen bölüm çubuğu
  (`read-dock`) aşağı okurken gizlenir, yukarı kaydırınca/sona gelince/metne dokununca görünür; ayarlar paneli: 6 tema
  (gece, siyah, alacakaranlık, kâğıt, sepya, yeşil), yazı boyutu/satır aralığı, yazı tipi (tırnaklı/düz/Atkinson okunaklı),
  sayfa genişliği, hizalama, kontrast (`--max`); hepsi localStorage `kitaplik`. Kartta "Tamamlandı" rozeti = yazarın bitirdiği
  (kaynak künyesi status Completed), çeviri yüzdesinden ayrı. Tekerlek yumuşatması `behavior: "instant"` ile (sayfa
  `scroll-behavior: smooth` iken her adım ayrıca yavaşlıyordu).
  Okuma durumu (`statuses`: okuyor/okuyacak/bitirdi/birakti; eski `liste.json` bir kez "okuyacak"a taşınır; bölüm okununca
  durum yoksa "okuyor"); profil sekmeleri durumlar + favoriler + yorumlar + İstatistik (`reading_stats`: bugün/hafta/toplam,
  gün serisi, son 30 gün, türler; `Europe/Istanbul`). Kitap sayfası: "Karakterler ve terimler" (`/api/rehber/<slug>`:
  sozluk.json + hafiza.json karakterleri, notlar spoiler gizli). Yorumda emoji ve resim/GIF (`/yorum-resim/`, sihirli bayttan
  tür, ≤3 MB; CSP img-src `blob:` önizleme için). Sesli okuma (Web Speech, paragraf paragraf, hız/ses, bölüm bitince
  sonrakine; 2026-12-01'den beri sunucu sesleri: `tts.py` — Google Cloud TTS (Chirp 3 HD + WaveNet, liste API'den;
  `.google_tts_key`), Azure Emel/Ahmet Neural (`.azure_tts_key`: anahtar + bölge satırı) — anahtar gelince görünür; kullanıcı
  Gemini/Piper seslerini "çok kötü" buldu (Android Chrome Türkçede tek cihaz sesi veriyor, tr-tr-x-*-network seçilemiyor) —, Gemini TTS (Kore/Aoede kadın, Charon/Puck erkek; en doğal,
  ücretsiz kotası sınırlı, ≤1400 karakterlik parçalar, 429'da 1 saat Piper'a düşer) + Piper (Fettah/Fahrettin/DFKI erkek, CC0
  veri, sınırsız, modeller `/var/lib/devspace-mcp/piper`), ffmpeg ile MP3, `site-veri/ses/` önbelleği (800 MB, eskiler
  silinir); `/api/sesler`, `/api/ses/<slug>/<n>/<başlangıç>?ses=` (X-Son = parçanın son paragrafı, X-Ses = kullanılan
  ses); anahtar ortamdan ya da çalışma klasöründeki `.gemini_key`; cihaz sesleri yedek). PWA: `/manifest.webmanifest`, `/sw.js` (önek yerleştirilir; statik + kapak önbellekte, bölümler ağ önce/önbellek
  yedek, okuyucuda "sonraki 10 bölümü kaydet", `/cevrimdisi`), simgeler `static/site/icon-*.png`. Bildirim: `webpush.py`
  (VAPID ES256, içeriksiz dürtü; SW metni `/api/bildirimler`'den alır; yalnız bilinen push servislerine `push_endpoint_ok`),
  `calistir` 15 dk'da bir `notify_round` (favoriler + okuyor; ilk görüşte yalnız kaydeder, kitap başına 6 saatte bir),
  zil simgesi + `/bildirimler`. `[hidden]` her yerde `display: none !important`.
  Hata bildirimi: okuyucuda seçili metin ya da bayrak → `/api/hata` (`reports`, tür `REPORT_KINDS`, paragraf `#pN`);
  geri bildirim `/geri-bildirim` (`feedback`, yönetici yanıtı kullanıcıya görünür); `/yonetim` (yönetici): hatalar,
  geri bildirimler, kullanıcı ekleme (şifre bir kez gösterilir). Yazar sayfası `/yazar/<ad>` (kitaplıktakiler + kaynakta
  "Same Author/More From Author" adları, `INFO_VERSION` artınca künye yeniden çekilir); künyede `updated_year`
  ("Updated N years ago" → tamamlanmış eserde yaklaşık bitiş yılı). 404/403/400/500 sayfaları (`error.html`, /api altında JSON).
  Çevrimdışı kayıt 10/25/50/100/hepsi (en çok 300; reklamla kilit açma istendi, yapılmadı: telifli eserin çevirisinden
  gelir sağlamak + reklam ağları bunu yasaklıyor). Sesli okumada sesler kaliteye göre sıralı (Natural/Neural > Online/
  network/Gelişmiş > Google > cihaz) + ton; cihaza göre daha doğal ses ipucu. `html { scrollbar-gutter: stable }` (kısa/
  uzun sayfada başlık kaymasın). Üretimde waitress (`requirements-site.txt`), `--guvenli` ile HSTS.
  CSRF: `Sec-Fetch-Site` (yoksa Origin); Referrer-Policy `same-origin` (no-referrer formlarda Origin: null yapıyordu).
  Durağan dosyalar `asset()` ile `?v=<mtime>` ekli (eski CSS önbellekte kalmasın). Ana sayfa: kaldığın yer / öne çıkan kitap, sayılar, çevirmenin seçimi, son güncellenenler, yanda En popüler + Son yorumlar + Türler (altında Çevirisi tamamlananlar / devam edenler kutuları).
  Manga bölümü (2026-11-30, kapalı sitede): `manga.py` MangaDex API'den (yalnız safe/suggestive) `kutuphane-manga/<slug>/`
  (manga.json: bölümler İngilizce `id` + varsa hazır Türkçe `tr_id`; kapak.jpg, sozluk.json, ceviri/NNNNN.json v2, yama/).
  Görseller saklanmaz (disk dolu): okuyucu MangaDex at-home adresinden yükler. Çeviri (Gemini görsel girdisi, `llm._parts`,
  4 sayfa/istek → romanların ücretsiz kotasıyla yarışır) her yazı için kutu + Türkçe + biçim (tür balon/dusunce/anlatim/
  bagirma/efekt/yazi/el/kredi, renk, kontur, eğik/kalın/büyük harf, açı, satır) döndürür; künye/bağış/Discord sayfası
  `skip` (gizlenir), çizimle aynı sayfadaki künye yazısı `kredi` (silinir, çevrilmez). Dizgi `manga_clean.py` (yalnız
  sunucuda numpy + opencv-python-headless, `requirements-site.txt`; masaüstü exe'ye girmez, yoksa yalnız kutu): kutunun
  ortasından taşma doldurma → kapalı bölge = balon, içindeki delikler = yazı (çizgi korunur) → zemin rengiyle doldur ya da
  `cv2.inpaint` → yama WebP; balonsuz efekt yazı rengine yakın piksellerle silinir. Ölçülen: yazı boyu (satır şeritleri,
  büyük harf ≈ 0.72 em), renk, Türkçenin alanı (balon içi, ovalde %76). Okuyucu (`manga.js`) yamayı koyar, Türkçeyi özgün
  boydan başlatıp kelime bölmeden sığana kadar küçültür (taşmaz); yazı tipleri Shantell Sans (balon), Bangers (efekt),
  Caveat (el yazısı). Model kutuları flash-lite'ta bazen kayık (ses efekti silinmeyebilir). Hazır Türkçe bölüm (MangaDex
  `tr`) varsa 5 örnek sayfayla kalite denetimi (QC_PROMPT: Türkçe mi, puan ≥3, künye sayfaları) → geçerse o kullanılır
  (`source: "tr"`), yoksa İngilizcesinden çeviri. Kullanıcı kararı (2026-12-01): çeviri yok, hazır Türkçeler kullanılır:
  `turkce --en-cok 50` MangaDex'te en çok takip edilen ve ≥15 hazır Türkçe bölümü olanları ekler (`rank`), bölümleri ağsız
  "hazır" işaretler (`mark_turkish`, sayfalar okurken at-home'dan), seri başına 2 örnek bölümle kalite denetimi (`tr_qc`,
  puan <3 sitede gizli); `guncelle` yeni Türkçe bölümleri ekler. Kullanıcı (2026-12-01): popüler **tamamlanmış** seriler öncelikli: `turkce --tamamlanan` (MangaDex status=completed, Türkçe bölüm/İngilizce+Türkçe bölüm ≥ `--en-az-oran` 0.8); sıralama takipçi sayısıyla (`follows`, `/statistics/manga`), `/manga?durum=tamamlanan|devam`. `denetle` QC'siz serileri denetler. Kullanıcı (2026-12-01): kalite denetiminde düşük puanlı 8 seri elle açıldı (manga.json `show: true`; yeni düşükler yine gizlenir); hiç hazır Türkçesi olmayan seri listede görünmez. Klasikler (Demon Slayer, Hunter x Hunter…) MangaDex'te İngilizcesi telif yüzünden kaldırılmış, Türkçesi yalnız ilk 15–20 bölüm: `original` (aslı: son bölüm alanı ya da aggregate'teki en büyük tam sayı) ile "21 / 205 bölüm Türkçe" gösterilir; başka MangaDex kaydında da yok. Sunucuda günlük `novel-manga-guncelle.timer` (kullanıcı onayladı) `guncelle` çalıştırır. Kendi çevirimiz (2026-12-01 denemesi, Slam Dunk/Bocchi/Kaguya): yazı alanları önce görüntü işlemeyle bulunur (`page_bubbles`: açık zeminli kapalı bölgeler + siyah dikdörtgen kutular; içteki harf boyundaki delikler satır/paragraf kümesi, büyük delikler çizim), sayfa numaralı kırmızı çerçevelerle işaretlenip (`annotate`) modele gönderilir (`PROMPT_MARKS`, `translate_marked`; işaretsiz yazı `extra`), öğe `mark_box` ile kesin yerine oturur. Ücretsiz kota istek başına sayıldığından işaretli sayfalar `mark_groups` ile 15'erli (işaret ≤400) dengeli paketlerle gider (20 sayfalık bölüm 2 istek; eskiden 4'erli = 5); kesik yanıtta eksik sayfalar ikiye bölünüp yeniden sorulur. Sayfaların metni hazır bulunamaz (MangaDex yalnız görsel veriyor). Kullanıcı kararı (2026-12-01): ana iş romanlar, manga günde en çok 200 istek (~%20): `DailyBudget` (`kutuphane-manga/istek-sayaci.json`, gün UTC-8 = Gemini kota yenilenmesi, 5xx sayılmaz) her `_ask` öncesi bakar, dolunca `BudgetExhausted` (RuntimeError → komut "durdu"); CLI `--gunluk-istek` (varsayılan 200 ya da `NOVEL_EPUB_MANGA_DAILY`; 200'ü geçme). OCR yolu (`--yol ocr`, 2026-12-01; dış rapor önerisi, sunucuda ölçüldü: RapidOCR Slam Dunk 2'de 1,2 sn/sayfa, Gemini'nin okuduğuyla %87 yazıda ≥%90 aynı): `manga_clean.ocr_lines` (RapidOCR `use_cls=False`; sunucuda `.venv`'e `--no-deps` kuruldu + pyclipper/shapely/pyyaml/six/tqdm, çünkü bağımlılığı opencv-python headless ile çakışır) → `ocr_blocks` (balon adayına düşen satırlar o balonda, kalanlar yakınlıkla kümelenir; sayfa no/çöp atılır; sağdan sola sıra) → `translate_ocr` (PROMPT_OCR: kimlikli metin + konum + 768 px küçük sayfa görselleri, ilgili sözlük, tür üslubu, seri hafızası `hafiza.json` özet/karakter/kalıcı sen-siz `merge_memory`; bölüm tek istek, 40 sayfaya kadar). Balonsuz OCR yazısı yerinden oynatılmaz (`ocr` bayrağı), yazı bulunamazsa OCR kutusuna kart. Varsayılan 2026-12-02'den beri `ocr` (Slam Dunk 3 karşılaştırması: 1 istek yerine 2, taşan kutu 2 yerine 8, daha doğal Türkçe, İngilizce sızıntı yok; OCR kurulu değilse işaretli yola düşer). 2026-12-02 karşılaştırması (Slam Dunk 3) sonrası düzeltmeler: satır kendi yazı kümesine atanır (aynı balondaki ikinci küme silinmeden İngilizce kalıyordu), `skip_pages` yalnız künye (`kredi`) yazısı olan sayfada uygulanır (yazısız çizim sayfasını gizliyordu), büyük harfli özgün yazıda `caps`. Mangada OpenRouter/Command Code kullanma (romanların yedeği). Günlük kendi çevirimiz (kullanıcı onayı 2026-12-02): `gunluk <liste>` (`daily`): sunucuda `mangalar_50.txt` (kullanıcının 50 seri öncelik listesi, MangaDex bağlantıları) sırayla; seri yoksa eklenir + hazır Türkçeler ağsız işaretlenir; her seride en küçük çevrilmemiş bölümden OCR yoluyla; pay dolunca ya da art arda 3 başarısızlıkta durur; `novel-manga-gunluk.timer` her gün 08:20 UTC (kota 08:00'de yenilenir), çıktı `manga-gunluk.log` — **2026-12-02'de kullanıcı manga çevirisini bıraktı: timer kapatıldı (disable), istekler romanlara döndü** (romanların zincirinde aynı flash-lite modelleri var); `novel-manga-guncelle.timer` (yalnız MangaDex'ten hazır Türkçe bölümler, Gemini kullanmaz) duruyor; her bölüm ayrı süreçte (`chapter_in_subprocess`: OCR/onnxruntime belleği bölümden bölüme büyüyordu, ilk gün 14 bölümde 4,8 GB'la OOM), birimde `MemoryMax=2500M`; OCR en uzun kenarı 1800 px'e küçültülmüş kopyada (`OCR_MAX_SIDE`; büyük renkli taramada tek bölüm 2,5 GB'ı aşıyordu). Asıl şişme aday maskeleriydi: `translate_chapter` bölüm boyunca adayların yalnız kutularını tutar (`_light`; karanlık Berserk sayfasında 330 aday ~750 MB, 22 sayfada 5,5 GB'la OOM — DevSpace de düştü). Yama ~0,8 MB/bölüm: disk izlenmeli. flash-lite'ın kendi kutuları çok kayıyordu (sayfa ortasına yazı). Dizgi: balonun içinde kalan en geniş dikdörtgen (`inscribed_rect`, yatay/dikey sıralı büyütme), aynı balona düşen parçalar birleşir, çizim üstü yazıya düz kart, ses efekti/künye dokunulmaz (işaretli balondaki efekt çevrilir), yazısı bulunamayan kutu dizilmez. Okuyucu: yamalar alta (z-index), sığma ölçüsü metnin gerçek dikdörtgeni (Range), sığmazsa alan büyür, en son okunaklı boyun altında taşmaya izin (kesilmez); uzun Türkçe kelimelere hece sınırında yumuşak tire (`site.tr_hyphenate`, ≥9 harf). `yeniden-diz <slug>` modele sormadan dizgiyi yeniler. Deneme düzeneği: sunucuda `/var/tmp/pw` (Playwright + chromium-headless-shell, `shot.py`, `dbg2.py`, `dene.sh`), deneme sitesi `novel-site-test` (127.0.0.1:8097). Türk manga siteleri: MangaDenizi sayfa görsellerini
  karıştırıyor (scramble/seed) → korumayı aşmak sayılır, kullanılmaz; manga-tr DDoS-Guard, sadscans/mangawt/golgebahcesi
  Cloudflare 403; uzaymanga/afroditscans/trmanga açık ama çoğu manhwa. CLI `python -m novel_epub.manga --klasor kutuphane-manga populer|ekle
  <link>|guncelle|cevir <slug> [--ilk --son --en-cok --model --makine --yeniden]`. Site: sağ üstte Mangalar/Noveller
  geçişi, `/manga`, `/manga/<slug>`, `/manga/<slug>/<n>` (üstte/altta Önceki/Bölüm seçici/Sonraki + yüzen çubuk, novel
  okuyucusu gibi), `/api/manga-bolumler/<slug>`, `/manga-yama/...`; ilerleme anahtarı `m:<slug>`.
  Hazır Türkçe hayran çevirileri (kullanıcı isteği 2026-12-01; kapalı sitede): `hazir.py` + `sources/novelokutr.py` (Madara; bölüm listesi `POST <kitap>/ajax/chapters/`, `Fetcher.get(data=...)` POST). Bizim listede (`kitaplar.txt` + kitaplık başlık/diğer adları) olmayan kitaplar dış popülerliğe göre: Webnovel (aynı adlı kopyalardan oyu en çok olan; puan, oy, `pvNum`), Qidian mobil (`/so/<ad>.html` → kitap sayfasında `vipClickAll`, `recomWeek`), Syosetu API (`all_point/all_hyoka_cnt/2`). `kutuphane/novelokutr-<kitap>/ceviri/` + kitap.json `fan/origin/info/ext/ext_score/rating_url` (site puanı Webnovel'den yeniler, Türkçe siteye bakmaz); sitede "Hayran çevirisi" etiketi + dış ilgi satırları (site adı yazılmaz, dil adı yazılır). Karşılaştırma (6 bölüm, kör hakem): bizim çeviri 7–9, onlarınki 6–7 (bir bölüm karışık: 2) → kendi listemizdekilerde kullanılmaz. novelgecesi Cloudflare (denenmez), novelturk.com açık ama bölüm listesi kısmi (eklenmedi). CLI `python -m novel_epub.hazir --kutuphane kutuphane liste|ekle --en-cok 50|guncelle`; aday önbelleği `site-veri/hazir-aday.json` (7 gün). Dış kaynakta bulunamayanların (Türkçe başlık + yalnız Korece/Çince diğer ad) İngilizce adı bir kez modele sorulur (`--model`, `guess_english`; Webnovel'de birebir eşleşmezse kullanılmaz; kitap.json `names_guess`). 20'den az oylu dış puan gösterilmez. Kullanıcı önce 100 kitap istedi, aynı gün vazgeçti (2026-12-01): aktarım durduruldu, `novel-hazir-guncelle.timer` kaldırıldı, indirilenler silindi; kod duruyor ama sunucuda çalışmıyor. Diğer Türkçe siteler: novelturk metni Turnstile ile yüklüyor, pyg-kit bölüm sayfası 403, novzon/makineceviri 403, noveloku.com.tr kapanmış (korumaları aşma).
  Sunucuda `novel-site.service` (127.0.0.1:8095, `--onek /kitap`), Cloudflare tüneline yalnız `/kitap` yolu kuralı eklendi (yedek: `/etc/cloudflared/config.yml.bak-kitap-*`); kullanıcı `said`.

## Android uygulaması (android/, dal: `android` → main'e alınınca sürümlere APK eklenir)
- Chaquopy 17 (Python 3.12) + WebView: aynı Flask arayüzü telefonda 127.0.0.1'de (`novel_epub/android_main.py`
  `start/busy/status/output_path`), `WorkService.kt` ön plan hizmeti (specialUse; bildirimde ilerleme, iş sürerken
  uyanık kalma kilidi, boşta 10 dk sonra kapanır), `MainActivity.kt` (dosya seçme, kitabı İndirilenler/WebNovel'e kaydedip
  açma, tarayıcıdan "Paylaş" ile link → `#url=`). `web.ANDROID` (NOVEL_EPUB_ANDROID=1): klasör aç/Site bul gizli.
- Ağ: `net.py` — masaüstünde curl_cffi, Android'de HttpURLConnection, yoksa urllib. **Siteyi reddeden bağlantıyı
  telefonun tarayıcı motoruyla (WebView) yeniden denemek engellendi (erişim engelini aşmak sayılıyor); yapma.**
  Düz bağlantıyı reddeden siteler (ör. Royal Road 403) telefonda çalışmaz, bilgisayar uygulamasında kullanılır.
- CI: `android-apk.yml` (elle; denemeler mail atmasın diye `continue-on-error`) APK + emülatör testi
  (`.github/emulator-smoke.sh`: arayüz açılıyor mu; GitHub IP'sinden siteler Cloudflare engeline takılır, bilgi amaçlı).
  Sürüm hattındaki `android` işi APK'yı yalnız `ANDROID_KEYSTORE_B64` + `ANDROID_KEYSTORE_PASSWORD` gizli değerleri
  varsa yayımlar (yoksa atlar): Gradle imzasız derler (`ANDROID_UNSIGNED=1`), gizli değerler yalnız ayrı "İmzala"
  adımına (zipalign + apksigner, parola dosyadan) verilir; APK'nın SHA-256'sı sürüm notuna eklenir. Gizli değerlerden
  türeyen hiçbir şeyi (özet öneki, uzunluk) loga basma: depo herkese açık. Anahtarı kullanıcı GitHub'a ekler; oturum gizli değerlere yazamaz, anahtarı
  ekrana basma. Uygulama kimliği `io.github.n4cr0n.novelepub`, yalnız arm64.
- Bildirim yalnız iş sürerken (ön plan hizmetine iş başlayınca geçer, `MainActivity.onPause` → `syncNow`), iş bitince
  kalkar; uygulama kapalıyken bittiyse kapatılabilir "bitti" notu.
- Drive girişi Android'de de masaüstü istemcisiyle Chrome'da yapılır (gömülü WebView'de Google izin vermez); Google
  projesi "In production" olmalı yoksa giriş 7 günde düşer. Yedekten geri yükleme henüz yok.

## Yeni site eklerken
1. `novel_epub/sources/<site>.py`: `name`, `domains`; novel sayfası **ve** bölüm linkinden çalışsın; bölüm listesinin
   TAMAMI sırayla (sayfalı/ajax uçlarını bul); içerik seçicisi; `self.build_chapter(...)`.
2. `SOURCES`'a ekle. `tests/test_sources_sites.py`'ye uydurma ("Lorem") HTML ile ağsız test yaz (FakeFetcher deseni).
3. Canlı doğrulamada yalnız sayı yazdır (bölüm sayısı, ilk/son başlık, bir bölümün paragraf/karakter sayısı).
   **Bölüm metnini ekrana, teste ya da commit'e koyma** (telif).
4. Uygulamada "Siteyi test et" ile kullanıcıya da denet.

## Kararlar (kullanıcı)
- Ayrı depo; PC'de masaüstü uygulaması (pencere, konsol yok). Ad: "WebNovel Downloader & Translator".
- Yapay zekâ: Vercel AI SDK yerine LiteLLM seçildi, boyut için LiteLLM'in yerine aynı arayüzlü `llm.py` yazıldı. Kullanıcı yalnız anahtar yapıştırır; sağlayıcı ve
  modeller otomatik bulunur, kullanıcı işaretler, sıra otomatik en iyiden kötüye.
- Ücretsiz kota model başına (ör. gemini-3.8-flash günde 20 istek, 3.x Flash Lite 500). Önerilen zincir:
  `gemini-3.8-flash, gemini-3.6-flash, gemini-3-flash, gemini-2.5-flash, gemini-3.5-flash-lite, gemini-3.1-flash-lite`
  (adları Ayarlar → Listele doğrular; olmayan ad atlanır). Argon/Pro ücretsiz katmanda kapalı.
- Sıcaklık 0.7 (redaksiyon ≤0.5), düşünme "orta", redaksiyon varsayılan açık ve **tek geçiş** (2026-11-26 denemesi: aynı
  kalite, yarı istek; `Options.one_pass`, `Translator.self_edit` → SELF_EDIT_RULES çeviri istemine eklenir, ayrı edit_batch yok;
  CLI `--iki-gecis` eski düzen). Tek geçiş sayıları yazıyla yazabiliyor: sayı denetimi Türkçe yazılışı kabul eder (`tr_number_words`). Hata olunca durma; yalnız tüm modellerin
  günlük kotası bitince ya da anahtar geçersizse dur.
- Türkçe: anlatım -dı/-di, "-maktadır" yok; sen/siz tablosu ilk kayıtta sabit; "Book N Chapter M" → "Cilt N Bölüm M".
- Kod imzalama yok (Azure Artifact Signing Türkiye'den bireysel alınamıyor; SignPath için depo açık kaynak olmalı).
- Stellar Transformations için kullanıcının sözlüğü/talimatı uygulamada (Kitaplığım) duruyor.

## Açık işler
- Kullanıcının okuduğu siteler: telefon root'lu değil; Brave geçmişinde "chapter/novel/bölüm" aramasının ekran
  görüntülerinden ya da PC'deki "Bu PC'yi tara" sonucundan gelecek listeye göre site eklentileri eklenecek.
- Gerçek Gemini ile toplu çeviri/redaksiyon/hitap tablosunun kalitesi kullanıcıdan gelen örneklerle izlenmeli.
- novelbin canlı doğrulanmadı (sunucudan da 503). Desteklenmeyen (2026-11): novelfire (bölüm sayfası 403), scribblehub/
  novelupdates/ranobes/novelhall (Cloudflare), wtr-lab/wuxiaworld/webnovel (metin JS/şifreli API), lightnovelpub.vip,
  mtlnovels (JS). Bunların korumasını aşmaya çalışma.
- Sunucuda `denetle.sh <url> [ilk son]` bitmiş kitabı denetler (anahtarı kuyruk.sh'den okur, `denetim.log`);
  Cosmic'in denetim öncesi yedeği `yedek-cosmic-2026-11-19/`.
- Kullanıcının 8 GB Ubuntu sunucusunda `builds/novel-epub/kuyruk.sh` çeviri kuyruğu çalışıyor (kitaplar.txt; `tamam.py`
  bitmemiş ya da kaynak dilde paragraf kalmış bölümleri `ceviri_eski/`'ye alıp yeniden çevirtir; bitmeyince 1 saat bekler).
  Süreç öldürürken `pkill -f` kullanma (kendi kabuğunu da vurur), PID ver. Kuyruk 2026-11-30'dan beri systemd servisi
  (`novel-kuyruk.service`, Restart=always, açılışta başlar; DevSpace yeniden başlayınca ölmüyor): kuyruk.sh'yi elle
  başlatma, değişiklikten sonra `systemctl restart novel-kuyruk`. Süren seriler (2026-12-17, kullanıcı saat başı istedi): `novel-yeni-bolum.timer` (saat başı) → `yeni_bolum.sh`: kitaplar.txt'te indirilmiş ve künyesi "Completed" olmayan kitapların bölüm listesine bakar (`indir.py <link> yeni`: yapay zekâ yok, liste büyümediyse hiçbir dosyaya dokunmaz; büyüdüyse kitap.json + yeni ham bölümler, çıkış 3) ve, çevrilmemiş bölümü ≤100 ise (`eksik_say.py`; 2026-12-22: eşik yokken hiç çevrilmemiş Supreme Magus ve Trash of the Count's Family baştan sona öne geçip Shadow Slave'i 387'de bırakmıştı), linki `oncelik.txt`'ye yazar; `kuyruk.sh` her kitaptan önce `oncelikli()` ile bunları çevirir (bitenler listeden çıkar). tamam.py'deki eski 12 saat kuralı kaldırıldı. Toplu indirme: `indir_hepsi.sh` (`systemd-run --unit=novel-indir`, disk %97'de durur, `indir.log`). 2026-12-17: kitaplar.txt'e Shadow Slave (2026-12-22'de listenin en başına alındı; 3277 bölüm, sürüyor) + 50 popüler kitap (freewebnovel en popüler + kullanıcı zevki; Against the Gods ve A Record of a Mortal's Journey novelfull'dan; Desolate Era/Snow Eagle Lord/Mushoku Tensei bulunamadı) eklendi, toplam 97; disk 2026-12-19'da %97'ye varıp indirmeyi durdurdu, 2026-12-22'de %84 (13 GB boş), indirme yeniden başlatıldı. Sitede favori/okuyor bildirimleri zaten var. Masaüstü uygulamasında otomatik takip yok (aynı linkle Başlat yeni bölümleri alır). Bellek: 29 Kas'ta OOM öldürdü (shingle önbelleği
  50 bin girdi ~2,4 GB) → önbellek 4096.
- Exe boyutu: Python + PyInstaller ile taban ~12–14 MB görünüyor; ≤10 MB için Rust/Tauri (+ wreq) yeniden yazımı tartışıldı.
