"""
Kompaniya qadriyatlari va marketing bazasi uchun tayyor matnlar.

  • TEMPLATE — yangi restoran «Namuna bilan boshlash»ni bossa: missiya, vizyon, 6 ta qadriyat, madaniyat (keyin o'zgartiradi).
  • VALUES_SAMPLES — ichki qoidalar (korporativ kodeks, ichki mehnat tartibi, rag'bat va javobgarlik …) namunalari.
  • MARKETING_SAMPLES — marketing bazasi namunalari (aksiya, kampaniya, kontent-reja, brend …).
  • DOC_MAP — «Hujjatlar xaritasi»: kompaniyaning 12 ta asosiy hujjati va ular RestoPOS'ning qaysi bo'limida yuritiladi.

Namunalar formati kb.EXTRA bilan bir xil: (tayyor bo'lim kodi, mavzu, nomi, qatorlar, hamma uchunmi, rollar).
«# » bilan boshlangan qator — sarlavha, qolgani — band (qadam).
"""
from __future__ import annotations

ALL = True

TEMPLATE: dict = {
    "slogan": "Mazali taom, toza joy, samimiy xizmat",
    "mission": "Har bir mehmonga sifatli, mazali va xavfsiz taomni tez va samimiy xizmat bilan taqdim etish.",
    "vision": "Shahrimizdagi eng ishonchli va eng yaxshi ko'riladigan oilaviy restoranlar tarmog'iga aylanish.",
    "culture": "\n".join([
        "Mehmon — eng muhim odam: u bizga maosh to'laydi.",
        "Xatoni yashirmaymiz — aytamiz va birga tuzatamiz.",
        "Yangi xodimga yordam beramiz: hammamiz ham bir kun yangi bo'lganmiz.",
        "Rahbar avval o'zi namuna ko'rsatadi.",
        "Yaxshi ishni ko'pchilik oldida maqtaymiz, kamchilikni yolg'iz gaplashamiz.",
    ]),
    "values": [
        {"icon": "🤝", "title": "Halollik", "text": "Mehmonga, hamkasbga va kompaniyaga rost gapiramiz. Pul, mahsulot va vaqtga halol munosabatdamiz.",
         "do": ["Xato qilsangiz — darhol menejerga ayting", "Kassadagi har so'mni chek bilan o'tkazing"],
         "dont": ["Mehmonga «tayyor» deb hali tayyor bo'lmagan taomni aytish", "Mahsulotni ruxsatsiz olib ketish"]},
        {"icon": "🙏", "title": "Mehmonga hurmat", "text": "Har mehmonni uyimizga kelgan aziz mehmondek kutib olamiz va kuzatamiz.",
         "do": ["30 soniyada salomlashing", "Shikoyatni oxirigacha tinglang va uzr so'rang"],
         "dont": ["Mehmon bilan bahslashish", "Mehmon oldida telefon bilan band bo'lish"]},
        {"icon": "✨", "title": "Sifat va tozalik", "text": "Taom har safar bir xil mazada chiqadi. Oshxona va zal doim toza.",
         "do": ["Tex-karta bo'yicha tayyorlang", "Ish joyini har soatda tartibga keltiring"],
         "dont": ["Muddati o'tgan mahsulot ishlatish", "«Bir marta mayli» deb standartni buzish"]},
        {"icon": "⚡", "title": "Tezlik", "text": "Mehmon vaqtini qadrlaymiz: buyurtma, taom va hisob — kutdirmasdan.",
         "do": ["Taom chiqish vaqtini kuzating", "Bo'sh vaqtda keyingi smenaga zagotovka qiling"],
         "dont": ["Tayyor taomni stolga olib bormay turish"]},
        {"icon": "👥", "title": "Jamoaviylik", "text": "Bitta jamoamiz: smena, bo'lim va filialdan qat'i nazar bir-birimizga yordam beramiz.",
         "do": ["Navbat bo'lsa — kassaga yoki zalga yordamga chiqing", "Smenani toza va to'liq topshiring"],
         "dont": ["«Bu mening ishim emas» deyish", "Hamkasbni boshqalar oldida tanqid qilish"]},
        {"icon": "🎯", "title": "Mas'uliyat", "text": "O'z ishimiz natijasi uchun o'zimiz javob beramiz va va'dani bajaramiz.",
         "do": ["Ishga vaqtida keling", "Vazifani muddatida bajaring yoki oldindan ayting"],
         "dont": ["Aybni boshqaga ag'darish"]},
    ],
}

