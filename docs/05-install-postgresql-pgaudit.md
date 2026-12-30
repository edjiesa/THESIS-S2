# 05 — Panduan Instalasi & Konfigurasi PostgreSQL 18 + pgAudit 18 di Linux Mint

Dokumen ini memandu instalasi, konfigurasi, dan verifikasi **PostgreSQL 18** beserta ekstensi **pgAudit 18** (`postgresql-18-pgaudit`) pada **Node Basis Data** sesuai spesifikasi tesis.

---

## 1. Spesifikasi Node Target

| Atribut | Spesifikasi |
| --- | --- |
| **Hostname / Mesin** | `edjie-ThinkCentre-M73` — Lenovo ThinkCentre M73 |
| **Sistem Operasi** | Linux Mint 22.3 `zena` (berbasis Ubuntu 24.04 `noble`) |
| **Prosesor** | Intel(R) Core(TM) i3-4130 @ 3.40 GHz (2 core / 4 thread, cache 3 MB) |
| **Memori (RAM)** | 8 GB (`7,7 GiB` usable, Swap `2,0 GiB`) |
| **Penyimpanan** | HDD 500 GB |
| **Perangkat Lunak Terpasang** | PostgreSQL 18.7 (`18.7-1.pgdg24.04+5`), pgAudit 18 (`postgresql-18-pgaudit`), `chrony` |
| **Basis Data Produksi** | `core_db` |

> **Catatan Penting Khusus Linux Mint:** Jangan gunakan `$(lsb_release -cs)` saat menambahkan repositori resmi PostgreSQL (PGDG) karena akan menghasilkan *codename* Linux Mint (seperti `wilma`, `xia`, `virginia`) yang menyebabkan galat **404 Not Found**. Gunakan variabel **`UBUNTU_CODENAME`** dari `/etc/os-release` (mis. `noble` untuk Mint 22.x atau `jammy` untuk Mint 21.x).

---

## 2. Opsi A — Instalasi Cepat via Skrip Otomatis

Salin berkas [install_postgresql_mint.sh](../scripts/install_postgresql_mint.sh) dan [99-thesis-pgaudit.conf](../config/99-thesis-pgaudit.conf) ke Node DB (`edjie-ThinkCentre-M73`), lalu jalankan:

```bash
chmod +x scripts/install_postgresql_mint.sh
sudo ./scripts/install_postgresql_mint.sh
```

---

## 3. Opsi B — Instalasi Manual Langkah demi Langkah

### Langkah 1: Cek Versi Linux Mint & Ubuntu Base Codename
```bash
source /etc/os-release
echo "OS              : $PRETTY_NAME"
echo "Ubuntu Codename : $UBUNTU_CODENAME"
```
Pastikan `UBUNTU_CODENAME` terisi (contoh: `noble` atau `jammy`).

### Langkah 2: Pasang Prasyarat & Sinkronisasi Waktu (`chrony`)
Sinkronisasi jam sangat penting karena Node DB dan Node Fabric (`edjiepc-HP-Desktop-Pro-PCI-MT`) terpisah secara fisik dan pengukuran latensi menghitung $T_{\text{tercatat}} - T_{\text{ditulis}}$.

```bash
sudo apt update
sudo apt install -y curl ca-certificates gnupg lsb-release chrony
sudo systemctl enable --now chrony
chronyc tracking
```

### Langkah 3: Tambahkan Repositori Resmi PostgreSQL (PGDG)
Gunakan `printf` dalam satu baris agar berkas `/etc/apt/sources.list.d/pgdg.list` tidak terpecah menjadi dua baris saat disalin:

```bash
sudo install -d /usr/share/postgresql-common/pgdg
sudo curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
  -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc

UBUNTU_CODENAME=$(. /etc/os-release && echo "$UBUNTU_CODENAME")
printf 'deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt %s-pgdg main\n' "$UBUNTU_CODENAME" \
  | sudo tee /etc/apt/sources.list.d/pgdg.list

cat /etc/apt/sources.list.d/pgdg.list
sudo apt update
```

