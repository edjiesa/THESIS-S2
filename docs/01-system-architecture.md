# 01 — Arsitektur Sistem & Model Ancaman

Dokumen ini menjelaskan rancangan arsitektur kerangka kerja, topologi jaringan Hyperledger Fabric, pemisahan data *off-chain* dan *on-chain*, pembagian peran dan hak akses (RBAC), model ancaman pengguna berprivilese, serta lima batas rancangan berdasarkan Bab I–III proposal tesis.

---

## 1. Gambaran Arsitektur Tiga Wilayah

Sistem dibagi menjadi **tiga wilayah terpisah** agar acuan kebenaran (*trust anchor*) dan proses pemeriksaan berada di luar kendali DBA:

1. **Wilayah 1 — Server Basis Data (Wilayah DBA)**: Menjalankan PostgreSQL 18 dengan ekstensi pgAudit 18, menyimpan berkas log `csvlog` dan `pgaudit_dedicated.csv` (*off-chain*), serta menjalankan layanan agen pengirim log.
2. **Wilayah 2 — Jaringan Hyperledger Fabric**: Jaringan blockchain berizin dengan dua organisasi (`OrgDB` / `Org1MSP` dan `OrgAuditor` / `Org2MSP`), satu layanan pengurut (*orderer*) Raft, satu kanal bersama, serta chaincode `auditlog` dengan kebijakan pengesahan `AND(OrgDB, OrgAuditor)`.
3. **Wilayah 3 — Auditor Internal (`OrgAuditor`)**: Lingkungan terpisah tempat auditor menjalankan Dasbor Auditor yang terhubung langsung ke *peer* `OrgAuditor` menggunakan identitas sertifikat auditor.

```mermaid
flowchart LR
    subgraph W1["Wilayah 1: Server Basis Data (Wilayah DBA)"]
        DBA["DBA (superuser & root)\nTanpa identitas Fabric"]
        PG["PostgreSQL 18 + pgAudit 18"]
        LOG["Berkas Log pgAudit (Off-Chain)\ncsvlog & pgaudit_dedicated.csv"]
        AGENT["Agen Pengirim Log (Klien Org1MSP)\nRantai SHA-256, Batch N / T detik, Heartbeat"]

        DBA -. "dapat mengubah berkas" .-> LOG
        DBA -. "dapat menonaktifkan/menghentikan" .-> PG
        PG -- "csvlog" --> LOG
        LOG -- "baca baris AUDIT:" --> AGENT
    end

    subgraph W2["Wilayah 2: Jaringan Hyperledger Fabric 2.5"]
        direction TB
        EP["Kebijakan Pengesahan:\nAND(Org1MSP, Org2MSP)"]
        P1["Peer OrgDB\n(Org1MSP)"]
        P2["Peer OrgAuditor\n(Org2MSP)"]
        ORD["Orderer (Raft)"]
        CC["Chaincode: auditlog\nSimpanLog | SimpanHeartbeat\nBacaLog | BacaHeartbeat\nCatatHasilAudit | BacaHasilAudit"]
        LEDGER[("Buku Besar (On-Chain)\nSidik jari, metadata, heartbeat,\nhasil audit & identitas auditor")]

        P1 --- ORD
        P2 --- ORD
        ORD --> CC
        CC --> LEDGER
    end

    subgraph W3["Wilayah 3: Auditor Internal (OrgAuditor)"]
        COPY["Salinan Berkas Log\n(diserahkan saat audit)"]
        DASH["Dasbor Auditor (Klien Org2MSP)\nverifikasi(): Cek 1–4"]
        RES["Status: VALID / TAMPERED"]

        COPY --> DASH
        DASH --> RES
    end

    AGENT -- "SimpanLog & SimpanHeartbeat" --> CC
    CC -- "BacaLog, BacaHeartbeat, BacaHasilAudit" --> DASH
    DASH -- "CatatHasilAudit" --> CC
```

---

## 2. Alur Transaksi Hyperledger Fabric (*Execute–Order–Validate*)

Setiap pengiriman batch sidik jari (`SimpanLog`), sinyal `SimpanHeartbeat`, maupun pencatatan hasil audit (`CatatHasilAudit`) mengikuti siklus 3 tahap Hyperledger Fabric:

```mermaid
sequenceDiagram
    participant Klien as Klien (Agen Org1MSP / Dasbor Org2MSP)
    participant P1 as Peer OrgDB (Org1MSP)
    participant P2 as Peer OrgAuditor (Org2MSP)
    participant Ord as Orderer (Raft)

    Note over Klien,P2: Tahap 1: Execute (Endorsement)
    Klien->>P1: 1. Usulan transaksi bertanda sertifikat X.509
    Klien->>P2: 1. Usulan transaksi bertanda sertifikat X.509
    Note over P1,P2: Cek hak kanal -> Cek MSP pemanggil -> Cek append-only (kunci belum ada)
    P1-->>Klien: 2. Pengesahan (endorsement + readset/writeset)
    P2-->>Klien: 2. Pengesahan (endorsement + readset/writeset)

    Note over Klien,Ord: Tahap 2: Order
    Klien->>Ord: 3. Kirim transaksi + 2 pengesahan (memenuhi AND(OrgDB, OrgAuditor))
    Ord->>Ord: Urutkan transaksi & susun ke dalam blok

    Note over Ord,P2: Tahap 3: Validate & Commit
    Ord->>P1: 4. Distribusikan blok baru
    Ord->>P2: 4. Distribusikan blok baru
    P1->>P1: Validasi kebijakan pengesahan & versi readset -> Commit buku besar
    P2->>P2: Validasi kebijakan pengesahan & versi readset -> Commit buku besar
```

**Implikasi Keamanan Kebijakan `AND(OrgDB, OrgAuditor)`**:
- Tidak ada transaksi pencatatan log, *heartbeat*, maupun hasil audit yang dapat masuk ke buku besar tanpa dijalankan dan disetujui oleh *peer* `OrgAuditor` sekaligus `OrgDB`.
- Kedua *peer* memvalidasi aturan *append-only* dan hak MSP sebelum menandatangani *endorsement*.

---

## 3. Pemisahan Data *Off-Chain* vs *On-Chain*

Untuk menjaga kerahasiaan data sensitif sekaligus efisiensi penyimpanan buku besar, data dipisahkan sebagai berikut:

| Penyimpanan | Lokasi | Data yang Disimpan | Tujuan |
| --- | --- | --- | --- |
| **Off-Chain** | Server Basis Data | Berkas log pgAudit lengkap: waktu, pengguna, nama DB, ID sesi, nomor baris sesi, alamat klien, nama aplikasi, kelas, perintah, objek, **teks SQL lengkap**, **parameter**, `Nomor_Urut`, dan `Sidik_Jari`. | Menjaga kerahasiaan isi perintah SQL/data sensitif & menghindari replikasi log masif di blockchain. |
| **On-Chain** | Buku Besar Hyperledger Fabric | **Log**: `Sidik_Jari` (SHA-256), `Nomor_Urut`, `Session_ID`, `Session_Line_Num`, `Log_Time`, `User_Name`, `Command`.<br>**Heartbeat**: `Timestamp`, status `pgAudit`, nilai konfigurasi `pgaudit.log`.<br>**Hasil Audit**: ID pemeriksaan, rentang nomor urut, status (`VALID`/`TAMPERED`), rincian cek, waktu, dan identitas X.509 auditor. | Menjadi acuan kebenaran yang tidak dapat diubah (*immutable*) dan terverifikasi lintas organisasi (*non-repudiation*). |

---

## 4. Pembagian Peran dan Hak Akses (RBAC)

Pembatasan akses ditegakkan pada dua lapisan: **otorisasi kanal Fabric** dan **pemeriksaan identitas pemanggil di dalam chaincode** (menggunakan MSP ID dan sertifikat X.509 dari Fabric CA).

| Peran | Identitas di Fabric | Hak di Server Basis Data | Hak di Jaringan Fabric |
| --- | --- | --- | --- |
| **DBA** | Tidak ada | Akses penuh (`superuser` PostgreSQL & `root` OS) | Tidak dapat menulis, mengubah, atau menghapus catatan apa pun di Fabric |
| **Agen Pengirim Log** | Identitas klien `OrgDB` (`Org1MSP`, non-admin) | Membaca berkas `csvlog` sebagai layanan `systemd` | Hanya boleh memanggil `SimpanLog` dan `SimpanHeartbeat` (*append-only*) |
| **Auditor Internal** | Identitas klien `OrgAuditor` (`Org2MSP`, non-admin; mis. `auditor01`, `auditor02`) | Menerima salinan berkas log saat proses audit | `BacaLog`, `BacaHeartbeat`, `CatatHasilAudit` (*append-only*), dan `BacaHasilAudit` |
| **Pengelola Jaringan** | Admin organisasi (`Org1`, `Org2`), *orderer*, dan Fabric CA | Tidak ada | Mengelola kanal, menerbitkan sertifikat X.509, dan memasang chaincode |

