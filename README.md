# Kerangka Kerja Hyperledger Fabric untuk Imutabilitas dan Deteksi Manipulasi Log Audit PostgreSQL oleh Pengguna Berprivilese

Dokumentasi resmi proyek implementasi dan evaluasi tesis Program Magister Ilmu Komputer, Sekolah Sains Data, Matematika, dan Informatika, Institut Pertanian Bogor (IPB University).

---

## 1. Informasi Proyek

| Atribut | Keterangan |
| --- | --- |
| **Judul Tesis** | Kerangka Kerja Hyperledger Fabric untuk Imutabilitas dan Deteksi Manipulasi Log Audit PostgreSQL oleh Pengguna Berprivilese |
| **Peneliti** | Eko Juli Saputro (`M0503251033`) |
| **Pembimbing 1** | Dr. Shelvie Nidya Neyman, S.Kom., M.Si. |
| **Pembimbing 2** | Rina Trisminingsih, S.Kom., M.T., Ph.D. |
| **Metodologi** | *Design Science Research* (DSR) — 4 Tahap |
| **Periode Penelitian** | Juli 2026 – Juni 2027 |

---

## 2. Ringkasan Masalah & Solusi

Log audit PostgreSQL yang dihasilkan ekstensi **pgAudit** disimpan sebagai berkas teks (*csvlog*) di server basis data yang dikuasai penuh oleh *Database Administrator* (**DBA**, dengan hak `superuser` PostgreSQL dan `root` sistem operasi). Pengamanan lokal berupa rantai *hash* dan tanda tangan digital tidak memadai karena kunci penandatangan dan acuan kebenaran (*trust anchor*) berada di server yang sama — DBA dapat mengubah, menukar urutan, atau menghapus baris log, lalu menghitung ulang rantai *hash* dan menandatanganinya kembali agar lolos verifikasi.

Proyek ini membangun kerangka kerja **tamper-evident** yang memindahkan acuan kebenaran log audit ke jaringan blockchain berizin **Hyperledger Fabric 2.5** yang dikelola lintas organisasi (`OrgDB` dan `OrgAuditor`):

1. **Sidik Jari Berantai Terikat Sesi**: Setiap baris log pgAudit diberi sidik jari **SHA-256 berantai** yang mengikat nomor urut global, identitas sesi (`session_id`), nomor baris dalam sesi (`session_line_num`), waktu, pengguna, perintah, dan teks SQL.
2. **Pemisahan Data *Off-Chain* & *On-Chain***: Teks SQL lengkap, parameter, alamat klien, dan nama aplikasi tetap berada di server basis data (*off-chain*), sementara hanya sidik jari dan metadata ringkas yang dicatat di Fabric (*on-chain*) secara *append-only* per kelompok $N$ baris atau per $T$ detik.
3. **Pemantauan *Heartbeat* & Non-Repudiation Audit**: Agen mengirimkan sinyal *heartbeat* berkala berisi status konfigurasi `pgAudit`. Auditor memverifikasi salinan log melalui 4 cek independen (Isi, Kelengkapan, Urutan, Keaktifan pgAudit) lewat Dasbor Auditor, lalu mencatat hasil pemeriksaan ke Fabric beserta identitas sertifikat X.509 auditor.
4. **Evaluasi Komparatif & Kinerja**: Dibandingkan langsung terhadap sistem pengamanan lokal yang setara (rumus sidik jari sama + ECDSA P-256) pada **300 percobaan keamanan**, serta diukur latensi, *throughput*, dan beban tambahan (*overhead*) PostgreSQL.

---

## 3. Peta Dokumentasi

