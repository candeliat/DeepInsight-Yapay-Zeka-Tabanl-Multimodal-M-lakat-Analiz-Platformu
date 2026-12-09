# Hugging Face: ücretsiz analiz ortamı uygunluk kontrolü

Token tekrarını önlemek için proje kökünde `.env.huggingface.example` dosyasını
`.env.huggingface.local` olarak kopyalayıp `HF_TOKEN` değerini bir kez ekleyin.
`HF_SPACE_ID=candeliat/deneme` ayarı Space sorusunu da kaldırır. Yerel dosya Git
ve yayın paketinin dışındadır. API profili token'ı uzak `HF_TOKEN` Secret'ına
aktarır; Gradio GPU çağrıları anonim kota yerine hesap kotasını kullanır.

## Ana API ile birlikte yayın profili

Mevcut Space'e FastAPI yollarını da ekleyen profil:

```powershell
uv run --with huggingface_hub --with python-dotenv scripts/upload_hf_space.py --api --worker-origin https://deepinsight-demo.acdeliat.workers.dev --watch
```

Bu profil `backend/.env` içinden yalnızca Supabase URL/anahtarı ve LLM
anahtarı/base URL ayarlarını okuyup Space Secrets alanına aktarır. Ortam dosyası
yüklenmez. Önceki analiz yükleyicisini kapatın; iki profil aynı Space'e eşzamanlı
yazmamalıdır. Ana API `/api/v1`, şifre korumalı Gradio analizi `/analysis`
yolunda çalışır. İşlem bittikten sonra terminal kapanabilir; bilgisayar sunucu olmaz.

HF, paket kurulurken yalnızca kök `requirements.txt` dosyasını bağladığından bu
dosya ikinci bir dosyaya `-r` ile başvurmaz. HF'nin eklediği Gradio MCP bağımlılığı
için bu profilde Pydantic 2.12.5 kullanılır; yerel backend sürümü ayrı kalır.

Yayın sınırlarını kullanıcı verisi göndermeden kontrol etmek için:

```powershell
python scripts/check_hosted_api.py
uv run --with gradio_client scripts/check_hf_analysis.py --gpu-probe
```

Hedef: web arayüzü Cloudflare Workers'ta; gerçek Whisper / DeepFace / MediaPipe
analizi Hugging Face üzerinde. Bilgisayarın açık kalması gerekmemeli ve ücretli
plan veya kart ekleme adımı olmamalı.

## Önce hesap uygunluğu

2026-11-07 tarihinde resmî belgelerde belirtilen koşullar:

- Yeni Docker/Gradio CPU Spaces oluşturmak ücretli plan gerektiriyor. CPU Basic
  tablosunda FREE yazması tek başına ücretsiz hesapla oluşturulabileceği anlamına gelmez.
- E-postası doğrulanmış, 30 günden eski ve uygun durumdaki ücretsiz kişisel hesaplar
  en fazla iki ZeroGPU Gradio Space barındırabilir.
- ZeroGPU yalnızca Gradio SDK ile destekleniyor; mevcut FastAPI uygulaması bir Docker
  Space gibi doğrudan bu ortama taşınamaz.
- Ücretsiz GPU kullanımı günlük kotaya ve sıraya bağlı; kesintisiz prod garantisi yok.

Hesap açıp e-postayı doğrulayın. https://huggingface.co/new-space adresinde hesabınız
için Gradio + ZeroGPU seçeneğinin kullanılabildiğini kontrol edin. Ücret veya PRO
istenirse devam etmeyin. Gerçek anahtarları veya kullanıcı videolarını yüklemeyin.
Hesap yeni ise yalnızca hesap açmak bugünkü ücretsiz hesap koşullarını karşılamaz.

## ZeroGPU deneme paketi

Elle yükleme yerine proje kökünde tek komut:

```powershell
uv run --with huggingface_hub scripts/upload_hf_space.py --watch
```

Başlatıcı mevcut Space adresini ve gerekirse gizli yerel girişle bir Hugging Face
write token ister. Token sohbete gönderilmez; yerelde kalıcı saklama yalnızca
kullanıcının doldurduğu `.env.huggingface.local` dosyasıyla yapılır.
Hugging Face Settings > Access Tokens bölümünde yalnızca hedef Space'e yazma izni
olan token kullanın. Token paylaşılmaz. Ücretli donanıma geçiş yapılmaz; Space'in
seçili donanımı ZeroGPU değilse yükleme durdurulur.

`--watch` terminali açık tutar; yalnızca açık paket listesindeki kaynak değişikliklerini
otomatik yükler ve derleme/çalışma durumunu `.artifacts/hf-remote-status.json` içine
yazar. Token loglara yazılmaz; `.env.huggingface.local` kullanılıyorsa kullanıcının
seçimiyle yerelde saklanır. Ctrl+C ile takip durur.

