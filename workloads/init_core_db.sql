-- =============================================================================
-- init_core_db.sql
-- Inisialisasi Cepat Skema Produksi `core_db` untuk pgbench (10.000 rekening)
-- Selaras 100% dengan skema `simulasi_pgaudit.sql`
-- Jalankan: sudo -u postgres psql -d core_db -f /opt/thesis-audit/workloads/init_core_db.sql
-- =============================================================================

CREATE TABLE IF NOT EXISTS public.nasabah (
    nasabah_id    SERIAL PRIMARY KEY,
    nik           CHAR(16) NOT NULL UNIQUE,
    nama_lengkap  VARCHAR(120) NOT NULL,
    email         VARCHAR(150) NOT NULL UNIQUE,
    no_telepon    VARCHAR(20) NOT NULL,
    cabang_kode   VARCHAR(10) NOT NULL,
    status_kyc    VARCHAR(20) NOT NULL DEFAULT 'TERVERIFIKASI',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.rekening (
    rekening_id     SERIAL PRIMARY KEY,
    no_rekening     VARCHAR(20) NOT NULL UNIQUE,
    nasabah_id      INTEGER NOT NULL REFERENCES public.nasabah(nasabah_id),
    jenis_rekening  VARCHAR(20) NOT NULL CHECK (jenis_rekening IN ('TABUNGAN', 'GIRO', 'DEPOSITO')),
    mata_uang       CHAR(3) NOT NULL DEFAULT 'IDR',
    saldo           NUMERIC(18, 2) NOT NULL DEFAULT 0.00,
    status_rekening VARCHAR(20) NOT NULL DEFAULT 'AKTIF',
    batas_harian    NUMERIC(18, 2) NOT NULL DEFAULT 100000000.00,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Pastikan minimal 5.000 nasabah & 10.000 rekening tersedia secara idempoten
INSERT INTO public.nasabah (nasabah_id, nik, nama_lengkap, email, no_telepon, cabang_kode)
SELECT
    g,
    '3271' || LPAD(((g * 7919) % 999999)::TEXT, 6, '0') || LPAD(g::TEXT, 6, '0'),
    'Nasabah Produksi ' || LPAD(g::TEXT, 5, '0'),
    'nasabah.' || g || '@nasabah-bank.co.id',
    '0812' || LPAD(g::TEXT, 8, '0'),
    'CBG-' || LPAD(((g % 20) + 1)::TEXT, 3, '0')
FROM generate_series(1, 5000) AS g
ON CONFLICT (nasabah_id) DO NOTHING;

INSERT INTO public.rekening (rekening_id, no_rekening, nasabah_id, jenis_rekening, saldo)
SELECT
    g,
    '10' || LPAD(((g % 20) + 1)::TEXT, 2, '0') || LPAD(g::TEXT, 10, '0'),
    ((g - 1) % 5000) + 1,
    CASE WHEN g % 10 = 0 THEN 'DEPOSITO' WHEN g % 4 = 0 THEN 'GIRO' ELSE 'TABUNGAN' END,
    ROUND((1500000 + ((g * 48271) % 248500000))::NUMERIC, 2)
FROM generate_series(1, 10000) AS g
ON CONFLICT (rekening_id) DO NOTHING;

SELECT setval(pg_get_serial_sequence('public.nasabah', 'nasabah_id'), COALESCE((SELECT MAX(nasabah_id) FROM public.nasabah), 1));
SELECT setval(pg_get_serial_sequence('public.rekening', 'rekening_id'), COALESCE((SELECT MAX(rekening_id) FROM public.rekening), 1));

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_core_service') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.nasabah, public.rekening TO app_core_service;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_service') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.nasabah, public.rekening TO app_service;
    END IF;
END $$;

ANALYZE public.nasabah;
ANALYZE public.rekening;
