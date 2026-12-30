# 03 — Protokol Pengujian & Evaluasi

Dokumen ini merinci protokol pelaksanaan ketiga tahap pengujian (Uji 1 Fungsional, Uji 2 Keamanan, dan Uji 3 Kinerja), parameter standar, skenario manipulasi, serta rumus analisis data berdasarkan Subbab 3.3.4 dan 3.4 proposal tesis.

---

## 1. Lingkungan & Parameter Bawaan Pengujian

Seluruh pengujian dijalankan berurutan pada lingkungan yang identik:
- **Node Basis Data (`edjie-ThinkCentre-M73`)**: Lenovo ThinkCentre M73 (Linux), Intel Core i3-4130 @ 3.40 GHz (2 core / 4 thread, cache 3 MB), RAM 8 GB (`7,7 GiB` usable, Swap `2,0 GiB`), HDD 500 GB (menjalankan PostgreSQL 18, pgAudit 18, agen pengirim log, dan sistem pembanding lokal).
- **Node Hyperledger Fabric (`edjiepc-HP-Desktop-Pro-PCI-MT`)**: HP Desktop Pro PCI MT (Linux Mint), Intel Core i3-7100 @ 3.90 GHz (2 core / 4 thread, cache 3 MB), RAM 12 GB (`11 GiB` usable, Swap `1,9 GiB`), HDD 500 GB (LVM root `456 GiB`) — menjalankan Hyperledger Fabric 2.5 (2 peer organisasi + 1 orderer Raft, chaincode `auditlog`) dan Dasbor Auditor. Jam sistem antar-node disinkronkan (`chrony`/NTP) untuk akurasi pengukuran latensi.
- **Perangkat Lunak**: PostgreSQL 18 + pgAudit 18 (`csvlog` aktif, `pgaudit.log = 'write, ddl, role, misc_set'`, `pgaudit.log_statement_once = 'off'`), Hyperledger Fabric 2.5 (2 peer organisasi + 1 orderer Raft, kebijakan `AND(OrgDB, OrgAuditor)`).
- **Parameter Bawaan (Uji 1 & Uji 2)**: $N = 10$ baris, $T = 5$ detik, ambang *heartbeat* $2 \times T = 10$ detik.
- **Aturan Gerbang (*Quality Gate*)**: Uji 2 dan Uji 3 **baru boleh dijalankan setelah seluruh 6 butir Uji 1 lulus 100%**. Jika ada butir yang gagal, prototipe diperbaiki lalu Uji 1 diulang.

### Ringkasan Matriks Pengujian

| Uji | Metode DSR | Tujuan yang Dijawab | Ukuran Hasil | Total Percobaan |
| --- | --- | --- | --- | --- |
| **Uji 1 — Fungsional** | *Black-box testing* | Tujuan 1 & 2 | Lulus / Tidak Lulus | 6 butir × 3 ulangan = **18** |
| **Uji 2 — Keamanan** | *Controlled experiment* | Tujuan 3 | Tingkat deteksi (TPR), tingkat alarm palsu (FPR), waktu deteksi | 2 sistem × (4 × 30 + 30) = **300** |
| **Uji 3 — Kinerja** | *Dynamic analysis* | Tujuan 4 | Latensi (mean, SD, p95), *throughput*, beban tambahan PostgreSQL | (8 kondisi × 3) + (3 kondisi × 3) = **33 run (masing-masing 5 menit)** |

---

## 2. Uji 1 — Pengujian Fungsional (Butir F1–F6)

Setiap butir dijalankan **3 kali** dan dinyatakan **LULUS** hanya apabila seluruh ulangan sesuai kriteria.

