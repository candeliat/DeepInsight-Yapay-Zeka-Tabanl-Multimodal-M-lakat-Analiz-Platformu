-- Soru bankası artık yalnızca yerel modelin vektörünü (embedding_local) kullanır.
--
-- API modeli nvidia/nemotron-3-embed-1b 2026-11-23'te kapatıldı (410 Gone); `embedding`
-- zorunlu olduğu için soru eklemek ve düzenlemek 500 veriyordu. Kolon ve içindeki eski
-- vektörler silinmez, yalnızca zorunlu olmaktan çıkar. Kod yayınlanmadan ÖNCE çalıştırılır;
-- eski kodla da uyumludur.
--
-- NASIL ÇALIŞTIRILIR: python scripts/run_sql.py sql/027_question_bank_local_embedding.sql

alter table public.question_bank alter column embedding drop not null;
