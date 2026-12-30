# 04 — Peta Jalan Implementasi (*Implementation Roadmap*)

Dokumen ini memetakan langkah kerja teknis implementasi dan pengujian proyek tesis, diselaraskan dengan tahapan *Design Science Research* (Gambar 12) dan Jadwal Penelitian Juli 2026 – Juni 2027 (Tabel 10 proposal).

---

## 1. Fase Pengembangan & Target Artefak

### Fase 1: Pondasi Basis Data, Agen Lokal & Sidik Jari *(Target: Agt – Okt 2026)*
- [ ] Menyiapkan Node Basis Data (`edjie-ThinkCentre-M73`: Lenovo ThinkCentre M73, Linux, Intel Core i3-4130 2C/4T @ 3.40 GHz, RAM 8 GB / 7,7 GiB usable, Swap 2,0 GiB, HDD 500 GB) dan mencatat spesifikasi + versi paket.
- [ ] Memasang PostgreSQL 18 + ekstensi `postgresql-18-pgaudit`.
- [ ] Mengonfigurasi `logging_collector = on`, `log_destination = 'csvlog'`, `pgaudit.log = 'write, ddl, role, misc_set'`, dan `pgaudit.log_statement_once = 'off'`.
- [ ] Menyusun skrip SQL beban kerja: `workloads/simulasi_pgaudit.sql` dan `workloads/perintah_berprivilese.sql`.
- [ ] Mengimplementasikan `agent/pgaudit_to_csv.py` (parser 26 kolom `csvlog` → 16 kolom `pgaudit_dedicated.csv`, tahan rotasi harian & SQL *multiline*).
- [ ] Mengimplementasikan `agent/buat_sidik_jari.py` (rantai SHA-256 Persamaan 2 & 3 dengan pemisah `0x1F` dan $H_0 = 64 \times \text{'0'}$).
- [ ] Mengonfigurasi unit `systemd` (`config/pgaudit-agent.service`) untuk agen.

### Fase 2: Jaringan Hyperledger Fabric & Chaincode `auditlog` *(Target: Nov – Des 2026)*
- [ ] Menyiapkan Node Hyperledger Fabric (`edjiepc-HP-Desktop-Pro-PCI-MT`: HP Desktop Pro PCI MT, Linux Mint, Intel Core i3-7100 2C/4T @ 3.90 GHz, RAM 12 GB / 11 GiB usable, Swap 1,9 GiB, HDD 500 GB), memasang Docker, Docker Compose, dan `fabric-samples/test-network` (Hyperledger Fabric 2.5) dengan **Fabric CA**, serta mengaktifkan sinkronisasi waktu `chrony`/NTP dengan Node DB.
- [ ] Memetakan `Org1` sebagai `OrgDB` (`Org1MSP`) dan `Org2` sebagai `OrgAuditor` (`Org2MSP`), 1 orderer Raft, 1 kanal bersama.
- [ ] Mendaftarkan dan menerbitkan sertifikat X.509 klien non-admin:
  - Klien agen pada `Org1MSP`
  - Klien auditor (`auditor01`, `auditor02`) pada `Org2MSP`
  - Memastikan kredensial admin organisasi dipisahkan dari server basis data.
- [ ] Mengimplementasikan chaincode `fabric/chaincode/auditlog/` (Node.js) dengan 6 fungsi: `SimpanLog`, `SimpanHeartbeat`, `BacaLog`, `BacaHeartbeat`, `CatatHasilAudit`, `BacaHasilAudit`.
- [ ] Menulis *unit test* chaincode (verifikasi RBAC MSP, penolakan duplikasi kunci / *append-only*, dan determinisme timestamp).
- [ ] Memasang dan menyetujui chaincode pada kanal dengan kebijakan pengesahan `AND('Org1MSP.peer', 'Org2MSP.peer')`.

### Fase 3: Integrasi Agen, Sistem Pembanding & Dasbor Auditor *(Target: Des 2026 – Jan 2027)*
- [ ] Mengimplementasikan `agent/sender/` (Node.js + Fabric Gateway client API):
  - Pengiriman batch `SimpanLog` berbasis ambang $N$ baris atau $T$ detik.
  - Pengiriman berkala `SimpanHeartbeat` setiap $T$ detik dengan pembacaan status `SHOW pgaudit.log;`.
  - Pencatatan log metrik latensi ($T_{\text{ditulis}}$ vs $T_{\text{tercatat}}$).
- [ ] Mengimplementasikan sistem pembanding di `baseline/` (Python 3 + `cryptography`):
  - `local_signer.py`: rantai SHA-256 sama + tanda tangan ECDSA P-256.
  - `local_verifier.py`: verifikasi lokal menggunakan kunci publik.
