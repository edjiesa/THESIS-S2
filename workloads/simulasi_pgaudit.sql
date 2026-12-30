-- =============================================================================
-- simulasi_pgaudit.sql
-- Simulasi Operasional Produksi Core Banking / Keuangan pada `core_db`
-- sekaligus Validasi Uji 1 Fungsional Butir F1 (Tabel 8 Proposal Tesis)
--
-- Skema Produksi (4 Tabel Relasional, total ~42.000 baris data realistis):
--   1. public.nasabah                      ( 5.000 baris)
--   2. public.rekening                     (10.000 baris)
--   3. public.transaksi_keuangan           (25.000 baris)
--   4. public.staging_rekonsiliasi_harian  ( 2.000 baris)
--
-- Peran (Roles) Realistis:
--   - app_core_service        : layanan aplikasi backend (non-superuser, DML)
--   - teller_operasional      : staf operasional / teller (non-superuser)
--   - auditor_readonly        : auditor internal (hanya SELECT)
--   - kontraktor_migrasi_temp : akun sementara migrasi (uji GRANT/REVOKE/DROP)
--
-- Kelas pgAudit yang diuji:
--   Aktif (WAJIB tercatat) : WRITE, DDL (+ALTER SYSTEM), ROLE, MISC_SET
--   Mati  (TIDAK tercatat) : READ (SELECT)
--
-- Jalankan: sudo -u postgres psql -d core_db -f /opt/thesis-audit/workloads/simulasi_pgaudit.sql
-- =============================================================================

\timing on

-- -----------------------------------------------------------------------------
-- 1. DDL: Pembuatan Skema Produksi (Multi-baris — menguji parser CSV multiline)
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS
    public.staging_rekonsiliasi_harian,
    public.transaksi_keuangan,
    public.rekening,
    public.nasabah
CASCADE;

