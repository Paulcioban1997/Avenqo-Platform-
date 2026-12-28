import 'package:intl/intl.dart';
import 'package:avenqo/i18n/commercial_billing_copy.generated.dart';

// Commercial names synchronized with web/src/lib/i18n/commercial-module-names.ts.
const commercialModuleKeys = <String>['retail', 'crm', 'accounting', 'marketing', 'ocr', 'hr', 'voice', 'media', 'legal', 'trading'];
const _names = <String, String>{
  'fr': 'Ventes et commerce|Clients et rendez-vous|Comptabilité|Marketing|Documents|Ressources humaines|Assistant vocal|Création de contenu|Juridique|Marchés financiers',
  'en': 'Sales & Commerce|Customers & Appointments|Accounting|Marketing|Documents|Human Resources|Voice Assistant|Content Creation|Legal|Financial Markets',
  'es': 'Ventas y comercio|Clientes y citas|Contabilidad|Marketing|Documentos|Recursos humanos|Asistente de voz|Creación de contenido|Asuntos legales|Mercados financieros',
  'pt': 'Vendas e comércio|Clientes e agendamentos|Contabilidade|Marketing|Documentos|Recursos humanos|Assistente de voz|Criação de conteúdo|Jurídico|Mercados financeiros',
  'ro': 'Vânzări și comerț|Clienți și programări|Contabilitate|Marketing|Documente|Resurse umane|Asistent vocal|Creare de conținut|Juridic|Piețe financiare',
  'de': 'Vertrieb und Handel|Kunden und Termine|Buchhaltung|Marketing|Dokumente|Personalwesen|Sprachassistent|Inhaltserstellung|Recht|Finanzmärkte',
  'it': 'Vendite e commercio|Clienti e appuntamenti|Contabilità|Marketing|Documenti|Risorse umane|Assistente vocale|Creazione di contenuti|Affari legali|Mercati finanziari',
  'nl': 'Verkoop en handel|Klanten en afspraken|Boekhouding|Marketing|Documenten|Personeelszaken|Spraakassistent|Contentcreatie|Juridische zaken|Financiële markten',
  'pl': 'Sprzedaż i handel|Klienci i terminy|Księgowość|Marketing|Dokumenty|Kadry|Asystent głosowy|Tworzenie treści|Sprawy prawne|Rynki finansowe',
  'ru': 'Продажи и торговля|Клиенты и записи|Бухгалтерия|Маркетинг|Документы|Персонал|Голосовой помощник|Создание контента|Правовые вопросы|Финансовые рынки',
  'uk': 'Продажі й торгівля|Клієнти та записи|Бухгалтерія|Маркетинг|Документи|Персонал|Голосовий помічник|Створення контенту|Правові питання|Фінансові ринки',
  'el': 'Πωλήσεις και εμπόριο|Πελάτες και ραντεβού|Λογιστική|Μάρκετινγκ|Έγγραφα|Ανθρώπινο δυναμικό|Φωνητικός βοηθός|Δημιουργία περιεχομένου|Νομικά θέματα|Χρηματοπιστωτικές αγορές',
  'sv': 'Försäljning och handel|Kunder och bokningar|Bokföring|Marknadsföring|Dokument|Personal|Röstassistent|Innehållsskapande|Juridik|Finansmarknader',
  'tr': 'Satış ve ticaret|Müşteriler ve randevular|Muhasebe|Pazarlama|Belgeler|İnsan kaynakları|Sesli asistan|İçerik oluşturma|Hukuk|Finansal piyasalar',
  'cs': 'Prodej a obchod|Zákazníci a schůzky|Účetnictví|Marketing|Dokumenty|Lidské zdroje|Hlasový asistent|Tvorba obsahu|Právní záležitosti|Finanční trhy',
  'ka': 'გაყიდვები და ვაჭრობა|კლიენტები და შეხვედრები|ბუღალტერია|მარკეტინგი|დოკუმენტები|ადამიანური რესურსები|ხმოვანი ასისტენტი|კონტენტის შექმნა|სამართლებრივი საკითხები|ფინანსური ბაზრები',
  'hy': 'Վաճառք և առևտուր|Հաճախորդներ և հանդիպումներ|Հաշվապահություն|Մարքեթինգ|Փաստաթղթեր|Մարդկային ռեսուրսներ|Ձայնային օգնական|Բովանդակության ստեղծում|Իրավական հարցեր|Ֆինանսական շուկաներ',
  'ar': 'المبيعات والتجارة|العملاء والمواعيد|المحاسبة|التسويق|المستندات|الموارد البشرية|المساعد الصوتي|إنشاء المحتوى|الشؤون القانونية|الأسواق المالية',
  'he': 'מכירות ומסחר|לקוחות ופגישות|הנהלת חשבונות|שיווק|מסמכים|משאבי אנוש|עוזר קולי|יצירת תוכן|עניינים משפטיים|שווקים פיננסיים',
  'fa': 'فروش و تجارت|مشتریان و قرارها|حسابداری|بازاریابی|اسناد|منابع انسانی|دستیار صوتی|تولید محتوا|امور حقوقی|بازارهای مالی',
  'sw': 'Mauzo na biashara|Wateja na miadi|Uhasibu|Masoko|Hati|Rasilimali watu|Msaidizi wa sauti|Uundaji wa maudhui|Masuala ya kisheria|Masoko ya fedha',
  'am': 'ሽያጭ እና ንግድ|ደንበኞች እና ቀጠሮዎች|የሂሳብ አያያዝ|ግብይት|ሰነዶች|የሰው ሀብት|የድምፅ ረዳት|ይዘት መፍጠር|የሕግ ጉዳዮች|የፋይናንስ ገበያዎች',
  'af': 'Verkope en handel|Kliënte en afsprake|Rekeningkunde|Bemarking|Dokumente|Menslike hulpbronne|Stemassistent|Inhoudskepping|Regsaangeleenthede|Finansiële markte',
  'ha': 'Tallace-tallace da kasuwanci|Abokan ciniki da alƙawura|Lissafin kuɗi|Tallatawa|Takardu|Ma\'aikata|Mataimakin murya|Ƙirƙirar abun ciki|Harkokin shari\'a|Kasuwannin kuɗi',
  'zh': '销售与商务|客户与预约|会计|市场营销|文档|人力资源|语音助手|内容创作|法务|金融市场',
  'ja': '販売・商取引|顧客・予約|会計|マーケティング|書類|人事|音声アシスタント|コンテンツ作成|法務|金融市場',
  'ko': '판매 및 상거래|고객 및 예약|회계|마케팅|문서|인사 관리|음성 비서|콘텐츠 제작|법무|금융 시장',
  'hi': 'बिक्री और वाणिज्य|ग्राहक और अपॉइंटमेंट|लेखांकन|विपणन|दस्तावेज़|मानव संसाधन|वॉइस असिस्टेंट|सामग्री निर्माण|कानूनी मामले|वित्तीय बाज़ार',
  'bn': 'বিক্রয় ও বাণিজ্য|গ্রাহক ও অ্যাপয়েন্টমেন্ট|হিসাবরক্ষণ|বিপণন|নথি|মানবসম্পদ|ভয়েস সহকারী|কনটেন্ট তৈরি|আইনি বিষয়|আর্থিক বাজার',
  'ur': 'فروخت اور تجارت|صارفین اور ملاقاتیں|حساب داری|مارکیٹنگ|دستاویزات|انسانی وسائل|صوتی معاون|مواد کی تخلیق|قانونی امور|مالیاتی منڈیاں',
  'ta': 'விற்பனை மற்றும் வர்த்தகம்|வாடிக்கையாளர்கள் மற்றும் சந்திப்புகள்|கணக்கியல்|சந்தைப்படுத்தல்|ஆவணங்கள்|மனித வளம்|குரல் உதவியாளர்|உள்ளடக்க உருவாக்கம்|சட்ட விவகாரங்கள்|நிதிச் சந்தைகள்',
  'pa': 'ਵਿਕਰੀ ਅਤੇ ਵਪਾਰ|ਗਾਹਕ ਅਤੇ ਮੁਲਾਕਾਤਾਂ|ਲੇਖਾਕਾਰੀ|ਮਾਰਕੀਟਿੰਗ|ਦਸਤਾਵੇਜ਼|ਮਨੁੱਖੀ ਸਰੋਤ|ਆਵਾਜ਼ ਸਹਾਇਕ|ਸਮੱਗਰੀ ਸਿਰਜਣਾ|ਕਾਨੂੰਨੀ ਮਾਮਲੇ|ਵਿੱਤੀ ਬਾਜ਼ਾਰ',
  'ne': 'बिक्री र व्यापार|ग्राहक र भेटघाट|लेखांकन|बजारीकरण|कागजात|मानव संसाधन|आवाज सहायक|सामग्री निर्माण|कानुनी मामिला|वित्तीय बजार',
  'vi': 'Bán hàng và thương mại|Khách hàng và lịch hẹn|Kế toán|Tiếp thị|Tài liệu|Nhân sự|Trợ lý giọng nói|Sáng tạo nội dung|Pháp lý|Thị trường tài chính',
  'th': 'การขายและการค้า|ลูกค้าและการนัดหมาย|บัญชี|การตลาด|เอกสาร|ทรัพยากรบุคคล|ผู้ช่วยเสียง|การสร้างเนื้อหา|กฎหมาย|ตลาดการเงิน',
  'id': 'Penjualan dan perdagangan|Pelanggan dan janji temu|Akuntansi|Pemasaran|Dokumen|Sumber daya manusia|Asisten suara|Pembuatan konten|Urusan hukum|Pasar keuangan',
  'ms': 'Jualan dan perdagangan|Pelanggan dan janji temu|Perakaunan|Pemasaran|Dokumen|Sumber manusia|Pembantu suara|Penciptaan kandungan|Hal ehwal undang-undang|Pasaran kewangan',
  'tl': 'Benta at kalakalan|Mga kliyente at appointment|Accounting|Marketing|Mga dokumento|Yamang pantao|Voice assistant|Paglikha ng nilalaman|Usaping legal|Mga pamilihang pinansyal',
  'my': 'အရောင်းနှင့် ကူးသန်းရောင်းဝယ်ရေး|ဖောက်သည်များနှင့် ချိန်းဆိုမှုများ|စာရင်းကိုင်|စျေးကွက်ရှာဖွေရေး|စာရွက်စာတမ်းများ|လူ့စွမ်းအားအရင်းအမြစ်|အသံအကူ|အကြောင်းအရာဖန်တီးမှု|ဥပဒေရေးရာ|ဘဏ္ဍာရေးစျေးကွက်များ',
  'km': 'ការលក់ និងពាណិជ្ជកម្ម|អតិថិជន និងការណាត់ជួប|គណនេយ្យ|ទីផ្សារ|ឯកសារ|ធនធានមនុស្ស|ជំនួយការសំឡេង|ការបង្កើតមាតិកា|កិច្ចការច្បាប់|ទីផ្សារហិរញ្ញវត្ថុ',
  'mn': 'Борлуулалт ба худалдаа|Үйлчлүүлэгч ба уулзалт|Нягтлан бодох бүртгэл|Маркетинг|Баримт бичиг|Хүний нөөц|Дуут туслах|Контент бүтээх|Хууль эрх зүй|Санхүүгийн зах зээл',
};