| Kode | Langkah Pengujian | Kriteria Lulus yang Diharapkan |
| --- | --- | --- |
| **F1** | Jalankan `simulasi_pgaudit.sql`, `GRANT`/`REVOKE`, `ALTER SYSTEM`, `SET`, serta perintah `SELECT`. | Kelas `WRITE`, `DDL`, `ROLE`, dan `MISC_SET` tercatat di log; perintah `SELECT` **tidak** tercatat. |
| **F2** | Bandingkan jumlah baris `AUDIT:` pada `csvlog` terhadap keluaran agen `pgaudit_dedicated.csv`; hitung sidik jari dua kali pada berkas yang sama. | Jumlah baris sama persis; hasil perhitungan sidik jari selalu identik (deterministik). |
| **F3** | Agen mengirim kelompok baris ke Fabric via `SimpanLog`, lalu baca data dari peer `OrgDB` dan peer `OrgAuditor`. | Data terbaca identik dari kedua peer (`Org1MSP` dan `Org2MSP`). |
| **F4** | Uji 4 aksi ilegal: (a) kirim transaksi tanpa identitas terdaftar, (b) panggil `SimpanLog` dengan identitas auditor (`Org2MSP`), (c) panggil `CatatHasilAudit` dengan identitas agen (`Org1MSP`), (d) kirim ulang `Nomor_Urut` yang sudah tercatat. | **Keempatnya ditolak** oleh Fabric/chaincode. |
| **F5** | Auditor memeriksa salinan log normal (tanpa manipulasi) melalui Dasbor Auditor dan menekan *Catat hasil ke Fabric*. | Status `VALID`; identitas auditor (dari sertifikat X.509) dan waktu pemeriksaan tercatat di Fabric dan tampil di halaman Riwayat Audit. |
| **F6** | Diamkan basis data tanpa transaksi selama 30 detik. | *Heartbeat* tercatat setiap $T = 5$ detik beserta status `pgAudit`, dan dapat dibaca dengan `BacaHeartbeat`. |

---

## 3. Uji 2 — Pengujian Keamanan (300 Percobaan)

Dijalankan secara otomatis oleh `jalankan_uji_keamanan.py` terhadap dua sistem:
1. **Sistem Usulan** (Hyperledger Fabric + rantai SHA-256 + *heartbeat*)
2. **Sistem Pembanding** (Pengamanan lokal: rantai SHA-256 sama + tanda tangan ECDSA P-256 dengan kunci di server, tanpa *heartbeat*)

### Alur 5 Langkah Setiap Percobaan
1. Reset lingkungan ke kondisi awal yang bersih dan jalankan beban normal sekitar **60 detik**.
2. Tunggu hingga kelompok baris sasaran terkonfirmasi tercatat di Fabric (atau tertandatangani pada sistem lokal).
3. Catat stempel waktu manipulasi $T_{\text{manipulasi}}$ (ketelitian milidetik), lalu jalankan skrip serangan (menggunakan parser CSV Python untuk menangani SQL *multiline*). Pada sistem pembanding, skrip penyerang **selalu menghitung ulang seluruh rantai sidik jari dan menandatangani ulang dengan kunci privat lokal**.
4. Jalankan pemeriksaan auditor (`verifikasi()` + Cek 4) segera setelah serangan *(khusus S4, tunggu $2 \times T = 10$ detik sebelum pemeriksaan)*.
5. Catat status (`VALID`/`TAMPERED`), cek yang gagal, waktu alarm $T_{\text{alarm}}$, lalu klasifikasikan hasil ke `TP`, `FN`, `FP`, atau `TN`.

### Matriks Skenario Serangan (150 Percobaan per Sistem)

| Kode | Skenario Manipulasi oleh DBA | Jumlah | Ekspektasi Sistem Lokal | Ekspektasi Sistem Usulan | Cek Pemicu |
| --- | --- | --- | --- | --- | --- |
| **S1** | Mengubah isi baris (nilai transaksi pada satu baris SQL) | 30 | Lolos (`FN`) — dihitung & ditandatangani ulang | Terdeteksi (`TP`) | Cek 1 |
| **S2** | Menukar urutan dua baris berurutan | 30 | Lolos (`FN`) — dihitung & ditandatangani ulang | Terdeteksi (`TP`) | Cek 3, Cek 1 |
| **S3** | Menghapus baris terakhir yang telah tercatat (*truncation*) | 30 | Lolos (`FN`) — dihitung & ditandatangani ulang | Terdeteksi (`TP`) | Cek 2 |
| **S4** | Mematikan `pgAudit` via `ALTER SYSTEM SET pgaudit.log = 'none'` + `pg_reload_conf()` (15 kali) **dan** menghentikan layanan agen (15 kali) | 30 | Lolos (`FN`) — tidak ada *heartbeat* | Terdeteksi (`TP`) | Cek 4 |
| **Normal** | Log normal tanpa manipulasi apa pun | 30 | `VALID` (`TN`) | `VALID` (`TN`) | — |
| **Total** | | **150 / sistem** | | **300 total percobaan** | |

### Rumus Evaluasi Keamanan (Persamaan 5–7)

$$\text{Tingkat Deteksi (TPR)} = \frac{TP}{TP + FN} \times 100\% \quad (\text{ideal: } 100\%)$$

$$\text{Tingkat Alarm Palsu (FPR)} = \frac{FP}{FP + TN} \times 100\% \quad (\text{ideal: } 0\%)$$