CREATE TABLE public.nasabah (
    nasabah_id    SERIAL PRIMARY KEY,
    nik           CHAR(16) NOT NULL UNIQUE,
    nama_lengkap  VARCHAR(120) NOT NULL,
    email         VARCHAR(150) NOT NULL UNIQUE,
    no_telepon    VARCHAR(20) NOT NULL,
    cabang_kode   VARCHAR(10) NOT NULL,
    status_kyc    VARCHAR(20) NOT NULL DEFAULT 'TERVERIFIKASI',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE public.rekening (
    rekening_id     SERIAL PRIMARY KEY,
    no_rekening     VARCHAR(20) NOT NULL UNIQUE,
    nasabah_id      INTEGER NOT NULL REFERENCES public.nasabah(nasabah_id),
    jenis_rekening  VARCHAR(20) NOT NULL CHECK (jenis_rekening IN ('TABUNGAN', 'GIRO', 'DEPOSITO')),
    mata_uang       CHAR(3) NOT NULL DEFAULT 'IDR',
    saldo           NUMERIC(18, 2) NOT NULL DEFAULT 0.00,
    status_rekening VARCHAR(20) NOT NULL DEFAULT 'AKTIF',
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE public.transaksi_keuangan (
    transaksi_id        BIGSERIAL PRIMARY KEY,
    no_referensi        VARCHAR(32) NOT NULL UNIQUE,
    rekening_sumber_id  INTEGER NOT NULL REFERENCES public.rekening(rekening_id),
    rekening_tujuan_id  INTEGER REFERENCES public.rekening(rekening_id),
    jenis_transaksi     VARCHAR(24) NOT NULL CHECK (
        jenis_transaksi IN ('TRANSFER', 'SETOR_TUNAI', 'TARIK_TUNAI', 'PEMBAYARAN', 'KOREKSI_ADMIN')
    ),
    nominal             NUMERIC(18, 2) NOT NULL CHECK (nominal > 0),
    keterangan          TEXT,
    dibuat_oleh         VARCHAR(64) NOT NULL,
    waktu_transaksi     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE public.staging_rekonsiliasi_harian (
    staging_id      BIGSERIAL PRIMARY KEY,
    tanggal_kliring DATE NOT NULL,
    cabang_kode     VARCHAR(10) NOT NULL,
    jumlah_trx      INTEGER NOT NULL,
    total_nominal   NUMERIC(18, 2) NOT NULL,
    diproses_pada   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Perubahan struktur tambahan & pembuatan indeks (DDL)
ALTER TABLE public.rekening
    ADD COLUMN IF NOT EXISTS batas_harian NUMERIC(18, 2) NOT NULL DEFAULT 100000000.00;

CREATE INDEX idx_rekening_nasabah   ON public.rekening (nasabah_id);
CREATE INDEX idx_trx_sumber_waktu   ON public.transaksi_keuangan (rekening_sumber_id, waktu_transaksi DESC);
CREATE INDEX idx_trx_tujuan_waktu   ON public.transaksi_keuangan (rekening_tujuan_id, waktu_transaksi DESC);
CREATE INDEX idx_nasabah_cabang     ON public.nasabah (cabang_kode);

-- -----------------------------------------------------------------------------
-- 2. WRITE (Bulk INSERT): Populasi Data Produksi Skala Besar (~42.000 baris)
-- -----------------------------------------------------------------------------

-- 2a. 5.000 data nasabah dengan nama Indonesia realistis
WITH nama_depan(idx, nama) AS (
    VALUES
        (1,'Budi'),(2,'Siti'),(3,'Andi'),(4,'Dewi'),(5,'Rizky'),
        (6,'Putri'),(7,'Agus'),(8,'Rina'),(9,'Hendra'),(10,'Lestari'),
        (11,'Fajar'),(12,'Nadia'),(13,'Wahyu'),(14,'Ayu'),(15,'Dimas'),
        (16,'Fitri'),(17,'Eko'),(18,'Kartika'),(19,'Bagus'),(20,'Indah')
),
nama_belakang(idx, nama) AS (
    VALUES
        (1,'Santoso'),(2,'Wijaya'),(3,'Pratama'),(4,'Kusuma'),(5,'Hidayat'),
        (6,'Nugroho'),(7,'Saputra'),(8,'Rahmawati'),(9,'Setiawan'),(10,'Permata'),
        (11,'Wibowo'),(12,'Siregar'),(13,'Utami'),(14,'Mahendra'),(15,'Suryani'),
        (16,'Kurniawan'),(17,'Puspita'),(18,'Gunawan'),(19,'Anggraini'),(20,'Ramadhan')
)
INSERT INTO public.nasabah (nik, nama_lengkap, email, no_telepon, cabang_kode, status_kyc, created_at)
SELECT
    '3271' || LPAD(((g * 7919) % 999999)::TEXT, 6, '0') || LPAD(g::TEXT, 6, '0') AS nik,
    nd.nama || ' ' || nb.nama || ' ' || LPAD((g % 100)::TEXT, 2, '0')            AS nama_lengkap,
    LOWER(nd.nama || '.' || nb.nama || '.' || g || '@nasabah-bank.co.id')        AS email,
    '08' || (11 + (g % 88))::TEXT || LPAD(((g * 3571) % 100000000)::TEXT, 8, '0') AS no_telepon,
    'CBG-' || LPAD(((g % 20) + 1)::TEXT, 3, '0')                                 AS cabang_kode,
    CASE WHEN g % 50 = 0 THEN 'TINJAU_ULANG' ELSE 'TERVERIFIKASI' END            AS status_kyc,
    NOW() - ((g % 730) || ' days')::INTERVAL                                     AS created_at
FROM generate_series(1, 5000) AS g
JOIN nama_depan    nd ON nd.idx = ((g - 1) % 20) + 1
JOIN nama_belakang nb ON nb.idx = (((g - 1) / 20) % 20) + 1;

-- 2b. 10.000 rekening (rata-rata 2 rekening per nasabah)
INSERT INTO public.rekening (no_rekening, nasabah_id, jenis_rekening, saldo, status_rekening, batas_harian, updated_at)
SELECT
    '10' || LPAD(((g % 20) + 1)::TEXT, 2, '0') || LPAD(g::TEXT, 10, '0')        AS no_rekening,
    ((g - 1) % 5000) + 1                                                         AS nasabah_id,
    CASE
        WHEN g % 10 = 0 THEN 'DEPOSITO'
        WHEN g % 4  = 0 THEN 'GIRO'
        ELSE 'TABUNGAN'
    END                                                                          AS jenis_rekening,
    ROUND((1500000 + ((g * 48271) % 248500000))::NUMERIC, 2)                     AS saldo,
    CASE WHEN g % 200 = 0 THEN 'DIBEKUKAN' ELSE 'AKTIF' END                      AS status_rekening,
    CASE WHEN g % 4 = 0 THEN 500000000.00 ELSE 100000000.00 END                  AS batas_harian,
    NOW() - ((g % 90) || ' days')::INTERVAL                                      AS updated_at
FROM generate_series(1, 10000) AS g;

-- 2c. 25.000 transaksi keuangan realistis dalam 90 hari terakhir
INSERT INTO public.transaksi_keuangan (
    no_referensi, rekening_sumber_id, rekening_tujuan_id,
    jenis_transaksi, nominal, keterangan, dibuat_oleh, waktu_transaksi
)
SELECT
    'TRX-2026-' || LPAD(g::TEXT, 8, '0')                                         AS no_referensi,
    ((g * 37) % 10000) + 1                                                       AS rekening_sumber_id,
    CASE
        WHEN g % 5 IN (0, 1, 2) THEN (((g * 53) + 17) % 10000) + 1
        ELSE NULL
    END                                                                          AS rekening_tujuan_id,
    CASE (g % 5)
        WHEN 0 THEN 'TRANSFER'
        WHEN 1 THEN 'TRANSFER'
        WHEN 2 THEN 'PEMBAYARAN'
        WHEN 3 THEN 'SETOR_TUNAI'
        ELSE 'TARIK_TUNAI'
    END                                                                          AS jenis_transaksi,
    ROUND((50000 + ((g * 19391) % 25000000))::NUMERIC, 2)                        AS nominal,
    CASE (g % 5)
        WHEN 0 THEN 'Transfer antar rekening via mobile banking'
        WHEN 1 THEN 'Pembayaran invoice vendor operasional'
        WHEN 2 THEN 'Pembayaran tagihan utilitas dan pajak'
        WHEN 3 THEN 'Setoran tunai loket cabang'
        ELSE 'Penarikan tunai ATM / teller'
    END                                                                          AS keterangan,
    CASE
        WHEN g % 3 = 0 THEN 'teller_operasional'
        ELSE 'app_core_service'
    END                                                                          AS dibuat_oleh,
    NOW() - ((g % 129600) || ' minutes')::INTERVAL                               AS waktu_transaksi
FROM generate_series(1, 25000) AS g;

-- 2d. 2.000 baris data staging rekonsiliasi harian
INSERT INTO public.staging_rekonsiliasi_harian (tanggal_kliring, cabang_kode, jumlah_trx, total_nominal)
SELECT
    CURRENT_DATE - (g % 100),
    'CBG-' || LPAD(((g % 20) + 1)::TEXT, 3, '0'),
    50 + (g % 450),
    ROUND((25000000 + ((g * 9187) % 950000000))::NUMERIC, 2)
FROM generate_series(1, 2000) AS g;

-- -----------------------------------------------------------------------------
-- 3. WRITE (UPDATE & DELETE): Transaksi Operasional & Tindakan Berprivilese
-- -----------------------------------------------------------------------------

-- Transfer dana antar-rekening nasabah
UPDATE public.rekening
   SET saldo = saldo - 12500000.00, updated_at = NOW()
 WHERE rekening_id = 101;

UPDATE public.rekening
   SET saldo = saldo + 12500000.00, updated_at = NOW()
 WHERE rekening_id = 202;

INSERT INTO public.transaksi_keuangan (
    no_referensi, rekening_sumber_id, rekening_tujuan_id,
    jenis_transaksi, nominal, keterangan, dibuat_oleh
) VALUES (
    'TRX-2026-KOREKSI-001', 101, 202,
    'KOREKSI_ADMIN', 12500000.00, 'Penyesuaian saldo manual oleh DBA saat rekonsiliasi', 'postgres'
);

-- Penghapusan catatan transaksi uji/batal (DELETE)
DELETE FROM public.transaksi_keuangan
 WHERE no_referensi = 'TRX-2026-00025000';

-- -----------------------------------------------------------------------------
-- 4. READ (SELECT): Kueri Pelaporan — TIDAK BOLEH tercatat di log AUDIT:
-- -----------------------------------------------------------------------------
SELECT cabang_kode, COUNT(*) AS jumlah_nasabah
  FROM public.nasabah
 GROUP BY cabang_kode
 ORDER BY cabang_kode
 LIMIT 5;

SELECT jenis_rekening, COUNT(*) AS total_rekening, SUM(saldo) AS total_dana
  FROM public.rekening
 GROUP BY jenis_rekening;

SELECT no_referensi, jenis_transaksi, nominal, dibuat_oleh
  FROM public.transaksi_keuangan
 ORDER BY nominal DESC
 LIMIT 5;

-- -----------------------------------------------------------------------------
-- 5. ROLE: Manajemen Hak Akses Produksi (CREATE/ALTER/DROP ROLE, GRANT, REVOKE)
-- -----------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_core_service') THEN
        CREATE ROLE app_core_service LOGIN PASSWORD 'AppCoreService#2026';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'teller_operasional') THEN
        CREATE ROLE teller_operasional LOGIN PASSWORD 'TellerOps#2026';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'auditor_readonly') THEN
        CREATE ROLE auditor_readonly LOGIN PASSWORD 'AuditorReadOnly#2026';
    END IF;
END $$;

GRANT CONNECT ON DATABASE core_db TO app_core_service, teller_operasional, auditor_readonly;
GRANT USAGE ON SCHEMA public TO app_core_service, teller_operasional, auditor_readonly;

-- Hak akses aplikasi backend & teller
GRANT SELECT, INSERT, UPDATE, DELETE ON public.nasabah, public.rekening, public.transaksi_keuangan TO app_core_service;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_core_service;
GRANT SELECT, INSERT, UPDATE ON public.rekening, public.transaksi_keuangan TO teller_operasional;
GRANT USAGE, SELECT ON SEQUENCE public.transaksi_keuangan_transaksi_id_seq TO teller_operasional;

-- Hak akses read-only untuk auditor internal
GRANT SELECT ON public.nasabah, public.rekening, public.transaksi_keuangan, public.staging_rekonsiliasi_harian TO auditor_readonly;

-- Siklus akun sementara kontraktor migrasi (memastikan CREATE, ALTER, GRANT, REVOKE, DROP ROLE selalu tercatat)
DROP ROLE IF EXISTS kontraktor_migrasi_temp;
CREATE ROLE kontraktor_migrasi_temp LOGIN PASSWORD 'MigrasiTemp#2026';
ALTER ROLE kontraktor_migrasi_temp CONNECTION LIMIT 5;
GRANT SELECT, INSERT ON public.staging_rekonsiliasi_harian TO kontraktor_migrasi_temp;
REVOKE INSERT, SELECT ON public.staging_rekonsiliasi_harian FROM kontraktor_migrasi_temp;
DROP ROLE kontraktor_migrasi_temp;

-- -----------------------------------------------------------------------------
-- 6. MISC_SET & DDL (ALTER SYSTEM): Perubahan Konfigurasi Sesi & Server
-- -----------------------------------------------------------------------------
SET application_name = 'core_banking_batch';
SET work_mem = '32MB';
RESET work_mem;
RESET application_name;

ALTER SYSTEM SET work_mem = '16MB';
ALTER SYSTEM RESET work_mem;
SELECT pg_reload_conf();

-- -----------------------------------------------------------------------------
-- 7. WRITE (TRUNCATE): Pembersihan Tabel Staging Harian Setelah Rekonsiliasi
-- -----------------------------------------------------------------------------
TRUNCATE TABLE public.staging_rekonsiliasi_harian;

ANALYZE public.nasabah;
ANALYZE public.rekening;
ANALYZE public.transaksi_keuangan;