String commercialModuleName(String key, String locale) {
  final index = commercialModuleKeys.indexOf(key);
  if (index < 0) return key;
  final language = locale.toLowerCase().split('-').first;
  return (_names[language] ?? _names['en']!).split('|')[index];
}

String _formatCommercialNumber(String locale, num n, {bool price = false}) {
  final code = locale.startsWith('fr') ? 'fr_CA' : locale.replaceAll('-', '_');
  try {
    return price ? NumberFormat.decimalPatternDigits(locale: code, decimalDigits: 2).format(n) : NumberFormat.decimalPattern(code).format(n);
  } catch (_) {
    return price ? n.toStringAsFixed(2) : n.toString();
  }
}

String commercialPlanModuleCount(String locale, int index, {int? catalogSize}) {
  final total = catalogSize ?? commercialModuleKeys.length;
  final cap = index == 2 ? total : (index == 0 ? 2 : 5);
  final count = cap > total ? total : cap;
  return commercialBillingLabel(locale, 'modules').replaceAll('{n}', _formatCommercialNumber(locale, count)).replaceAll('{total}', _formatCommercialNumber(locale, total));
}

String commercialPlanPrice(String locale, int index, {bool annual = false, num? amount}) {
  final price = amount ?? (annual ? [399.99, 899.99, 2499.99][index] : [39.99, 89.99, 249.99][index]);
  final prefix = index == 2 ? '${commercialBillingLabel(locale, 'from')} ' : '';
  return '$prefix${_formatCommercialNumber(locale, price, price: true)} CAD / ${commercialBillingLabel(locale, annual ? 'year' : 'month')}';
}

