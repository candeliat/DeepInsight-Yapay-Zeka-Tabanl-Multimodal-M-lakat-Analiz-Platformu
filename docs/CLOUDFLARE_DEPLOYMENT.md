# Cloudflare ile geliştirme ve prod yayını

Güncel seçilen yöntem ve doğrulama sonuçları: [ücretsiz Workers + ZeroGPU yayını](FREE_HOSTING.md).
Aşağıdaki VPS/Tunnel adımları ilk değerlendirmedir; mevcut ücretsiz kurulum için uygulanmaz.

## Durum

İlk hazırlık tamamlandı; henüz yayın yapılmadı. Bu belge güvenlik onayı değildir.
Backend artık açık CORS listesi kullanır. `APP_ENV=staging` ve `production`
HTTPS origin ve aynı ortama ait HTTPS şifre sıfırlama adresi gerektirir;
Swagger, ReDoc ve OpenAPI bu ortamlarda kapalıdır.
Yerel geliştirme için varsayılan `APP_ENV=development` kalır.

## Önerilen topoloji

| Bileşen | Geliştirme/test yayını | Prod |
|---|---|---|
| Web | dev.example.com | app.example.com |
| API | dev-api.example.com | api.example.com |
| Backend APP_ENV | staging | production |
| Erişim | Cloudflare Access ile ekip | Kullanıcı girişi |
| Supabase | Ayrı test projesi | Ayrı prod projesi |
| Kod | develop veya seçilen test sürümü | Test edilmiş sabit commit |
| Dosya ve süreçler | Ayrı servis/dizin | Ayrı servis/dizin |

Alan adları örnektir. Sunucu, domain ve mevcut Supabase durumu netleşmeden
gerçek adresler ve yayın komutları kesinleştirilmemelidir.

Next.js ve FastAPI uzun süre çalışan sunucu servisleri olarak yayınlanabilir.
Whisper, TensorFlow, DeepFace ve yerel dosya analizi nedeniyle mevcut backend'i
Workers'a taşımak ayrı bir mimari çalışmadır. İlk yayın için VPS + Tunnel uygundur.
Prod için kişisel bilgisayarın açık kalmasına bağlı bir kurulumdan kaçının.

Her ortamın Next.js derlemesinde `NEXT_PUBLIC_API_URL` o ortamın API adresidir;
bu değişken tarayıcı paketine girer, sonradan servis değişkenini değiştirmek yetmez.
Prod servisi `next dev` veya `uvicorn --reload` ile çalıştırılmaz.
Backend tek worker ile başlamalıdır: mevcut analiz kuyruğu ve istek sayaçları süreç içidir.
Çoklu worker/replica öncesinde ortak kuyruk, sayaç ve yeniden başlatma davranışı ele alınmalıdır.

## Ortam ayarları

`backend/.env.example` yerel geliştirme şablonudur. Prod örneği:

```dotenv
APP_ENV=production
CORS_ORIGINS=https://app.example.com
PASSWORD_RESET_REDIRECT=https://app.example.com/reset-password
TEMP_UPLOAD_DIR=/srv/deepinsight/production/uploads
```

Test ortamı için `APP_ENV=staging`, `https://dev.example.com` ve ayrı yükleme dizini kullanın.
`SUPABASE_URL`, `SUPABASE_KEY` ve LLM anahtarı her servise kendi gizli ayarlarından verilir.
Service-role anahtarı web/mobil değişkenlerine yazılmaz. Gerçek `.env` dosyaları repoya eklenmez.
Mevcut `.env` dosyaları değiştirilmedi; bu denetimde anahtar değerleri görüntülenmedi.
Mevcut Git takibinde gerçek `.env` dosyası bulunmaması, geçmişte anahtar sızmadığını kanıtlamaz.
Git geçmişi ve dağıtım logları ayrıca taranmalıdır; sızmış anahtar varsa döndürülmelidir.

Supabase Auth Site URL ve izinli redirect listesi her projede kendi web alan adına ayarlanır.
SQL `000`–`026` test veritabanında (`deepinsight-test`) denenir; prod'a uygulanmadan önce yedek ve geri dönüş
planı gerekir. Test ortamında gerçek CV, ses ve video kullanılmaz.

## Yayın sırası ve kabul koşulları

1. Alan adı, sunucu, ekip erişimi ve iki Supabase projesini belirle.
2. Güvenlik incelemesini tamamla: login/register/reset kötüye kullanım sınırları,
   hesap/kurum sahipliği, dosya doğrulama, hata mesajları, anahtar geçmişi ve bağımlılık açıkları.
3. İki ayrı servis ve derleme hazırla; loopback üzerinde dinlet. Tunnel dışında
   sunucunun API/web portlarına internetten doğrudan erişimi kapat.
4. Önce geliştirme Tunnel rotalarını ve hem web hem API için Access politikasını kur.
   Ayrı API alan adında Access oturumu/CORS davranışını gerçek tarayıcıda doğrula;
   gerekirse aynı alan adında `/api` yönlendirmesini kur. Mobil testte Access yöntemi ayrıca gerekir.
5. Kayıt, e-posta doğrulama, giriş/yenileme, şifre sıfırlama, CV, SSE mülakat akışı,
   video yükleme, analiz kuyruğu, kurum yetkileri ve KVKK silme akışlarını test et.
6. Testler geçince sabit commit'i prod ortamına aktar. Prod Supabase yedeğini,
   servis yeniden başlatmayı, dışarıdan sağlık kontrolünü ve geri dönüşü doğrula.

Cloudflare üzerinde kullanıcıya özel API yanıtları ve kimlik doğrulama için cache bypass
uygulanmalıdır. Dev ortamının API'sini korumadan yalnızca web'i Access arkasına almak yetmez.
CORS bir kimlik doğrulama veya bot engelleme mekanizması değildir.

## İlk incelemede kalan yayın engelleri

- API video sınırı 500 MiB. Cloudflare Free/Pro istek sınırı 100 MB olduğundan,
  dosya ve multipart payı hesaba katılmalı; sınır istemci/sunucuda uyumlu hale getirilmeli
  veya yetkili doğrudan nesne depolama yüklemesi tasarlanmalıdır.
- Bazı auth hata yanıtlarında sağlayıcının ham istisna metni var; kullanıcıya genel
  hata, sunucuda hassas bilgi içermeyen kayıt kullanılmalıdır.
- Web erişim ve refresh token'ları JavaScript'in okuyabildiği çerezlerde tutuluyor.
  XSS etkisini azaltmak için HttpOnly oturum/BFF geçişi ve CSRF tasarımı değerlendirilmelidir.
- AI uçlarında kullanıcı başına süreç içi sınır mevcut; auth uçları ve dağıtık
  kötüye kullanım koruması ayrıca tamamlanmalıdır.
- Bu ilk inceleme tam güvenlik denetimi veya bağımlılık zafiyet taraması değildir.

## Resmî kaynaklar

- [Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/)
- [Tunnel ile uygulama yayınlama](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/routing-to-tunnel/)
- [Workers kaynak sınırları](https://developers.cloudflare.com/workers/platform/limits/)
- [Cloudflare 413 / yükleme sınırları](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-413/)
