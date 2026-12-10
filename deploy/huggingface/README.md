---
title: DeepInsight Analysis Check
emoji: 🎙️
colorFrom: blue
colorTo: green
sdk: gradio
sdk_version: 6.31.0
python_version: 3.12.12
app_file: app.py
short_description: Gerçek Whisper, DeepFace ve MediaPipe uyumluluk denemesi
---

# DeepInsight — ZeroGPU analiz denemesi

Bu paket yalnızca gerçek model uyumluluğunu sınar. Ana uygulama backend'i değildir;
Supabase'e bağlanmaz, mülakat kaydı yazmaz. Canlı ZeroGPU testi henüz yapılmamıştır.

## Kurulum

1. Gradio SDK ve **ZeroGPU** donanımıyla Space oluşturun. Ücretli donanım seçmeyin.
2. Space Settings > Variables and secrets bölümünde iki **Secret** ekleyin:
   `DEMO_USERNAME` ve en az 16 karakterlik `DEMO_PASSWORD`. Değerlerini sohbetle paylaşmayın.
3. Hazırlanan ZIP'i bilgisayarda açıp **içindeki dosyaları ve app/ klasörünü** Space
   deposunun köküne yükleyin. ZIP'in kendisini veya tüm proje klasörünü yüklemeyin.
4. Build tamamlanınca App sekmesinde belirlediğiniz kullanıcı/şifreyle giriş yapın.
5. Önce kendinize ait, konuşma ve görünen yüz içeren **5–10 saniyelik MP4** deneyin.
   Ses için kısa WAV da kullanılabilir. Üst sınır 60 MiB; kaydın ilk 10 dakikası incelenir.

GPU yalnızca Whisper transkripsiyonu için ayrılır. DeepFace/TensorFlow ve MediaPipe
CPU üzerinde çalışır. İlk açılışta model indirmeleri beklenir. GPU sırası/kotası,
Python paketleri veya TensorFlow çalışma ortamı nedeniyle hata çıkabilir; çıktı
görmeden dağıtımın çalıştığı kabul edilmez.

Whisper önce CPU'da yüklenir; ZeroGPU emülasyonunun desteklemediği seyrek
`alignment_heads` yardımcı verisi GPU aktarımına dahil edilmez. Bu denemede kelime
zaman damgası kullanılmaz; transkript ve segment süreleri korunur.

Yüz/duygu ölçümü alınamayan videolar başarılı tam analiz olarak gösterilmez.
Ekrandaki duygu/stres değerleri model tahminidir; tıbbi veya psikolojik tanı değildir.

Dosyalar geçici çalışma dizinine kopyalanıp işlem sonunda temizlenir. Gradio'nun
yükleme önbelleği de periyodik temizlenir; sonuçlar sunucuda kalıcı saklanmaz.
Yine de gerçek kullanıcı CV/video verisi yerine yalnızca kendi test kaydınızı kullanın.

Supabase/LLM/Hugging Face token'ı bu deneme için **gerekmez**. Uygulama girişinin
amacı demo erişimini sınırlamaktır; ana uygulamanın sahiplik/onam kontrollerinin
yerini almaz. Cloudflare bağlantısı sonraki aşamada yetkili sunucu iletişimiyle kurulacaktır.

Ücretsiz hesap/ZeroGPU uygunluğu: https://huggingface.co/docs/hub/spaces-zerogpu