String commercialPlanTitle(String locale, int index) => commercialBillingLabel(locale, ['baseTitle', 'proTitle', 'enterpriseTitle'][index]);

List<String> commercialPlanBenefits(String locale, int index) {
  final fr = locale.startsWith('fr');
  final benefits = commercialLocalizedBenefits(locale, index);
  final comparison = Map<String, String>.from(commercialBillingCopy(locale)['comparison'] as Map);
  if (index == 2) return [
    commercialBillingLabel(locale, 'allSubtitle'),
    "${comparison['totalStorage']}: ${comparison['upTo']!.replaceAll('{n}', fr ? '100 To' : '100 TB')}",
    "${comparison['maxFile']}: ${fr ? '5 Go' : '5 GB'}",
    "${comparison['dataImportFile']}: ${fr ? '250 Mo' : '250 MB'}",
    comparison['quoteNote']!,
    ...benefits,
  ];
  return [
    commercialBillingLabel(locale, 'seats').replaceAll('{n}', _formatCommercialNumber(locale, index == 0 ? 3 : 10)),
    commercialBillingLabel(locale, 'credits').replaceAll('{n}', _formatCommercialNumber(locale, index == 0 ? 6500 : 25000)),
    "${comparison['totalStorage']}: ${index == 0 ? (fr ? '500 Go' : '500 GB') : (fr ? '2 To' : '2 TB')}",
    "${comparison['maxFile']}: ${index == 0 ? (fr ? '250 Mo' : '250 MB') : (fr ? '1 Go' : '1 GB')}",
    "${comparison['dataImportFile']}: ${fr ? '250 Mo' : '250 MB'}",
    ...benefits,
  ];
}