- [ ] Mengimplementasikan modul `auditor-dashboard/verifier/verifikasi.py` (Cek 1 Isi, Cek 2 Kelengkapan, Cek 3 Urutan, + integrasi Cek 4 *heartbeat*).
- [ ] Mengimplementasikan aplikasi web `auditor-dashboard/` (Node.js terhubung ke peer `OrgAuditor`):
  - Halaman Ringkasan Pencatatan (kartu status, timeline *heartbeat* 5 menit, tabel batch terbaru).
  - Halaman Pemeriksaan Log (input berkas + rentang, status `VALID`/`TAMPERED`, rincian gagal, tombol *Catat hasil ke Fabric*).
  - Halaman Riwayat Hasil Audit (filter status & tanggal, tabel *read-only*).

### Fase 4: Eksekusi Pengujian *(Target: Feb – Apr 2027)*
- [ ] **Uji 1 — Fungsional** (`tests/functional/`): Eksekusi `F1–F6` × 3 ulangan. Pastikan 100% lulus sebelum lanjut.
- [ ] **Uji 2 — Keamanan** (`tests/security/jalankan_uji_keamanan.py`): Eksekusi otomatis 300 percobaan (150 Sistem Usulan + 150 Sistem Lokal; S1–S4 + Normal masing-masing 30 kali).
- [ ] **Uji 3 — Kinerja** (`tests/performance/`):
  - Bagian A: 8 kondisi ($N \in \{1,10,50,100\}$ × 10/100 TPS) × 3 ulangan × 5 menit.
  - Bagian B: 3 kondisi *overhead* tanpa `-R` × 3 ulangan × 5 menit.

### Fase 5: Analisis Data & Penulisan Tesis *(Target: Feb – Jun 2027)*
- [ ] Menyusun skrip analisis di `tests/analysis/` untuk menghasilkan tabel metrik (TPR, FPR, waktu deteksi, mean/SD/p95 latensi, *throughput*, *overhead* %) dan grafik publikasi.
- [ ] Melengkapi Bab IV (Hasil dan Pembahasan) & Bab V (Simpulan dan Saran) beserta naskah publikasi ilmiah.

---

## 2. Alur Ketergantungan Antar-Modul

```mermaid
flowchart TD
    F1A["Setup PostgreSQL 18 + pgAudit 18"] --> F1B["Agen Parser (pgaudit_to_csv.py) & Sidik Jari (buat_sidik_jari.py)"]
    F1B --> F3A["Agen Pengirim Fabric (Node.js Gateway + Heartbeat)"]
    F1B --> F3B["Sistem Pembanding Lokal (ECDSA P-256)"]

    F2A["Setup Fabric 2.5 (test-network + Fabric CA)"] --> F2B["Chaincode auditlog (6 fungsi + AND policy)"]
    F2B --> F3A
    F2B --> F3C["Dasbor Auditor + verifikasi()"]

    F3A --> U1["Uji 1: Fungsional (F1–F6)"]
    F3B --> U1
    F3C --> U1

    U1 -- "Semua lulus?" --> U2["Uji 2: Keamanan (300 percobaan)"]
    U1 -- "Semua lulus?" --> U3["Uji 3: Kinerja (8 + 3 kondisi)"]
    U2 --> AN["Analisis Data & Penulisan Tesis"]
    U3 --> AN
```

---

## 3. Catatan Praktis Pengembangan Awal

1. **Keseragaman Rumus Hash**: Jadikan modul perhitungan sidik jari (dengan `SEP = "\x1f"` dan `H0 = "0"*64`) sebagai satu sumber kebenaran (*single source of truth*) yang diimpor bersama oleh `buat_sidik_jari.py`, `local_signer.py`, dan `verifikasi.py` untuk menghindari *false positive* akibat beda serialisasi string.
2. **Penanganan *Multiline SQL* pada CSV**: Baik agen maupun skrip serangan S1–S3 wajib memakai modul `csv` Python standar (`csv.reader` / `csv.DictReader`), bukan pemecahan baris biasa (`split('\n')`).
3. **Pengembangan di Windows vs Lingkungan Uji Linux (2 Node Fisik)**: Kode sumber (chaincode, skrip Python, agen Node.js, dasbor, skrip uji) dapat dikembangkan langsung di repositori ini, lalu dideploy ke Node DB (`edjie-ThinkCentre-M73` — Intel Core i3-4130, RAM 8 GB, HDD 500 GB) dan Node Hyperledger Fabric (`edjiepc-HP-Desktop-Pro-PCI-MT` — Intel Core i3-7100, RAM 12 GB, HDD 500 GB) pada saat eksekusi eksperimen resmi dengan sinkronisasi waktu `chrony`/NTP.