VALUES_SAMPLES: list[tuple] = [
    ("v_philosophy", "Missiya va vizyon", "Kompaniyamiz falsafasi", [
        "# Missiya — nima uchun ishlaymiz",
        "Har bir mehmonga sifatli, mazali va xavfsiz taomni tez va samimiy xizmat bilan taqdim etish.",
        "# Vizyon — qayerga intilamiz",
        "Shahrimizdagi eng ishonchli oilaviy restoranlar tarmog'iga aylanish.",
        "# Har kuni qanday ko'rinadi",
        "Mehmon bizdan to'q, xursand va yana kelish niyatida chiqadi.",
        "Har xodim o'z ishini biladi va undan faxrlanadi.",
    ], ALL, []),
    ("v_philosophy", "Qadriyatlar", "Qadriyatlarimiz amalda", [
        "# Halollik",
        "Xato qilsangiz — yashirmang, menejerga ayting. Birga tuzatamiz.",
        "# Mehmonga hurmat",
        "Mehmon bilan bahslashmaymiz. Avval tinglaymiz, keyin yechim taklif qilamiz.",
        "# Sifat va tozalik",
        "Tex-kartadan chetga chiqmaymiz. Ish joyi doim toza.",
        "# Jamoaviylik",
        "Navbat bo'lsa — kim bo'sh bo'lsa yordamga chiqadi.",
        "# Mas'uliyat",
        "Va'da berdingizmi — bajaring. Ulgurmasangiz — oldindan ayting.",
    ], ALL, []),
    ("v_code", "Xulq-atvor", "Korporativ kodeks", [
        "# Asosiy tamoyillar",
        "Mehmon, hamkasb va rahbarga hurmat bilan, «siz» deb murojaat qilamiz.",
        "Ish joyida so'kinish, baland ovozda janjal va kamsitish taqiqlanadi.",
        "Kompaniya mol-mulki va mahsulotlarini faqat ish uchun ishlatamiz.",
        "# Mehmon oldida",
        "Mehmon oldida shaxsiy gaplar, telefon va ovqatlanish yo'q.",
        "Mehmon so'rovini bajara olmasangiz — «yo'q» demang, menejerni chaqiring.",
        "# Ijtimoiy tarmoqlarda",
        "Ish joyidagi ichki holatlar, mehmonlar va hamkasblar suratini ruxsatsiz joylamang.",
    ], ALL, []),
    ("v_code", "Hamkasblar bilan", "Xodimlar o'rtasidagi munosabatlar", [
        "Hamkasbni ismi bilan, hurmat bilan chaqiring.",
        "Kelishmovchilikni mehmon oldida emas, smena oxirida menejer bilan birga hal qiling.",
        "Yangi xodimga yordam bering: birinchi haftada u ko'p narsani bilmaydi.",
        "Mish-mish tarqatmang. Muammo bo'lsa — to'g'ridan-to'g'ri gaplashing.",
    ], ALL, []),
    ("v_code", "Maxfiylik", "Maxfiylik va kompaniya ma'lumotlari", [
        "Retseptlar, tex-kartalar, narxlar, savdo raqamlari va mehmonlar telefonlari — kompaniya siri.",
        "Panelga kirish kodingizni hech kimga bermang, boshqa birovning nomidan kirmang.",
        "Ishdan ketganda ham bu ma'lumotlarni tarqatmaslik majburiyati saqlanadi.",
    ], ALL, []),
    ("v_code", "Manfaatlar to'qnashuvi", "Sovg'a va manfaatlar to'qnashuvi", [
        "Ta'minotchidan shaxsiy sovg'a, pul yoki chegirma olish taqiqlanadi.",
        "Qarindoshingiz ta'minotchi bo'lsa — rahbarga oldindan ayting.",
        "Do'stlar va qarindoshlarga ruxsatsiz chegirma bermang: chegirma faqat sababi bilan va tizim orqali.",
    ], False, ["manager", "buyer", "cashier", "shift_manager"]),
    ("v_labor", "Ish vaqti", "Ichki mehnat tartibi", [
        "# Ish vaqti",
        "Ish vaqti smena jadvali bo'yicha. Jadval kamida bir hafta oldin e'lon qilinadi.",
        "Smenani almashtirish faqat menejer roziligi bilan.",
        "# Xodimning majburiyatlari",
        "Standartlar va lavozim yo'riqnomasini bilish va bajarish.",
        "Kompaniya mol-mulkini asrash, kamomad va buzilishni darhol aytish.",
        "# Kompaniyaning majburiyatlari",
        "Maoshni o'z vaqtida to'lash, ish joyini xavfsiz qilish, o'qitish.",
    ], ALL, []),
    ("v_labor", "Kelish va ketish", "Ishga kelish va ketish tartibi", [
        "Smenadan 15 daqiqa oldin keling, formani kiying va «Keldim» belgisini qo'ying.",
        "Kech qolsangiz — kamida 3 soat oldin menejerga xabar bering.",
        "Ketishdan oldin ish joyini topshiring va «Ketdim» belgisini qo'ying.",
        "Sababsiz kelmaslik — intizom buzilishi.",
    ], ALL, []),
    ("v_labor", "Tashqi ko'rinish", "Forma va tashqi ko'rinish standarti", [
        "Forma toza va dazmollangan, ism yozilgan beydj ko'rinib turadi.",
        "Oshxonada — qalpoq yoki to'r, sochlar yig'ilgan, tirnoqlar kalta, uzuk va soat yo'q.",
        "Kuchli atir, ko'p bezak ishlatmang.",
    ], ALL, []),
    ("v_labor", "Telefon", "Telefon ishlatish qoidalari", [
        "Ish vaqtida shaxsiy telefon xodimlar xonasida turadi.",
        "Shoshilinch qo'ng'iroq — menejerga aytib, mehmon ko'rmaydigan joyda.",
        "Ish uchun telefon (kuryer, menejer) — faqat ish ilovalari va qo'ng'iroqlar uchun.",
    ], ALL, []),
    ("v_labor", "Tanaffus va dam olish", "Tanaffus va dam olish tartibi", [
        "8 soatdan uzun smenada 30 daqiqalik tanaffus beriladi.",
        "Tanaffus vaqtini smena menejeri belgilaydi: navbat paytida tanaffus yo'q.",
        "Tanaffusga chiqish va qaytish tizimda belgilanadi.",
        "Xodimlar ovqati — belgilangan joyda va vaqtda.",
    ], ALL, []),
    ("v_reward", "Bonuslar", "Rag'batlantirish tizimi", [
        "# Nima uchun bonus beriladi",
        "KPI bahosi A yoki B bo'lsa — oylik bonusi.",
        "Mehmonlardan maqtov va yuqori baho olgan xodimga — qo'shimcha bonus.",
        "Yangi xodimni o'qitgan murabbiyga — bir martalik mukofot.",
        "# Qachon to'lanadi",
        "Bonus oylik bilan birga, KPI natijasi e'lon qilingandan keyin.",
    ], ALL, []),
    ("v_reward", "Mukofotlar", "Oyning eng yaxshi xodimi", [
        "Har oy har filialda bitta xodim tanlanadi: KPI, mehmonlar bahosi va jamoa fikri bo'yicha.",
        "G'olib nomi xodimlar burchagida va Telegram guruhda e'lon qilinadi.",
        "Mukofot: pul mukofoti yoki qo'shimcha dam olish kuni.",
    ], ALL, []),
    ("v_reward", "Intizomiy choralar", "Intizomiy choralar tartibi", [
        "Intizomiy jazo faqat Mehnat kodeksida belgilangan turlarda va tartibda qo'llanadi.",
        "Avval xodimdan yozma tushuntirish so'raladi.",
        "Har holat tizimda yoziladi: nima bo'ldi, qachon, kim aniqladi.",
        "Aniq turlari va tartibini yuristingiz bilan kelishib shu yerga yozing.",
    ], ALL, []),
    ("v_structure", "Bo'ysunish", "Kim kimga bo'ysunadi", [
        "Xodim — smena menejeriga, smena menejeri — filial direktoriga, filial direktori — bosh menejer yoki egasiga.",
        "Topshiriq bevosita rahbardan keladi. Boshqa rahbardan kelsa — o'z rahbaringizni xabardor qiling.",
        "To'liq tuzilma — «Xodimlar → Tuzilma» sahifasida.",
    ], ALL, []),
    ("v_structure", "Vakolatlar", "Kim qanday qaror qabul qiladi", [
        "Chek bekor qilish va katta chegirma — smena menejeri yoki filial direktori.",
        "Ta'minotchi tanlash va narx — xarid bo'yicha mas'ul va filial direktori.",
        "Ishga olish va ishdan bo'shatish — filial direktori, egasi bilan kelishib.",
        "Menyu va narxni o'zgartirish — egasi yoki bosh menejer.",
    ], False, ["manager", "general_manager", "shift_manager"]),
]

