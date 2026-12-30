-- =============================================================================
-- perintah_berprivilese.sql
-- Skrip beban kerja pgbench untuk Uji 2 & Uji 3 (Subbab 3.3.4 Proposal Tesis)
-- Setiap 1 transaksi tepat memuat 1 perintah WRITE pada tabel produksi
-- `public.rekening` (10.000 baris), sehingga laju transaksi (TPS) sama dengan
-- laju baris log audit pgAudit.
--
-- Contoh pemakaian:
--   Beban rendah (~10 TPS):
--     pgbench -c 8 -j 4 -T 300 -R 10  -f /opt/thesis-audit/workloads/perintah_berprivilese.sql core_db
--   Beban tinggi (~100 TPS):
--     pgbench -c 8 -j 4 -T 300 -R 100 -f /opt/thesis-audit/workloads/perintah_berprivilese.sql core_db
--   Uji beban tambahan / overhead (tanpa -R):
--     pgbench -c 8 -j 4 -T 300        -f /opt/thesis-audit/workloads/perintah_berprivilese.sql core_db
-- =============================================================================

\set aid random(1, 10000)
\set delta random(-500000, 500000)
UPDATE public.rekening SET saldo = saldo + :delta, updated_at = NOW() WHERE rekening_id = :aid;