Başlatıcı paket dosyalarını yükler ve demo giriş bilgilerini Space secrets alanına
yazar. Üretilen demo kullanıcı/şifresi yalnızca yerel `.artifacts/hf-demo-access.json`
dosyasına kaydedilir; bu dosya yüklenmez veya Git'e eklenmez. Mevcut Space'in
paketle aynı isimdeki dosyaları güncellenir; hedefte bağımsız deneme Space'i kullanın.

Kullanıcı ZeroGPU seçeneğini gördüğünü doğruladı. İlk uyumluluk denemesi
`deploy/huggingface/` altında hazırlandı. Paketlemek için proje kökünde:

```powershell
py scripts/package_hf_space.py
```

Çıktı `.artifacts/deepinsight-hf-zerogpu.zip` dosyasıdır. Yalnızca açıkça listelenmiş
analiz kaynaklarını içerir; `.env`, gerçek videolar, veritabanı istemcisi veya test
hesapları kopyalanmaz. ZIP içindeki README, yükleme ve demo secrets adımlarını açıklar.

Bu yalnızca bağımsız analiz denemesidir; Cloudflare/backend entegrasyonu değildir.
Linux x86_64 / Python 3.12 bağımlılık çözümleme ve 15 yerel paketleme/ortam testi
geçti. Space'te gerçek CUDA hesabı ve kısa videodan Whisper + DeepFace + MediaPipe
sonucu alındı. Ayrıntılar ve sınırlar [güncel yayın durumu](FREE_HOSTING.md) belgesinde.
Ana uygulama entegrasyonu tamamlanmadan tüm platform yayına hazır sayılmaz.

## Mevcut kodda uyarlanacak noktalar

| Kod | Mevcut davranış | Hugging Face için gereken |
|---|---|---|
| `backend/app/services/whisper_service.py` | Model ilk transkripsiyonda yüklenir; cihaz otomatik seçilir | ZeroGPU model yükleme/cihaz yaşam döngüsüne uygun ayrı sarmalayıcı |
| `backend/app/services/analytics.py` | DeepFace/TensorFlow, MediaPipe, ffmpeg ve Whisper ardışık çalışır | TensorFlow/MediaPipe CPU denemesi; Whisper GPU denemesi; gerçek video karşılaştırması |
| `backend/app/services/analysis_queue.py` | Süreç içi thread havuzu ve yerel dosyalar | Gradio kuyruğu ile entegrasyon; kalıcı iş durumu, yeniden başlatma ve dosya yaşam döngüsü |
| `backend/app/api/routes/analytics.py` | JWT, mülakat sahipliği ve video onamı kontrolünden sonra iş başlatır | Gradio API üzerinden bu kontrollerin atlanmasını engelleyen servis yetkilendirmesi |
| `backend/app/main.py` | Tüm FastAPI route'larını yükler | Cloudflare'da kalacak hafif API ile analiz servisi sınırını belirlemek |

ZeroGPU belgeleri PyTorch tabanlı işlemlere odaklanır. TensorFlow GPU desteği
varsayılmamalıdır. DeepFace'in CPU'da çalışması ve Whisper'ın ZeroGPU kullanımı
ayrı ayrı ölçülmelidir; hepsini tek `@spaces.GPU` dekoratörüyle sarmalamak doğrulanmış
bir çözüm değildir. Mevcut Python 3.13 bağımlılık kilidi de belgelerdeki ZeroGPU
Python sürümleriyle yeniden çözülmeli; sürümler körlemesine kopyalanmamalıdır.

## Uygulama sırası

1. Ücretsiz hesabın ZeroGPU Space açabildiğini doğrula.
2. Örnek sesle Whisper, örnek yüz içeren kısa videoyla DeepFace ve MediaPipe smoke testi yap.
3. Süre, bellek, GPU kotası ve gerçek çıktıların yeterli olduğunu doğrula.
4. Analiz sarmalayıcısını ekle; mevcut sahiplik/onam denetimlerini koru ve API anahtarlarını
   yalnızca sunucu secrets alanında sakla. Kullanıcının verdiği rastgele bir URL'yi indirerek
   analiz etme; dosya boyutu/süre sınırı ve güvenilir özel depolama kullan.
5. Hafif backend'in nerede çalışacağını uygula ve doğrula. Cloudflare üzerinde arayüzü
   yayınlamak mevcut FastAPI API'sini kendiliğinden yayına almaz.
6. Cloudflare web'den gerçek bir mülakatı analiz et; sonuçları Supabase'e yaz; kullanıcılar
   arası erişim, kota bitişi, başarısız iş ve yeniden deneme akışlarını kontrol et.

## Kaynaklar

- https://huggingface.co/docs/hub/spaces-overview
- https://huggingface.co/docs/hub/spaces-zerogpu
- https://huggingface.co/docs/hub/spaces-sdks-docker

Güncel doğrulama sonuçları ve kalan işler: [ücretsiz yayın durumu](FREE_HOSTING.md).
