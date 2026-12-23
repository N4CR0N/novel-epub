"""Türkçe dil bilgisi başvurusu ve web novel kalıp sözlüğü (yalnız hedef Türkçe iken kullanılır).

Kaynaklar: TDK Yazım Kılavuzu ve noktalama kuralları; GECTurk'ün (Kara vd. 2023) TDK'den derlediği yazım kuralı
sınıfları (bağlaç de/da/ki, yardımcı fiillerin yazımı, birleşik fiiller, kalıplaşmış bitişik zamirler, yabancı
kelimeler); çeviri kokusu üzerine Türkçe çeviribilim çalışmaları. Kalıp sözlüğü İngilizceden (Çince/Korece
web romanlarının İngilizce çevirilerinden) Türkçeye sık yapılan kelimesi kelimesine çeviri hatalarına karşıdır:
istemin tamamına değil, yalnız o paketin kaynağında geçen kalıplar eklenir (bağlam içi örnekle deyim çevirisi
araştırmalarda en çok kazandıran yöntem; istek başına birkaç yüz token).
"""
from __future__ import annotations

import re

# Çeviri istemine (TURKISH_RULES'un sonuna) eklenen kapsamlı dil bilgisi başvurusu.
GRAMMAR = """
Türkçe dil bilgisi başvurusu (her cümlede uygula):
D1. Ses uyumu: ekler büyük ve küçük ünlü uyumuna göre seçilir (kitapta, evde, adamın, gelince). Yabancı ve Çince adlara gelen ek, adın yazılışına değil okunuşuna göre seçilir: Lin'in, Wang Lin'e, Meng Chuan'ın, Myriad Star'a, Fiend Eye'ın, North Sense'in, Klein'ın, Shaw'a. Özel adlarda ünsüz yumuşaması yazılmaz (Ahmet'e, Mehmet'in); sıradan kelimelerde yazılır (kitap → kitabı, ağaç → ağacı, renk → rengi, kanat → kanadı).
D2. Kesme işareti: yalnız özel adlara gelen çekim ekleri ayrılır (Pekin'de, Usta Chen'in). Kurum/tarikat adlarında ek, adın son kelimesine kesmesiz bitişir (Kılıç Tarikatına, Gök Sarayından). Yapım eki ve çoğul ekinden sonra kesme yok (Pekinli, Çinliler). Unvan + ad öbeğinde kesme en sondaki ada gelir (Kral Wu'nun). Sıra sayısından ve sayılardan sonra gelen ek kesmeyle ayrılır (3'te, 1990'larda).
D3. Bağlaç "de/da" her zaman ayrı yazılır ve ünlü uyumuna girer ama ünsüz benzeşmesine girmez (Ben de geldim, kitap da). Bulunma eki bitişiktir (evde, kitapta). Ayırt etmek için: "de" çıkarılınca cümle bozulmuyorsa bağlaçtır, ayrı yazılır.
D4. Bağlaç "ki" ayrı yazılır (Bil ki, Öyle yorgundu ki, Demek ki). Sıfat yapan "-ki" bitişiktir (evdeki, yarınki, onunki, benimki). Kalıplaşmış olanlar bitişik: belki, çünkü, sanki, oysaki, halbuki, mademki, meğerki. Ünlü uyumuna girmez, yalnız bugünkü, dünkü, öbürkü uyar.
D5. Soru eki "mi" ayrı yazılır, uyuma girer, kendinden sonraki ekler ona bitişir (Geldin mi? Gelecek misin? Güzel miydi? Sen de mi?). Soru eki soru sözcüklü cümlede kullanılmaz ("Nereye gidiyorsun?" doğru, "Nereye mi gidiyorsun?" yalnız yankı sorusunda).
D6. "-ken", "ile/-le", "ise/-se", "idi/-di", "imiş/-miş" bitişik ya da ayrı yazılabilir; bitişince uyuma girer (giderken, kılıçla, oysa, gelmişti). Ünlüyle biten kelimede y kaynaştırması gelir (odayla, kapıyken).
D7. Yardımcı fiiller: etmek/olmak/eylemek ses değişimi olmayan kelimeyle ayrı yazılır (yardım etmek, kabul etmek, arz etmek, terk etmek, yok olmak, sabit kalmak); ses düşen ya da türeyen kelimeyle bitişik yazılır (affetmek, hissetmek, kaybetmek, sabretmek, emretmek, reddetmek, zannetmek, şükretmek, kaybolmak, seyretmek).
D8. Birleşik fiiller: -ebil, -ıver, -egel, -edur, -ekal, -eyaz bitişik (görebildi, yapıverdi, bakakaldı, uyuyakaldı, düşeyazdı). Tezlik/yeterlilik dışındaki fiil öbekleri ayrı (çekip gitti, koşup geldi).
D9. Bitişik ve ayrı yazımlar: hiçbir, hiçbiri, birkaç, birçok, birbiri, herhangi, birdenbire, bugün, veya, biraz, bazen, şimdilik; ayrı: her şey, bir şey, hiçbir şey, her biri, her zaman, her yer, hiç kimse, şu an, bir gün, bir an, bir daha, pek çok, ya da, ne var ki, ne yazık ki, tabii ki. Pekiştirmeler bitişik (bembeyaz, kapkara, sapasağlam, yemyeşil, tertemiz, büsbütün). İkilemeler ayrı ve virgülsüz (yavaş yavaş, er geç, çoluk çocuk, ağlaya ağlaya).
D10. Sık yanlışlar: yanlış (yalnış değil), yalnız (yanlız değil), herkes (herkez değil), şoför, unvan, orijinal, maalesef, tabii, kirpik, egzoz, sürpriz, kafatası, yüzyıl, öğle (vakit) / öyle (biçim), hâlâ (henüz) / hala (babanın kız kardeşi), ama (fakat) / âmâ (kör). Şapka yalnız anlam ayırt etmek için (hâlâ, âlem, kâr, rüzgâr gibi yerleşik olanlar).
D11. Sayılar: romanda küçük ve yuvarlak sayılar yazıyla (üç adam, yüz yıl, on bin yıl); büyük, kesin ve teknik sayılar rakamla (3.287 ruh taşı); sayılar ayrı yazılır (on bin, yüz yirmi üç); sıra sayıları yazıyla ya da noktalı rakamla (üçüncü, 3.); kesirler yazıyla (üçte biri, yarısı, dörtte üçü).
D12. Çokluk: sayı sıfatı ve "birçok, birkaç, pek çok, bütün" ile çoğul eki kullanılmaz (üç adam, birçok öğrenci; "üç adamlar", "birçok öğrenciler" yanlış). İnsan topluluğu öznesinde yüklem tekil kalabilir (Askerler geri çekildi). Cansız çoğul öznenin yüklemi tekil olur (Kılıçlar parladı).
D13. Büyük harf: cümle başı, özel adlar ve özel adın önündeki unvan büyük (Kral Wu, Usta Chen, Patrik Yun); yalnız kullanılan unvan küçük (kral geldi, usta gülümsedi). Gün, ay, yön adları cümle içinde küçük. Tarikat, âlem, kademe ve teknik adları özel ad gibi her kelimesi büyük (Altın Çekirdek, Göksel Kılıç Tarikatı).
D14. Söz dizimi: yüklem sondadır; anlatıda devrik cümle kurma, diyalogda doğal konuşma için olabilir. Vurgulanan öge yüklemden hemen önce gelir. Uzun İngilizce cümleyi iki üç Türkçe cümleye bölmekten çekinme; "ki"li yan cümle yerine sıfat-fiil kullan (gördüğü adam, geldiği gün).
D15. Anlatım bozukluklarından kaçın: gereksiz sözcük (geri iade, yeniden tekrar, kısaca özetle, en son → son, karşılıklı paslaşmak), özne-yüklem uyumsuzluğu, ortak öge yanlışı ("Onu sevdi ve güvendi" → "Onu sevdi ve ona güvendi"), aynı cümlede aynı kelimenin tekrarı, anlamca çelişen sözcükler ("kesinlikle belki").
D16. Ünlem ve yansıma sesler Türkçe yazılır: Hmph/Humph → Hıh, Tsk → Cık (ya da Tıh), Huh? → Ha?, Hm → Hım, Ahem → Öhöm, Pfft → Pff, Hehe/Haha olduğu gibi, Ugh → Of / Ah, Ouch → Ay / Ah, Wow → Vay, Boom → Bum / Güm, Bang → Pat / Güm, Crack → Çat, Swish/Whoosh → Vın / Fış, Thud → Güm, Rumble → Gürültü / gümbürtü, Drip → Damla damla. Tekrarlanan harfle uzatmayı abartma (Aaah yerine Aah).
D17. Hitap: Türkçede hitap virgülle ayrılır (Usta, lütfen bekleyin.). "Mr./Mrs./Miss X" → "X Bey / X Hanım" (genç kadına "Hanım" ya da yalnız ad), "Sir" → "efendim" (kılıçlı şövalye için "Sör X"), "Young Master" → "Genç Efendi", "Your Majesty" → "Majesteleri", "Your Highness" → "Yüce Prens", "Prensim" (soyluya göre), "Your Excellency" → "Ekselansları". Aynı karakter için kitap boyunca aynı hitap.
D19. Konuşma dili ve anlatı dili ayrıdır: anlatı sade ve çağdaş; diyalogda karakterin sesi korunur (yaşlı bir usta ağırbaşlı ve resmî ama bugünün Türkçesiyle konuşur, sokak çocuğu argo ve kısa konuşur, kibirli genç efendi küçümseyici konuşur). Küfür ve hakaret kaynaktaki sertlikte kalır, ne yumuşatılır ne ağırlaştırılır ("Damn it" → "Lanet olsun", "bastard" → "piç/alçak" bağlama göre, "brat" → "velet").
D18. Dolgu sözcükler: "Actually" her yerde "aslında" değildir (çoğu yerde atılır); "Just" → "sadece" yerine bağlama göre "az önce / tam / yalnızca / öylece"; "Even" → "bile"; "Still" → "hâlâ / yine de"; "Then" → çoğunlukla bağlaçla ("Sonra" her cümlenin başında olmaz); "Suddenly" → bir paragrafta bir kez ve "birden" de olabilir; "Couldn't help but" → "kendini tutamadı / elinde olmadan" ya da doğrudan fiil; "began to" → çoğu yerde doğrudan fiil ("ağlamaya başladı" yerine bağlama göre "ağladı"); "slowly" → "yavaşça"; "nodded" → "başını salladı"; "shook his head" → "başını iki yana salladı".
"""