| Dokumen | Deskripsi |
| --- | --- |
| [01 — Arsitektur Sistem & Model Ancaman](docs/01-system-architecture.md) | Arsitektur 3 wilayah, topologi Hyperledger Fabric, pembagian peran & hak akses (RBAC), pemisahan *off-chain*/*on-chain*, alur transaksi, serta 5 batas rancangan. |
| [02 — Spesifikasi Teknis & Desain Komponen](docs/02-technical-specification.md) | Konfigurasi PostgreSQL 18 + pgAudit 18, skema `csvlog` & `pgaudit_dedicated.csv`, rumus sidik jari SHA-256 & sistem pembanding ECDSA P-256, kontrak chaincode `auditlog` (6 fungsi), desain agen, logika 4 cek `verifikasi()`, dan spesifikasi Dasbor Auditor. |
| [03 — Protokol Pengujian & Evaluasi](docs/03-testing-and-evaluation.md) | Rancangan Uji 1 Fungsional (F1–F6), Uji 2 Keamanan (300 percobaan, S1–S4 + Normal), Uji 3 Kinerja (8 kondisi latensi/*throughput* + 3 kondisi *overhead*), serta rumus analisis data dan target penyajian hasil. |
| [04 — Peta Jalan Implementasi](docs/04-implementation-roadmap.md) | Tahapan pengembangan modul, prasyarat lingkungan, penjadwalan selaras Tabel 10 proposal (Juli 2026 – Juni 2027), dan daftar periksa (*checklist*) kesiapan tiap fase. |
| [05 — Panduan Instalasi PostgreSQL 18 + pgAudit 18](docs/05-install-postgresql-pgaudit.md) | Panduan langkah demi langkah instalasi, konfigurasi `csvlog` & `pgAudit`, skrip otomatis, verifikasi Butir F1, dan *troubleshooting* khusus Linux Mint pada Node DB. |
| [06 — Panduan Fase 1: Agen Pembaca Log & Sidik Jari](docs/06-panduan-fase1-agen-sidik-jari.md) | Panduan deploy `pgaudit_to_csv.py`, `buat_sidik_jari.py`, `systemd`, beban kerja `pgbench`, dan validasi otomatis Butir F1 & F2 di Node DB. |

---

## 4. Stack Teknologi Utama

- **Basis Data & Audit**: PostgreSQL 18, pgAudit 18 (`postgresql-18-pgaudit`), format `csvlog`
- **Blockchain**: Hyperledger Fabric 2.5 (`test-network` + Fabric CA), Docker & Docker Compose, 2 organisasi (`Org1MSP` / OrgDB & `Org2MSP` / OrgAuditor), 1 orderer Raft, kebijakan pengesahan `AND(OrgDB, OrgAuditor)`
- **Chaincode (`auditlog`)**: Node.js (`fabric-contract-api`)
- **Agen Pengirim Log**:
  - Parser & pemroses sidik jari: Python 3 (`pgaudit_to_csv.py`, `buat_sidik_jari.py`) sebagai layanan `systemd`
  - Pengirim transaksi & *heartbeat*: Node.js menggunakan **Fabric Gateway client API** (`@hyperledger/fabric-gateway`)
- **Dasbor Auditor**: Aplikasi web Node.js terhubung ke peer `OrgAuditor` via Fabric Gateway + modul `verifikasi()` (Python 3)
- **Sistem Pembanding (Pengamanan Lokal)**: Python 3 + pustaka `cryptography` (SHA-256 berantai + ECDSA kurva P-256)
- **Beban Kerja & Otomasi Uji**: `pgbench`, `simulasi_pgaudit.sql`, `perintah_berprivilese.sql`, `jalankan_uji_keamanan.py`

---

## 5. Rencana Struktur Direktori Repositori

```text
THESIS PROJECT/
├── README.md                          # Ringkasan proyek & navigasi dokumentasi
├── docs/                              # Dokumentasi arsitektur, teknis, uji, & roadmap
│   ├── 01-system-architecture.md
│   ├── 02-technical-specification.md
│   ├── 03-testing-and-evaluation.md
│   └── 04-implementation-roadmap.md
├── config/                            # Konfigurasi PostgreSQL, pgAudit, & systemd
│   ├── postgresql-pgaudit.conf
│   └── pgaudit-agent.service
├── fabric/                            # Konfigurasi jaringan Fabric & chaincode
│   ├── network/                       # Skrip setup test-network, CA, & enrollment identitas
│   └── chaincode/
│       └── auditlog/                  # Chaincode Node.js (6 fungsi + unit test)
├── agent/                             # Agen pengirim log di server basis data
│   ├── pgaudit_to_csv.py              # Pembaca csvlog -> pgaudit_dedicated.csv (16 kolom)
│   ├── buat_sidik_jari.py             # Generator rantai SHA-256 (Nomor_Urut & Sidik_Jari)
│   └── sender/                        # Pengirim batch SimpanLog & SimpanHeartbeat (Node.js)
├── baseline/                          # Sistem pembanding pengamanan lokal (ECDSA P-256)
│   ├── local_signer.py                # Rantai SHA-256 + tanda tangan ECDSA P-256
│   └── local_verifier.py              # Verifikasi lokal dengan kunci publik
├── auditor-dashboard/                 # Aplikasi web Dasbor Auditor (Node.js + verifikasi)
│   ├── backend/                       # Gateway OrgAuditor & integrasi verifikasi()
│   ├── frontend/                      # 3 halaman: Ringkasan, Pemeriksaan, Riwayat Audit
│   └── verifier/
│       └── verifikasi.py              # Implementasi Cek 1–3 (+ Cek 4 heartbeat)
├── workloads/                         # Skrip SQL pembangkit beban kerja
│   ├── simulasi_pgaudit.sql           # Pengujian kelas WRITE, DDL, ROLE, MISC_SET, SELECT
│   └── perintah_berprivilese.sql      # Skrip transaksi tunggal untuk pgbench
└── tests/                             # Otomasi pengujian & analisis hasil
    ├── functional/                    # Uji 1: skrip verifikasi butir F1–F6
    ├── security/                      # Uji 2: jalankan_uji_keamanan.py & skrip serangan S1–S4
    ├── performance/                   # Uji 3: skrip pgbench (8 kondisi + 3 kondisi overhead)
    └── analysis/                      # Pengolahan metrik & grafik hasil uji
```

---

## 6. Ruang Lingkup Utama

1. **Sifat *Tamper-Evident***: Melindungi integritas log audit pgAudit tanpa memblokir perintah DBA. Imutabilitas berlaku pada sidik jari di Fabric; berkas log lokal tetap dapat diubah, namun setiap manipulasi dapat dibuktikan.
2. **Kelas Audit Aktif**: `pgaudit.log = 'write, ddl, role, misc_set'` (`SELECT` tidak dicatat).
3. **Lingkungan Laboratorium (Topologi 2 Node Fisik Terpisah)**:
   - **Node Basis Data (`edjie-ThinkCentre-M73`)**: Lenovo ThinkCentre M73 (Linux Mint), Intel Core i3-4130 @ 3.40 GHz (2 core / 4 thread, cache 3 MB), RAM 8 GB (`7,7 GiB` usable, Swap `2,0 GiB`), HDD 500 GB — menjalankan PostgreSQL 18 + pgAudit 18, agen pengirim log, dan sistem pembanding lokal.
   - **Node Hyperledger Fabric (`edjiepc-HP-Desktop-Pro-PCI-MT`)**: HP Desktop Pro PCI MT (Linux Mint), Intel Core i3-7100 @ 3.90 GHz (2 core / 4 thread, cache 3 MB), RAM 12 GB (`11 GiB` usable, Swap `1,9 GiB`), HDD 500 GB (LVM root `456 GiB`) — menjalankan Hyperledger Fabric 2.5 (2 organisasi, 1 orderer Raft, chaincode `auditlog`) dan Dasbor Auditor. Jam sistem antar-node disinkronkan (`chrony`/NTP) pada jaringan lokal untuk akurasi pengukuran latensi.
4. **Asumsi Keamanan**: DBA memiliki hak `superuser` + `root` di server basis data, namun tidak berkolusi dengan `OrgAuditor` dan tidak memegang kredensial admin MSP maupun Fabric CA.
