# 06 — Panduan Deploy & Verifikasi Fase 1 (Agen Pembaca Log & Sidik Jari)

Panduan ini menuntaskan **Fase 1** di **Node Basis Data (`edjie-ThinkCentre-M73` — Linux Mint 22.3)**: memasang `pgaudit_to_csv.py`, `buat_sidik_jari.py`, skrip beban kerja `pgbench`, layanan `systemd`, serta memverifikasi **Uji 1 Fungsional Butir F1 & F2**.

---

## 1. Komponen yang Dideploy ke Node DB

Salin folder berikut dari PC Windows ke `/opt/thesis-audit/` di `edjie-ThinkCentre-M73`:
- `agent/hash_chain.py` *(modul tunggal rumus SHA-256 Persamaan 2 & 3, pemisah `0x1F`, $H_0 = 64 \times \text{'0'}$)*
- `agent/pgaudit_to_csv.py` *(pembaca `csvlog` 26 kolom → `pgaudit_dedicated.csv` 16 kolom, tahan rotasi harian & SQL multiline)*
- `agent/buat_sidik_jari.py` *(penghitung `Nomor_Urut` & `Sidik_Jari` berantai + mode `--verify`)*
- `workloads/simulasi_pgaudit.sql`, `workloads/init_core_db.sql`, `workloads/perintah_berprivilese.sql`
- `config/pgaudit-agent.service`
- `tests/functional/uji_f1_f2.py`

---

## 2. Langkah Deploy di `edjie@edjie-ThinkCentre-M73`

### Langkah 1: Siapkan Direktori & Izin Baca `csvlog` Tanpa `root`
```bash
sudo mkdir -p /opt/thesis-audit /var/lib/pgaudit-agent
sudo chown -R edjie:edjie /opt/thesis-audit
sudo chown -R edjie:postgres /var/lib/pgaudit-agent
sudo chmod 750 /var/lib/pgaudit-agent

# Masukkan akun `edjie` ke grup `postgres` agar bisa membaca berkas csvlog (mode 0640) secara read-only
sudo usermod -aG postgres edjie
sudo chmod 750 /var/lib/postgresql/18/main/log
```
*(Salin folder `agent/`, `workloads/`, `config/`, dan `tests/` ke `/opt/thesis-audit/`, misalnya via `scp` dari PC Windows).*

### Langkah 2: Jalankan Uji Mandiri Sintetis (Cek Multiline & Rotasi Harian)
```bash
python3 /opt/thesis-audit/tests/functional/uji_f1_f2.py --self-test
```
Pastikan kedua hasil `"passed": true` untuk `F1` dan `F2`.

### Langkah 3: Inisialisasi Tabel Produksi `rekening` & Jalankan `simulasi_pgaudit.sql`
```bash
sudo -u postgres psql -d core_db -f /opt/thesis-audit/workloads/init_core_db.sql
sudo -u postgres psql -d core_db -f /opt/thesis-audit/workloads/simulasi_pgaudit.sql
```

### Langkah 4: Jalankan Validasi Live Uji 1 Butir F1 & F2 pada `csvlog` Aktual
```bash
sudo python3 /opt/thesis-audit/tests/functional/uji_f1_f2.py \
  --log-dir /var/lib/postgresql/18/main/log \
  --work-dir /tmp/uji_f1_f2
```
**Kriteria Lulus (3 kali ulangan sesuai Tabel 8 proposal):**
- **F1**: `passed: true` — kelas `DDL`, `MISC_SET`, `ROLE`, `WRITE` seluruhnya ditemukan, `has_alter_system: true`, `has_grant: true`, `has_revoke: true`, dan `select_count: 0`.
- **F2**: `passed: true` — `count_match: true` (jumlah baris `csvlog` `AUDIT:` == jumlah baris `pgaudit_dedicated.csv`), `deterministic_two_runs: true` (2× hitung sidik jari identik byte-per-byte), dan `chain_valid_run1/2: true`.

### Langkah 5: Aktifkan Agen sebagai Layanan `systemd`
```bash
sudo cp /opt/thesis-audit/config/pgaudit-agent.service /etc/systemd/system/pgaudit-agent.service
sudo systemctl daemon-reload
sudo systemctl enable --now pgaudit-agent.service
sudo systemctl status pgaudit-agent.service --no-pager
```

Periksa hasil berkas keluaran agen:
```bash
ls -la /var/lib/pgaudit-agent/
head -n 5 /var/lib/pgaudit-agent/pgaudit_dedicated.csv
python3 /opt/thesis-audit/agent/buat_sidik_jari.py --verify /var/lib/pgaudit-agent/pgaudit_fingerprinted.csv
```

---

## 3. Uji Cepat `pgbench` (Persiapan Uji 3)
Pastikan `perintah_berprivilese.sql` berjalan lancar pada `core_db` (uji singkat 10 detik):
```bash
sudo -u postgres pgbench -c 8 -j 4 -T 10 -R 10 -f /opt/thesis-audit/workloads/perintah_berprivilese.sql core_db
```
Jika `pgbench` sukses dan jumlah baris baru pada `/var/lib/pgaudit-agent/pgaudit_fingerprinted.csv` bertambah sesuai jumlah transaksi `pgbench` (~100 baris), maka **Fase 1 selesai 100%** dan siap lanjut ke **Fase 2 (Node Hyperledger Fabric)**.