MARKETING_SAMPLES: list[tuple] = [
    ("m_promo", "Joriy aksiyalar", "Tug'ilgan kun haftasi — bonus ikki baravar", [
        "# Shart",
        "Tug'ilgan kunidan 3 kun oldin va 3 kun keyin mehmonning bonusi 3% emas, 6% bo'ladi.",
        "Mehmon Telegram botda yoki kassada kiritgan tug'ilgan kun bo'yicha.",
        "# Kassir va ofitsiant nima qiladi",
        "Mehmon raqamini kassada kiriting — tizim bonusni o'zi hisoblaydi.",
        "Tabriklang va kichik shirinlik taklif qiling.",
    ], False, ["cashier", "waiter", "manager", "marketer"]),
    ("m_promo", "Joriy aksiyalar", "4-buyurtmada ichimlik bepul", [
        "Har 4-buyurtmada mehmon tanlagan bitta ichimlik bepul.",
        "Faqat bonus kartasi (telefon raqami) bor mehmonlarga.",
        "Kassa ekranida «Sovg'a ichimlik» belgisi chiqadi — 0 so'mga qo'shing.",
    ], False, ["cashier", "waiter", "manager", "marketer"]),
    ("m_promo", "Mexanika va shartlar", "Aksiya shartini qanday yozish kerak", [
        "Bir jumlada: nima beriladi, kimga, qachongacha.",
        "Cheklovlar: bir chekka bittami, boshqa aksiyalar bilan qo'shiladimi.",
        "Kassada qanday o'tkaziladi: promo-kod, bonus yoki sovg'a taom.",
        "Natijani qanday o'lchaymiz: savdo, o'rtacha chek, yangi mijozlar.",
    ], False, ["manager", "marketer"]),
    ("m_campaigns", "Reja", "Kampaniya rejasi shabloni", [
        "# Maqsad",
        "Bitta raqam bilan: masalan, kechki savdo +15% yoki 300 ta yangi mijoz.",
        "# Kanallar",
        "Telegram kanal va bot, Instagram, zal materiallari, kuryer sumkasidagi varaqa.",
        "# Muddat va byudjet",
        "Boshlanish va tugash sanasi, har kanalga ajratilgan summa.",
        "# Mas'ul",
        "Har vazifa uchun bitta mas'ul va muddat — «Vazifalar»ga kiriting.",
    ], False, ["manager", "marketer"]),
    ("m_campaigns", "Maketlar", "Maketlar: stol tent-kartochkasi va banner", [
        "Tent-kartochka: A6, ikki tomonlama, QR kod pastki o'ng burchakda.",
        "Banner: 3×1 m, matn 7 so'zdan oshmasin, uzoqdan o'qilsin.",
        "Ranglar va logotip — «Brend» bo'limidagi qoidalar bo'yicha.",
        "Maket chop etishdan oldin egasi yoki marketolog tasdiqlaydi.",
    ], False, ["manager", "marketer"]),
    ("m_campaigns", "Natijalar", "Kampaniya natijasini qanday yozamiz", [
        "Reja va fakt: savdo, o'rtacha chek, buyurtmalar soni, yangi mijozlar.",
        "Qaysi kanal ko'proq olib keldi: promo-kod va manba bo'yicha.",
        "Xarajat va har bir yangi mijoz narxi.",
        "Xulosa: keyingi safar nimani takrorlaymiz, nimani o'zgartiramiz.",
    ], False, ["manager", "marketer"]),
    ("m_cases", "Muvaffaqiyatli", "Keys qanday yoziladi", [
        "# Muammo",
        "Qaysi filialda, qaysi raqam yomon edi.",
        "# Nima qildik",
        "Aniq harakatlar: aksiya, menyu, xizmat, reklama.",
        "# Natija",
        "Raqamlar bilan: oldin va keyin.",
        "# Saboq",
        "Boshqa filiallar nimani takrorlashi mumkin.",
    ], False, ["manager", "marketer"]),
    ("m_social", "Kontent-reja", "Haftalik kontent-reja", [
        "Dushanba — haftaning taomi (surat va narx).",
        "Chorshanba — oshxona ichidan qisqa video.",
        "Juma — aksiya yoki dam olish kuni taklifi.",
        "Yakshanba — mehmonlar fikri va suratlari (ruxsati bilan).",
    ], False, ["marketer", "manager"]),
    ("m_social", "Instagram", "Taom suratini qanday olish kerak", [
        "Kunduzgi yorug'lik, deraza yonida, chiroqsiz.",
        "Bitta taom, toza fon, ustidan yoki 45° burchakdan.",
        "Taom issiq va yangi bo'lsin — bug' ko'rinsa yanada yaxshi.",
        "Suratni «Menyu»dagi taom kartasiga ham qo'ying.",
    ], False, ["marketer", "manager", "cook"]),
    ("m_social", "Telegram", "Telegram kanalga post yozish", [
        "Sarlavha — bitta qisqa jumla, emoji bilan.",
        "Matn 3–4 qator: nima, qancha, qachongacha.",
        "Pastda tugma: «Buyurtma berish» — botga yoki saytga.",
        "Kuniga ikkitadan ko'p post qo'ymang.",
    ], False, ["marketer", "manager"]),
    ("m_trade", "Zal materiallari", "Zalga aksiya materiallarini joylash", [
        "Tent-kartochkalar har stolda, QR kod mehmon tomonda.",
        "Eshikdagi plakat — ko'z balandligida.",
        "Kassa yonida — bitta asosiy taklif, ko'p emas.",
        "Aksiya tugagan kuni eski materiallarni olib tashlang.",
    ], False, ["manager", "waiter", "marketer"]),
    ("m_trade", "Menyu-board va TV", "TV menyu-taxtasini yangilash", [
        "Taxta menyudan o'zi yangilanadi: narx va stop-list avtomatik.",
        "Aksiya taomini «Haftaning taomi» qilib belgilang — taxtada katta chiqadi.",
        "Har kuni ochilishda TV yoqilgani va to'g'ri ko'rsatayotganini tekshiring.",
    ], False, ["manager", "marketer"]),
    ("m_brand", "Logotip va ranglar", "Brend qoidalari: logotip va ranglar", [
        "Logotip faqat asl faylidan: cho'zmang, rangini o'zgartirmang.",
        "Asosiy rang va qo'shimcha rang — «Sayt va brend» sozlamasidagi ranglar.",
        "Logotip atrofida bo'sh joy — kamida logotip balandligining yarmi.",
    ], False, ["marketer", "manager"]),
    ("m_brand", "Ovoz ohangi", "Mehmon bilan qanday ohangda gaplashamiz", [
        "Samimiy va hurmatli: «siz» deb, lekin rasmiyatchiliksiz.",
        "Qisqa va aniq: mehmon vaqtini qadrlaymiz.",
        "Hazil mumkin, kinoya va kamsitish — yo'q.",
        "Xato bo'lsa — uzr so'raymiz va nima qilishimizni aytamiz.",
    ], ALL, []),
    ("m_events", "Bayramlar", "Bayram kunlari zal va menyu", [
        "Bayramdan 2 hafta oldin: maxsus menyu yoki set va narxi.",
        "1 hafta oldin: zal bezagi, xodimlar tarkibi kuchaytiriladi.",
        "Bayram kuni: bron jadvali menejer nazoratida, stop-list ertalab tekshiriladi.",
        "Keyin: natijani «Keyslar»ga yozing.",
    ], False, ["manager", "marketer"]),
    ("m_events", "Bolalar", "Bolalar burchagi va bolalar tadbiri", [
        "Burchak har soatda tekshiriladi: o'yinchoqlar toza, o'tkir narsa yo'q.",
        "Bolalar menyusi — kichik porsiya, achchiq va yong'oqsiz.",
        "Tug'ilgan kun buyurtmasi: torti, sharlar va kutib olish — oldindan kelishiladi.",
    ], False, ["manager", "waiter", "marketer"]),
]