> **Catatan:** Pesan `N: Skipping acquire of configured file 'main/binary-i386/Packages'` saat `apt update` bersifat normal karena repositori PGDG hanya menyediakan paket 64-bit (`amd64`).

### Langkah 4: Pasang PostgreSQL 18 dan Ekstensi pgAudit 18
```bash
sudo apt install -y postgresql-18 postgresql-client-18 postgresql-contrib-18 postgresql-18-pgaudit
```

Pastikan layanan PostgreSQL aktif:
```bash
sudo systemctl status postgresql --no-pager
```

### Langkah 5: Konfigurasi `csvlog` dan `pgAudit` (Drop-in File)
Buat berkas konfigurasi terpisah di direktori `conf.d` agar `postgresql.conf` bawaan tetap bersih:

```bash
sudo tee /etc/postgresql/18/main/conf.d/99-thesis-pgaudit.conf > /dev/null <<'EOF'
# Memuat pgAudit saat startup (butuh restart penuh)
shared_preload_libraries = 'pgaudit'

# Format log CSV (wajib logging_collector = on)
logging_collector = on
log_destination = 'csvlog'
log_directory = 'log'
log_filename = 'postgresql-%Y-%m-%d.log'
log_file_mode = 0640
log_rotation_age = 1d
log_rotation_size = 0
log_truncate_on_rotation = off
log_timezone = 'Asia/Jakarta'

# Session Audit Logging sesuai ruang lingkup tesis
pgaudit.log = 'write, ddl, role, misc_set'
pgaudit.log_statement_once = off
pgaudit.log_catalog = off
pgaudit.log_level = 'log'
pgaudit.log_parameter = off
pgaudit.log_relation = off
EOF

sudo chown postgres:postgres /etc/postgresql/18/main/conf.d/99-thesis-pgaudit.conf
sudo chmod 640 /etc/postgresql/18/main/conf.d/99-thesis-pgaudit.conf
```

> **Penjelasan Parameter Utama:**
> - `shared_preload_libraries = 'pgaudit'` wajib diaktifkan sebelum restart agar modul `pgAudit` dimuat oleh proses *postmaster*.
> - `logging_collector = on` wajib aktif untuk mengaktifkan `log_destination = 'csvlog'`.
> - `log_file_mode = 0640` memungkinkan akun layanan agen (jika dimasukkan ke grup `postgres`) membaca `csvlog` secara *read-only* tanpa hak `root`.
> - `pgaudit.log = 'write, ddl, role, misc_set'` mencatat seluruh perubahan data, struktur (`DDL` + `ALTER SYSTEM`), hak akses (`ROLE`), dan perintah `SET`, sementara `SELECT` (`READ`) tidak dicatat.

### Langkah 6: Restart PostgreSQL & Aktifkan Ekstensi pada `core_db`
Perubahan `shared_preload_libraries` dan `logging_collector` **memerlukan restart penuh** (bukan `reload`):

```bash
sudo systemctl restart postgresql
sudo -u postgres createdb core_db
sudo -u postgres psql -d postgres -c "CREATE EXTENSION IF NOT EXISTS pgaudit;"
sudo -u postgres psql -d core_db  -c "CREATE EXTENSION IF NOT EXISTS pgaudit;"
```

---

## 4. Verifikasi Instalasi & Uji Pencatatan (Validasi Awal Butir F1)

### 4.1 Verifikasi Parameter Aktif
```bash
sudo -u postgres psql -d core_db -c "
SELECT name, setting
  FROM pg_settings
 WHERE name IN (
   'shared_preload_libraries',
   'logging_collector',
   'log_destination',
   'log_directory',
   'log_filename',
   'pgaudit.log',
   'pgaudit.log_statement_once'
 )
 ORDER BY name;
"
```

Keluaran yang diharapkan:
- `log_destination` = `csvlog`
- `logging_collector` = `on`
- `pgaudit.log` = `write, ddl, role, misc_set`
- `pgaudit.log_statement_once` = `off`
- `shared_preload_libraries` = `pgaudit`

