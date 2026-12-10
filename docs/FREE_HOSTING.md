# Ücretsiz demo yayını

8 Kasım 2026 itibarıyla:

| Bileşen | Adres / durum |
| --- | --- |
| Web arayüzü | https://deepinsight-demo.acdeliat.workers.dev |
| Ana API | https://candeliat-deneme.hf.space — RUNNING |
| Analiz ekranı | https://candeliat-deneme.hf.space/analysis — ayrı demo şifresi |
| Kaynak Space | https://huggingface.co/spaces/candeliat/deneme |
| Veritabanı / kimlik | Mevcut Supabase projesi |

Bilgisayar sunucu değildir. Terminal kapansa da uzaktaki yayın devam eder.
Kart veya ücretli donanım eklenmedi. Cloudflare yalnızca Worker ve Static Assets
kullanır; R2, KV, D1 ve Images bağlanmadı.

## Doğrulananlar

- Canlı giriş/gizlilik sayfaları, statik dosyalar ve korumalı sayfanın girişe yönlenmesi.
- Canlı API sağlık kontrolü, test hesabıyla giriş, profil ve mülakat listesini okuma.
- Kimliksiz API isteğinin reddi; izinli Worker origin'i ve izinsiz origin'in gerçek API isteğinde reddi.
- Yayında docs/OpenAPI kapalı; Gradio analizi ayrı şifreyle korunuyor.
- Mevcut geniş backend grubunda 536 test geçti. Yeni entegrasyon/origin kontrolleri
  ayrıca geçti; yayındaki Pydantic sürümüyle 29 test ve Gradio mount kontrolü yapıldı.
- İlk bağımsız analiz yayınında 6,46 saniyelik yapay konuşma/video örneği Whisper
  `cuda:0`, DeepFace duygu dağılımı ve MediaPipe çıktısıyla tamamlandı.

Ortak API yayınının gerçek video denemesi, yerel env dosyasından okunan HF token
ile başarıyla tamamlandı: 6,46 saniyelik örnek 10,85 saniyede işlendi; Whisper
cuda:0, TensorFlow/DeepFace ve MediaPipe CPU çıktıları doğrulandı. Anonim çağrı
kotası dolduğu için uygulamanın sunucu çağrıları da HF_TOKEN Secret'ını kullanmalı.
Fine-grained token için Space yazma yetkisi doğrulandı ve HF_TOKEN Secret'ı
otomatik aktarıldı. Ardından mevcut test hesabıyla gerçek
/api/v1/interview/transcribe isteği HTTP 200 döndü; yapay örnek konuşma doğru
çözümlendi. Canlı giriş/profil/mülakat listesi ve origin kontrolleri tekrar geçti.

Test klibi NASA astronaut örnek fotoğrafı ve yapay konuşmadan oluşturuldu. Bu
bir işlev kontrolüdür; duygu/göz teması ölçümlerinin bilimsel doğruluğunu kanıtlamaz.

## Gizli ayarlar

Supabase ve LLM ayarları Hugging Face Secrets alanındadır. `.env`, test hesabı,
demo şifresi ve kullanıcı kayıtları kaynak paketine eklenmez. Gradio istemcisi
`HF_TOKEN` Secret'ını hesaba bağlı çağrılarda kullanır; değer web arayüzüne veya
`NEXT_PUBLIC_*` değişkenlerine konmaz.

HF ön sunucusu OPTIONS/CORS başlıklarını değiştirebildiği için FastAPI gerçek
`/api/v1` isteğinin Origin başlığını da denetler. Bearer oturumu ve mevcut sahiplik
kontrolleri ayrıca uygulanır. Native istemcilerin Origin göndermemesi desteklenir.

## Tekrar yayınlama

Önceki HF yükleyicisini kapatıp proje kökünde:

```powershell
uv run --with huggingface_hub --with python-dotenv scripts/upload_hf_space.py --api --worker-origin https://deepinsight-demo.acdeliat.workers.dev --watch
```

Token proje kökündeki `.env.huggingface.local` dosyasından okunur:

```dotenv
HF_TOKEN=BURAYA_GIZLI_TOKEN
HF_SPACE_ID=candeliat/deneme
```

Bu dosya Git dışında tutulur ve Space paketine eklenmez. Kullanıcının tercihiyle
token yerelde saklanır; değeri loglara yazılmaz. Ortam değişkenleri dosyadan
önceliklidir. Dosya yoksa veya token boşsa gizli terminal girişi kullanılabilir.
`--watch` yalnızca kaynak güncellemelerini gönderir; bilgisayarda API çalıştırmaz.
Kapatılması uzaktaki uygulamayı kapatmaz. API profili aynı token'ı Space'in
`HF_TOKEN` Secret'ına da aktarır; uzak analiz çağrıları hesap kotasını kullanır.
Token değiştirildiğinde yükleyici yeniden başlatılmalıdır. Hedef Space'e yazma
yetkili, mümkün olduğunca dar kapsamlı bir token kullanın.

Cloudflare:

```powershell
powershell -NoProfile -File scripts/Deploy-Cloudflare.ps1
```

Betik Node 24.22+ kullanır; canlı API adresini derlemeye verir ve API doğrulanmadan
yayını durdurur. Resmî Node 24.22.2 ZIP'i SHA-256 ile doğrulanıp `.artifacts`
altına açıldı; genel Node kurulumu değiştirilmedi.

Kontroller:

```powershell
python scripts/check_hosted_frontend.py
python scripts/check_hosted_api.py --login-check
uv run --with gradio_client scripts/check_hf_analysis.py --sample .artifacts/hf-smoke-video.mp4 --language en
```

`--login-check`, yerel `backend/.env.testaccount.local` dosyasını kullanır;
oturum değerlerini yazdırmaz. Kontrol çıktıları Git dışında `.artifacts` altındadır.

## Demo sınırları ve sonraki işler

Analiz kaydı en fazla **60 MiB** olabilir; uzun kayıtların ilk **10 dakikası** incelenir.
ZeroGPU sıra, günlük GPU süresi ve çağrı sınırlarına tabidir. Bu yayın öğretmene
demo içindir; ayrı geliştirme/prod veritabanları ve yayınları henüz kurulmadı.

Şifre sıfırlama için Supabase Auth → URL Configuration listesine
`https://deepinsight-demo.acdeliat.workers.dev/reset-password` eklenmelidir;
e-posta sıfırlama akışı canlıda henüz sınanmadı. Tüm özellikler için kapsamlı
güvenlik denetimi tamamlanmış sayılmaz. Son üretim npm audit sonucu 0 açıktı;
geliştirme araçlarının uyarıları ayrıca ele alınmalı.

## Kaynaklar

- https://developers.cloudflare.com/workers/framework-guides/web-apps/nextjs/
- https://huggingface.co/docs/hub/spaces-zerogpu
- https://scikit-image.org/docs/stable/api/skimage.data#skimage.data.astronaut
- [HF paketleme ayrıntıları](HUGGING_FACE_DEPLOYMENT.md)
