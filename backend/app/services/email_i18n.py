"""Native corporate email strings for all 44 canonical AVENQO locales.

Supports LTR and RTL scripts (ar, ar-EG, he, fa, ur). Every corporate email
uses the unified PMC SOLUTIONS AI INC. signature, dynamic copyright year,
confidentiality notice and links to official Privacy, Terms and Trust pages.
"""

from __future__ import annotations

from dataclasses import dataclass

RTL_LOCALES = frozenset({"ar", "ar-EG", "he", "fa", "ur"})


@dataclass(frozen=True, slots=True)
class EmailLocaleCopy:
    code: str
    direction: str
    greeting_named: str
    greeting_plain: str
    closing: str
    team: str
    tagline: str
    copyright_tpl: str
    confidentiality: str
    privacy_label: str
    terms_label: str
    trust_label: str
    fallback_link_note: str
    support_question: str
    contract_names: dict[str, str]


def _c(
    code: str,
    greeting_named: str,
    greeting_plain: str,
    closing: str,
    team: str,
    tagline: str,
    copyright_tpl: str,
    confidentiality: str,
    privacy_label: str,
    terms_label: str,
    trust_label: str,
    fallback_link_note: str,
    support_question: str,
    contract_names: dict[str, str] | None = None,
) -> EmailLocaleCopy:
    direction = "rtl" if code in RTL_LOCALES else "ltr"
    default_contracts = {
        "MUTUAL_NDA": "Mutual Non-Disclosure Agreement (NDA)",
        "SAAS_SUBSCRIPTION": "SaaS Subscription Agreement",
        "DATA_PROCESSING_ADDENDUM": "Data Processing Addendum (DPA)",
        "PRIVATE_LICENSE": "Private Software License",
    }
    return EmailLocaleCopy(
        code=code,
        direction=direction,
        greeting_named=greeting_named,
        greeting_plain=greeting_plain,
        closing=closing,
        team=team,
        tagline=tagline,
        copyright_tpl=copyright_tpl,
        confidentiality=confidentiality,
        privacy_label=privacy_label,
        terms_label=terms_label,
        trust_label=trust_label,
        fallback_link_note=fallback_link_note,
        support_question=support_question,
        contract_names=contract_names or default_contracts,
    )


_FR_CONTRACTS = {
    "MUTUAL_NDA": "Accord de confidentialité (NDA)",
    "SAAS_SUBSCRIPTION": "Contrat d'abonnement SaaS",
    "DATA_PROCESSING_ADDENDUM": "Addenda de protection des données (DPA)",
    "PRIVATE_LICENSE": "Licence logicielle privée",
}

_FR = _c(
    "fr", "Bonjour {name},", "Bonjour,", "Cordialement,", "L'équipe AVENQO",
    "Plateforme intelligente d'analyse et de gestion d'entreprise",
    "© {year} PMC Solutions AI Inc. Tous droits réservés.",
    "Ce message et ses pièces jointes sont confidentiels et destinés exclusivement à leur destinataire.",
    "Confidentialité", "Conditions d'utilisation", "Centre de confiance",
    "Le bouton ne fonctionne pas ? Copiez ce lien :", "Questions ou assistance :",
    _FR_CONTRACTS,
)
_EN = _c(
    "en", "Hello {name},", "Hello,", "Kind regards,", "The AVENQO Team",
    "Intelligent business analytics and management platform",
    "© {year} PMC Solutions AI Inc. All rights reserved.",
    "This message and any attachments are confidential and intended solely for the recipient.",
    "Privacy Policy", "Terms of Service", "Trust Center",
    "Button not working? Copy this link:", "Questions or support:",
)

