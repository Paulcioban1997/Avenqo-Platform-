/**
 * International plain-language copy for the 8 Trust Center categories and
 * international Privacy Policy sections (all 44 locales, RTL-ready).
 *
 * Zero technical jargon (no OTP/TLS/RLS/RBAC/SHA-256/enum names), zero
 * Quebec-only commercial framing, zero unverified external certifications,
 * and every "Consult" link targets a PUBLIC route or anchor (never /login).
 */

export interface TrustCategoryCard {
  id: string;
  title: string;
  summary: string;
  ctaLabel: string;
  href: string;
}

export interface TrustCenterCopy {
  kicker: string;
  subtitle: string;
  disclosure: string;
  navLinks: Array<{ label: string; href: string }>;
  categories: TrustCategoryCard[];
  privacyHeading: string;
  privacyIntro: string;
  privacyNote: string;
  privacySections: Array<{ id: string; title: string; body: string }>;
  backHome: string;
}

const FR_COPY: TrustCenterCopy = {
  kicker: "Centre de confiance international",
  subtitle:
    "Une présentation claire et transparente de la manière dont AVENQO protège les données, encadre l'intelligence artificielle et respecte la maîtrise de chaque entreprise cliente.",
  disclosure:
    "Nous publions uniquement des pratiques réellement en place. Aucune certification externe non obtenue, garantie absolue ou conformité universelle n'est revendiquée. Certains textes contractuels demeurent soumis à une validation juridique professionnelle avant commercialisation finale.",
  navLinks: [
    { label: "Confidentialité", href: "/privacy" },
    { label: "Conditions", href: "/terms" },
    { label: "Catégories de confiance", href: "/trust#categories" },
    { label: "Nous contacter", href: "/contact" },
  ],
  categories: [
    {
      id: "protection-des-donnees",
      title: "Protection des données",
      summary:
        "Vos informations professionnelles sont protégées pendant leur transmission et leur conservation. Les accès sont limités aux personnes autorisées au sein de votre entreprise et aux besoins réels du service.",
      ctaLabel: "Consulter",
      href: "/privacy#donnees-collectees",
    },
    {
      id: "separation-espaces",
      title: "Séparation des espaces des entreprises",
      summary:
        "Chaque organisation dispose de son propre espace strictement isolé. Les documents, chiffres, employés et conversations d'une entreprise ne sont jamais visibles par une autre.",
      ctaLabel: "Consulter",
      href: "/privacy#conservation",
    },
    {
      id: "ia-responsable",
      title: "Intelligence artificielle responsable",
      summary:
        "Les assistants IA travaillent exclusivement à partir des informations que vous autorisez. Les actions sensibles exigent toujours une validation humaine, et les données métier ne servent pas à entraîner des modèles publics.",
      ctaLabel: "Consulter",
      href: "/privacy#fournisseurs-ia",
    },
    {
      id: "contrats-signatures",
      title: "Contrats et signatures électroniques",
      summary:
        "Les accords commerciaux sont présentés avant toute activation payante. La signature s'effectue volontairement en deux étapes avec vérification d'identité par courriel, choix d'une signature tracée ou saisie, et archivage d'une copie PDF.",
      ctaLabel: "Consulter",
      href: "/terms",
    },
    {
      id: "paiements-securises",
      title: "Paiements sécurisés",
      summary:
        "Les paiements par carte sont traités directement par Stripe ; AVENQO ne conserve ni numéro complet de carte ni code de sécurité. L'essai gratuit de 7 jours ne déclenche aucun prélèvement automatique sans votre confirmation explicite.",
      ctaLabel: "Consulter",
      href: "/privacy#paiements",
    },
    {
      id: "gestion-exportation",
      title: "Gestion et exportation des données",
      summary:
        "Vous demeurez propriétaire de vos fichiers et enregistrements. Vous pouvez demander l'accès, la correction, l'exportation ou la suppression de vos données à tout moment, notamment avant la clôture d'un compte.",
      ctaLabel: "Consulter",
      href: "/privacy#droits-et-demandes",
    },
    {
      id: "services-internationaux",
      title: "Services internationaux et fournisseurs",
      summary:
        "AVENQO s'appuie sur des prestataires cloud, de messagerie, de paiement et d'intelligence artificielle reconnus. Certains traitements peuvent s'effectuer dans plusieurs régions du monde selon les services activés par votre entreprise.",
      ctaLabel: "Consulter",
      href: "/privacy#traitements-internationaux",
    },
    {
      id: "assistance-securite",
      title: "Assistance et sécurité",
      summary:
        "Notre équipe traite les demandes de confidentialité, les signalements de sécurité et les questions commerciales via un point de contact unique avec un engagement de réponse sous 24 à 48 heures ouvrables.",
      ctaLabel: "Consulter",
      href: "/contact",
    },
  ],
  privacyHeading: "Politique de confidentialité internationale",
  privacyIntro:
    "Dernière mise à jour : 1er janvier 2027 • Éditeur : PMC Solutions AI Inc. (Canada). Cette politique explique de manière accessible comment AVENQO traite les données personnelles et professionnelles dans le monde.",
  privacyNote:
    "Avertissement de transparence : cette politique reflète le fonctionnement technique actuel d'AVENQO et ne constitue pas une certification juridique définitive. Les délais légaux et obligations locales applicables dans chaque juridiction doivent faire l'objet d'une revue juridique humaine avant lancement commercial final.",
  privacySections: [
    {
      id: "donnees-collectees",
      title: "1. Données collectées",
      body: "Nous recueillons les informations nécessaires à la création et à la gestion de votre espace : identité et courriel des représentants et employés invités, coordonnées de l'entreprise, rôle et permissions, documents et fichiers importés volontairement, conversations avec l'assistant IA, données issues des intégrations que vous connectez, préférences de langue et références de facturation.",
    },
    {
      id: "finalites",
      title: "2. Finalités d'utilisation",
      body: "Ces données servent uniquement à fournir les services demandés par votre entreprise : accès sécurisé à l'espace de travail, exécution des modules activés, synchronisation des outils connectés, production d'analyses et de réponses IA sur demande, gestion des contrats et factures, assistance technique et prévention des abus.",
    },
    {
      id: "fournisseurs-ia",
      title: "3. Fournisseurs d'intelligence artificielle",
      body: "Selon la configuration active, AVENQO peut acheminer une demande autorisée vers OpenAI, Anthropic, Google Gemini ou xAI afin de générer une analyse ou une réponse. Seul le contexte nécessaire et permis par les droits de l'utilisateur est transmis. Nous n'utilisons pas vos données pour entraîner nos propres modèles publics et configurons l'usage entreprise de nos fournisseurs ; les conditions propres à chaque fournisseur demeurent applicables.",
    },
    {
      id: "integrations",
      title: "4. Intégrations tierces",
      body: "Lorsque votre entreprise connecte un logiciel externe (boutique en ligne, comptabilité, calendrier, messagerie ou téléphonie), AVENQO traite uniquement les données nécessaires à cette synchronisation. Révoquer une connexion arrête les futurs échanges, sans effacer les données déjà traitées chez le fournisseur tiers.",
    },
    {
      id: "traitements-internationaux",
      title: "5. Traitements et transferts internationaux",
      body: "Notre infrastructure d'hébergement, de stockage privé, de messagerie transactionnelle, de paiement et d'IA repose sur des fournisseurs internationaux (notamment Railway, Render, Vercel, Stripe, Resend, fournisseurs de stockage objet compatibles S3 et fournisseurs IA cités ci-dessus). Vos données peuvent donc être traitées hors de votre pays de résidence selon les lois et garanties contractuelles applicables.",
    },
    {
      id: "conservation",
      title: "6. Conservation et séparation des espaces",
      body: "Chaque entreprise est isolée logiquement des autres clients. Les fichiers et documents demeurent accessibles tant que le compte est actif ou selon vos instructions. Aucune donnée n'est supprimée automatiquement dès la fin des 7 jours d'essai gratuit. Les durées exactes de conservation varient selon le type de donnée, les obligations comptables et fiscales applicables et les cycles de rotation des sauvegardes chiffrées ; aucun délai universel arbitraire n'est annoncé.",
    },
    {
      id: "cookies",
      title: "7. Cookies et préférences locales",
      body: "Le site et l'application utilisent des cookies essentiels pour maintenir votre session sécurisée, ainsi que le stockage local du navigateur pour retenir la langue, le pays de tarification et le thème clair ou sombre. Nous n'installons pas de traceur publicitaire intrusif sans consentement requis.",
    },
    {
      id: "paiements",
      title: "8. Paiements et facturation",
      body: "Les transactions par carte bancaire sont traitées exclusivement par Stripe. AVENQO ne stocke jamais le numéro complet de carte ni le code de sécurité, et conserve uniquement les références d'abonnement, statuts de paiement et informations de facture. Pendant l'essai gratuit de 7 jours, aucun montant n'est prélevé automatiquement sans confirmation explicite du client.",
    },
    {
      id: "droits-et-demandes",
      title: "9. Accès, exportation, correction et suppression",
      body: "Les administrateurs et utilisateurs autorisés peuvent consulter, corriger, exporter et demander la suppression de leurs données depuis leur espace ou en écrivant à info@avenqo.ca (ainsi que via notre formulaire public de contact). Les suppressions vérifiées révoquent les sessions actives et les connecteurs associés, sous réserve des obligations légales de conservation fiscale et de l'expiration progressive des sauvegardes.",
    },
  ],
  backHome: "Retour à l'accueil",
};

