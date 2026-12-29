/** Stable commercial module identifiers; localized display names never change entitlements. */
export const COMMERCIAL_MODULE_KEYS = [
  "retail",
  "crm",
  "accounting",
  "marketing",
  "ocr",
  "hr",
  "voice",
  "media",
  "legal",
  "trading",
  "procurement",
  "projects",
  "manufacturing",
] as const;
type CommercialModuleKey = typeof COMMERCIAL_MODULE_KEYS[number];

const names: Record<string, string> = {
  fr: "Commerce|CRM|Finance|Marketing|Documents|Ressources humaines|Service client|Création de contenu|Juridique|Trading|Approvisionnement|Projets|Fabrication",
  en: "Commerce|CRM|Finance|Marketing|Documents|Human Resources|Customer Service|Content Creation|Legal|Trading|Procurement|Projects|Manufacturing",
  es: "Comercio|CRM|Finanzas|Marketing|Documentos|Recursos humanos|Atención al cliente|Creación de contenido|Jurídico|Trading|Compras|Proyectos|Fabricación",
  pt: "Comércio|CRM|Finanças|Marketing|Documentos|Recursos humanos|Atendimento ao cliente|Criação de conteúdo|Jurídico|Trading|Suprimentos|Projetos|Fabricação",
  ro: "Comerț|CRM|Finanțe|Marketing|Documente|Resurse umane|Asistență clienți|Creare de conținut|Juridic|Trading|Aprovizionare|Proiecte|Producție",
  de: "Handel|CRM|Finanzen|Marketing|Dokumente|Personalwesen|Kundenservice|Inhaltserstellung|Recht|Trading|Beschaffung|Projekte|Fertigung",
  it: "Commercio|CRM|Finanza|Marketing|Documenti|Risorse umane|Servizio clienti|Creazione di contenuti|Legale|Trading|Approvvigionamento|Progetti|Produzione",
  nl: "Handel|CRM|Financiën|Marketing|Documenten|Personeelszaken|Klantenservice|Contentcreatie|Juridisch|Trading|Inkoop|Projecten|Productie",
  pl: "Handel|CRM|Finanse|Marketing|Dokumenty|Kadry|Obsługa klienta|Tworzenie treści|Prawo|Trading|Zaopatrzenie|Projekty|Produkcja",
  ru: "Торговля|CRM|Финансы|Маркетинг|Документы|Персонал|Поддержка клиентов|Создание контента|Право|Трейдинг|Закупки|Проекты|Производство",
  uk: "Торгівля|CRM|Фінанси|Маркетинг|Документи|Персонал|Підтримка клієнтів|Створення контенту|Право|Трейдинг|Закупівлі|Проєкти|Виробництво",
  el: "Εμπόριο|CRM|Οικονομικά|Μάρκετινγκ|Έγγραφα|Ανθρώπινο δυναμικό|Εξυπηρέτηση πελατών|Δημιουργία περιεχομένου|Νομικά|Trading|Προμήθειες|Έργα|Παραγωγή",
  sv: "Handel|CRM|Ekonomi|Marknadsföring|Dokument|Personal|Kundservice|Innehållsskapande|Juridik|Trading|Inköp|Projekt|Tillverkning",
  tr: "Ticaret|CRM|Finans|Pazarlama|Belgeler|İnsan kaynakları|Müşteri hizmetleri|İçerik oluşturma|Hukuk|Trading|Tedarik|Projeler|Üretim",
  cs: "Obchod|CRM|Finance|Marketing|Dokumenty|Lidské zdroje|Zákaznická podpora|Tvorba obsahu|Právo|Trading|Nákup|Projekty|Výroba",
  ka: "ვაჭრობა|CRM|ფინანსები|მარკეტინგი|დოკუმენტები|ადამიანური რესურსები|მომხმარებელთა სერვისი|კონტენტის შექმნა|იურიდიული|ტრეიდინგი|შესყიდვები|პროექტები|წარმოება",
  hy: "Առևտուր|CRM|Ֆինանսներ|Մարքեթինգ|Փաստաթղթեր|Մարդկային ռեսուրսներ|Հաճախորդների սպասարկում|Բովանդակության ստեղծում|Իրավական|Թրեյդինգ|Գնումներ|Նախագծեր|Արտադրություն",
  ar: "التجارة|CRM|المالية|التسويق|المستندات|الموارد البشرية|خدمة العملاء|إنشاء المحتوى|القانونية|التداول|المشتريات|المشاريع|التصنيع",
  he: "מסחר|CRM|כספים|שיווק|מסמכים|משאבי אנוש|שירות לקוחות|יצירת תוכן|משפטי|מסחר בשוק|רכש|פרויקטים|ייצור",
  fa: "بازرگانی|CRM|مالی|بازاریابی|اسناد|منابع انسانی|خدمات مشتریان|تولید محتوا|حقوقی|معاملات|تأمین|پروژه‌ها|تولید",
  sw: "Biashara|CRM|Fedha|Masoko|Hati|Rasilimali watu|Huduma kwa wateja|Uundaji wa maudhui|Kisheria|Biashara ya fedha|Ununuzi|Miradi|Uzalishaji",
  am: "ንግድ|CRM|ፋይናንስ|ግብይት|ሰነዶች|የሰው ሀብት|የደንበኞች አገልግሎት|ይዘት መፍጠር|ሕጋዊ|ንግድ ልውውጥ|ግዥ|ፕሮጀክቶች|ማምረት",
  af: "Handel|CRM|Finansies|Bemarking|Dokumente|Menslike hulpbronne|Kliëntediens|Inhoudskepping|Regte|Handelmarkte|Verkryging|Projekte|Vervaardiging",
  ha: "Kasuwanci|CRM|Kuɗi|Tallatawa|Takardu|Ma'aikata|Hidimar abokan ciniki|Ƙirƙirar abun ciki|Shari'a|Ciniki|Saye-saye|Ayyuka|Masana'antu",
  zh: "商业|CRM|财务|营销|文档|人力资源|客户服务|内容创作|法务|交易|采购|项目|制造",
  ja: "コマース|CRM|財務|マーケティング|書類|人事|カスタマーサービス|コンテンツ作成|法務|トレーディング|調達|プロジェクト|製造",
  ko: "커머스|CRM|재무|마케팅|문서|인사|고객 서비스|콘텐츠 제작|법무|트레이딩|조달|프로젝트|제조",
  hi: "वाणिज्य|CRM|वित्त|विपणन|दस्तावेज़|मानव संसाधन|ग्राहक सेवा|सामग्री निर्माण|कानूनी|ट्रेडिंग|खरीद|परियोजनाएं|विनिर्माण",
  bn: "বাণিজ্য|CRM|অর্থ|বিপণন|নথি|মানবসম্পদ|গ্রাহক সেবা|কনটেন্ট তৈরি|আইনি|ট্রেডিং|ক্রয়|প্রকল্প|উৎপাদন",
  ur: "تجارت|CRM|مالیات|مارکیٹنگ|دستاویزات|انسانی وسائل|کسٹمر سروس|مواد کی تخلیق|قانونی|ٹریڈنگ|خریداری|منصوبے|تیاری",
  ta: "வர்த்தகம்|CRM|நிதி|சந்தைப்படுத்தல்|ஆவணங்கள்|மனித வளம்|வாடிக்கையாளர் சேவை|உள்ளடக்க உருவாக்கம்|சட்டம்|வர்த்தகச் சந்தை|கொள்முதல்|திட்டங்கள்|உற்பத்தி",
  pa: "ਵਪਾਰ|CRM|ਵਿੱਤ|ਮਾਰਕੀਟਿੰਗ|ਦਸਤਾਵੇਜ਼|ਮਨੁੱਖੀ ਸਰੋਤ|ਗਾਹਕ ਸੇਵਾ|ਸਮੱਗਰੀ ਸਿਰਜਣਾ|ਕਾਨੂੰਨੀ|ਟ੍ਰੇਡਿੰਗ|ਖਰੀਦ|ਪ੍ਰੋਜੈਕਟ|ਉਤਪਾਦਨ",
  ne: "वाणिज्य|CRM|वित्त|बजारीकरण|कागजात|मानव संसाधन|ग्राहक सेवा|सामग्री निर्माण|कानुनी|ट्रेडिङ|खरिद|परियोजना|उत्पादन",
  vi: "Thương mại|CRM|Tài chính|Tiếp thị|Tài liệu|Nhân sự|Dịch vụ khách hàng|Sáng tạo nội dung|Pháp lý|Giao dịch|Mua sắm|Dự án|Sản xuất",
  th: "การค้า|CRM|การเงิน|การตลาด|เอกสาร|ทรัพยากรบุคคล|บริการลูกค้า|การสร้างเนื้อหา|กฎหมาย|การเทรด|จัดซื้อ|โครงการ|การผลิต",
  id: "Perdagangan|CRM|Keuangan|Pemasaran|Dokumen|Sumber daya manusia|Layanan pelanggan|Pembuatan konten|Hukum|Perdagangan aset|Pengadaan|Proyek|Manufaktur",
  ms: "Perdagangan|CRM|Kewangan|Pemasaran|Dokumen|Sumber manusia|Khidmat pelanggan|Penciptaan kandungan|Undang-undang|Dagangan|Perolehan|Projek|Pembuatan",
  tl: "Komersiyo|CRM|Pananalapi|Marketing|Mga dokumento|Yamang pantao|Serbisyo sa customer|Paglikha ng nilalaman|Legal|Trading|Pagbili|Mga proyekto|Paggawa",
  my: "ကူးသန်းရောင်းဝယ်ရေး|CRM|ဘဏ္ဍာရေး|စျေးကွက်ရှာဖွေရေး|စာရွက်စာတမ်းများ|လူ့စွမ်းအားအရင်းအမြစ်|ဖောက်သည်ဝန်ဆောင်မှု|အကြောင်းအရာဖန်တီးမှု|ဥပဒေ|ကုန်သွယ်မှု|ဝယ်ယူရေး|စီမံကိန်းများ|ထုတ်လုပ်မှု",
  km: "ពាណិជ្ជកម្ម|CRM|ហិរញ្ញវត្ថុ|ទីផ្សារ|ឯកសារ|ធនធានមនុស្ស|សេវាអតិថិជន|ការបង្កើតមាតិកា|ច្បាប់|ការជួញដូរ|លទ្ធកម្ម|គម្រោង|ផលិតកម្ម",
  mn: "Худалдаа|CRM|Санхүү|Маркетинг|Баримт бичиг|Хүний нөөц|Хэрэглэгчийн үйлчилгээ|Контент бүтээх|Хууль|Арилжаа|Худалдан авалт|Төслүүд|Үйлдвэрлэл",
};

export function commercialModuleName(key: string, locale: string): string | undefined {
  const index = COMMERCIAL_MODULE_KEYS.indexOf(key as CommercialModuleKey);
  if (index < 0) return undefined;
  const language = locale.toLowerCase().split("-")[0];
  return names[language]?.split("|")[index];
}