# «Lavozim standartlari» (standartlar bazasi): har lavozim papkasi — kuni qanday o'tadi, nimaga javob beradi
ROLE_SAMPLES: list[tuple] = [
    ("roles", "Filial direktori", "Filial direktorining kuni", [
        "# Ertalab",
        "Kechagi hisobot: savdo, food cost, yo'qotishlar, shikoyatlar — AI Kotib xabarida yoki «Moliya va hisobot»da.",
        "Bugungi smena tarkibini tekshiring: kelmaganlar o'rniga odam toping.",
        "# Kun davomida",
        "Smena menejerlari bilan 10 daqiqalik yig'ilish: reja, aksiyalar, kechagi xatolar.",
        "Kamida bitta audit yoki chek-list natijasini o'zingiz tekshiring.",
        "# Haftada bir",
        "Xodimlar KPI va davomatini ko'ring, oylik oldidan avanslarni tasdiqlang.",
        "Ta'minotchilarga qarz va ombor qoldig'ini ko'rib chiqing.",
    ], False, ["manager", "general_manager"]),
    ("roles", "Filial direktori", "Filial direktori nimaga javob beradi", [
        "Filial savdosi va foydasi — oylik reja bo'yicha.",
        "Mehmonlar bahosi va shikoyatlar o'z vaqtida hal qilinishi.",
        "Jamoa: ishga olish, o'qitish, smena jadvali, intizom.",
        "Filial mol-mulki: jihozlar, ombor, kassa.",
    ], False, ["manager", "general_manager"]),
    ("roles", "Smena menejeri", "Smena menejeri: smena davomida nima qiladi", [
        "# Smena boshida",
        "Kim keldi, kim kechikdi — «Smena boshqaruvi»da belgilang, o'rniga odam qo'ying.",
        "Ochilish chek-listini bajaring, stop-listni yangilang.",
        "# Smena davomida",
        "Har soatda zal, kassa va oshxonani aylanib chiqing: navbat, taom chiqish vaqti, tozalik.",
        "Tanaffuslarni navbat bilan bering — navbat paytida tanaffus yo'q.",
        "Chegirma va bekor qilishni faqat sababi bilan tasdiqlang.",
        "# Smena oxirida",
        "Kassa yopilishi va naqd pulni tekshiring, smenani dalolat bilan topshiring.",
    ], False, ["shift_manager", "manager"]),
    ("roles", "Kassir", "Kassir: ishni to'g'ri bajarish", [
        "Smenani ochishda kassadagi naqd pulni sanab, tizimga kiriting.",
        "Har buyurtma kassadan o'tadi — qog'ozga yozib, keyin kiritish mumkin emas.",
        "Chegirma faqat sababi bilan; mijoz telefonini so'rang — bonus yoziladi.",
        "Smena oxirida naqd pulni sanang va Z-hisobotni chiqaring. Farq bo'lsa — darhol menejerga ayting.",
    ], False, ["cashier", "shift_manager", "manager"]),
    ("roles", "Ofitsiant", "Ofitsiant: mehmonni kutib olishdan kuzatishgacha", [
        "30 soniyada salomlashing va menyu bering.",
        "Kun taomi va aksiyani ayting, allergiyani so'rang.",
        "Buyurtmani darhol kassaga kiriting — oshxona ekranida chiqadi.",
        "Taom chiqqach 2 daqiqada «Hammasi yoqdimi?» deb so'rang.",
        "Hisobni kutdirmang, xayrlashib kuzating, stolni 3 daqiqada tayyorlang.",
    ], False, ["waiter", "shift_manager", "manager"]),
    ("roles", "Oshpaz", "Oshpaz: smena tartibi", [
        "Smena boshida muzlatgich haroratini yozing va zagotovkani tekshiring.",
        "Taomni faqat tex-karta bo'yicha tayyorlang — grammdan chetga chiqmang.",
        "Tugagan mahsulotni darhol stop-listga qo'yishni so'rang.",
        "Smena oxirida ish joyini tozalang va keyingi smenaga zagotovka qoldiring.",
    ], False, ["cook", "manager"]),
    ("roles", "Kuryer", "Kuryer: buyurtmani olishdan topshirishgacha", [
        "Navbatga turing — kassir buyurtmani sizga beradi.",
        "Buyurtma tarkibini chek bilan tekshirib oling, termosumkani yoping.",
        "Mijozga yo'lga chiqqaningizni ayting, va'da vaqtiga ulguring.",
        "Topshirgach telefonda «Yetkazdim» tugmasini bosing.",
    ], False, ["courier", "manager"]),
]