const EN_COPY: TrustCenterCopy = {
  kicker: "International Trust Center",
  subtitle:
    "A clear, plain-language overview of how AVENQO protects business data, governs artificial intelligence, and keeps every customer organization in control.",
  disclosure:
    "We only publish practices that are genuinely in place. No unobtained external certification, absolute security promise, or universal compliance claim is made. Certain contractual documents remain subject to human legal review prior to final commercial release.",
  navLinks: [
    { label: "Privacy", href: "/privacy" },
    { label: "Terms", href: "/terms" },
    { label: "Trust Categories", href: "/trust#categories" },
    { label: "Contact Us", href: "/contact" },
  ],
  categories: [
    {
      id: "protection-des-donnees",
      title: "Data Protection",
      summary:
        "Your business information is protected while moving across networks and while stored. Access is restricted to authorized people inside your organization and strictly scoped to operating the service.",
      ctaLabel: "Read more",
      href: "/privacy#donnees-collectees",
    },
    {
      id: "separation-espaces",
      title: "Company Workspace Separation",
      summary:
        "Every organization operates inside its own isolated workspace. One company's documents, figures, team records, and conversations are never visible to another customer.",
      ctaLabel: "Read more",
      href: "/privacy#conservation",
    },
    {
      id: "ia-responsable",
      title: "Responsible Artificial Intelligence",
      summary:
        "AI assistants work solely with the information you authorize. Sensitive actions always require human confirmation, and your business records are not used to train public AI models.",
      ctaLabel: "Read more",
      href: "/privacy#fournisseurs-ia",
    },
    {
      id: "contrats-signatures",
      title: "Contracts and Electronic Signatures",
      summary:
        "Commercial agreements are presented clearly before any paid activation. Signing is voluntary in two separate steps with email identity verification, choice of drawn or typed signature, and archived PDF copies.",
      ctaLabel: "Read more",
      href: "/terms",
    },
    {
      id: "paiements-securises",
      title: "Secure Payments",
      summary:
        "Card payments are processed directly by Stripe; AVENQO never stores full card numbers or security codes. The 7-day free trial never triggers an automatic charge without your explicit confirmation.",
      ctaLabel: "Read more",
      href: "/privacy#paiements",
    },
    {
      id: "gestion-exportation",
      title: "Data Management and Export",
      summary:
        "You retain full ownership of your files and records. You may request access, correction, export, or deletion of your data at any time, including before closing an account.",
      ctaLabel: "Read more",
      href: "/privacy#droits-et-demandes",
    },
    {
      id: "services-internationaux",
      title: "International Services and Providers",
      summary:
        "AVENQO relies on established cloud hosting, email delivery, payment, and AI providers. Depending on enabled features, processing may occur across multiple countries under applicable terms.",
      ctaLabel: "Read more",
      href: "/privacy#traitements-internationaux",
    },
    {
      id: "assistance-securite",
      title: "Support and Security",
      summary:
        "Our team handles privacy requests, security reports, and commercial inquiries through a single contact channel with a 24–48 business-hour response commitment.",
      ctaLabel: "Read more",
      href: "/contact",
    },
  ],
  privacyHeading: "International Privacy Policy",
  privacyIntro:
    "Last updated: January 1, 2027 • Publisher: PMC Solutions AI Inc. (Canada). This policy explains in plain language how AVENQO handles personal and business data worldwide.",
  privacyNote:
    "Transparency notice: this policy reflects AVENQO's current technical operation and does not constitute final legal certification. Local statutory timelines and obligations across customer jurisdictions remain subject to professional legal review before final commercial launch.",
  privacySections: [
    {
      id: "donnees-collectees",
      title: "1. Data Collected",
      body: "We collect information required to create and run your workspace: names and email addresses of authorized representatives and invited employees, company details, assigned roles and permissions, files voluntarily uploaded, AI assistant conversations, data from integrations you connect, language preferences, and billing references.",
    },
    {
      id: "finalites",
      title: "2. Purposes of Processing",
      body: "This information is used solely to deliver the services requested by your company: secure workspace access, operating enabled business modules, synchronizing connected tools, generating requested AI analyses, managing contracts and invoices, providing support, and preventing abuse.",
    },
    {
      id: "fournisseurs-ia",
      title: "3. AI Providers",
      body: "Depending on active configuration, AVENQO may send an authorized request to OpenAI, Anthropic, Google Gemini, or xAI to produce an analysis or response. Only the necessary context allowed by the user's permissions is shared. We do not use customer data to train our own public models, and each provider's enterprise API terms apply.",
    },
    {
      id: "integrations",
      title: "4. Third-Party Integrations",
      body: "When your company connects external software (e-commerce, accounting, calendar, messaging, or telephony), AVENQO processes only the data needed for that synchronization. Revoking access stops future syncing without erasing data already held by the external provider.",
    },
    {
      id: "traitements-internationaux",
      title: "5. International Processing",
      body: "Our hosting, private file storage, transactional email, payments, and AI services rely on international providers (including Railway, Render, Vercel, Stripe, Resend, S3-compatible object storage providers, and the AI providers listed above). Your data may be processed outside your country of residence under applicable laws and contractual terms.",
    },
    {
      id: "conservation",
      title: "6. Retention and Workspace Separation",
      body: "Each organization is logically separated from all other customers. Uploaded documents remain available while the account stays active or per your instructions. No data is automatically deleted immediately when the 7-day free trial ends. Retention varies by data category, statutory accounting obligations, and encrypted backup rotation cycles; no arbitrary universal deadline is promised.",
    },
    {
      id: "cookies",
      title: "7. Cookies and Local Preferences",
      body: "The website and application use essential cookies to keep your session secure, plus browser local storage to remember language, billing country, and light/dark theme choices. We do not place intrusive advertising trackers without required consent.",
    },
    {
      id: "paiements",
      title: "8. Payments and Billing",
      body: "Card payments are processed exclusively by Stripe. AVENQO never stores full card numbers or security codes and keeps only subscription references, payment statuses, and invoice records. During the 7-day free trial, no automatic charge occurs without explicit customer confirmation.",
    },
    {
      id: "droits-et-demandes",
      title: "9. Access, Export, Correction, and Deletion",
      body: "Authorized administrators and users may access, correct, export, and request deletion of their data from their workspace or by emailing info@avenqo.ca (or using our public contact form). Verified deletion requests revoke active sessions and connected integrations, subject to statutory financial record retention and gradual expiration of encrypted backups.",
    },
  ],
  backHome: "Back to homepage",
};