### 4.2 Jalankan Skrip Simulasi (`simulasi_pgaudit.sql`)
Salin [simulasi_pgaudit.sql](../workloads/simulasi_pgaudit.sql) ke Node DB lalu jalankan:
```bash
sudo -u postgres psql -d core_db -f workloads/simulasi_pgaudit.sql
```

### 4.3 Periksa Keluaran Berkas `csvlog`
Temukan direktori log aktif dan tampilkan baris berawalan `AUDIT:`:
```bash
DATA_DIR=$(sudo -u postgres psql -tAc "SHOW data_directory;")
echo "Direktori log: ${DATA_DIR}/log"
sudo ls -la "${DATA_DIR}/log/"

# Tampilkan seluruh entri AUDIT: dari berkas CSV hari ini
sudo grep "AUDIT:" "${DATA_DIR}/log/postgresql-$(date +%Y-%m-%d).csv"
```

**Kriteria Verifikasi Sukses (Butir F1):**
1. Berkas `postgresql-YYYY-MM-DD.csv` otomatis terbuat di `${DATA_DIR}/log/`.
2. Perintah `CREATE TABLE`, `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE` (`WRITE`/`DDL`), `CREATE/DROP ROLE`, `GRANT`/`REVOKE` (`ROLE`), `SET` (`MISC_SET`), dan `ALTER SYSTEM` (`DDL`) **muncul** dengan awalan `AUDIT: SESSION,...`.
3. Perintah `SELECT id, no_rekening, pemilik, saldo FROM public.simulasi_rekening...` **TIDAK muncul** pada entri `AUDIT:`.
4. Setiap baris CSV memiliki **26 kolom**, termasuk kolom ke-6 (`session_id`, mis. `6953a1b2.12f4`) dan kolom ke-7 (`session_line_num`, bilangan urut per sesi).

---

## 5. Konfigurasi Akses Remote (dari PC Windows) & Tuning `max_connections`

### 5.1 Rekomendasi `max_connections` dan Memori (ThinkCentre M73)
Dengan spesifikasi **Intel Core i3-4130 (2 core / 4 thread)**, **RAM 8 GB (`7,7 GiB` usable; ~`5,5 GiB` tersedia di luar OS Linux Mint)**, dan **HDD 500 GB**, nilai optimal untuk beban kerja tesis (`pgbench -c 8`, agen pengirim log, serta akses admin jarak jauh) adalah **`max_connections = 50`** (bawaan PostgreSQL 100 tidak perlu dinaikkan agar tidak memicu *disk thrashing* pada HDD maupun kekurangan RAM):

| Parameter | Nilai | Alasan Teknis |
| --- | --- | --- |
| `listen_addresses` | `'*'` | Mengizinkan koneksi dari LAN / PC Windows (tetap dibatasi oleh `pg_hba.conf` & firewall). |
| `max_connections` | `50` | Lega untuk `pgbench` (`-c 8` s.d. `-c 32`), agen, dan pgAdmin/DBeaver tanpa membebani RAM & HDD. |
| `superuser_reserved_connections` | `3` | Cadangan slot darurat khusus superuser. |
| `shared_buffers` | `1536MB` | ~20% RAM tersedia; aman berdampingan dengan desktop Linux Mint. |
| `effective_cache_size` | `4GB` | Estimasi gabungan cache OS dan PostgreSQL untuk perencana kueri. |
| `work_mem` | `16MB` | Aman pada 50 koneksi simultan (`50 × 16 MB` batas terburuk `800 MB`). |
| `maintenance_work_mem` | `256MB` | Mempercepat pembuatan indeks dan `VACUUM`. |
| `random_page_cost` | `4.0` | Nilai standar untuk **HDD mekanis** (bukan SSD/NVMe). |
| `effective_io_concurrency` | `2` | Optimal untuk satu piringan HDD. |