# Namuna restoranda e'lon qilinadigan qo'shimcha marketing materiallari (raqamlari bilan — faqat demo uchun)
DEMO_MARKETING: list[tuple] = [
    ("m_cases", "Muvaffaqiyatli", "Keys: Yunusobodda tushlik kombo — o'rtacha chek +18%", [
        "# Muammo",
        "Yunusobod filialida 12:00–14:00 da o'rtacha chek boshqa filiallardan 15% past edi.",
        "# Nima qildik",
        "Tushlik kombo: sho'rva + osh + choy — alohidadan 12% arzon.",
        "Ofitsiantlar menyu berishda birinchi kombo haqida aytadi.",
        "# Natija",
        "3 haftada tushlikdagi o'rtacha chek 18% oshdi, buyurtmalar soni kamaymadi.",
        "# Saboq",
        "Kombo faqat ofitsiant aytganda ishlaydi — tent-kartochkaning o'zi yetmaydi.",
    ], False, ["manager", "marketer"]),
    ("m_cases", "Saboqlar", "Saboq: «Juma oshi» aksiyasi kutilganidek ishlamadi", [
        "Juma kuni oshga 20% chegirma qilindi — savdo 4% oshdi, foyda kamaydi.",
        "Sabab: juma kuni osh baribir eng ko'p sotiladi, chegirmasiz ham.",
        "Saboq: chegirmani savdosi past kunga va vaqtga qo'yish kerak.",
    ], False, ["manager", "marketer"]),
    ("m_campaigns", "Reja", "Dekabr kampaniyasi: «Qishki osh kunlari»", [
        "# Maqsad",
        "Dekabrda kechki savdo +15%.",
        "# Mexanika",
        "Har kuni 18:00 dan keyin qozon oshi + issiq choy seti.",
        "# Kanallar",
        "Telegram kanal (3 post), Instagram (6 post, 4 video), zalda tent-kartochka, kuryer sumkasida varaqa.",
        "# Mas'ul",
        "Marketolog — kontent, filial direktorlari — zal materiallari.",
    ], False, ["manager", "marketer"]),
    ("m_campaigns", "Natijalar", "Mustaqillik kuni kampaniyasi natijalari", [
        "Savdo reja 9,5 mln, fakt 10,8 mln so'm (+14%).",
        "Eng ko'p olib kelgan kanal — Telegram kanal (promo-kod MUSTAQIL — 214 chek).",
        "Xarajat 1,2 mln so'm; har yangi mijoz ~9 400 so'm.",
        "Keyingi safar: setni oldindan bron qilish imkonini qo'shish.",
    ], False, ["manager", "marketer"]),
    ("m_social", "Kontent-reja", "Dekabr kontent-rejasi", [
        "1–7 dekabr: «Qishki osh kunlari» e'loni, oshpaz videosi.",
        "8 dekabr: Konstitutsiya kuni — bayram seti.",
        "9–20 dekabr: mehmonlar fikri, sho'rva va mastava suratlari.",
        "21–31 dekabr: Yangi yil korporativ buyurtmalari va bron.",
    ], False, ["marketer", "manager"]),
]

