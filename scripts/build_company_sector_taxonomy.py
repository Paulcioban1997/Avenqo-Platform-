# -*- coding: utf-8 -*-
"""Generate the canonical company sector taxonomy for backend, web and Flutter.

Sector labels come from the 44-locale industry catalog already used by
onboarding and Voice (web/src/lib/i18n/voice-industry-catalogs.generated.json).
Mappings come from shared/company_sectors.py.

Outputs (kept identical by tests/backend/test_company_sector_profile.py):
  - shared/company_sector_taxonomy.generated.json
  - web/src/lib/sectors/company-sector-taxonomy.generated.json
  - frontend/lib/sectors/company_sector_taxonomy.g.dart

Run: python scripts/build_company_sector_taxonomy.py [--check]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.company_sectors import COMPANY_SECTORS  # noqa: E402
from shared.company_sector_extensions import EXTENDED_SECTORS, extension_labels  # noqa: E402
from shared.company_subsectors import subsectors_for  # noqa: E402

LOCALES = [entry["code"] for entry in json.loads((ROOT / "shared/locales/canonical_locales.json").read_text(encoding="utf-8"))]
VOICE_CATALOG = ROOT / "web/src/lib/i18n/voice-industry-catalogs.generated.json"
SHARED_OUT = ROOT / "shared/company_sector_taxonomy.generated.json"
WEB_OUT = ROOT / "web/src/lib/sectors/company-sector-taxonomy.generated.json"
DART_OUT = ROOT / "frontend/lib/sectors/company_sector_taxonomy.g.dart"

UI_KEYS = (
    "title", "primary", "secondary", "save", "saved", "detected", "accept", "dismiss",
    "confidence", "recommendedModules", "suggestedKpis", "emptyState", "adminOnly", "required",
)

# Order follows UI_KEYS.
UI_STRINGS: dict[str, tuple[str, ...]] = {
    "en": ("Business sector", "Primary sector", "Secondary sectors (optional)", "Save sector", "Sector saved", "Detected in your imported sources", "Add as secondary sector", "Dismiss", "Confidence", "Recommended modules", "Indicators suggested for your sector", "No data source yet. Import a file or connect a tool to calculate these indicators.", "Only company owners and administrators can change the sector.", "Choose your business sector"),
    "en-GB": ("Business sector", "Primary sector", "Secondary sectors (optional)", "Save sector", "Sector saved", "Detected in your imported sources", "Add as secondary sector", "Dismiss", "Confidence", "Recommended modules", "Indicators suggested for your sector", "No data source yet. Import a file or connect a tool to calculate these indicators.", "Only company owners and administrators can change the sector.", "Choose your business sector"),
    "fr": ("Secteur d'activité", "Secteur principal", "Secteurs secondaires (facultatif)", "Enregistrer le secteur", "Secteur enregistré", "Détecté dans vos sources importées", "Ajouter comme secteur secondaire", "Ignorer", "Confiance", "Modules recommandés", "Indicateurs suggérés pour votre secteur", "Aucune source de données pour l'instant. Importez un fichier ou connectez un outil pour calculer ces indicateurs.", "Seuls les propriétaires et administrateurs de l'entreprise peuvent modifier le secteur.", "Choisissez votre secteur d'activité"),
    "fr-FR": ("Secteur d'activité", "Secteur principal", "Secteurs secondaires (facultatif)", "Enregistrer le secteur", "Secteur enregistré", "Détecté dans vos sources importées", "Ajouter comme secteur secondaire", "Ignorer", "Confiance", "Modules recommandés", "Indicateurs suggérés pour votre secteur", "Aucune source de données pour l'instant. Importez un fichier ou connectez un outil pour calculer ces indicateurs.", "Seuls les propriétaires et administrateurs de l'entreprise peuvent modifier le secteur.", "Choisissez votre secteur d'activité"),
    "es": ("Sector de actividad", "Sector principal", "Sectores secundarios (opcional)", "Guardar sector", "Sector guardado", "Detectado en sus fuentes importadas", "Añadir como sector secundario", "Descartar", "Confianza", "Módulos recomendados", "Indicadores sugeridos para su sector", "Aún no hay fuentes de datos. Importe un archivo o conecte una herramienta para calcular estos indicadores.", "Solo los propietarios y administradores de la empresa pueden cambiar el sector.", "Elija su sector de actividad"),
    "pt": ("Setor de atividade", "Setor principal", "Setores secundários (opcional)", "Salvar setor", "Setor salvo", "Detectado nas suas fontes importadas", "Adicionar como setor secundário", "Dispensar", "Confiança", "Módulos recomendados", "Indicadores sugeridos para o seu setor", "Ainda não há fontes de dados. Importe um arquivo ou conecte uma ferramenta para calcular estes indicadores.", "Somente proprietários e administradores da empresa podem alterar o setor.", "Escolha o seu setor de atividade"),
    "ro": ("Sector de activitate", "Sector principal", "Sectoare secundare (opțional)", "Salvează sectorul", "Sector salvat", "Detectat în sursele importate", "Adaugă ca sector secundar", "Respinge", "Încredere", "Module recomandate", "Indicatori sugerați pentru sectorul dvs.", "Nicio sursă de date încă. Importați un fișier sau conectați un instrument pentru a calcula acești indicatori.", "Doar proprietarii și administratorii companiei pot modifica sectorul.", "Alegeți sectorul de activitate"),
    "de": ("Branche", "Hauptbranche", "Weitere Branchen (optional)", "Branche speichern", "Branche gespeichert", "In Ihren importierten Quellen erkannt", "Als weitere Branche hinzufügen", "Verwerfen", "Konfidenz", "Empfohlene Module", "Vorgeschlagene Kennzahlen für Ihre Branche", "Noch keine Datenquelle. Importieren Sie eine Datei oder verbinden Sie ein Tool, um diese Kennzahlen zu berechnen.", "Nur Inhaber und Administratoren des Unternehmens können die Branche ändern.", "Wählen Sie Ihre Branche"),
    "it": ("Settore di attività", "Settore principale", "Settori secondari (facoltativo)", "Salva settore", "Settore salvato", "Rilevato nelle origini importate", "Aggiungi come settore secondario", "Ignora", "Affidabilità", "Moduli consigliati", "Indicatori suggeriti per il tuo settore", "Nessuna origine dati per ora. Importa un file o collega uno strumento per calcolare questi indicatori.", "Solo i proprietari e gli amministratori dell'azienda possono modificare il settore.", "Scegli il tuo settore di attività"),
    "nl": ("Sector", "Hoofdsector", "Nevensectoren (optioneel)", "Sector opslaan", "Sector opgeslagen", "Gedetecteerd in uw geïmporteerde bronnen", "Toevoegen als nevensector", "Negeren", "Betrouwbaarheid", "Aanbevolen modules", "Voorgestelde indicatoren voor uw sector", "Nog geen gegevensbron. Importeer een bestand of koppel een tool om deze indicatoren te berekenen.", "Alleen eigenaren en beheerders van het bedrijf kunnen de sector wijzigen.", "Kies uw sector"),
    "pl": ("Branża", "Branża główna", "Branże dodatkowe (opcjonalnie)", "Zapisz branżę", "Branża zapisana", "Wykryto w zaimportowanych źródłach", "Dodaj jako branżę dodatkową", "Odrzuć", "Pewność", "Zalecane moduły", "Wskaźniki sugerowane dla Twojej branży", "Brak źródła danych. Zaimportuj plik lub połącz narzędzie, aby obliczyć te wskaźniki.", "Tylko właściciele i administratorzy firmy mogą zmienić branżę.", "Wybierz swoją branżę"),
    "ru": ("Отрасль", "Основная отрасль", "Дополнительные отрасли (необязательно)", "Сохранить отрасль", "Отрасль сохранена", "Обнаружено в импортированных источниках", "Добавить как дополнительную отрасль", "Отклонить", "Достоверность", "Рекомендуемые модули", "Показатели, рекомендуемые для вашей отрасли", "Источников данных пока нет. Импортируйте файл или подключите инструмент, чтобы рассчитать эти показатели.", "Изменять отрасль могут только владельцы и администраторы компании.", "Выберите отрасль"),
    "uk": ("Галузь", "Основна галузь", "Додаткові галузі (необов'язково)", "Зберегти галузь", "Галузь збережено", "Виявлено в імпортованих джерелах", "Додати як додаткову галузь", "Відхилити", "Достовірність", "Рекомендовані модулі", "Показники, рекомендовані для вашої галузі", "Джерел даних ще немає. Імпортуйте файл або підключіть інструмент, щоб розрахувати ці показники.", "Змінювати галузь можуть лише власники та адміністратори компанії.", "Оберіть галузь"),
    "el": ("Κλάδος δραστηριότητας", "Κύριος κλάδος", "Δευτερεύοντες κλάδοι (προαιρετικό)", "Αποθήκευση κλάδου", "Ο κλάδος αποθηκεύτηκε", "Εντοπίστηκε στις εισαγόμενες πηγές σας", "Προσθήκη ως δευτερεύων κλάδος", "Απόρριψη", "Βεβαιότητα", "Προτεινόμενες ενότητες", "Προτεινόμενοι δείκτες για τον κλάδο σας", "Δεν υπάρχει ακόμη πηγή δεδομένων. Εισαγάγετε ένα αρχείο ή συνδέστε ένα εργαλείο για τον υπολογισμό αυτών των δεικτών.", "Μόνο οι ιδιοκτήτες και οι διαχειριστές της εταιρείας μπορούν να αλλάξουν τον κλάδο.", "Επιλέξτε τον κλάδο σας"),
    "sv": ("Bransch", "Huvudbransch", "Sekundära branscher (valfritt)", "Spara bransch", "Bransch sparad", "Upptäckt i dina importerade källor", "Lägg till som sekundär bransch", "Avvisa", "Säkerhet", "Rekommenderade moduler", "Föreslagna nyckeltal för din bransch", "Ingen datakälla ännu. Importera en fil eller anslut ett verktyg för att beräkna dessa nyckeltal.", "Endast företagets ägare och administratörer kan ändra branschen.", "Välj din bransch"),
    "tr": ("Faaliyet sektörü", "Ana sektör", "İkincil sektörler (isteğe bağlı)", "Sektörü kaydet", "Sektör kaydedildi", "İçe aktarılan kaynaklarınızda algılandı", "İkincil sektör olarak ekle", "Yoksay", "Güven", "Önerilen modüller", "Sektörünüz için önerilen göstergeler", "Henüz veri kaynağı yok. Bu göstergeleri hesaplamak için bir dosya içe aktarın veya bir araç bağlayın.", "Sektörü yalnızca şirket sahipleri ve yöneticileri değiştirebilir.", "Faaliyet sektörünüzü seçin"),
    "cs": ("Obor podnikání", "Hlavní obor", "Vedlejší obory (volitelné)", "Uložit obor", "Obor uložen", "Zjištěno ve vašich importovaných zdrojích", "Přidat jako vedlejší obor", "Zamítnout", "Spolehlivost", "Doporučené moduly", "Ukazatele doporučené pro váš obor", "Zatím žádný zdroj dat. Importujte soubor nebo připojte nástroj pro výpočet těchto ukazatelů.", "Obor mohou měnit pouze vlastníci a správci společnosti.", "Vyberte svůj obor podnikání"),
    "ka": ("საქმიანობის სექტორი", "მთავარი სექტორი", "დამატებითი სექტორები (არასავალდებულო)", "სექტორის შენახვა", "სექტორი შენახულია", "აღმოჩენილია თქვენს იმპორტირებულ წყაროებში", "დამატებით სექტორად დამატება", "უარყოფა", "სანდოობა", "რეკომენდებული მოდულები", "თქვენი სექტორისთვის შემოთავაზებული მაჩვენებლები", "მონაცემთა წყარო ჯერ არ არის. ამ მაჩვენებლების გამოსათვლელად შემოიტანეთ ფაილი ან დააკავშირეთ ინსტრუმენტი.", "სექტორის შეცვლა მხოლოდ კომპანიის მფლობელებსა და ადმინისტრატორებს შეუძლიათ.", "აირჩიეთ საქმიანობის სექტორი"),
    "hy": ("Գործունեության ոլորտ", "Հիմնական ոլորտ", "Լրացուցիչ ոլորտներ (ըստ ցանկության)", "Պահպանել ոլորտը", "Ոլորտը պահպանված է", "Հայտնաբերվել է ներմուծված աղբյուրներում", "Ավելացնել որպես լրացուցիչ ոլորտ", "Մերժել", "Վստահություն", "Առաջարկվող մոդուլներ", "Ձեր ոլորտի համար առաջարկվող ցուցանիշներ", "Տվյալների աղբյուր դեռ չկա։ Ներմուծեք ֆայլ կամ միացրեք գործիք այս ցուցանիշները հաշվարկելու համար։", "Ոլորտը կարող են փոխել միայն ընկերության սեփականատերերն ու ադմինիստրատորները։", "Ընտրեք ձեր գործունեության ոլորտը"),
    "ar": ("قطاع النشاط", "القطاع الرئيسي", "القطاعات الثانوية (اختياري)", "حفظ القطاع", "تم حفظ القطاع", "تم اكتشافه في مصادرك المستوردة", "إضافة كقطاع ثانوي", "تجاهل", "الثقة", "الوحدات الموصى بها", "المؤشرات المقترحة لقطاعك", "لا يوجد مصدر بيانات بعد. استورد ملفًا أو اربط أداة لحساب هذه المؤشرات.", "يمكن لمالكي الشركة ومسؤوليها فقط تغيير القطاع.", "اختر قطاع نشاطك"),
    "ar-EG": ("قطاع النشاط", "القطاع الرئيسي", "القطاعات الثانوية (اختياري)", "حفظ القطاع", "تم حفظ القطاع", "اتكشف في مصادرك المستوردة", "إضافة كقطاع ثانوي", "تجاهل", "الثقة", "الوحدات المقترحة", "المؤشرات المقترحة لقطاعك", "مفيش مصدر بيانات لسه. استورد ملف أو اربط أداة علشان تحسب المؤشرات دي.", "مالكي الشركة والمسؤولين بس هم اللي يقدروا يغيّروا القطاع.", "اختار قطاع نشاطك"),
    "he": ("תחום פעילות", "תחום ראשי", "תחומים משניים (אופציונלי)", "שמירת התחום", "התחום נשמר", "זוהה במקורות שייבאת", "הוספה כתחום משני", "דחייה", "רמת ודאות", "מודולים מומלצים", "מדדים מוצעים לתחום שלך", "אין עדיין מקור נתונים. ייבא קובץ או חבר כלי כדי לחשב את המדדים האלה.", "רק בעלי החברה ומנהליה יכולים לשנות את התחום.", "בחר את תחום הפעילות שלך"),
    "fa": ("حوزه فعالیت", "حوزه اصلی", "حوزه‌های فرعی (اختیاری)", "ذخیره حوزه", "حوزه ذخیره شد", "در منابع واردشده شما شناسایی شد", "افزودن به‌عنوان حوزه فرعی", "رد کردن", "اطمینان", "ماژول‌های پیشنهادی", "شاخص‌های پیشنهادی برای حوزه شما", "هنوز منبع داده‌ای وجود ندارد. برای محاسبه این شاخص‌ها یک فایل وارد کنید یا ابزاری را متصل کنید.", "فقط مالکان و مدیران شرکت می‌توانند حوزه را تغییر دهند.", "حوزه فعالیت خود را انتخاب کنید"),
    "sw": ("Sekta ya biashara", "Sekta kuu", "Sekta za ziada (si lazima)", "Hifadhi sekta", "Sekta imehifadhiwa", "Imegunduliwa katika vyanzo ulivyoingiza", "Ongeza kama sekta ya ziada", "Puuza", "Uhakika", "Moduli zinazopendekezwa", "Viashiria vinavyopendekezwa kwa sekta yako", "Bado hakuna chanzo cha data. Ingiza faili au unganisha zana ili kukokotoa viashiria hivi.", "Wamiliki na wasimamizi wa kampuni pekee ndio wanaweza kubadilisha sekta.", "Chagua sekta yako ya biashara"),
    "am": ("የሥራ ዘርፍ", "ዋና ዘርፍ", "ተጨማሪ ዘርፎች (አማራጭ)", "ዘርፉን አስቀምጥ", "ዘርፉ ተቀምጧል", "ባስገቧቸው ምንጮች ውስጥ ተገኝቷል", "እንደ ተጨማሪ ዘርፍ አክል", "አሰናብት", "እርግጠኝነት", "የሚመከሩ ሞጁሎች", "ለዘርፍዎ የሚመከሩ አመላካቾች", "እስካሁን የውሂብ ምንጭ የለም። እነዚህን አመላካቾች ለማስላት ፋይል ያስገቡ ወይም መሣሪያ ያገናኙ።", "ዘርፉን መቀየር የሚችሉት የኩባንያው ባለቤቶችና አስተዳዳሪዎች ብቻ ናቸው።", "የሥራ ዘርፍዎን ይምረጡ"),
    "af": ("Bedryfsektor", "Hoofsektor", "Sekondêre sektore (opsioneel)", "Stoor sektor", "Sektor gestoor", "Bespeur in jou ingevoerde bronne", "Voeg by as sekondêre sektor", "Verwerp", "Sekerheid", "Aanbevole modules", "Voorgestelde aanwysers vir jou sektor", "Nog geen databron nie. Voer 'n lêer in of koppel 'n hulpmiddel om hierdie aanwysers te bereken.", "Slegs eienaars en administrateurs van die maatskappy kan die sektor verander.", "Kies jou bedryfsektor"),
    "ha": ("Fannin kasuwanci", "Babban fanni", "Ƙarin fannoni (zaɓi)", "Ajiye fanni", "An ajiye fanni", "An gano a cikin tushen da kuka shigo da su", "Ƙara a matsayin ƙarin fanni", "Yi watsi", "Tabbaci", "Kayayyakin da aka ba da shawara", "Alamomin da aka ba da shawara don fanninku", "Babu tushen bayanai tukuna. Shigo da fayil ko haɗa kayan aiki don ƙididdige waɗannan alamomi.", "Masu kamfani da masu gudanarwa ne kawai za su iya canza fanni.", "Zaɓi fannin kasuwancinku"),
    "zh": ("所属行业", "主要行业", "次要行业（可选）", "保存行业", "行业已保存", "在您导入的数据源中检测到", "添加为次要行业", "忽略", "置信度", "推荐模块", "为您的行业推荐的指标", "暂无数据源。请导入文件或连接工具以计算这些指标。", "只有公司所有者和管理员可以更改行业。", "请选择您的行业"),
    "ja": ("業種", "主な業種", "副次的な業種（任意）", "業種を保存", "業種を保存しました", "インポートしたソースで検出", "副次的な業種として追加", "無視", "信頼度", "おすすめのモジュール", "お客様の業種におすすめの指標", "データソースがまだありません。これらの指標を計算するには、ファイルをインポートするかツールを接続してください。", "業種を変更できるのは会社のオーナーと管理者のみです。", "業種を選択してください"),
    "ko": ("업종", "주 업종", "부 업종(선택 사항)", "업종 저장", "업종이 저장되었습니다", "가져온 소스에서 감지됨", "부 업종으로 추가", "무시", "신뢰도", "추천 모듈", "업종에 맞는 추천 지표", "아직 데이터 소스가 없습니다. 이 지표를 계산하려면 파일을 가져오거나 도구를 연결하세요.", "회사 소유자와 관리자만 업종을 변경할 수 있습니다.", "업종을 선택하세요"),
    "hi": ("व्यवसाय क्षेत्र", "मुख्य क्षेत्र", "द्वितीयक क्षेत्र (वैकल्पिक)", "क्षेत्र सहेजें", "क्षेत्र सहेजा गया", "आपके आयात किए गए स्रोतों में पाया गया", "द्वितीयक क्षेत्र के रूप में जोड़ें", "खारिज करें", "विश्वसनीयता", "अनुशंसित मॉड्यूल", "आपके क्षेत्र के लिए सुझाए गए संकेतक", "अभी कोई डेटा स्रोत नहीं है। इन संकेतकों की गणना के लिए फ़ाइल आयात करें या कोई टूल कनेक्ट करें।", "केवल कंपनी के मालिक और प्रशासक ही क्षेत्र बदल सकते हैं।", "अपना व्यवसाय क्षेत्र चुनें"),
    "bn": ("ব্যবসার খাত", "প্রধান খাত", "গৌণ খাত (ঐচ্ছিক)", "খাত সংরক্ষণ করুন", "খাত সংরক্ষিত হয়েছে", "আপনার আমদানি করা উৎসে শনাক্ত হয়েছে", "গৌণ খাত হিসেবে যোগ করুন", "বাতিল করুন", "নির্ভরযোগ্যতা", "প্রস্তাবিত মডিউল", "আপনার খাতের জন্য প্রস্তাবিত সূচক", "এখনও কোনো ডেটা উৎস নেই। এই সূচকগুলো গণনা করতে একটি ফাইল আমদানি করুন বা একটি টুল সংযুক্ত করুন।", "শুধু কোম্পানির মালিক ও প্রশাসকরাই খাত পরিবর্তন করতে পারেন।", "আপনার ব্যবসার খাত বেছে নিন"),
    "ur": ("کاروباری شعبہ", "بنیادی شعبہ", "ثانوی شعبے (اختیاری)", "شعبہ محفوظ کریں", "شعبہ محفوظ ہو گیا", "آپ کے درآمد شدہ ذرائع میں پایا گیا", "ثانوی شعبے کے طور پر شامل کریں", "مسترد کریں", "اعتماد", "تجویز کردہ ماڈیولز", "آپ کے شعبے کے لیے تجویز کردہ اشاریے", "ابھی کوئی ڈیٹا ذریعہ نہیں ہے۔ ان اشاریوں کا حساب لگانے کے لیے فائل درآمد کریں یا کوئی ٹول جوڑیں۔", "صرف کمپنی کے مالکان اور منتظمین ہی شعبہ تبدیل کر سکتے ہیں۔", "اپنا کاروباری شعبہ منتخب کریں"),
    "ta": ("வணிகத் துறை", "முதன்மைத் துறை", "இரண்டாம் நிலைத் துறைகள் (விருப்பத்தேர்வு)", "துறையைச் சேமி", "துறை சேமிக்கப்பட்டது", "நீங்கள் இறக்குமதி செய்த மூலங்களில் கண்டறியப்பட்டது", "இரண்டாம் நிலைத் துறையாகச் சேர்", "நிராகரி", "நம்பகத்தன்மை", "பரிந்துரைக்கப்படும் தொகுதிகள்", "உங்கள் துறைக்குப் பரிந்துரைக்கப்படும் குறிகாட்டிகள்", "இன்னும் தரவு மூலம் இல்லை. இந்தக் குறிகாட்டிகளைக் கணக்கிட ஒரு கோப்பை இறக்குமதி செய்யவும் அல்லது ஒரு கருவியை இணைக்கவும்.", "நிறுவன உரிமையாளர்களும் நிர்வாகிகளும் மட்டுமே துறையை மாற்ற முடியும்.", "உங்கள் வணிகத் துறையைத் தேர்ந்தெடுக்கவும்"),
    "pa": ("ਕਾਰੋਬਾਰੀ ਖੇਤਰ", "ਮੁੱਖ ਖੇਤਰ", "ਸਹਾਇਕ ਖੇਤਰ (ਵਿਕਲਪਿਕ)", "ਖੇਤਰ ਸੰਭਾਲੋ", "ਖੇਤਰ ਸੰਭਾਲਿਆ ਗਿਆ", "ਤੁਹਾਡੇ ਆਯਾਤ ਕੀਤੇ ਸਰੋਤਾਂ ਵਿੱਚ ਲੱਭਿਆ ਗਿਆ", "ਸਹਾਇਕ ਖੇਤਰ ਵਜੋਂ ਸ਼ਾਮਲ ਕਰੋ", "ਰੱਦ ਕਰੋ", "ਭਰੋਸੇਯੋਗਤਾ", "ਸਿਫ਼ਾਰਸ਼ੀ ਮੋਡੀਊਲ", "ਤੁਹਾਡੇ ਖੇਤਰ ਲਈ ਸੁਝਾਏ ਸੂਚਕ", "ਹਾਲੇ ਕੋਈ ਡਾਟਾ ਸਰੋਤ ਨਹੀਂ। ਇਹ ਸੂਚਕ ਗਿਣਨ ਲਈ ਫ਼ਾਈਲ ਆਯਾਤ ਕਰੋ ਜਾਂ ਕੋਈ ਟੂਲ ਜੋੜੋ।", "ਸਿਰਫ਼ ਕੰਪਨੀ ਦੇ ਮਾਲਕ ਅਤੇ ਪ੍ਰਸ਼ਾਸਕ ਹੀ ਖੇਤਰ ਬਦਲ ਸਕਦੇ ਹਨ।", "ਆਪਣਾ ਕਾਰੋਬਾਰੀ ਖੇਤਰ ਚੁਣੋ"),
    "ne": ("व्यवसाय क्षेत्र", "मुख्य क्षेत्र", "सहायक क्षेत्रहरू (वैकल्पिक)", "क्षेत्र सुरक्षित गर्नुहोस्", "क्षेत्र सुरक्षित भयो", "तपाईंका आयात गरिएका स्रोतहरूमा भेटियो", "सहायक क्षेत्रको रूपमा थप्नुहोस्", "अस्वीकार गर्नुहोस्", "विश्वसनीयता", "सिफारिस गरिएका मोड्युलहरू", "तपाईंको क्षेत्रका लागि सुझाइएका सूचकहरू", "अहिलेसम्म कुनै डेटा स्रोत छैन। यी सूचकहरू गणना गर्न फाइल आयात गर्नुहोस् वा उपकरण जोड्नुहोस्।", "कम्पनीका मालिक र प्रशासकहरूले मात्र क्षेत्र परिवर्तन गर्न सक्छन्।", "आफ्नो व्यवसाय क्षेत्र छान्नुहोस्"),
    "vi": ("Lĩnh vực kinh doanh", "Lĩnh vực chính", "Lĩnh vực phụ (không bắt buộc)", "Lưu lĩnh vực", "Đã lưu lĩnh vực", "Phát hiện trong các nguồn bạn đã nhập", "Thêm làm lĩnh vực phụ", "Bỏ qua", "Độ tin cậy", "Mô-đun được đề xuất", "Chỉ số được đề xuất cho lĩnh vực của bạn", "Chưa có nguồn dữ liệu. Hãy nhập tệp hoặc kết nối công cụ để tính các chỉ số này.", "Chỉ chủ sở hữu và quản trị viên công ty mới có thể thay đổi lĩnh vực.", "Chọn lĩnh vực kinh doanh của bạn"),
    "th": ("ประเภทธุรกิจ", "ประเภทธุรกิจหลัก", "ประเภทธุรกิจรอง (ไม่บังคับ)", "บันทึกประเภทธุรกิจ", "บันทึกประเภทธุรกิจแล้ว", "ตรวจพบในแหล่งข้อมูลที่คุณนำเข้า", "เพิ่มเป็นประเภทธุรกิจรอง", "ปิด", "ความเชื่อมั่น", "โมดูลที่แนะนำ", "ตัวชี้วัดที่แนะนำสำหรับธุรกิจของคุณ", "ยังไม่มีแหล่งข้อมูล นำเข้าไฟล์หรือเชื่อมต่อเครื่องมือเพื่อคำนวณตัวชี้วัดเหล่านี้", "เฉพาะเจ้าของและผู้ดูแลบริษัทเท่านั้นที่เปลี่ยนประเภทธุรกิจได้", "เลือกประเภทธุรกิจของคุณ"),
    "id": ("Sektor usaha", "Sektor utama", "Sektor sekunder (opsional)", "Simpan sektor", "Sektor disimpan", "Terdeteksi di sumber yang Anda impor", "Tambahkan sebagai sektor sekunder", "Abaikan", "Keyakinan", "Modul yang direkomendasikan", "Indikator yang disarankan untuk sektor Anda", "Belum ada sumber data. Impor file atau hubungkan alat untuk menghitung indikator ini.", "Hanya pemilik dan administrator perusahaan yang dapat mengubah sektor.", "Pilih sektor usaha Anda"),
    "ms": ("Sektor perniagaan", "Sektor utama", "Sektor sekunder (pilihan)", "Simpan sektor", "Sektor disimpan", "Dikesan dalam sumber yang anda import", "Tambah sebagai sektor sekunder", "Abaikan", "Keyakinan", "Modul yang disyorkan", "Penunjuk yang dicadangkan untuk sektor anda", "Belum ada sumber data. Import fail atau sambungkan alat untuk mengira penunjuk ini.", "Hanya pemilik dan pentadbir syarikat boleh menukar sektor.", "Pilih sektor perniagaan anda"),
    "tl": ("Sektor ng negosyo", "Pangunahing sektor", "Mga pangalawang sektor (opsyonal)", "I-save ang sektor", "Na-save ang sektor", "Natukoy sa mga na-import mong pinagmulan", "Idagdag bilang pangalawang sektor", "Balewalain", "Katiyakan", "Mga inirerekomendang module", "Mga iminumungkahing indicator para sa iyong sektor", "Wala pang pinagmulan ng data. Mag-import ng file o magkonekta ng tool para makalkula ang mga indicator na ito.", "Ang mga may-ari at administrator lang ng kumpanya ang makakapagpalit ng sektor.", "Piliin ang sektor ng iyong negosyo"),
    "my": ("လုပ်ငန်းကဏ္ဍ", "အဓိကကဏ္ဍ", "ဒုတိယကဏ္ဍများ (မဖြစ်မနေမဟုတ်)", "ကဏ္ဍကို သိမ်းရန်", "ကဏ္ဍကို သိမ်းပြီးပါပြီ", "သင်တင်သွင်းထားသော ရင်းမြစ်များတွင် တွေ့ရှိသည်", "ဒုတိယကဏ္ဍအဖြစ် ထည့်ရန်", "ပယ်ရန်", "ယုံကြည်မှု", "အကြံပြုထားသော မော်ဂျူးများ", "သင့်ကဏ္ဍအတွက် အကြံပြုထားသော ညွှန်ကိန်းများ", "ဒေတာရင်းမြစ် မရှိသေးပါ။ ဤညွှန်ကိန်းများကို တွက်ချက်ရန် ဖိုင်တင်သွင်းပါ သို့မဟုတ် ကိရိယာချိတ်ဆက်ပါ။", "ကုမ္ပဏီပိုင်ရှင်နှင့် စီမံခန့်ခွဲသူများသာ ကဏ္ဍကို ပြောင်းနိုင်သည်။", "သင့်လုပ်ငန်းကဏ္ဍကို ရွေးပါ"),
    "km": ("វិស័យអាជីវកម្ម", "វិស័យចម្បង", "វិស័យបន្ទាប់បន្សំ (ស្រេចចិត្ត)", "រក្សាទុកវិស័យ", "បានរក្សាទុកវិស័យ", "បានរកឃើញក្នុងប្រភពដែលអ្នកបាននាំចូល", "បន្ថែមជាវិស័យបន្ទាប់បន្សំ", "បោះបង់", "ភាពជឿជាក់", "ម៉ូឌុលដែលបានណែនាំ", "សូចនាករដែលបានស្នើសម្រាប់វិស័យរបស់អ្នក", "មិនទាន់មានប្រភពទិន្នន័យទេ។ នាំចូលឯកសារ ឬភ្ជាប់ឧបករណ៍ ដើម្បីគណនាសូចនាករទាំងនេះ។", "មានតែម្ចាស់ និងអ្នកគ្រប់គ្រងក្រុមហ៊ុនប៉ុណ្ណោះដែលអាចប្ដូរវិស័យបាន។", "ជ្រើសរើសវិស័យអាជីវកម្មរបស់អ្នក"),
    "mn": ("Үйл ажиллагааны салбар", "Үндсэн салбар", "Нэмэлт салбарууд (заавал биш)", "Салбарыг хадгалах", "Салбар хадгалагдлаа", "Таны импортолсон эх үүсвэрүүдээс илэрсэн", "Нэмэлт салбараар нэмэх", "Татгалзах", "Итгэлцүүр", "Санал болгох модулиуд", "Таны салбарт санал болгох үзүүлэлтүүд", "Одоогоор өгөгдлийн эх үүсвэр алга. Эдгээр үзүүлэлтийг тооцоолохын тулд файл импортлох эсвэл хэрэгсэл холбоно уу.", "Салбарыг зөвхөн компанийн эзэмшигч, админ өөрчилж чадна.", "Үйл ажиллагааны салбараа сонгоно уу"),
}


def build() -> dict:
    voice = json.loads(VOICE_CATALOG.read_text(encoding="utf-8"))
    missing = [locale for locale in LOCALES if locale not in UI_STRINGS or locale not in voice]
    if missing:
        raise SystemExit(f"Missing locales: {missing}")
    sectors = []
    extensions = {code: (en, fr) for code, en, fr, _engine, _modules, _subs in EXTENDED_SECTORS}
    for sector in COMPANY_SECTORS:
        if sector.code in extensions:
            translated = extension_labels(sector.code)
            labels = {locale: translated[locale] for locale in LOCALES}
        else:
            labels = {locale: voice[locale]["industries"][sector.code]["name"] for locale in LOCALES}
        voice_entry = voice["en"]["industries"].get(sector.code, {})
        nested = []
        for item in subsectors_for(sector.code):
            nested.append({
                "code": item.code,
                "sector_code": item.sector_code,
                "labels": {
                    locale: item.labels[locale] if sector.code in extensions else (item.labels.get(locale) or item.labels.get(locale.split("-")[0]) or item.labels["en"])
                    for locale in LOCALES
                },
            })
        if not nested:
            raise SystemExit(f"Missing subsectors for {sector.code}")
        sectors.append({
            "code": sector.code,
            "engine_sector": sector.engine_sector,
            "icon": voice_entry.get("icon", ""),
            "category": voice_entry.get("category", "other"),
            "recommended_modules": list(sector.recommended_modules),
            "labels": labels,
            "subsectors": nested,
        })
    ui = {locale: dict(zip(UI_KEYS, UI_STRINGS[locale], strict=True)) for locale in LOCALES}
    return {"version": 2, "locales": LOCALES, "sectors": sectors, "ui": ui}


def render_json(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=False) + "\n"


def render_dart(payload: dict) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    escaped = encoded.replace("\\", "\\\\").replace("'''", "\\'\\'\\'").replace("$", "\\$")
    return (
        "// GENERATED by scripts/build_company_sector_taxonomy.py. Do not edit.\n"
        "// ignore_for_file: lines_longer_than_80_chars\n\n"
        f"const String companySectorTaxonomyJson = '''{escaped}''';\n"
    )


def outputs() -> dict[Path, str]:
    payload = build()
    text = render_json(payload)
    return {SHARED_OUT: text, WEB_OUT: text, DART_OUT: render_dart(payload)}


def main() -> int:
    check = "--check" in sys.argv
    stale = []
    for path, content in outputs().items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == content:
            continue
        if check:
            stale.append(str(path.relative_to(ROOT)))
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    if stale:
        print("Stale generated taxonomy files: " + ", ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

