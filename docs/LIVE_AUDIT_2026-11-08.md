# Canlı kontrol: CV profili ve temel sayfalar

## Bulunan ve düzeltilenler

1. CV'nin ATS skoru oluşurken aday profili üretilemiyordu. Canlı kayıtlarda iki
   NVIDIA modelinin `finish_reason=length` ile JSON'u tamamlayamadığı, yedek
   modelin zaman aşımına düştüğü görüldü. CV çıkarımı için desteklenen NVIDIA
   modellerinde thinking kapatıldı; profil çıktı bütçesi 3000'den 6000'e çıkarıldı.
   Bu sağlayıcı ayarı başka sağlayıcılara ve mülakat değerlendirmesine uygulanmaz.
2. Başarısız profil çıkarımından sonra son analiz yeniden açıldığında hata alanı
   koşulsuz boş dönüyordu. Kayıtlı profili olmayan analizler artık yeniden deneme
   mesajını korur. ATS sonucu kullanılabilir kalır.

Düzeltmeler mevcut Hugging Face API yayınına gönderildi. Mevcut CV'yi yeniden
yüklemek gerekmez; CV Analizi ekranında **Yeniden analiz et** kullanılabilir.

## Doğrulama

- Gerçek sağlayıcıya yapay CV metni: 12,02 saniye; 7 beceri ve 1 deneyim kaydı.
- Canlı API'de yapay DOCX yükleme, analiz ve son analizi okuma: HTTP 200.
  Profil 13,93 saniyede oluştu; 7 beceri ve 1 deneyim döndü, profil hatası yoktu.
  Son analiz okunduğunda profilin kaydedildiği doğrulandı. Yalnızca bu testin
  oluşturduğu CV temizlendi; mevcut CV'lere dokunulmadı.
- Backend testleri: **550 geçti**, üç bağımlılık deprecation uyarısı.
- Gerçek Chrome'da kayıtlı test hesabıyla giriş ve 10 sayfa kontrol edildi:
  dashboard, CV, profil, mülakatlar, metin mülakatı hazırlığı, ilanlar, gelişim,
  kurumlar, ödevler ve geri bildirim. Bu kontrolde sayfa JS hatası, görünür hata
  bildirimi veya başarısız API yanıtı görülmedi.

Sayfa kontrolleri okuma/açılış akışlarını kapsar. Tüm kurum/yönetici işlemleri,
ilan oluşturma/eşleştirme, şifre sıfırlama ve uzun bir mülakatın uçtan uca bitirilmesi
bu kontrolün kapsamına dahil değildir.

Yerel raporlar Git ve yayın paketi dışında `.artifacts` altında tutulur:
`cv-provider-check.json`, `hosted-cv-check.json`, `live-browser-audit.json`.
Şifreler, oturum token'ları ve gerçek CV içerikleri raporlara yazılmaz.

## Mevcut test dosyalarıyla geniş kontrol

Sonraki kontrolde mevcut Playwright paketi `e2e/tests/web` ve `e2e/tests/mobile`
tam çalıştırıldı: **116 ilk denemede geçti; 1 kamera/kayıt senaryosu tekrarında
geçti**. Aynı senaryo ayrıca tek worker ile, otomatik retry kapalı üç kez
çalıştırıldı ve **3/3 geçti**. Kamera edinme aşamasındaki bu geçici test hatası
ilk sonuçtan gizlenmedi. Tarayıcı testlerinde API taklit edilir.

`backend/check_llm_live.py` gerçek sağlayıcıyla çalıştırıldığında aday cevabından
sonra yeni soru üretiminin zaman aşımı/boş içerik nedeniyle düştüğü görüldü.
Desteklenen NVIDIA modellerinde kısa soru üretimi ve soru akışına da thinking
kapalı çıktı ayarı uygulandı. Başka sağlayıcılara veya değerlendirmeye bu ayar
gönderilmez. Aynı mevcut test dosyasının sonraki çalışmasında ilk soru, sonraki
soru, nihai değerlendirme ve streaming **4/4 başarılı** oldu; hepsi ilk modelde
tamamlandı. Bu kontrolde kullanım kaydı DB'ye yazılmadı ve ücretli model fallback'i
kapalıydı.

Son kodla geniş backend paketi: **554 test geçti**. Düzeltme HF API yayınına
gönderildi. Testler gerçek şifre sıfırlama e-postasının teslim edildiğini, Supabase
redirect izin listesinin ayarlandığını veya dev/prod ortamlarının ayrıldığını
kanıtlamaz; bunlar ayrı ortam kontrolleridir.

Tekrar kontrol:

```powershell
python scripts/check_cv_profile_provider.py
python scripts/check_hosted_cv.py
node scripts/audit_live_browser.cjs
```

Sağlayıcı davranışı için kaynaklar:

- https://docs.api.nvidia.com/nim/reference/nvidia-nemotron-3-ultra-550b-a55b-infer
- https://docs.nvidia.com/nim/large-language-models/2.0.10/get-started/advanced/get-started-nemotron-3.5-lightning.html
