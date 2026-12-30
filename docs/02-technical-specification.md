# 02 — Spesifikasi Teknis & Desain Komponen

Dokumen ini menjadi acuan teknis implementasi seluruh komponen prototipe: PostgreSQL & pgAudit, skema berkas log, mekanisme kriptografi (sistem usulan & pembanding), chaincode `auditlog`, agen pengirim log, algoritma verifikasi auditor, serta Dasbor Auditor.

---

## 1. Konfigurasi PostgreSQL 18 & pgAudit 18

### Parameter `postgresql.conf`
```ini
# Aktifkan ekstensi pgAudit saat startup
shared_preload_libraries = 'pgaudit'

# Logging ke format CSV (wajib logging_collector = on)
logging_collector = on
log_destination = 'csvlog'
log_directory = 'log'
log_filename = 'postgresql-%Y-%m-%d.log'
log_rotation_age = 1d

# Konfigurasi pgAudit (Session Audit Logging)
pgaudit.log = 'write, ddl, role, misc_set'
pgaudit.log_statement_once = off
```

### Cakupan Kelas pgAudit
| Kelas | Perintah SQL yang Dicatat | Status |
| --- | --- | --- |
| `WRITE` | `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `COPY` ke relasi | **Aktif** |
| `DDL` | Semua DDL di luar kelas `ROLE`, termasuk `ALTER SYSTEM` | **Aktif** |
| `ROLE` | `GRANT`, `REVOKE`, `CREATE/ALTER/DROP ROLE` | **Aktif** |
| `MISC_SET` | Perintah `SET` lain-lain, misal `SET ROLE`, `SET pgaudit.log` | **Aktif** |
| `READ` | `SELECT`, `COPY` dari relasi/kueri | Tidak aktif |
| `FUNCTION` | Pemanggilan fungsi dan blok `DO` | Tidak aktif |
| `MISC` | `DISCARD`, `FETCH`, `CHECKPOINT`, `VACUUM` | Tidak aktif |

---

## 2. Format Data Log (`csvlog` → `pgaudit_dedicated.csv`)

### Sumber: `csvlog` PostgreSQL (26 Kolom)
Kolom penting dari 26 kolom standar `csvlog` PostgreSQL 18:
- Kolom 1: `log_time` (timestamp ketelitian milidetik)
- Kolom 2: `user_name`
- Kolom 3: `database_name`
- Kolom 6: `session_id` (waktu mulai proses + PID dalam heksadesimal, escape `%c`)
- Kolom 7: `session_line_num` (nomor baris urut per sesi mulai dari 1, escape `%l`)
- Kolom 5: `connection_from` (alamat klien)
- Kolom 14: `message` (baris pgAudit diawali prefix `AUDIT: `)
- Kolom 23: `application_name`

Isi kolom `message` untuk entri pgAudit berformat CSV 9 bagian setelah prefix `AUDIT: `:
`AUDIT_TYPE, STATEMENT_ID, SUBSTATEMENT_ID, CLASS, COMMAND, OBJECT_TYPE, OBJECT_NAME, STATEMENT, PARAMETER`

### Keluaran Agen: `pgaudit_dedicated.csv` (16 Kolom + 2 Kolom Sidik Jari)
Skrip `pgaudit_to_csv.py` mengekstrak hanya baris dengan `message` berawalan `AUDIT:`, menangani rotasi harian dan perintah SQL *multiline*, lalu menulis **16 kolom**:

| No | Nama Kolom | Sumber | Dikirim ke Fabric? |
| --- | --- | --- | --- |
| 1 | `Log_Time` | `csvlog[0]` | Ya (metadata) |
| 2 | `User_Name` | `csvlog[1]` | Ya (metadata) |
| 3 | `Database_Name` | `csvlog[2]` | Tidak (*off-chain*) |
| 4 | `Session_ID` | `csvlog[5]` | Ya (metadata) |
| 5 | `Session_Line_Num` | `csvlog[6]` | Ya (metadata) |
| 6 | `Client_Address` | `csvlog[4]` (`connection_from`) | Tidak (*off-chain*) |
| 7 | `Application_Name` | `csvlog[22]` | Tidak (*off-chain*) |
| 8 | `Audit_Type` | `AUDIT[0]` (mis. `SESSION`) | Tidak (*off-chain*) |
| 9 | `Statement_ID` | `AUDIT[1]` | Tidak (*off-chain*) |
| 10 | `Substatement_ID` | `AUDIT[2]` | Tidak (*off-chain*) |
| 11 | `Class` | `AUDIT[3]` (`WRITE`/`DDL`/`ROLE`/`MISC_SET`) | Tidak (*off-chain*) |
| 12 | `Command` | `AUDIT[4]` (mis. `INSERT`, `CREATE TABLE`) | Ya (metadata) |
| 13 | `Object_Type` | `AUDIT[5]` | Tidak (*off-chain*) |
| 14 | `Object_Name` | `AUDIT[6]` | Tidak (*off-chain*) |
| 15 | `Statement` | `AUDIT[7]` (teks SQL lengkap) | **Tidak** (*off-chain*, masuk input hash) |
| 16 | `Parameter` | `AUDIT[8]` | **Tidak** (*off-chain*) |

Skrip `buat_sidik_jari.py` (atau tahap pemrosesan sidik jari di agen) menambahkan **2 kolom** pada setiap baris:
- `Nomor_Urut`: Nomor urut global monotonically increasing (`1, 2, 3, ...`) untuk seluruh berkas.
- `Sidik_Jari`: Nilai hex SHA-256 sepanjang 64 karakter (huruf kecil).

---

## 3. Spesifikasi Kriptografi

### 3.1 Rumus Sidik Jari Berantai SHA-256 (Persamaan 2 & 3)

$$H_i = \text{SHA256}(D_i \parallel H_{i-1}), \quad H_0 = \underbrace{000\dots0}_{64 \text{ karakter '0'}}$$

$$D_i = \text{Nomor\_Urut} \parallel \text{Session\_ID} \parallel \text{Session\_Line\_Num} \parallel \text{Log\_Time} \parallel \text{User\_Name} \parallel \text{Command} \parallel \text{Statement}$$

**Konvensi Implementasi Deterministik** (harus identik di agen, `buat_sidik_jari.py`, sistem pembanding, dan `verifikasi()`):
- **Pemisah (*delimiter*)**: Karakter ASCII Unit Separator `0x1F` (`\x1f`).
- **Payload persis yang di-hash** (UTF-8):
  ```python
  SEP = "\x1f"
  H0 = "0" * 64
  payload = SEP.join([
      str(nomor_urut),
      session_id,
      str(session_line_num),
      log_time,
      user_name,
      command,
      statement,
      prev_hash,
  ]).encode("utf-8")
  sidik_jari = hashlib.sha256(payload).hexdigest()
  ```
- **Alasan Dua Tingkat Penomoran**:
  - `Nomor_Urut` global (`1, 2, 3, ...`) diberikan agen → penghapusan baris (termasuk baris terakhir) langsung tampak sebagai nomor urut yang hilang.
  - `Session_Line_Num` berasal dari PostgreSQL (dimulai dari 1 per `Session_ID`, boleh melompat karena pesan non-audit) → penukaran urutan baris dalam sesi tampak dari nilai `Session_Line_Num` yang tidak menaik (*not strictly increasing*).

### 3.2 Sistem Pembanding (Pengamanan Lokal — ECDSA P-256)
- Menggunakan rumus rantai sidik jari SHA-256 yang **persis sama** (Persamaan 2 & 3).
- Menandatangani rantai sidik jari dengan **ECDSA kurva P-256 (`SECP256R1`) + SHA-256** (NIST FIPS 186-5) menggunakan pustaka Python `cryptography`.
- Kunci privat (`local_private_key.pem`) disimpan di server basis data; verifikasi lokal menggunakan kunci publik pasangannya (`local_public_key.pem`).
- Tidak memiliki mekanisme *heartbeat*.
- Pada skenario serangan Uji 2, DBA selalu menghitung ulang seluruh rantai sidik jari dan menandatangani ulang menggunakan kunci privat yang ada di server.

---

## 4. Spesifikasi Chaincode `auditlog` (Node.js)

- **Nama Chaincode**: `auditlog`
- **Bahasa**: Node.js (`fabric-contract-api`)
- **Kebijakan Pengesahan**: `AND('Org1MSP.peer', 'Org2MSP.peer')`
- **Sifat Penyimpanan**: *Append-only* (menolak penulisan apabila kunci sudah ada di *world state*; tidak ada fungsi update/delete).

### Skema Kunci (*World State Keys*)
Gunakan *zero-padding* agar *range query* (`getStateByRange`) terurut secara leksikografis dengan akurat:
- **Entri Log**: `LOG_<12-digit zero-padded Nomor_Urut>`, contoh `LOG_000000000001`
- **Heartbeat**: `HB_<13-digit zero-padded epoch ms dari TxTimestamp>`, contoh `HB_1793691118000`
- **Hasil Audit**: `AUDIT_<13-digit zero-padded epoch ms dari TxTimestamp>_<txId>`

> **Penting (Determinisme Chaincode)**: Chaincode **dilarang** memakai `Date.now()` atau `new Date()`. Untuk stempel waktu kunci `SimpanHeartbeat` dan `CatatHasilAudit`, wajib gunakan `ctx.stub.getTxTimestamp()` (stempel waktu usulan transaksi dari klien) agar `readset`/`writeset` identik di `Peer OrgDB` dan `Peer OrgAuditor`.

### Daftar 6 Fungsi Chaincode

| # | Nama Fungsi | MSP Diizinkan | Input | Perilaku & Output |
| --- | --- | --- | --- | --- |
| 1 | `SimpanLog` | `Org1MSP` saja | JSON array berisi kelompok $1 \dots N$ entri: `[{nomorUrut, sessionId, sessionLineNum, logTime, userName, command, sidikJari}]` | Validasi MSP == `Org1MSP`. Untuk tiap entri, cek `getState(key)`: jika sudah ada, **tolak seluruh transaksi** (*append-only*). Simpan JSON entri dengan `putState`. Kembalikan ringkasan jumlah tersimpan & `txId`. |
| 2 | `SimpanHeartbeat` | `Org1MSP` saja | `statusPgAudit` (string, mis. `'write, ddl, role, misc_set'` atau `'none'`), `isActive` (boolean), `agentBatchN` (int), `agentIntervalT` (int) | Validasi MSP == `Org1MSP`. Ambil timestamp deterministik dari `ctx.stub.getTxTimestamp()`. Key = `HB_<epochMs>`. Cek *append-only*. Simpan catatan *heartbeat*. |
| 3 | `BacaLog` | `Org1MSP`, `Org2MSP` | `startSeq` (int), `endSeq` (int) *(opsional: filter rentang waktu)* | Membaca rentang kunci `LOG_<start>` hingga `LOG_<end>` (inklusif) via `getStateByRange` dan mengembalikan array JSON terurut. |
| 4 | `BacaHeartbeat` | `Org1MSP`, `Org2MSP` | `startTimeMs` (string/int), `endTimeMs` (string/int) | Membaca rentang kunci `HB_<start>` hingga `HB_<end>` via `getStateByRange` dan mengembalikan array JSON *heartbeat* terurut. |
| 5 | `CatatHasilAudit` | `Org2MSP` saja | `startSeq`, `endSeq`, `status` (`VALID`/`TAMPERED`), `cek1`, `cek2`, `cek3`, `cek4`, `detailGagal` (JSON array) | Validasi MSP == `Org2MSP`. Ekstrak identitas auditor secara otomatis dari sertifikat X.509 (`ctx.clientIdentity.getID()` + Common Name + MSP ID) dan timestamp dari `ctx.stub.getTxTimestamp()`. Simpan *append-only*. |
| 6 | `BacaHasilAudit` | `Org1MSP`, `Org2MSP` | *(opsional: filter `status`, `startTimeMs`, `endTimeMs`)* | Membaca seluruh catatan `AUDIT_*` via `getStateByRange` dan mengembalikan riwayat pemeriksaan lengkap dengan identitas auditor & waktunya. |

### Pemeriksaan Akses di Chaincode (Ringkasan)
```js
function assertCallerMSP(ctx, expectedMsp) {
    const mspId = ctx.clientIdentity.getMSPID();
    if (mspId !== expectedMsp) {
        throw new Error(`Akses ditolak: fungsi ini hanya dapat dipanggil oleh ${expectedMsp}, bukan ${mspId}`);
    }
}
```

---

## 5. Desain Agen Pengirim Log

Agen berjalan di server basis data sebagai layanan `systemd` dan terdiri atas 3 bagian terkoordinasi:

1. **Pembaca & Parser (`pgaudit_to_csv.py`)**:
   - Memantau berkas `csvlog` aktif secara berkelanjutan (*tailing* dengan pelacakan inode & offset).
   - Menangani rotasi berkas log harian secara otomatis tanpa kehilangan atau menggandakan baris.
   - Menggunakan parser CSV Python yang mendukung nilai field *multiline* (perintah SQL multi-baris).
   - Memfilter hanya baris yang kolom `message`-nya diawali `AUDIT: `.
   - Menulis 16 kolom terstruktur ke `pgaudit_dedicated.csv`.
2. **Penghitung Sidik Jari (`buat_sidik_jari.py`)**:
   - Mempertahankan status `Nomor_Urut` terakhir dan `Sidik_Jari` terakhir (`prev_hash`, diawali `H0`) secara persisten.
   - Menghitung `Sidik_Jari` setiap baris sesuai Persamaan 2 & 3 dan menuliskannya bersama `Nomor_Urut`.
3. **Pengirim Fabric (`agent/sender/` — Node.js + Fabric Gateway API)**:
   - Terhubung menggunakan sertifikat klien agen dari `Org1MSP`.
   - **Pengelompokan (*Batching*)**: Mengakumulasi sidik jari + metadata ke dalam buffer dan memanggil `SimpanLog` apabila:
     - Jumlah baris dalam buffer mencapai **$N$ baris** (bawaan $N = 10$), **ATAU**
     - Waktu sejak baris pertama di buffer mencapai **$T$ detik** (bawaan $T = 5$ detik), mana saja yang tercapai lebih dulu.
   - **Heartbeat Berkala**: Setiap **$T$ detik** (bawaan $T = 5$ detik), agen membaca parameter aktif `SHOW pgaudit.log;` dari PostgreSQL (atau memeriksa status koneksi/konfigurasi) lalu memanggil `SimpanHeartbeat`.
   - **Pencatatan Metrik Latensi**: Untuk Uji 3, agen mencatat $T_{\text{ditulis}}$ (dari `Log_Time` csvlog) dan $T_{\text{tercatat}}$ (saat konfirmasi commit blok diterima dari Fabric Gateway).

---

## 6. Algoritma Verifikasi Auditor (`verifikasi()` & Cek 1–4)

Status pemeriksaan ditentukan oleh **Persamaan 4**:

$$\text{Status} = \text{Cek 1} \land \text{Cek 2} \land \text{Cek 3} \land \text{Cek 4}$$

- Status = **`VALID`** jika dan hanya jika keempat cek lolos.
- Status = **`TAMPERED`** jika minimal satu cek gagal.

| Cek | Aturan Pemeriksaan | Kondisi Gagal | Manipulasi Tertangkap |
| --- | --- | --- | --- |
| **Cek 1 — Isi** | Ambil sidik jari acuan dari Fabric (`BacaLog`) untuk rentang nomor urut. Hitung ulang rantai SHA-256 baris demi baris dari salinan berkas log (dimulai dari $H_0$ atau $H_{\text{start}-1}$ dari Fabric). Bandingkan `sidik_jari_hitung == sidik_jari_fabric`. | Ada minimal 1 baris yang sidik jari hitung ulangnya berbeda dari catatan Fabric. | S1 (Isi diubah), S2 (Urutan ditukar) |
| **Cek 2 — Kelengkapan** | Bandingkan himpunan `Nomor_Urut` yang tercatat di Fabric pada rentang audit terhadap himpunan `Nomor_Urut` pada salinan berkas log. | Ada minimal 1 `Nomor_Urut` di Fabric yang tidak ditemukan di berkas log. | S3 (Baris dihapus / *truncation*) |
| **Cek 3 — Urutan** | Periksa pada salinan berkas log: (a) `Nomor_Urut` selalu naik secara ketat (`seq[k] > seq[k-1]`), dan (b) untuk setiap `Session_ID`, `Session_Line_Num` selalu naik secara ketat (`line[k] > line_prev[session_id]`). *(Catatan: boleh melompat karena pesan non-audit, namun tidak boleh turun atau sama).* | `Nomor_Urut` tidak naik atau `Session_Line_Num` dalam satu sesi tidak naik. | S2 (Urutan ditukar) |
| **Cek 4 — pgAudit Aktif** | Baca data *heartbeat* dari Fabric (`BacaHeartbeat`) pada rentang waktu audit. Periksa: (a) tidak ada jeda antar-*heartbeat* (dan jeda dari *heartbeat* terakhir ke waktu pemeriksaan) yang melebihi **$2 \times T$ detik** (bawaan 10 detik), dan (b) semua *heartbeat* melaporkan konfigurasi `pgaudit.log` sesuai acuan (`write, ddl, role, misc_set`, dinormalisasi urutan/spasi). | Terdapat jeda $> 2 \times T$ detik **atau** status `pgaudit.log` tidak sesuai acuan. | S4 (pgAudit dimatikan atau agen dihentikan) |

---

## 7. Spesifikasi Dasbor Auditor (Web — Node.js)

Dasbor berjalan di lingkungan `OrgAuditor` dan terhubung langsung ke **Peer `OrgAuditor` (`Org2MSP`)** melalui Fabric Gateway client API menggunakan identitas auditor (mis. `auditor01 · OrgAuditor (Org2MSP)`).

### Halaman 1: Ringkasan Pencatatan
- **4 Kartu Status**:
  1. Status `pgAudit` (`AKTIF` / `NONAKTIF` + nilai konfigurasi)
  2. *Heartbeat* terakhir (selisih detik + batas jeda $2 \times T$)
  3. Total baris tercatat di Fabric + rentang nomor urut (`1–...`)
  4. Status agen pengirim (`BERJALAN` / `TERHENTI` + info $N$ & $T$)
- **Visualisasi Deretan *Heartbeat* 5 Menit Terakhir**: Garis waktu tiap *heartbeat* beserta penanda apabila ada jeda $> 2 \times T$ detik.
- **Tabel Kelompok Baris Terbaru di Fabric**: Rentang nomor urut, jumlah baris, waktu tercatat, dan ID transaksi Fabric.

### Halaman 2: Pemeriksaan Log
- **Input**: Unggah/pilih salinan berkas log (`pgaudit_dedicated.csv`) + input rentang nomor urut (`startSeq` – `endSeq`) + tombol **Periksa**.
- **Hasil Pemeriksaan**:
  - Badge status besar: `VALID` atau `TAMPERED` beserta timestamp pemeriksaan.
  - Daftar hasil Cek 1 sampai Cek 4 (ikon lolos/gagal + ringkasan keterangan).
  - Tabel rincian baris yang tidak lolos: `Nomor urut`, `ID sesi`, `Nomor baris sesi`, `Cek`, `Keterangan`.
- **Aksi Pencatatan**: Tombol **Catat hasil ke Fabric** yang memanggil chaincode `CatatHasilAudit` (identitas auditor otomatis diambil dari sertifikat X.509).

### Halaman 3: Riwayat Hasil Audit
- **Filter**: Dropdown Status (`Semua`, `VALID`, `TAMPERED`) + rentang tanggal + tombol **Tampilkan**.
- **Tabel Riwayat** (dari `BacaHasilAudit`): `Waktu pemeriksaan`, `Auditor (dari sertifikat)`, `Rentang`, `Status`, `Keterangan`.
- **Aturan UI**: Bersifat *read-only* / *append-only* — **tidak ada** tombol ubah maupun hapus.
