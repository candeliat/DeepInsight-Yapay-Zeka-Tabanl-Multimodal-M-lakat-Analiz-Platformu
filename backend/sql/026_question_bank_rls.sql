-- Soru bankası tablolarında RLS.
--
-- Canlı projede bu tablolarda RLS, panelin "yeni tablolarda RLS'yi otomatik aç"
-- event trigger'ı (rls_auto_enable) sayesinde açıktı; 001/002/004 dosyaları
-- bunu açıkça yapmıyordu. Sıfırdan kurulan bir veritabanında (ör. test projesi,
-- 2026-12-09) bu üç tablo anon anahtarla REST üzerinden okunabilir kalıyordu.
--
-- Diğer tablolar gibi: RLS açık + politika yok = yalnızca service_role (backend).
-- Canlıda zaten açık olduğu için orada çalıştırmak zararsızdır.
--
-- NASIL ÇALIŞTIRILIR: python scripts/run_sql.py sql/026_question_bank_rls.sql

alter table public.question_bank enable row level security;
alter table public.question_bank_gaps enable row level security;
alter table public.question_bank_candidates enable row level security;