# Redaksiyon/onarım istemine eklenen kısa hâl.
GRAMMAR_SHORT = (" Dil bilgisi: ekler okunuşa göre uyumlu (Lin'in, Myriad Star'a); bağlaç de/da/ki ve soru eki mi ayrı; "
                 "affetmek/hissetmek/kaybetmek bitişik, yardım etmek/kabul etmek ayrı; sayı sıfatı ve birçok/birkaç ile "
                 "çoğul eki yok; özel addan önceki unvan büyük harf, tek başına küçük; gereksiz sözcük ve tekrar yok; "
                 "ünlemler Türkçe (Hmph → Hıh, Tsk → Cık).")


# (kaynakta aranacak kalıp, Türkçe karşılık/uyarı). Kalıplar İngilizce kaynak metinde büyük/küçük harf duyarsız aranır.
IDIOMS: list[tuple[str, str]] = [
    # Web novel (Çin/Kore) kalıpları
    (r"\b(court(s|ed|ing)?|seek(s|ing)?|ask(s|ing)? for) death\b", "courting/seeking death → \"Canına mı susadın?\", \"ölümüne susamış\", \"ölümle oynuyor\" (\"ölüm arıyorsun\" değil)"),
    (r"\btoad\b.{0,40}\bswan\b", "a toad lusting after swan meat → \"kurbağanın kuğuya göz dikmesi\" ya da anlamca: \"boyundan büyük işlere kalkışmak\", \"haddini aşmak\""),
    (r"\bdoesn'?t know the (height|vastness) of (the )?heavens?( and| or)( the)? (depth|thickness) of (the )?earth\b|\bheight of heaven and (depth|thickness) of earth\b", "not know the height of heaven and depth of earth → \"haddini bilmemek\", \"burnu büyük\""),
    (r"\beyes? (are |is |were |was )?(grow(n|s)? |placed )?(on|above|atop) (the top of )?(his|her|their) heads?\b|\beyes on top of (his|her) head\b", "eyes above one's head → \"burnu havada\", \"kimseyi beğenmeyen\", \"gözü kimseyi görmüyor\""),
    (r"\b(slap(ped|ping|s)? (him|her|them|me|you|my|his|her|their)? ?(in the |on the )?face|face[- ]slap(ping)?)\b", "face-slapping → (mecazsa) \"rezil etmek\", \"yüzüne çarpmak\", \"ağzının payını vermek\"; gerçek tokat değilse \"tokat\" yazma"),
    (r"\b(lose|lost|losing|save|saved|saving|give|gave|giving) (some )?face\b|\bno face left\b", "lose/save/give face → \"rezil olmak / itibarını kurtarmak / itibar göstermek, hatırını saymak\" (\"yüz kaybetmek\" değil)"),
    (r"\bcup(ped|s|ping)? (his|her|their|one'?s)? ?(fists?|hands)\b|\bfist[- ]and[- ]palm salute\b", "cupped his fists (in salute) → \"yumruğunu avucuna dayayıp selam verdi\" ya da \"ellerini birleştirip selam verdi\""),
    (r"\bkowtow(ed|ing|s)?\b", "kowtow → \"yere kapanıp alnını yere vurdu\", \"secdeye kapandı\" (bağlama göre)"),
    (r"\b(time it takes to burn an? |an? |one )?(incense stick|stick of incense)('s)? (time|worth)?\b", "an incense stick's time → \"bir tütsü yanacak kadar zaman\" ya da yaklaşık süre (\"yarım saat kadar\")"),
    (r"\b(cup of tea'?s? time|time (it takes )?to drink a cup of tea)\b", "a cup of tea's time → \"bir çay içimi kadar süre\", \"birkaç dakika\""),
    (r"\bscalp(s)? (went |turned |grew )?numb\b", "his scalp went numb → \"tüyleri diken diken oldu\", \"ensesinden soğuk bir ürperti geçti\""),
    (r"\bpupils? (shrank|contracted|constricted|narrowed)\b", "his pupils shrank → \"gözbebekleri daraldı\" ya da şaşkınlıkta \"gözleri irileşti\" (\"büzüldü\" değil)"),
    (r"\bcorners? of (his|her|their) (mouth|lips?) (twitched|curled|rose|raised|lifted)\b", "the corners of his mouth twitched/curled → \"dudağının kenarı seğirdi\" / \"dudağının kenarı kıvrıldı\", gülümseme ise \"hafifçe gülümsedi\""),
    (r"\b(grit(ted)?|clench(ed)?|gnash(ed)?) (his|her|their|my) teeth\b", "gritted his teeth → \"dişlerini sıktı\" (öfke/kararlılık); \"gıcırdattı\" yalnız gerçekten ses varsa"),
    (r"\b(snort(ed)? coldly|cold(ly)? snort(ed)?|cold harrumph|harrumph(ed)?)\b", "snorted coldly → \"soğuk bir sesle 'Hıh!' dedi\", \"burnundan soludu\""),
    (r"\b(\w+ )?(was|were|is|are|be|been|stood|sat) (completely |utterly )?(dumbfounded|stupefied|dumbstruck|flabbergasted)\b", "dumbfounded → \"donakaldı\", \"ağzı açık kaldı\", \"şaşkınlıktan dili tutuldu\""),
    (r"\bjaw(s)? (dropped|fell|hit the floor)\b", "his jaw dropped → \"ağzı açık kaldı\""),
    (r"\b(at|was|were|left|rendered) (a loss for words|speechless)\b", "speechless → \"söyleyecek söz bulamadı\", \"dili tutuldu\""),
    (r"\bcold sweat\b", "cold sweat → \"soğuk ter\" (\"soğuk terler döktü\", \"alnında soğuk terler belirdi\")"),
    (r"\b(took|take|taking) a deep breath\b", "took a deep breath → \"derin bir nefes aldı\" (her paragrafta tekrarlanmasın)"),
    (r"\bheart (skipped a beat|sank|leapt|jumped)\b", "heart skipped a beat / sank / leapt → \"yüreği hop etti\" / \"yüreği ağzına geldi\", \"içi çekildi\" / \"yüreği sevinçle çarptı\""),
    (r"\b(his|her|their) eyes (lit up|brightened|shone)\b", "his eyes lit up → \"gözleri parladı\""),
    (r"\b(face|expression) (darkened|turned dark|sank|changed drastically|changed greatly|turned ugly)\b", "his face darkened / changed greatly → \"yüzü karardı\", \"yüzünün rengi attı\" (korku), \"yüzü asıldı\" (öfke)"),
    (r"\b(face|complexion) (turned|went) (pale|white|ashen)\b", "his face went pale → \"benzi attı\", \"bembeyaz kesildi\""),
    (r"\bblood (boil(ed|ing)?|surged|churned)\b", "his blood boiled → \"kanı beynine sıçradı\", \"öfkeden kudurdu\" (kan gerçekten değilse)"),
    (r"\bspat out (a mouthful of )?(fresh )?blood\b|\b(cough(ed)?|vomit(ed)?) (up |out )?(a mouthful of )?blood\b", "spat out a mouthful of blood → \"ağzından bir yudum kan boşandı\", \"kan kustu\""),
    (r"\b(an? )?ant(s)?\b.{0,30}\b(crush|squash|trample|step on)", "crush him like an ant → \"karınca gibi ezmek\" (deyim Türkçede de doğal)"),
    (r"\b(is|are|was|were) (just|merely|only) (an? )?ants?\b", "you are just an ant → \"senin gibi bir karınca\", \"benim gözümde bir karıncasın\""),
    (r"\bfrog (at|in) the bottom of (a|the) well\b", "a frog at the bottom of a well → \"kuyudaki kurbağa\" (dar görüşlü); ilk geçişte \"dünyayı kuyusundan ibaret sanan kurbağa\""),
    (r"\bhumph\b|\bhmph\b", "Hmph/Humph → \"Hıh!\""),
    (r"\btsk\b", "Tsk → \"Cık\" ya da \"Tıh\""),
    (r"\bjunior (brother|sister)\b|\bsenior (brother|sister)\b", "senior/junior brother/sister (tarikat) → \"Kıdemli Kardeş X / Küçük Kardeş X\" ya da hitapta \"ağabey/abla\"; kitap boyunca aynı biçim"),
    (r"\b(this|the) (young master|lord|king|emperor|venerable|seat|daddy|lady)\b(?= (will|is|has|shall|won'?t|wants?|doesn'?t|am|was))", "\"This young master/king/lord will…\" (kendinden üçüncü kişi gibi söz etme) → \"Ben…\" ya da kibir varsa \"Bu genç efendi…\" tutarlı biçimde"),
    (r"\b(a|the) (blink|flash|twinkling) of an eye\b", "in the blink of an eye → \"göz açıp kapayıncaya kadar\""),
    (r"\b(in )?an instant\b|\bin a split second\b", "in an instant → \"bir anda\", \"anında\""),
    (r"\b(the )?next moment\b", "the next moment → \"hemen ardından\", \"bir an sonra\" (\"bir sonraki an\" değil)"),
    (r"\bat this (moment|time)\b", "at this moment → \"o sırada\", \"tam o anda\" (anlatıda \"şu anda\" değil)"),
    (r"\bcouldn'?t help but\b|\bcould not help but\b|\bcouldn'?t help (\w+ing)\b", "couldn't help but X → \"kendini X'mekten alamadı\", \"elinde olmadan X\" ya da doğrudan fiil (\"yardım edemedi\" değil)"),
    (r"\b(sweep|swept|sweeping) (his|her|their) (gaze|eyes) (over|across)\b", "swept his gaze over → \"gözlerini … üzerinde gezdirdi\""),
    (r"\b(his|her|their) gaze (fell|landed) on\b", "his gaze fell on → \"bakışları …'e takıldı\""),
    (r"\bshrug(ged)?\b", "shrugged → \"omuz silkti\""),
    (r"\brolled (his|her|their) eyes\b", "rolled his eyes → \"gözlerini devirdi\""),
    (r"\braised (an|one|his|her) eyebrows?\b", "raised an eyebrow → \"kaşını kaldırdı\""),
    (r"\b(pursed|pressed) (his|her|their) lips\b", "pursed her lips → \"dudaklarını büzdü\" / \"dudaklarını birbirine bastırdı\""),
    (r"\bclicked (his|her|their) tongue\b", "clicked his tongue → \"dilini şaklattı\", \"cıkladı\""),
    (r"\b(let out|heaved) a (long |deep |soft )?sigh\b|\bsighed\b", "sighed → \"iç geçirdi\", \"derin bir iç çekti\""),
    (r"\b(burst|broke) (out )?(into )?laughter\b|\blaughed out loud\b", "burst out laughing → \"kahkahayı bastı\", \"gülmeye başladı\""),
    (r"\b(smirk(ed)?)\b", "smirked → \"sırıttı\", \"alaycı bir şekilde gülümsedi\""),
    (r"\bsneer(ed|ing)?\b", "sneered → \"küçümseyerek güldü\", \"dudak büktü\""),
    (r"\b(gulp(ed)?|swallowed hard)\b", "gulped → \"yutkundu\""),
    (r"\bdrew a sharp breath\b|\bsucked in a (sharp |cold )?breath\b|\bgasped\b|\bcold air\b", "sucked in a cold breath → \"soluğu kesildi\", \"derin bir nefes çekti\", \"nefesi tıkandı\""),
    (r"\b(goosebumps|hair(s)? (stood|standing) on end)\b", "hair stood on end → \"tüyleri diken diken oldu\""),
    (r"\b(chill|shiver) (ran|went) (down|up) (his|her|their) spine\b", "a chill ran down his spine → \"sırtından soğuk bir ürperti geçti\""),
    (r"\b(teeth|fists?) (were )?(clenched|tightened)\b|\bclenched (his|her|their) fists?\b", "clenched his fists → \"yumruklarını sıktı\""),
    (r"\b(was|were|felt) (stunned|taken aback)\b", "was stunned / taken aback → \"afalladı\", \"şaşırıp kaldı\""),
    (r"\bfrowned\b|\bknit (his|her|their) brows\b|\bbrows? (furrowed|knitted)\b", "frowned / knit his brows → \"kaşlarını çattı\""),
    (r"\b(with|in) (a|one) (single )?breath\b", "in one breath → \"bir solukta\""),
    (r"\b(mountain|sea|ocean) of (corpses|blood)\b", "mountains of corpses and seas of blood → \"ceset yığınları, kan deryası\""),
    (r"\bbehind (his|her|their) back\b", "behind his back → \"arkasından\", \"gizlice\""),
    (r"\bkill(ed|ing)? two birds with one stone\b", "kill two birds with one stone → \"bir taşla iki kuş vurmak\""),
    (r"\b(a )?piece of cake\b", "a piece of cake → \"çocuk oyuncağı\""),
    (r"\b(the )?tip of the iceberg\b", "the tip of the iceberg → \"buzdağının görünen yüzü\""),
    (r"\bout of the blue\b", "out of the blue → \"birdenbire\", \"durduk yerde\""),
    (r"\bneedle in a haystack\b", "needle in a haystack → \"samanlıkta iğne aramak\""),
    (r"\bspill(ed)? the beans\b|\blet the cat out of the bag\b", "spill the beans → \"ağzından kaçırmak\", \"baklayı ağzından çıkarmak\""),
    (r"\bbite the bullet\b", "bite the bullet → \"dişini sıkmak\""),
    (r"\bhit the nail on the head\b", "hit the nail on the head → \"tam üstüne basmak\""),
    (r"\bbeat(ing)? around the bush\b", "beat around the bush → \"lafı dolandırmak\""),
    (r"\bcost(s)? an arm and a leg\b", "cost an arm and a leg → \"servet değerinde\", \"dünyanın parası\""),
    (r"\bpull(ing)? (my|your|his|her) leg\b", "pulling my leg → \"benimle dalga geçmek\""),
    (r"\badd(ed|ing)? fuel to the fire\b|\bpour(ed|ing)? oil on the fire\b", "add fuel to the fire → \"yangına körükle gitmek\""),
    (r"\bthe last straw\b", "the last straw → \"bardağı taşıran son damla\""),
    (r"\bturn(ed)? a blind eye\b", "turn a blind eye → \"göz yummak\""),
    (r"\bjump(ed|ing)? to conclusions\b", "jump to conclusions → \"aceleyle hüküm vermek\""),
    (r"\bkeep an eye on\b", "keep an eye on → \"göz kulak olmak\", \"gözünü ayırmamak\""),
    (r"\bcold feet\b", "get cold feet → \"son anda cesaretini yitirmek\""),
    (r"\bkick(ed)? the bucket\b", "kick the bucket → \"nalları dikmek\""),
    (r"\bonce bitten,? twice shy\b", "once bitten twice shy → \"sütten ağzı yanan yoğurdu üfleyerek yer\""),
    (r"\bwouldn'?t hurt a fly\b", "wouldn't hurt a fly → \"karıncayı bile incitmez\""),
    (r"\bbreak(ing)? the ice\b", "break the ice → \"buzları eritmek\""),
    (r"\bunder the weather\b", "under the weather → \"keyifsiz\", \"rahatsız\""),
    (r"\bin the same boat\b", "in the same boat → \"aynı gemideyiz\""),
    (r"\bplay(ing|ed)? with fire\b", "playing with fire → \"ateşle oynamak\""),
    (r"\bthe apple of (my|his|her) eye\b", "the apple of my eye → \"gözümün bebeği\""),
    (r"\bspeak of the devil\b", "speak of the devil → \"iti an, çomağı hazırla\""),
    (r"\bover my dead body\b", "over my dead body → \"cesedimi çiğnemeden olmaz\""),
    (r"\bcall(ed)? it a day\b", "call it a day → \"bugünlük bu kadar demek\""),
    (r"\b(let|letting) (him|her|them|you) off the hook\b", "let him off the hook → \"yakasını bırakmak\""),
    (r"\b(old|young) (fox|monster|freak)\b", "old fox / old monster → \"kurnaz tilki\", \"yaşlı canavar\" (yaşlı ama korkunç güçlü biri)"),
    (r"\b(hidden|crouching) (dragons?|tigers?)\b", "hidden dragons, crouching tigers → \"gizli ustalar\", \"kim bilir kimler var\""),
    (r"\bdragon (in|among) (men|humans)\b", "a dragon among men → \"insanların arasında bir ejderha\", \"eşsiz biri\""),
    (r"\bgreen (with envy|-eyed)\b|\bred[- ]eyed\b.{0,20}\bjealous", "green with envy / red-eyed → \"kıskançlıktan çatlamak\", \"gözü dönmek\""),
    (r"\bsaid (coldly|indifferently|calmly|faintly|lightly)\b", "said coldly/faintly → \"soğuk bir sesle\", \"umursamazca\", \"sakin bir sesle\", \"hafifçe\" (\"zayıfça\" değil)"),
    (r"\bfaint(ly)? (smile|smiled)\b|\bsmiled faintly\b", "smiled faintly → \"hafifçe gülümsedi\""),
    (r"\bthe atmosphere (became|turned|grew) (tense|awkward|heavy|solemn)\b", "the atmosphere grew tense/awkward → \"ortam gerildi\", \"hava ağırlaştı\", \"ortamı garip bir sessizlik kapladı\""),
    (r"\bsilence (fell|descended)\b|\b(dead|deathly|pin-drop) silence\b", "a deathly silence → \"çıt çıkmadı\", \"ölüm sessizliği çöktü\""),
    (r"\b(you|he|she) (asked for it|had it coming)\b", "you asked for it → \"kendin istedin\", \"hak ettin\""),
    (r"\bwhat the (hell|heck|fuck)\b", "what the hell → \"Bu da ne böyle?\", \"Ne halt…\" (sahnenin tonuna göre)"),
    (r"\b(damn it|dammit|darn it)\b", "damn it → \"Lanet olsun!\", \"Kahretsin!\""),
    (r"\b(no way|impossible)!", "No way!/Impossible! → \"Olamaz!\", \"İmkânsız!\""),
    (r"\b(reveal|show|display)(ed|ing|s)? (a |an )?(\w+ ){0,3}(smile|expression|look|sneer|grin|gaze|smirk)\b", "revealed a (bitter/strange) smile/expression → doğrudan fiil: \"acı acı gülümsedi\", \"yüzünde tuhaf bir ifade belirdi\" (\"bir ifade sergiledi\" değil)"),
    (r"\bclasped (his|her|their) (hands|fists) (at|to|toward)", "clasped his hands at X → \"ellerini birleştirip X'i selamladı\""),
    (r"\bfellow cultivators?\b", "fellow cultivator (aynı tarikattan olmayan kültivatöre hitap) → \"kültivatör dostum\", çoğulu \"kültivatör dostlarım\" (\"tarikattaş\" değil; sözlükteki karşılık önce gelir)"),
    (r"\bas expected\b", "as expected → \"beklendiği gibi\", \"tahmin ettiği gibi\""),
    # Çok anlamlı kelimeler: sözlükteki ilk anlam bu türde çoğu zaman yanlıştır
    (r"\b(an? |the |powerful |peak |top )?experts?\b", "expert (güçlü dövüşçü/kültivatör) → \"usta\", \"güçlü biri\", \"kudretli\" (\"uzman\" değil)"),
    (r"\b(a |the |dark |black |tall )?figures? (appeared|emerged|flashed|stood|shot)\b|\b(a|the) (blurry |dark |black )?figure\b", "figure (insan) → \"silüet\", \"karaltı\", \"biri\" (\"figür\" değil)"),
    (r"\b(the )?(seal|seals|sealing) (formation|technique|array|was|broke|on)\b|\bbroke the seal\b", "seal → \"mühür\" (\"fok\" değil)"),
    (r"\bfortuitous encounters?\b|\b(great |good )?fortune\b", "fortune / fortuitous encounter → \"kısmet\", \"talih\", \"büyük fırsat\"; para anlamındaysa \"servet\""),
    (r"\b(cultivation |higher |next |great )?realms?\b", "realm (kültivasyon aşaması) → \"aşama\", \"âlem\" (yer anlamında \"diyar\"); sözlükteki karşılık önce gelir"),
    (r"\bcomprehend(ed|ing|s)?\b|\bcomprehension\b", "comprehend (Dao/teknik) → \"kavramak\", \"anlamak\" (\"idrak etmek\" değil)"),
    (r"\b(sudden |an )?insights?\b|\benlighten(ed|ment)\b", "insight / enlightenment → \"kavrayış\", \"aydınlanma\""),
    (r"\b(divine|spiritual|godly|immortal) senses?\b|\bsensed\b","(divine/spiritual) sense → \"ilahi algı\", \"ruhsal algı\" (\"his\" değil); \"sensed\" → \"sezdi\", \"hissetti\""),
    (r"\bthe heavens?\b|\bheavens\b","the heavens → \"gökler\", \"gök\"; ünlemde \"Gökler adına!\"; Hristiyan \"cennet\" anlamı yok"),
    (r"\bbody\b.{0,40}\b(tempering|refining|cultivation)\b|\b(physical )?bod(y|ies) (tempering|refining|cultivation)\b", "body tempering/refining → \"beden güçlendirme\", \"beden arıtma\" (\"vücut temperleme\" değil)"),
    (r"\b(pill|medicinal) (furnace|cauldron)\b", "pill furnace → \"hap kazanı\", \"simya kazanı\""),
    (r"\b(inheritance|legacy)\b", "inheritance (usta/kadim mirası) → \"miras\""),
    (r"\b(present|presence)\b.{0,25}\b(everyone|all|elders?|disciples)\b|\beveryone present\b", "everyone present → \"orada bulunan herkes\", \"oradakilerin hepsi\" (\"mevcut herkes\" değil)"),
    (r"\bfellow\b(?! daoist)", "fellow → bağlama göre \"herif\", \"adam\", \"dostum\", \"arkadaş\""),
    (r"\b(little )?brat\b", "brat → \"velet\""),
    (r"\b(this |that )?(old geezer|old fogey|old thing)\b", "old geezer → \"moruk\", \"ihtiyar\""),
    (r"\b(young lady|missy|lass)\b", "young lady / lass → \"genç hanım\", \"kızım\" (konuşana göre)"),
    (r"\bjunior\b(?! (brother|sister))", "this junior (kendinden söz ederken) → alçakgönüllü bir tonla \"ben\" (\"bu naçiz\" gibi eski söz değil)"),
    (r"\bsenior\b(?! (brother|sister))", "senior (hitap) → \"büyüğüm\", \"kıdemli\", \"üstat\" (kitap boyunca aynı)"),
    (r"\bpowerhouses?\b", "powerhouse → \"güçlü\", \"kudretli usta\", \"zirvedeki güç\""),
    (r"\b(you|this|a|little|useless) (trash|waste|garbage|cripple)\b","trash/waste/cripple (aşağılama) → \"işe yaramaz\", \"beceriksiz\", \"sakat\" (bağlama göre)"),
    (r"\bspatial (ring|bag|storage)\b|\bstorage ring\b|\binterspatial ring\b", "spatial/storage ring → \"uzay yüzüğü\" (sözlükteki karşılık önce gelir)"),
    (r"\b(formation|array)s?\b", "formation/array (büyülü düzen) → \"dizi\", \"düzen\" (sözlükteki karşılık önce gelir; askerî düzen ise \"saf\")"),
    (r"\bintent\b", "sword/killing intent → \"kılıç iradesi\", \"öldürme niyeti\" (sözlükteki karşılık önce gelir)"),
]

_IDIOM_RX = [(re.compile(p, re.I), t) for p, t in IDIOMS if t]


def phrase_hints(text: str, limit: int = 24) -> list[str]:
    """Kaynak metinde geçen kalıpların Türkçe karşılıkları (en çok `limit`, ilk geçiş sırasıyla)."""
    if not text:
        return []
    found: list[tuple[int, str]] = []
    for rx, hint in _IDIOM_RX:
        m = rx.search(text)
        if m:
            found.append((m.start(), hint))
    found.sort()
    out, seen = [], set()
    for _, h in found:
        if h not in seen:
            seen.add(h)
            out.append(h)
    return out[:limit]