const AR_COPY: TrustCenterCopy = {
  ...EN_COPY,
  kicker: "مركز الثقة الدولي",
  subtitle:
    "نظرة واضحة وبسيطة حول كيفية حماية AVENQO لبيانات الأعمال وتنظيم الذكاء الاصطناعي وضمان سيطرة كل شركة على بياناتها.",
  disclosure:
    "ننشر فقط الممارسات المطبقة فعليًا. لا ندّعي أي شهادات خارجية غير محصّل عليها أو ضمانات أمان مطلقة. تظل بعض المستندات التعاقدية خاضعة للمراجعة القانونية المتخصصة قبل الإطلاق التجاري النهائي.",
  navLinks: [
    { label: "الخصوصية", href: "/privacy" },
    { label: "الشروط", href: "/terms" },
    { label: "فئات الثقة", href: "/trust#categories" },
    { label: "اتصل بنا", href: "/contact" },
  ],
  categories: [
    { ...EN_COPY.categories[0], title: "حماية البيانات", summary: "تتم حماية معلومات عملك أثناء النقل والتخزين، ويقتصر الوصول على الأشخاص المصرح لهم داخل مؤسستك.", ctaLabel: "عرض" },
    { ...EN_COPY.categories[1], title: "فصل مساحات الشركات", summary: "تعمل كل شركة ضمن مساحة معزولة تمامًا. لا يمكن لأي شركة أخرى الاطلاع على ملفاتك أو بياناتك أو محادثاتك.", ctaLabel: "عرض" },
    { ...EN_COPY.categories[2], title: "الذكاء الاصطناعي المسؤول", summary: "تعتمد المساعدات الذكية فقط على البيانات المصرح بها، وتتطلب الإجراءات الحساسة تأكيدًا بشريًا.", ctaLabel: "عرض" },
    { ...EN_COPY.categories[3], title: "العقود والتوقيعات الإلكترونية", summary: "تُعرض الاتفاقيات قبل أي تفعيل مدفوع، ويتم التوقيع طوعًا بخطوتين مع التحقق عبر البريد الإلكتروني.", ctaLabel: "عرض" },
    { ...EN_COPY.categories[4], title: "المدفوعات الآمنة", summary: "تتم معالجة البطاقات عبر Stripe مباشرةً دون تخزين أرقام البطاقات لدى AVENQO، ولا يتم أي خصم تلقائي بعد التجربة دون موافقتك.", ctaLabel: "عرض" },
    { ...EN_COPY.categories[5], title: "إدارة البيانات وتصديرها", summary: "تحتفظ بملكية ملفاتك ويمكنك طلب الوصول أو التصحيح أو التصدير أو الحذف في أي وقت.", ctaLabel: "عرض" },
    { ...EN_COPY.categories[6], title: "الخدمات الدولية والمزودون", summary: "تعتمد AVENQO على مزودي سحابة ودفع وبريد وذكاء اصطناعي معروفين وفق الشروط المطبقة.", ctaLabel: "عرض" },
    { ...EN_COPY.categories[7], title: "الدعم والأمان", summary: "يعالج فريقنا طلبات الخصوصية والأمان والاستفسارات مع التزام بالرد خلال 24-48 ساعة عمل.", ctaLabel: "عرض" },
  ],
  privacyHeading: "سياسة الخصوصية الدولية",
  backHome: "العودة إلى الرئيسية",
};