> **Aturan Kunci Keamanan**: Identitas admin organisasi hanya dipakai saat instalasi/pemasangan chaincode dan **tidak boleh disimpan di server basis data**.

---

## 5. Model Ancaman & Kebutuhan Sistem

### Model Ancaman
- **Aktor Penyerang**: DBA yang memiliki hak penuh atas server basis data (`superuser` PostgreSQL dan `root` sistem operasi) serta memahami sepenuhnya mekanisme pencatatan dan kriptografi sistem.
- **Kapabilitas Penyerang**:
  1. Mengubah isi baris log (*modification* — S1).
  2. Menukar urutan antarbaris log (*reordering* — S2).
  3. Menghapus baris log termasuk baris terakhir (*deletion / truncation* — S3).
  4. Menonaktifkan pencatatan `pgAudit` atau menghentikan layanan agen (*disabling/interruption* — S4).
  5. **Selalu menghitung ulang rantai sidik jari SHA-256 dan menandatangani ulang log** dengan kunci privat lokal (pada sistem pembanding) agar tampak konsisten.
- **Asumsi Kepercayaan**:
  - DBA tidak bekerja sama (berkolusi) dengan `OrgAuditor`.
  - DBA tidak menguasai kredensial admin MSP maupun Fabric CA.
  - Serangan perangkat keras dan *Byzantine fault* pada simpul Fabric berada di luar cakupan.

### Tiga Kebutuhan Utama Sistem
1. **Deteksi 4 Bentuk Manipulasi**: Mendeteksi perubahan isi (S1), penukaran urutan (S2), penghapusan baris (S3), dan penonaktifan `pgAudit`/agen (S4) — *dibuktikan melalui Uji 2 (Keamanan)*.
2. **Pemisahan Wewenang (*Separation of Duties*)**: Tidak ada satu pihak pun yang dapat menulis log sekaligus menilai/mencatat hasil audit — *dibuktikan melalui Uji 1 butir F4*.
3. **Nirsangkal Hasil Pemeriksaan (*Non-Repudiation*)**: Setiap hasil audit tersimpan permanen bersama identitas auditor yang diambil otomatis dari sertifikat X.509 — *dibuktikan melalui Uji 1 butir F5*.

---

## 6. Lima Batas Rancangan (*Design Limitations*)

Sesuai Subbab 3.3.2 proposal, kerangka kerja ini memiliki lima batasan inheren yang harus didokumentasikan secara transparan:

1. **Kunci Klien Agen di Server Basis Data**: Karena agen berjalan di server yang diakses `root`, DBA secara teoritis dapat mengambil kunci klien agen. DBA tetap **tidak dapat mengubah baris yang sudah tercatat di Fabric**, tetapi dapat mengirim baris dan *heartbeat* palsu setelah titik kompromi kunci (*fabrication* setelah kompromi).
2. **Jendela Kerentanan (*Exposure Window*)**: Baris yang sudah tertulis ke `csvlog` namun belum dikirim ke Fabric — maksimal $N$ baris atau $T$ detik terakhir — belum terlindungi dari penghapusan jika agen dihentikan pada jendela tersebut (penghentian agen tetap terdeteksi oleh Cek 4, namun isi baris yang belum terkirim tidak dapat dibuktikan).
3. **Cakupan Global Cek 4**: Cek 4 memantau konfigurasi `pgaudit.log` secara global. Penonaktifan lokal untuk satu sesi (`SET pgaudit.log = 'none'`) atau satu peran (`ALTER ROLE ... SET pgaudit.log`) tidak mengubah nilai global, tetapi perintah tersebut tetap tertangkap di log oleh kelas `MISC_SET` atau `ROLE`.
4. **Ketersediaan Isi Log (*Availability*)**: Jika DBA menghapus seluruh berkas log *off-chain*, manipulasi pasti terdeteksi oleh Cek 2 (Kelengkapan), namun isi perintah SQL lengkap tidak dapat dipulihkan tanpa mekanisme cadangan (*backup*) eksternal.
5. **Satu Simpul *Orderer* pada Lingkungan Uji**: Lingkungan laboratorium menggunakan 1 *orderer* Raft sehingga ketahanan terhadap kegagalan simpul pengurut (*crash fault tolerance* multi-orderer) tidak diuji dalam lingkup tesis ini.