# Hujjatlar xaritasi: kompaniyada bo'lishi kerak bo'lgan 12 ta asosiy hujjat va RestoPOS'da qayerda yuritilishi
DOC_MAP: list[dict] = [
    {"n": 1, "title": "Kompaniya falsafasi", "desc": "Missiya, vizyon, qadriyatlar, madaniyat", "route": "/values", "src": "culture"},
    {"n": 2, "title": "Korporativ kodeks", "desc": "Xulq-atvor tamoyillari va odob qoidalari", "route": "/values?tab=rules", "src": "space:Korporativ kodeks"},
    {"n": 3, "title": "Ichki mehnat tartibi", "desc": "Ish vaqti, intizom, huquq va majburiyatlar", "route": "/values?tab=rules", "src": "space:Ichki mehnat tartibi"},
    {"n": 4, "title": "Tashkiliy tuzilma", "desc": "Lavozimlar, bo'ysunish va vakolatlar", "route": "/org", "src": "org"},
    {"n": 5, "title": "Lavozim yo'riqnomalari", "desc": "Har bir xodimning vazifasi va javobgarligi", "route": "/positions", "src": "positions"},
    {"n": 6, "title": "Operatsion standartlar", "desc": "Oshxona, kassa, zal, ombor, kuryer", "route": "/kb", "src": "standards"},
    {"n": 7, "title": "Sanitariya standartlari", "desc": "Tozalik, gigiyena, dezinfeksiya", "route": "/kb", "src": "standards:Gigiyena|Tozalik"},
    {"n": 8, "title": "Xizmat ko'rsatish standartlari", "desc": "Mijoz bilan ishlash va servis", "route": "/kb", "src": "standards:Kutib olish|Shikoyatlar|Allergenlar"},
    {"n": 9, "title": "Xavfsizlik standartlari", "desc": "Yong'in, texnika va oziq-ovqat xavfsizligi", "route": "/kb", "src": "standards:Xavfsizlik"},
    {"n": 10, "title": "Nazorat tizimi", "desc": "Chek-list, audit, tekshiruv, KPI", "route": "/checklists", "src": "control"},
    {"n": 11, "title": "Trening tizimi", "desc": "O'qitish, test, attestatsiya", "route": "/training", "src": "training"},
    {"n": 12, "title": "Rag'batlantirish va javobgarlik", "desc": "Bonuslar, mukofotlar va intizomiy choralar", "route": "/values?tab=rules", "src": "space:Rag'batlantirish va javobgarlik"},
]