const RESPONSE_COMMITMENT_BY_LOCALE: Record<string, string> = {
  fr: "Engagement de réponse 24-48h",
  "fr-CA": "Engagement de réponse 24-48h",
  "fr-FR": "Engagement de réponse 24-48h",
  en: "24–48h response commitment",
  "en-GB": "24–48h response commitment",
  es: "Compromiso de respuesta de 24-48 h",
  pt: "Compromisso de resposta de 24-48 h",
  ro: "Angajament de răspuns 24-48h",
  de: "Antwortzusage innerhalb von 24–48 Std.",
  it: "Impegno di risposta entro 24-48 ore",
  nl: "Reactietijd: 24-48 uur",
  pl: "Gwarancja odpowiedzi: 24–48 godz.",
  ru: "Ответ в течение 24–48 часов",
  uk: "Відповідь протягом 24–48 годин",
  el: "Δέσμευση απάντησης 24–48 ωρών",
  sv: "Svar inom 24–48 timmar",
  tr: "24-48 saat yanıt taahhüdü",
  cs: "Závazek odpovědi do 24–48 hodin",
  ka: "პასუხი 24–48 საათში",
  hy: "Պատասխան 24–48 ժամում",
  ar: "التزام بالرد خلال 24-48 ساعة",
  "ar-EG": "التزام بالرد خلال 24-48 ساعة",
  he: "התחייבות למענה תוך 24–48 שעות",
  fa: "تعهد پاسخ‌گویی در ۲۴ تا ۴۸ ساعت",
  sw: "Ahadi ya kujibu ndani ya saa 24–48",
  am: "በ24–48 ሰዓታት ውስጥ የመመለስ ቃል",
  af: "Reaksieverpligting van 24–48 uur",
  ha: "Alkawarin amsa cikin sa'o'i 24–48",
  zh: "24–48 小时响应承诺",
  ja: "24〜48時間以内の返信",
  ko: "24~48시간 내 답변 약속",
  hi: "24–48 घंटे में उत्तर की प्रतिबद्धता",
  bn: "২৪–৪৮ ঘণ্টার মধ্যে উত্তরের প্রতিশ্রুতি",
  ur: "24 سے 48 گھنٹوں میں جواب کی یقین دہانی",
  ta: "24–48 மணி நேரத்தில் பதில் அளிக்கும் உறுதி",
  pa: "24–48 ਘੰਟਿਆਂ ਵਿੱਚ ਜਵਾਬ ਦਾ ਵਾਅਦਾ",
  ne: "२४–४८ घण्टामा जवाफ दिने प्रतिबद्धता",
  vi: "Cam kết phản hồi trong 24–48 giờ",
  th: "มุ่งมั่นตอบกลับภายใน 24–48 ชั่วโมง",
  id: "Komitmen respons 24–48 jam",
  ms: "Komitmen maklum balas 24–48 jam",
  tl: "Pangako ng tugon sa loob ng 24–48 oras",
  my: "၂၄–၄၈ နာရီအတွင်း ပြန်ကြားရန် ကတိကဝတ်",
  km: "ការប្តេជ្ញាឆ្លើយតបក្នុង ២៤–៤៨ ម៉ោង",
  mn: "24–48 цагийн дотор хариу өгөх амлалт",
};

export function trustCenterCopyForLocale(locale: string): TrustCenterCopy {
  const norm = (locale || "fr").toLowerCase();
  if (norm.startsWith("fr")) return FR_COPY;
  if (norm.startsWith("ar")) return AR_COPY;
  return EN_COPY;
}

export function responseCommitmentForLocale(locale: string): string {
  if (RESPONSE_COMMITMENT_BY_LOCALE[locale]) return RESPONSE_COMMITMENT_BY_LOCALE[locale];
  const base = (locale || "en").split("-")[0].toLowerCase();
  return RESPONSE_COMMITMENT_BY_LOCALE[base] ?? "24–48h response commitment";
}