/// Describe the commercial module without claiming native screens or live integrations are certified.
List<String> commercialModuleDetails(String key, String locale) {
  final fr = locale.startsWith('fr');
  final details = <String, List<String>>{
    'retail': ['Ventes, commandes, stocks et reçus des sources connectées.', 'Boutique : suivre les commandes ; restaurant : surveiller les ventes.', 'Sales, orders, inventory and receipts from connected sources.', 'Shop: follow orders; restaurant: monitor sales.'],
    'crm': ['Fiches clients, rendez-vous et disponibilités.', 'Salon : planifier les prestations ; garage : organiser les interventions.', 'Customer records, appointments and availability.', 'Salon: schedule services; garage: organize repairs.'],
    'accounting': ['Revenus, dépenses, factures à payer et rapports.', 'Garage : suivre les charges ; cabinet : préparer les rapports.', 'Revenue, expenses, unpaid invoices and reports.', 'Garage: track expenses; office: prepare reports.'],
    'marketing': ['Suivi des campagnes connectées et préparation de textes.', 'Restaurant : suivre une promotion ; boutique : comparer les campagnes.', 'Track connected campaigns and draft copy.', 'Restaurant: track a promotion; shop: compare campaigns.'],
    'ocr': ['Importer, consulter et extraire les informations des documents.', 'Construction : retrouver les pièces ; commerce : traiter les justificatifs.', 'Import, view and extract information from documents.', 'Construction: find records; retailer: process receipts.'],
    'hr': ['Dossiers employés, compétences et demandes de congés.', 'Commerce : organiser les congés ; garage : suivre les compétences.', 'Employee records, skills and leave requests.', 'Retail: organize leave; garage: track skills.'],
    'voice': ['Accueil téléphonique après configuration et selon les droits accordés.', 'Salon : orienter les clients ; services : répondre aux appels.', 'Phone reception once configured and within granted permissions.', 'Salon: guide customers; services: answer calls.'],
    'media': ['Préparer des textes et brouillons professionnels.', 'Boutique : décrire un produit ; restaurant : préparer une annonce.', 'Prepare professional copy and communication drafts.', 'Shop: describe a product; restaurant: prepare an announcement.'],
    'legal': ['Analyser et comparer des documents, sans conseil juridique.', 'Cabinet : résumer un contrat ; construction : comparer des clauses.', 'Analyze and compare documents, not legal advice.', 'Office: summarize a contract; construction: compare clauses.'],
    'trading': ['Cours crypto publics et listes de suivi, sans courtage.', 'Entreprise : suivre un marché ; analyste : comparer les variations.', 'Public crypto prices and watchlists, no brokerage.', 'Business: monitor a market; analyst: compare price movements.'],
  };
  final entry = details[key];
  return entry == null ? ['', ''] : entry.sublist(fr ? 0 : 2, fr ? 2 : 4);
}
