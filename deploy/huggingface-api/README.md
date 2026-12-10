---
title: DeepInsight API and Analysis
emoji: 🎙️
colorFrom: blue
colorTo: green
sdk: gradio
sdk_version: 6.31.0
python_version: 3.12.12
app_file: app.py
short_description: FastAPI iş API'si ve ZeroGPU mülakat analizi
---

# DeepInsight API + ZeroGPU

Bu Space, FastAPI iş API'sini `/api/v1` ve giriş korumalı Gradio analizini `/analysis`
yolunda sunar. Web arayüzü ayrı Cloudflare Worker'dadır.

Anahtarlar yalnızca Space Secrets alanında saklanır. Kaynak deposuna `.env`, gerçek
yükleme dosyaları veya test hesabı bilgileri eklenmez. Tek API süreci ve tek analiz
işçisi kullanılır; ücretsiz ZeroGPU sıra/kota sınırları geçerlidir.

Analiz sınırı 60 MiB'dir; kaydın ilk 10 dakikası incelenir. Ana API'deki sahiplik, oturum ve
video onamı kontrolleri analiz çağrısından önce uygulanır. Tanılama ekranı yalnızca
`DEMO_USERNAME` / `DEMO_PASSWORD` ile açılır; bu ayarlar uygulama kullanıcı girişi değildir.
