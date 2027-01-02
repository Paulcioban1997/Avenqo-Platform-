/** Commercial onboarding copy: the payment phase is resumed only after email verification. */
const COPY: Readonly<Record<string, readonly [string, string, string]>> = {
  "fr": [
    "Paiement et activation",
    "Moyen de paiement non configuré",
    "Créez votre compte puis vérifiez votre courriel. Après connexion, vous pourrez configurer le moyen de paiement dans Stripe ou démarrer l’essai sans carte si votre offre le permet."
  ],
  "en": [
    "Payment and activation",
    "Payment method not configured",
    "Create your account and verify your email. After signing in, you can set up payment in Stripe or start a cardless trial if your plan allows it."
  ],
  "es": [
    "Pago y activación",
    "Método de pago sin configurar",
    "Crea tu cuenta y verifica tu correo. Después de iniciar sesión, podrás configurar el pago en Stripe o iniciar una prueba sin tarjeta si tu plan lo permite."
  ],
  "pt": [
    "Pagamento e ativação",
    "Forma de pagamento não configurada",
    "Crie sua conta e confirme seu e-mail. Após entrar, configure o pagamento no Stripe ou inicie o teste sem cartão se seu plano permitir."
  ],
  "ro": [
    "Plată și activare",
    "Metodă de plată neconfigurată",
    "Creați contul și verificați e-mailul. După autentificare, puteți configura plata în Stripe sau începe perioada de probă fără card, dacă planul permite."
  ],
  "de": [
    "Zahlung und Aktivierung",
    "Zahlungsmethode nicht eingerichtet",
    "Erstellen Sie Ihr Konto und bestätigen Sie Ihre E-Mail-Adresse. Nach der Anmeldung können Sie die Zahlung bei Stripe einrichten oder, sofern Ihr Tarif dies erlaubt, ohne Karte testen."
  ],
  "it": [
    "Pagamento e attivazione",
    "Metodo di pagamento non configurato",
    "Crea il tuo account e verifica l’e-mail. Dopo l’accesso puoi configurare il pagamento su Stripe o iniziare la prova senza carta se il piano lo consente."
  ],
  "nl": [
    "Betaling en activering",
    "Betaalmethode niet ingesteld",
    "Maak je account aan en verifieer je e-mail. Na het inloggen kun je betalen via Stripe instellen of zonder kaart proberen als je abonnement dit toestaat."
  ],
  "pl": [
    "Płatność i aktywacja",
    "Metoda płatności nieskonfigurowana",
    "Utwórz konto i zweryfikuj e-mail. Po zalogowaniu możesz skonfigurować płatność w Stripe lub rozpocząć okres próbny bez karty, jeśli plan na to pozwala."
  ],
  "ru": [
    "Оплата и активация",
    "Способ оплаты не настроен",
    "Создайте аккаунт и подтвердите электронную почту. После входа настройте оплату в Stripe или начните пробный период без карты, если тариф это позволяет."
  ],
  "uk": [
    "Оплата й активація",
    "Спосіб оплати не налаштовано",
    "Створіть обліковий запис і підтвердьте електронну пошту. Після входу налаштуйте оплату в Stripe або почніть пробний період без картки, якщо тариф це дозволяє."
  ],
  "el": [
    "Πληρωμή και ενεργοποίηση",
    "Ο τρόπος πληρωμής δεν έχει ρυθμιστεί",
    "Δημιουργήστε λογαριασμό και επαληθεύστε το email σας. Μετά τη σύνδεση, ρυθμίστε την πληρωμή στο Stripe ή ξεκινήστε δοκιμή χωρίς κάρτα, εφόσον το επιτρέπει το πρόγραμμά σας."
  ],
  "sv": [
    "Betalning och aktivering",
    "Betalningsmetod inte konfigurerad",
    "Skapa ditt konto och verifiera din e-post. Efter inloggning kan du konfigurera betalning i Stripe eller starta en provperiod utan kort om din plan tillåter det."
  ],
  "tr": [
    "Ödeme ve etkinleştirme",
    "Ödeme yöntemi yapılandırılmadı",
    "Hesabınızı oluşturun ve e-postanızı doğrulayın. Giriş yaptıktan sonra Stripe üzerinden ödeme yöntemini ayarlayabilir veya planınız izin veriyorsa kartsız denemeye başlayabilirsiniz."
  ],
  "cs": [
    "Platba a aktivace",
    "Platební metoda není nastavena",
    "Vytvořte účet a ověřte e-mail. Po přihlášení můžete nastavit platbu ve Stripe nebo zahájit zkušební období bez karty, pokud to váš tarif umožňuje."
  ],
  "ka": [
    "გადახდა და გააქტიურება",
    "გადახდის მეთოდი არ არის დაყენებული",
    "შექმენით ანგარიში და დაადასტურეთ ელფოსტა. შესვლის შემდეგ შეგიძლიათ დააყენოთ გადახდა Stripe-ში ან დაიწყოთ საცდელი პერიოდი ბარათის გარეშე, თუ თქვენი გეგმა ამის საშუალებას იძლევა."
  ],
  "hy": [
    "Վճարում և ակտիվացում",
    "Վճարման եղանակը կարգավորված չէ",
    "Ստեղծեք հաշիվ և հաստատեք էլփոստը։ Մուտքից հետո կարող եք կարգավորել վճարումը Stripe-ում կամ սկսել փորձաշրջանն առանց քարտի, եթե ձեր պլանը թույլ է տալիս։"
  ],
  "ar": [
    "الدفع والتفعيل",
    "لم يتم إعداد وسيلة الدفع",
    "أنشئ حسابك وتحقق من بريدك الإلكتروني. بعد تسجيل الدخول يمكنك إعداد الدفع عبر Stripe أو بدء تجربة دون بطاقة إذا كانت خطتك تسمح بذلك."
  ],
  "he": [
    "תשלום והפעלה",
    "אמצעי תשלום לא הוגדר",
    "יש ליצור חשבון ולאמת את הדוא״ל. לאחר הכניסה ניתן להגדיר תשלום ב־Stripe או להתחיל תקופת ניסיון ללא כרטיס אם התוכנית מאפשרת זאת."
  ],
  "fa": [
    "پرداخت و فعال‌سازی",
    "روش پرداخت تنظیم نشده است",
    "حساب خود را ایجاد و ایمیل را تأیید کنید. پس از ورود می‌توانید پرداخت را در Stripe تنظیم کنید یا در صورت مجاز بودن طرح، دوره آزمایشی بدون کارت را آغاز کنید."
  ],
  "sw": [
    "Malipo na uanzishaji",
    "Njia ya malipo haijasanidiwa",
    "Fungua akaunti na uthibitishe barua pepe yako. Baada ya kuingia, unaweza kusanidi malipo katika Stripe au kuanza jaribio bila kadi ikiwa mpango wako unaruhusu."
  ],
  "am": [
    "ክፍያ እና ማግበር",
    "የክፍያ ዘዴ አልተዋቀረም",
    "መለያ ይፍጠሩ እና ኢሜይልዎን ያረጋግጡ። ከገቡ በኋላ በStripe ክፍያ ማዋቀር ወይም ዕቅድዎ ከፈቀደ ያለ ካርድ ሙከራ መጀመር ይችላሉ።"
  ],
  "af": [
    "Betaling en aktivering",
    "Betaalmetode nie opgestel nie",
    "Skep jou rekening en bevestig jou e-pos. Nadat jy aangemeld het, kan jy betaling in Stripe opstel of sonder ’n kaart probeer as jou plan dit toelaat."
  ],
  "ha": [
    "Biya da kunnawa",
    "Ba a saita hanyar biyan kuɗi ba",
    "Ƙirƙiri asusu kuma tabbatar da imel ɗinka. Bayan shiga, za ka iya saita biyan kuɗi a Stripe ko fara gwaji ba tare da kati ba idan tsarinka ya yarda."
  ],
  "zh": [
    "付款与激活",
    "尚未设置付款方式",
    "创建账户并验证邮箱。登录后可在 Stripe 中设置付款方式，若套餐允许，也可开始无需银行卡的试用。"
  ],
  "ja": [
    "支払いと有効化",
    "支払い方法は未設定です",
    "アカウントを作成し、メールアドレスを確認してください。ログイン後、Stripe で支払い方法を設定するか、プランが許可する場合はカードなしで試用を開始できます。"
  ],
  "ko": [
    "결제 및 활성화",
    "결제 수단이 설정되지 않았습니다",
    "계정을 만들고 이메일을 인증하세요. 로그인 후 Stripe에서 결제 수단을 설정하거나 요금제가 허용하면 카드 없이 체험을 시작할 수 있습니다."
  ],
  "hi": [
    "भुगतान और सक्रियण",
    "भुगतान विधि सेट नहीं है",
    "खाता बनाएं और ईमेल सत्यापित करें। लॉग इन करने के बाद Stripe में भुगतान विधि सेट करें या योजना की अनुमति होने पर बिना कार्ड के परीक्षण शुरू करें।"
  ],
  "bn": [
    "পেমেন্ট ও সক্রিয়করণ",
    "পেমেন্ট পদ্ধতি সেট করা হয়নি",
    "অ্যাকাউন্ট তৈরি করুন ও ইমেইল যাচাই করুন। লগইনের পরে Stripe-এ পেমেন্ট সেট করুন বা প্ল্যান অনুমতি দিলে কার্ড ছাড়াই ট্রায়াল শুরু করুন।"
  ],
  "ur": [
    "ادائیگی اور فعال کرنا",
    "ادائیگی کا طریقہ ترتیب نہیں دیا گیا",
    "اکاؤنٹ بنائیں اور ای میل کی تصدیق کریں۔ لاگ ان کے بعد Stripe میں ادائیگی ترتیب دیں یا اگر منصوبہ اجازت دے تو کارڈ کے بغیر آزمائش شروع کریں۔"
  ],
  "ta": [
    "கட்டணம் மற்றும் செயல்படுத்தல்",
    "கட்டண முறை அமைக்கப்படவில்லை",
    "கணக்கை உருவாக்கி மின்னஞ்சலைச் சரிபார்க்கவும். உள்நுழைந்த பிறகு Stripe-இல் கட்டண முறையை அமைக்கலாம் அல்லது திட்டம் அனுமதித்தால் அட்டை இல்லாமல் சோதனையைத் தொடங்கலாம்."
  ],
  "pa": [
    "ਭੁਗਤਾਨ ਅਤੇ ਸਰਗਰਮੀ",
    "ਭੁਗਤਾਨ ਵਿਧੀ ਸੈੱਟ ਨਹੀਂ ਕੀਤੀ ਗਈ",
    "ਖਾਤਾ ਬਣਾਓ ਅਤੇ ਈਮੇਲ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ। ਲੌਗ ਇਨ ਤੋਂ ਬਾਅਦ Stripe ਵਿੱਚ ਭੁਗਤਾਨ ਸੈੱਟ ਕਰੋ ਜਾਂ ਯੋਜਨਾ ਦੀ ਆਗਿਆ ਹੋਵੇ ਤਾਂ ਕਾਰਡ ਤੋਂ ਬਿਨਾਂ ਅਜ਼ਮਾਇਸ਼ ਸ਼ੁਰੂ ਕਰੋ।"
  ],
  "ne": [
    "भुक्तानी र सक्रियता",
    "भुक्तानी विधि सेट गरिएको छैन",
    "खाता बनाउनुहोस् र इमेल प्रमाणित गर्नुहोस्। लगइनपछि Stripe मा भुक्तानी सेट गर्नुहोस् वा योजनाले अनुमति दिएमा कार्डबिना परीक्षण सुरु गर्नुहोस्।"
  ],
  "vi": [
    "Thanh toán và kích hoạt",
    "Chưa thiết lập phương thức thanh toán",
    "Tạo tài khoản và xác minh email. Sau khi đăng nhập, bạn có thể thiết lập thanh toán trong Stripe hoặc bắt đầu dùng thử không cần thẻ nếu gói cho phép."
  ],
  "th": [
    "การชำระเงินและการเปิดใช้งาน",
    "ยังไม่ได้ตั้งค่าวิธีชำระเงิน",
    "สร้างบัญชีและยืนยันอีเมล หลังเข้าสู่ระบบ คุณสามารถตั้งค่าการชำระเงินใน Stripe หรือเริ่มทดลองใช้โดยไม่ใช้บัตรหากแพ็กเกจอนุญาต"
  ],
  "id": [
    "Pembayaran dan aktivasi",
    "Metode pembayaran belum diatur",
    "Buat akun dan verifikasi email. Setelah masuk, Anda dapat mengatur pembayaran di Stripe atau memulai uji coba tanpa kartu jika paket mengizinkan."
  ],
  "ms": [
    "Pembayaran dan pengaktifan",
    "Kaedah pembayaran belum ditetapkan",
    "Cipta akaun dan sahkan e-mel. Selepas log masuk, anda boleh menetapkan pembayaran dalam Stripe atau memulakan percubaan tanpa kad jika pelan membenarkannya."
  ],
  "tl": [
    "Pagbabayad at pag-activate",
    "Hindi pa naka-set up ang paraan ng pagbabayad",
    "Gumawa ng account at i-verify ang email. Pagkatapos mag-sign in, maaari mong i-set up ang pagbabayad sa Stripe o magsimula ng trial na walang card kung pinapayagan ng plano."
  ],
  "my": [
    "ငွေပေးချေမှုနှင့် အသက်သွင်းခြင်း",
    "ငွေပေးချေမှုနည်းလမ်း မသတ်မှတ်ရသေးပါ",
    "အကောင့်ဖွင့်ပြီး အီးမေးလ်ကို အတည်ပြုပါ။ ဝင်ရောက်ပြီးနောက် Stripe တွင် ငွေပေးချေမှုကို သတ်မှတ်နိုင်သည် သို့မဟုတ် အစီအစဉ်က ခွင့်ပြုပါက ကတ်မပါဘဲ စမ်းသုံးနိုင်သည်။"
  ],
  "km": [
    "ការទូទាត់ និងការធ្វើឱ្យសកម្ម",
    "មិនទាន់កំណត់វិធីទូទាត់",
    "បង្កើតគណនី និងផ្ទៀងផ្ទាត់អ៊ីមែល។ បន្ទាប់ពីចូល អ្នកអាចកំណត់ការទូទាត់ក្នុង Stripe ឬចាប់ផ្តើមសាកល្បងដោយគ្មានកាត ប្រសិនបើគម្រោងអនុញ្ញាត។"
  ],
  "mn": [
    "Төлбөр ба идэвхжүүлэлт",
    "Төлбөрийн хэрэгсэл тохируулаагүй",
    "Бүртгэл үүсгэж, имэйлээ баталгаажуулна уу. Нэвтэрсний дараа Stripe-д төлбөрөө тохируулах эсвэл багц зөвшөөрвөл картгүй туршилт эхлүүлж болно."
  ],
  "fr-FR": [
    "Paiement et activation",
    "Moyen de paiement non configuré",
    "Créez votre compte puis vérifiez votre courriel. Après connexion, vous pourrez configurer le moyen de paiement dans Stripe ou démarrer l’essai sans carte si votre offre le permet."
  ],
  "en-GB": [
    "Payment and activation",
    "Payment method not configured",
    "Create your account and verify your email. After signing in, you can set up payment in Stripe or start a cardless trial if your plan allows it."
  ],
  "ar-EG": [
    "الدفع والتفعيل",
    "لم يتم إعداد وسيلة الدفع",
    "أنشئ حسابك وتحقق من بريدك الإلكتروني. بعد تسجيل الدخول يمكنك إعداد الدفع عبر Stripe أو بدء تجربة دون بطاقة إذا كانت خطتك تسمح بذلك."
  ]
};

export function signupPaymentStepCopy(locale: string) {
  const [title, notConfigured, verifyFirst] = COPY[locale] ?? COPY[locale.split("-")[0]] ?? COPY.en;
  return { title, notConfigured, verifyFirst };
}