EMAIL_LOCALE_COPY: dict[str, EmailLocaleCopy] = {
    "fr": _FR,
    "fr-FR": _FR,
    "en": _EN,
    "en-GB": _EN,
    "es": _c(
        "es", "Hola {name},", "Hola,", "Cordialmente,", "El equipo AVENQO",
        "Plataforma inteligente de análisis y gestión empresarial",
        "© {year} PMC Solutions AI Inc. Todos los derechos reservados.",
        "Este mensaje y sus archivos adjuntos son confidenciales y están destinados únicamente al destinatario.",
        "Privacidad", "Términos", "Centro de confianza",
        "¿El botón no funciona? Copie este enlace:", "¿Preguntas o soporte?:",
        {"MUTUAL_NDA": "Acuerdo de confidencialidad (NDA)", "SAAS_SUBSCRIPTION": "Contrato de suscripción SaaS", "DATA_PROCESSING_ADDENDUM": "Anexo de tratamiento de datos (DPA)", "PRIVATE_LICENSE": "Licencia privada de software"},
    ),
    "pt": _c(
        "pt", "Olá {name},", "Olá,", "Atenciosamente,", "A equipe AVENQO",
        "Plataforma inteligente de análise e gestão empresarial",
        "© {year} PMC Solutions AI Inc. Todos os direitos reservados.",
        "Esta mensagem e quaisquer anexos são confidenciais e destinados apenas ao destinatário.",
        "Privacidade", "Termos", "Centro de confiança",
        "O botão não funciona? Copie este link:", "Dúvidas ou suporte:",
        {"MUTUAL_NDA": "Acordo de confidencialidade (NDA)", "SAAS_SUBSCRIPTION": "Contrato de assinatura SaaS", "DATA_PROCESSING_ADDENDUM": "Aditivo de proteção de dados (DPA)", "PRIVATE_LICENSE": "Licença privada de software"},
    ),
    "ro": _c(
        "ro", "Bună ziua {name},", "Bună ziua,", "Cu stimă,", "Echipa AVENQO",
        "Platformă inteligentă de analiză și management al afacerii",
        "© {year} PMC Solutions AI Inc. Toate drepturile rezervate.",
        "Acest mesaj și atașamentele sunt confidențiale și destinate exclusiv destinatarului.",
        "Confidențialitate", "Termeni", "Centru de încredere",
        "Butonul nu funcționează? Copiați acest link:", "Întrebări sau suport:",
        {"MUTUAL_NDA": "Acord de confidențialitate (NDA)", "SAAS_SUBSCRIPTION": "Contract de abonament SaaS", "DATA_PROCESSING_ADDENDUM": "Act adițional privind protecția datelor (DPA)", "PRIVATE_LICENSE": "Licență software privată"},
    ),
    "de": _c(
        "de", "Guten Tag {name},", "Guten Tag,", "Mit freundlichen Grüßen,", "Ihr AVENQO-Team",
        "Intelligente Plattform für Unternehmensanalyse und -management",
        "© {year} PMC Solutions AI Inc. Alle Rechte vorbehalten.",
        "Diese Nachricht und etwaige Anhänge sind vertraulich und nur für den Empfänger bestimmt.",
        "Datenschutz", "Nutzungsbedingungen", "Trust Center",
        "Schaltfläche funktioniert nicht? Link kopieren:", "Fragen oder Support:",
        {"MUTUAL_NDA": "Vertraulichkeitsvereinbarung (NDA)", "SAAS_SUBSCRIPTION": "SaaS-Abonnementvertrag", "DATA_PROCESSING_ADDENDUM": "Auftragsverarbeitungsvertrag (AVV/DPA)", "PRIVATE_LICENSE": "Private Softwarelizenz"},
    ),
    "it": _c(
        "it", "Gentile {name},", "Gentile cliente,", "Cordiali saluti,", "Il team AVENQO",
        "Piattaforma intelligente di analisi e gestione aziendale",
        "© {year} PMC Solutions AI Inc. Tutti i diritti riservati.",
        "Questo messaggio e gli eventuali allegati sono riservati al solo destinatario.",
        "Privacy", "Termini", "Centro sicurezza",
        "Il pulsante non funziona? Copia questo link:", "Domande o assistenza:",
        {"MUTUAL_NDA": "Accordo di riservatezza (NDA)", "SAAS_SUBSCRIPTION": "Contratto di abbonamento SaaS", "DATA_PROCESSING_ADDENDUM": "Addendum sul trattamento dei dati (DPA)", "PRIVATE_LICENSE": "Licenza software privata"},
    ),
    "nl": _c(
        "nl", "Hallo {name},", "Hallo,", "Met vriendelijke groet,", "Het AVENQO-team",
        "Intelligent platform voor bedrijfsanalyse en -beheer",
        "© {year} PMC Solutions AI Inc. Alle rechten voorbehouden.",
        "Dit bericht en eventuele bijlagen zijn vertrouwelijk en uitsluitend bestemd voor de ontvanger.",
        "Privacy", "Voorwaarden", "Vertrouwenscentrum",
        "Werkt de knop niet? Kopieer deze link:", "Vragen of ondersteuning:",
    ),
    "pl": _c(
        "pl", "Dzień dobry {name},", "Dzień dobry,", "Z poważaniem,", "Zespół AVENQO",
        "Inteligentna platforma analizy i zarządzania firmą",
        "© {year} PMC Solutions AI Inc. Wszelkie prawa zastrzeżone.",
        "Ta wiadomość oraz załączniki są poufne i przeznaczone wyłącznie dla adresata.",
        "Prywatność", "Regulamin", "Centrum zaufania",
        "Przycisk nie działa? Skopiuj ten link:", "Pytania lub pomoc:",
    ),
    "ru": _c(
        "ru", "Здравствуйте, {name}!", "Здравствуйте!", "С уважением,", "Команда AVENQO",
        "Интеллектуальная платформа бизнес-аналитики и управления",
        "© {year} PMC Solutions AI Inc. Все права защищены.",
        "Это сообщение и вложения конфиденциальны и предназначены исключительно для адресата.",
        "Конфиденциальность", "Условия", "Центр доверия",
        "Кнопка не работает? Скопируйте ссылку:", "Вопросы и поддержка:",
    ),
    "uk": _c(
        "uk", "Вітаємо, {name}!", "Вітаємо!", "З повагою,", "Команда AVENQO",
        "Інтелектуальна платформа бізнес-аналітики та управління",
        "© {year} PMC Solutions AI Inc. Усі права захищено.",
        "Це повідомлення та вкладення є конфіденційними та призначені виключно для адресата.",
        "Конфіденційність", "Умови", "Центр довіри",
        "Кнопка не працює? Скопіюйте посилання:", "Питання та підтримка:",
    ),
    "el": _c(
        "el", "Γεια σας {name},", "Γεια σας,", "Με εκτίμηση,", "Η ομάδα AVENQO",
        "Έξυπνη πλατφόρμα ανάλυσης και διαχείρισης επιχειρήσεων",
        "© {year} PMC Solutions AI Inc. Με επιφύλαξη παντός δικαιώματος.",
        "Αυτό το μήνυμα και τυχόν συνημμένα είναι εμπιστευτικά και προορίζονται μόνο για τον παραλήπτη.",
        "Απόρρητο", "Όροι", "Κέντρο εμπιστοσύνης",
        "Δεν λειτουργεί το κουμπί; Αντιγράψτε τον σύνδεσμο:", "Ερωτήσεις ή υποστήριξη:",
    ),
    "sv": _c(
        "sv", "Hej {name},", "Hej,", "Vänliga hälsningar,", "AVENQO-teamet",
        "Intelligent plattform för affärsanalys och företagsledning",
        "© {year} PMC Solutions AI Inc. Alla rättigheter förbehållna.",
        "Detta meddelande och eventuella bilagor är konfidentiella och endast avsedda för mottagaren.",
        "Integritet", "Villkor", "Förtroendecenter",
        "Fungerar inte knappen? Kopiera denna länk:", "Frågor eller support:",
    ),
    "tr": _c(
        "tr", "Merhaba {name},", "Merhaba,", "Saygılarımızla,", "AVENQO Ekibi",
        "Akıllı iş analitiği ve yönetim platformu",
        "© {year} PMC Solutions AI Inc. Tüm hakları saklıdır.",
        "Bu ileti ve ekleri gizlidir ve yalnızca alıcısı için gönderilmiştir.",
        "Gizlilik", "Koşullar", "Güven Merkezi",
        "Düğme çalışmıyor mu? Bu bağlantıyı kopyalayın:", "Sorular veya destek:",
    ),
    "cs": _c(
        "cs", "Dobrý den {name},", "Dobrý den,", "S pozdravem,", "Tým AVENQO",
        "Inteligentní platforma pro analýzu a řízení podniku",
        "© {year} PMC Solutions AI Inc. Všechna práva vyhrazena.",
        "Tato zpráva a její přílohy jsou důvěrné a určeny pouze příjemci.",
        "Soukromí", "Podmínky", "Centrum důvěry",
        "Tlačítko nefunguje? Zkopírujte odkaz:", "Dotazy nebo podpora:",
    ),
    "ka": _c(
        "ka", "გამარჯობა {name},", "გამარჯობა,", "პატივისცემით,", "AVENQO-ს გუნდი",
        "ბიზნესის ანალიტიკისა და მართვის ინტელექტუალური პლატფორმა",
        "© {year} PMC Solutions AI Inc. ყველა უფლება დაცულია.",
        "ეს შეტყობინება და დანართები კონფიდენციალურია.",
        "კონფიდენციალურობა", "პირობები", "ნდობის ცენტრი",
        "ღილაკი არ მუშაობს? დააკოპირეთ ბმული:", "კითხვები ან მხარდაჭერა:",
    ),
    "hy": _c(
        "hy", "Բարև {name},", "Բարև,", "Հարգանքներով,", "AVENQO թիմ",
        "Բիզნეს վերլուծության և կառավարման խելացի հարթակ",
        "© {year} PMC Solutions AI Inc. Բոլոր իրավունքները պաշտպանված են։",
        "Այս հաղորդագրությունը և կցորդները գաղտնի են։",
        "Գաղտնիություն", "Պայմաններ", "Վստահության կենտրոն",
        "Կոճակը չի՞ աշխատում։ Պատճենեք հղումը՝", "Հարցեր կամ աջակցություն՝",
    ),
    "ar": _c(
        "ar", "مرحباً {name}،", "مرحباً،", "مع أطيب التحيات،", "فريق AVENQO",
        "منصة ذكية لتحليل وإدارة الأعمال",
        "© {year} PMC Solutions AI Inc. جميع الحقوق محفوظة.",
        "هذه الرسالة ومرفقاتها سرية ومخصصة للمستلم فقط.",
        "الخصوصية", "الشروط", "مركز الثقة",
        "هل الزر لا يعمل؟ انسخ هذا الرابط:", "للاستفسار أو الدعم:",
    ),
    "ar-EG": _c(
        "ar-EG", "أهلاً {name}،", "أهلاً بك،", "مع خالص التحيات،", "فريق AVENQO",
        "منصة ذكية لتحليل وإدارة الأعمال",
        "© {year} PMC Solutions AI Inc. جميع الحقوق محفوظة.",
        "هذه الرسالة ومرفقاتها سرية ومخصصة للمستلم فقط.",
        "الخصوصية", "الشروط", "مركز الثقة",
        "الزرار مش شغال؟ انسخ الرابط:", "أسئلة أو دعم:",
    ),
    "he": _c(
        "he", "שלום {name},", "שלום,", "בברכה,", "צוות AVENQO",
        "פלטפורמה חכמה לניתוח וניהול עסקים",
        "© {year} PMC Solutions AI Inc. כל הזכויות שמורות.",
        "הודעה זו וקבצים מצורפים הם סודיים ומיועדים לנמען בלבד.",
        "פרטיות", "תנאים", "מרכז אמון",
        "הכפתור לא עובד? העתק קישור זה:", "שאלות או תמיכה:",
    ),
    "fa": _c(
        "fa", "سلام {name}،", "سلام،", "با احترام،", "تیم AVENQO",
        "پلتفرم هوشمند تحلیل و مدیریت کسب‌وکار",
        "© {year} PMC Solutions AI Inc. تمامی حقوق محفوظ است.",
        "این پیام و پیوست‌های آن محرمانه است و فقط برای گیرنده ارسال شده است.",
        "حریم خصوصی", "شرایط", "مرکز اعتماد",
        "دکمه کار نمی‌کند؟ این لینک را کپی کنید:", "سوال یا پشتیبانی:",
    ),
    "ur": _c(
        "ur", "السلام علیکم {name}،", "السلام علیکم،", "نیک تمناؤں کے ساتھ،", "AVENQO ٹیم",
        "ذہین کاروباری تجزیہ اور مینجمنٹ پلیٹ فارم",
        "© {year} PMC Solutions AI Inc. جملہ حقوق محفوظ ہیں۔",
        "یہ پیغام اور اس کے منسلکات خفیہ ہیں۔",
        "رازداری", "شرائط", "ٹرسٹ سینٹر",
        "بٹن کام نہیں کر رہا؟ یہ لنک کاپی کریں:", "سوالات یا معاونت:",
    ),
    "sw": _c(
        "sw", "Habari {name},", "Habari,", "Wako mwaminifu,", "Timu ya AVENQO",
        "Jukwaa mahiri la uchambuzi na usimamizi wa biashara",
        "© {year} PMC Solutions AI Inc. Haki zote zimehifadhiwa.",
        "Ujumbe huu na viambatisho vyake ni siri kwa mpokeaji pekee.",
        "Faragha", "Masharti", "Kituo cha Uaminifu",
        "Kitufe hakifanyi kazi? Nakili kiungo hiki:", "Maswali au msaada:",
    ),
    "am": _c(
        "am", "ሰላም {name}፣", "ሰላም፣", "ከሰላምታ ጋር፣", "የAVENQO ቡድን",
        "ብልህ የንግድ ትንተና እና አስተዳደር መድረክ",
        "© {year} PMC Solutions AI Inc. መብቱ በሕግ የተጠበቀ ነው።",
        "ይህ መልእክት እና አባሪዎቹ ሚስጥራዊ ናቸው።",
        "ግላዊነት", "ውሎች", "የእምነት ማዕከል",
        "አዝራሩ አልሰራም? ይህን ሊንክ ይቅዱ:", "ጥያቄዎች ወይም ድጋፍ:",
    ),
    "af": _c(
        "af", "Hallo {name},", "Hallo,", "Vriendelike groete,", "Die AVENQO-span",
        "Intelligente besigheidsanalise- en bestuursplatform",
        "© {year} PMC Solutions AI Inc. Alle regte voorbehou.",
        "Hierdie boodskap en enige aanhangsels is vertroulik.",
        "Privaatheid", "Bepalings", "Vertrouensentrum",
        "Werk die knoppie nie? Kopieer hierdie skakel:", "Vrae of ondersteuning:",
    ),
    "ha": _c(
        "ha", "Sannu {name},", "Sannu,", "Da gaisuwa,", "Ƙungiyar AVENQO",
        "Dandamalin nazari da gudanar da kasuwanci mai hankali",
        "© {year} PMC Solutions AI Inc. Duk haƙƙoƙi suna da kariya.",
        "Wannan saƙon na sirri ne ga wanda aka aiko wa kawai.",
        "Sirri", "Sharuɗɗa", "Cibiyar Amana",
        "Maɓallin bai yi aiki ba? Kwafi wannan hanyar:", "Tambayoyi ko tallafi:",
    ),
    "zh": _c(
        "zh", "您好 {name}，", "您好，", "此致，", "AVENQO 团队",
        "智能商业分析与企业管理平台",
        "© {year} PMC Solutions AI Inc. 保留所有权利。",
        "本邮件及其附件均为保密信息，仅供收件人查阅。",
        "隐私政策", "服务条款", "信任中心",
        "按钮无法点击？请复制此链接：", "问题或支持：",
    ),
    "ja": _c(
        "ja", "{name} 様", "お客様", "よろしくお願いいたします。", "AVENQO チーム",
        "インテリジェントなビジネス分析・経営管理プラットフォーム",
        "© {year} PMC Solutions AI Inc. All rights reserved.",
        "本メールおよび添付ファイルは機密情報です。",
        "プライバシー", "利用規約", "トラストセンター",
        "ボタンが開けない場合はこちらのリンクをコピーしてください：", "お問い合わせ：",
    ),
    "ko": _c(
        "ko", "{name} 님,", "안녕하세요,", "감사합니다.", "AVENQO 팀",
        "지능형 비즈니스 분석 및 경영 관리 플랫폼",
        "© {year} PMC Solutions AI Inc. 모든 권리 보유.",
        "본 메일과 첨부파일은 기밀이며 수신인 전용입니다.",
        "개인정보처리방침", "이용약관", "신뢰 센터",
        "버튼이 작동하지 않으면 링크를 복사하세요:", "문의 및 지원:",
    ),
    "hi": _c(
        "hi", "नमस्ते {name},", "नमस्ते,", "सादर,", "AVENQO टीम",
        "बुद्धिमान व्यावसायिक विश्लेषण और प्रबंधन प्लेटफ़ॉर्म",
        "© {year} PMC Solutions AI Inc. सर्वाधिकार सुरक्षित।",
        "यह संदेश और इसके संलग्नक गोपनीय हैं।",
        "गोपनीयता", "शर्तें", "विश्वास केंद्र",
        "बटन काम नहीं कर रहा? यह लिंक कॉपी करें:", "प्रश्न या सहायता:",
    ),
    "bn": _c(
        "bn", "প্রিয় {name},", "নমস্কার,", "শুভেচ্ছান্তে,", "AVENQO টিম",
        "বুদ্ধিমান ব্যবসায়িক বিশ্লেষণ ও ব্যবস্থাপনা প্ল্যাটফর্ম",
        "© {year} PMC Solutions AI Inc. সর্বস্বত্ব সংরক্ষিত।",
        "এই বার্তা ও সংযুক্তিগুলো গোপনীয়।",
        "গোপনীয়তা", "শর্তাবলী", "ট্রাস্ট সেন্টার",
        "বাটন কাজ না করলে লিঙ্কটি কপি করুন:", "প্রশ্ন বা সহায়তা:",
    ),
    "ta": _c(
        "ta", "வணக்கம் {name},", "வணக்கம்,", "நன்றி,", "AVENQO குழு",
        "நுண்ணறிவு வணிக பகுப்பாய்வு மற்றும் மேலாண்மை தளம்",
        "© {year} PMC Solutions AI Inc. அனைத்து உரிமைகளும் பாதுகாக்கப்பட்டவை.",
        "இந்த செய்தியும் இணைப்புகளும் ரகசியமானவை.",
        "தனியுரிமை", "விதிமுறைகள்", "நம்பிக்கை மையம்",
        "பொத்தான் செயல்படவில்லையா? இந்த இணைப்பை நகலெடுக்கவும்:", "கேள்விகள் அல்லது உதவி:",
    ),
    "pa": _c(
        "pa", "ਸਤ ਸ੍ਰੀ ਅਕਾਲ {name},", "ਸਤ ਸ੍ਰੀ ਅਕਾਲ,", "ਧੰਨਵਾਦ ਸਹਿਤ,", "AVENQO ਟੀਮ",
        "ਬੁੱਧੀਮਾਨ ਵਪਾਰਕ ਵਿਸ਼ਲੇਸ਼ਣ ਅਤੇ ਪ੍ਰਬੰਧਨ ਪਲੇਟਫਾਰਮ",
        "© {year} PMC Solutions AI Inc. ਸਾਰੇ ਹੱਕ ਰਾਖਵੇਂ ਹਨ।",
        "ਇਹ ਸੁਨੇਹਾ ਅਤੇ ਇਸਦੇ ਅਟੈਚਮੈਂਟ ਗੁਪਤ ਹਨ।",
        "ਗੋਪਨੀਯਤਾ", "ਸ਼ਰਤਾਂ", "ਟਰੱਸਟ ਸੈਂਟਰ",
        "ਬਟਨ ਕੰਮ ਨਹੀਂ ਕਰ ਰਿਹਾ? ਇਹ ਲਿੰਕ ਕਾਪੀ ਕਰੋ:", "ਸਵਾਲ ਜਾਂ ਸਹਾਇਤਾ:",
    ),
    "ne": _c(
        "ne", "नमस्ते {name},", "नमस्ते,", "सादर,", "AVENQO टोली",
        "बुद्धिमान व्यापार विश्लेषण र व्यवस्थापन प्लेटफर्म",
        "© {year} PMC Solutions AI Inc. सर्वाधिकार सुरक्षित।",
        "यो सन्देश र यसका संलग्नकहरू गोप्य छन्।",
        "गोपनीयता", "सर्तहरू", "ट्रस्ट सेन्टर",
        "बटन काम गरेन? यो लिंक कपी गर्नुहोस्:", "प्रश्न वा सहयोग:",
    ),
    "vi": _c(
        "vi", "Xin chào {name},", "Xin chào,", "Trân trọng,", "Đội ngũ AVENQO",
        "Nền tảng phân tích và quản trị doanh nghiệp thông minh",
        "© {year} PMC Solutions AI Inc. Bảo lưu mọi quyền.",
        "Email này và các tệp đính kèm đều được bảo mật.",
        "Bảo mật", "Điều khoản", "Trung tâm tin cậy",
        "Nút không hoạt động? Sao chép liên kết:", "Câu hỏi hoặc hỗ trợ:",
    ),
    "th": _c(
        "th", "สวัสดีคุณ {name},", "สวัสดี,", "ขอแสดงความนับถือ,", "ทีมงาน AVENQO",
        "แพลตฟอร์มวิเคราะห์และบริหารธุรกิจอัจฉริยะ",
        "© {year} PMC Solutions AI Inc. สงวนลิขสิทธิ์",
        "ข้อความนี้และไฟล์แนบเป็นข้อมูลลับ",
        "ความเป็นส่วนตัว", "เงื่อนไข", "ศูนย์ความเชื่อมั่น",
        "ปุ่มไม่ทำงาน? คัดลอกลิงก์นี้:", "คำถามหรือความช่วยเหลือ:",
    ),
    "id": _c(
        "id", "Halo {name},", "Halo,", "Hormat kami,", "Tim AVENQO",
        "Platform analitik dan manajemen bisnis cerdas",
        "© {year} PMC Solutions AI Inc. Hak cipta dilindungi.",
        "Pesan ini dan lampirannya bersifat rahasia.",
        "Privasi", "Ketentuan", "Pusat Kepercayaan",
        "Tombol tidak berfungsi? Salin tautan ini:", "Pertanyaan atau dukungan:",
    ),
    "ms": _c(
        "ms", "Hai {name},", "Hai,", "Yang benar,", "Pasukan AVENQO",
        "Platform analitik dan pengurusan perniagaan pintar",
        "© {year} PMC Solutions AI Inc. Hak cipta terpelihara.",
        "Mesej ini dan lampirannya adalah sulit.",
        "Privasi", "Terma", "Pusat Kepercayaan",
        "Butang tidak berfungsi? Salin pautan ini:", "Soalan atau sokongan:",
    ),
    "tl": _c(
        "tl", "Kumusta {name},", "Kumusta,", "Sumasainyo,", "Ang AVENQO Team",
        "Matalinong platform ng business analytics at pamamahala",
        "© {year} PMC Solutions AI Inc. Nakalaan ang lahat ng karapatan.",
        "Ang mensaheng ito at mga kalakip ay kumpidensyal.",
        "Privacy", "Mga Tuntunin", "Trust Center",
        "Hindi gumagana ang button? Kopyahin ang link:", "Mga tanong o suporta:",
    ),
    "my": _c(
        "my", "မင်္ဂလာပါ {name},", "မင်္ဂလာပါ,", "လေးစားစွာဖြင့်,", "AVENQO အဖွဲ့",
        "ဉာဏ်ရည်ထက်မြက်သော စီးပွားရေးခွဲခြမ်းစိတ်ဖြာမှုနှင့် စီမံခန့်ခွဲမှု ပလက်ဖောင်း",
        "© {year} PMC Solutions AI Inc. မူပိုင်ခွင့်အားလုံး လက်ဝယ်ရှိသည်။",
        "ဤစာနှင့် ပူးတွဲဖိုင်များသည် လျှို့ဝှက်ထားပါသည်။",
        "ကိုယ်ရေးအချက်အလက်", "စည်းမျဉ်းများ", "ယုံကြည်မှုစင်တာ",
        "ခလုတ်အလုပ်မလုပ်ပါက လင့်ခ်ကိုကူးယူပါ:", "မေးခွန်းများ သို့မဟုတ် အကူအညီ:",
    ),
    "km": _c(
        "km", "សួស្តី {name},", "សួស្តី,", "ដោយក្តីគោរព,", "ក្រុមការងារ AVENQO",
        "វេទិកាវិភាគ និងគ្រប់គ្រងអាជីវកម្មឆ្លាតវៃ",
        "© {year} PMC Solutions AI Inc. រក្សាសិទ្ធិគ្រប់យ៉ាង។",
        "សារនេះ និងឯកសារភ្ជាប់គឺជាការសម្ងាត់។",
        "ភាពឯកជន", "លក្ខខណ្ឌ", "មជ្ឈមណ្ឌលទំនុកចិត្ត",
        "ប៊ូតុងមិនដំណើរការទេ? ចម្លងតំណនេះ៖", "សំណួរ ឬជំនួយ៖",
    ),
    "mn": _c(
        "mn", "Сайн байна уу, {name}!", "Сайн байна уу!", "Хүндэтгэсэн,", "AVENQO баг",
        "Ухаалаг бизнесийн шинжилгээ ба удирдлагын платформ",
        "© {year} PMC Solutions AI Inc. Бүх эрх хуулиар хамгаалагдсан.",
        "Энэ зурвас болон хавсралт нь нууцлалтай.",
        "Нууцлал", "Нөхцөл", "Итгэлцлийн төв",
        "Товч ажиллахгүй бол холбоосыг хуулна уу:", "Асуулт эсвэл дэмжлэг:",
    ),
}


def get_email_locale_copy(locale: str | None) -> EmailLocaleCopy:
    raw = (locale or "fr").strip()
    if raw in EMAIL_LOCALE_COPY:
        return EMAIL_LOCALE_COPY[raw]
    lower = raw.lower()
    for key, val in EMAIL_LOCALE_COPY.items():
        if key.lower() == lower:
            return val
    base = lower.split("-")[0]
    for key, val in EMAIL_LOCALE_COPY.items():
        if key.lower() == base:
            return val
    return _EN if base == "en" else _FR