### 5.2 Mengaktifkan Akses dari PC Windows (`pg_hba.conf`, Role & Firewall)
1. Tambahkan konfigurasi jaringan & tuning ke `/etc/postgresql/18/main/conf.d/99-thesis-pgaudit.conf` (lihat [config/99-thesis-pgaudit.conf](../config/99-thesis-pgaudit.conf)).
2. Atur kata sandi untuk `postgres` (atau buat role `dba_admin` dan `app_service`) dengan autentikasi `scram-sha-256`.
3. Izinkan subnet LAN Anda pada `/etc/postgresql/18/main/pg_hba.conf` (contoh: `host all all 192.168.0.0/16 scram-sha-256`), lalu buka port `5432/tcp` pada `ufw` jika aktif dan **restart** PostgreSQL.

---

## 6. Pencatatan Versi Perangkat Lunak (Untuk Lampiran Tesis)

Simpan hasil perintah berikut sebagai dokumentasi versi persis saat pengujian (sesuai Subbab 3.2 Proposal):

```bash
{
  echo "=== TANGGAL ==="; date -Iseconds
  echo "=== HOSTNAME & OS ==="; hostnamectl
  echo "=== KERNEL ==="; uname -a
  echo "=== POSTGRESQL VERSION ==="; sudo -u postgres psql -tAc "SELECT version();"
  echo "=== PGAUDIT VERSION ==="; sudo -u postgres psql -d core_db -tAc "SELECT extname, extversion FROM pg_extension WHERE extname='pgaudit';"
  echo "=== PAKET TERPASANG ==="; dpkg -l | grep -E "postgresql-18|chrony"
} | tee ~/versi_node_db.txt
```

---

## 7. Pemecahan Masalah (*Troubleshooting*) di Linux Mint

| Gejala / Galat | Penyebab | Solusi |
| --- | --- | --- |
| `E: Malformed entry 1 in list file /etc/apt/sources.list.d/pgdg.list (URI)` | Baris di `pgdg.list` terpotong menjadi 2 baris saat disalin dari dokumen | Tulis ulang `pgdg.list` menjadi tepat 1 baris menggunakan perintah `printf` pada Langkah 3, cek dengan `cat /etc/apt/sources.list.d/pgdg.list`, lalu `sudo apt update`. |
| `E: The repository ... does not have a Release file` saat `apt update` | Memakai *codename* Linux Mint (`zena`/`wilma`/`xia`/`virginia`) di `/etc/apt/sources.list.d/pgdg.list` | Ganti codename pada `pgdg.list` menjadi nilai `UBUNTU_CODENAME` dari `/etc/os-release` (`noble` atau `jammy`), lalu `sudo apt update`. |
| `ERROR: unrecognized configuration parameter "pgaudit.log"` | `shared_preload_libraries = 'pgaudit'` belum dimuat atau PostgreSQL hanya di-*reload* | Pastikan `shared_preload_libraries = 'pgaudit'` ada di `99-thesis-pgaudit.conf`, lalu jalankan `sudo systemctl restart postgresql`. |
| Berkas `.csv` tidak terbentuk di direktori `log/` | `logging_collector` masih `off` atau direktori `log/` belum memiliki izin tulis user `postgres` | Pastikan `logging_collector = on` lalu `sudo systemctl restart postgresql`, cek izin `chown postgres:postgres ${DATA_DIR}/log`. |
| `pgAudit` tidak mencatat baris `AUDIT:` | Ekstensi belum diaktifkan atau `pgaudit.log` masih `'none'` | Jalankan `CREATE EXTENSION IF NOT EXISTS pgaudit;` dan pastikan `SHOW pgaudit.log;` mengembalikan `write, ddl, role, misc_set`. |
| Perubahan `ALTER SYSTEM` tidak tercatat atau menimpa konfigurasi | `ALTER SYSTEM` menulis ke `postgresql.auto.conf` yang memiliki prioritas lebih tinggi daripada `conf.d` | Untuk mengembalikan setelah uji S4, jalankan `ALTER SYSTEM RESET pgaudit.log; SELECT pg_reload_conf();`. |