$$\text{Waktu Deteksi} = T_{\text{alarm}} - T_{\text{manipulasi}}$$

---

## 4. Uji 3 — Pengujian Kinerja

Pengaturan blok Hyperledger Fabric (`BatchTimeout`, `MaxMessageCount`, `PreferredMaxBytes`) dibiarkan pada nilai bawaan dan **wajib dicatat** bersama seluruh versi perangkat lunak.

### 4.1 Bagian A: Latensi & *Throughput* (8 Kondisi × 3 Ulangan × 5 Menit)
- **Faktor 1 — Ukuran Kelompok ($N$)**: `1`, `10`, `50`, `100` baris ($N=1$ berarti kirim per baris tanpa pengelompokan).
- **Faktor 2 — Tingkat Beban Kerja**:
  - **Rendah (~10 TPS)**: `pgbench -c 8 -j 4 -T 300 -R 10 -f perintah_berprivilese.sql core_db`
  - **Tinggi (~100 TPS)**: `pgbench -c 8 -j 4 -T 300 -R 100 -f perintah_berprivilese.sql core_db`
- **Desain `perintah_berprivilese.sql`**: Setiap 1 transaksi `pgbench` tepat memuat **1 perintah** yang dicatat oleh `pgAudit` (mis. `UPDATE`/`INSERT`), sehingga laju transaksi = laju baris log.

### 4.2 Bagian B: Beban Tambahan / *Overhead* PostgreSQL (3 Kondisi × 3 Ulangan × 5 Menit)
- Jalankan `pgbench` **tanpa opsi `-R`** agar PostgreSQL bekerja pada kapasitas TPS maksimumnya.
- Jaringan Fabric **tetap menyala dalam keadaan idle** pada ketiga kondisi agar baseline pemakaian sumber daya Fabric seragam.
- **3 Kondisi Perbandingan**:
  1. `pgAudit` mati (tanpa agen)
  2. `pgAudit` hidup, tanpa agen
  3. `pgAudit` hidup, dengan agen ($N = 10$, $T = 5$ detik)
- *(Catatan: Latensi tidak dianalisis pada Bagian B karena laju baris log maksimum dapat melampaui kapasitas pencatatan Fabric).*

### Rumus Evaluasi Kinerja (Persamaan 8–10)

$$\text{Latensi} = T_{\text{tercatat}} - T_{\text{ditulis}}$$

$$\text{Throughput} = \frac{\text{Jumlah Baris Tercatat}}{\text{Durasi Uji (detik)}}$$

$$\text{Beban Tambahan (Overhead)} = \frac{\text{TPS}_{\text{tanpa agen}} - \text{TPS}_{\text{dengan agen}}}{\text{TPS}_{\text{tanpa agen}}} \times 100\%$$

*(Persamaan Beban Tambahan juga digunakan untuk menghitung beban `pgAudit` sendiri dengan membandingkan kondisi `pgAudit` mati vs `pgAudit` hidup tanpa agen).*

---

## 5. Rencana Format Penyajian Hasil (Bab IV Tesis)

Seluruh skrip pengujian harus mengekspor hasil mentah dalam format CSV/JSON agar dapat direproduksi dan diolah ke format penyajian berikut:
1. **Uji 1**: Tabel kelulusan butir `F1–F6` (3 ulangan per butir).
2. **Uji 2**:
   - Tabel komparatif per skenario (`S1`, `S2`, `S3`, `S4`, `Normal`) menampilkan jumlah kejadian eksplisit (mis. `30/30`), TPR, FPR, serta rata-rata & simpangan baku waktu deteksi untuk Sistem Lokal vs Sistem Usulan.
   - Diagram batang (*bar chart*) perbandingan Tingkat Deteksi kedua sistem per skenario.
3. **Uji 3**:
   - Grafik garis (*line chart*) **Latensi rata-rata dan persentil ke-95 (p95)** terhadap variasi $N$ (`1, 10, 50, 100`) untuk beban rendah dan tinggi, dilengkapi simpangan baku.
   - Tabel *throughput* (baris/detik) pada 8 kondisi.
   - Tabel Beban Tambahan (*overhead* %) membandingkan 3 kondisi (`pgAudit` mati, `pgAudit` hidup tanpa agen, `pgAudit` hidup dengan agen).
4. **Metadata Lingkungan**: Catatan versi persis PostgreSQL, pgAudit, Hyperledger Fabric, Node.js, Python, Docker, serta konfigurasi blok Fabric dan spesifikasi VM.
