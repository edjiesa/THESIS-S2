#!/usr/bin/env python3
"""
pgaudit_to_csv.py — Agen Pembaca csvlog PostgreSQL 18 -> pgaudit_dedicated.csv (16 Kolom)

Fitur utama (sesuai Subbab 3.3.3 Proposal Tesis):
  1. Membaca berkas csvlog PostgreSQL 18 (26 kolom) pada direktori log aktif.
  2. Menyaring hanya baris dengan kolom `message` berawalan `AUDIT: `.
  3. Memecah 9 bagian entri pgAudit dengan parser CSV standar (aman terhadap
     koma, tanda kutip, dan perintah SQL multi-baris / multiline).
  4. Menulis 16 kolom terstruktur ke `pgaudit_dedicated.csv`, termasuk
     `Session_ID` dan `Session_Line_Num`.
  5. Menangani rotasi berkas log harian secara otomatis (menghabiskan sisa
     berkas lama sebelum beralih ke berkas baru) dan menyimpan offset byte
     secara atomik agar tahan restart.
  6. Mendukung mode sekali jalan (`--once`) maupun layanan berkelanjutan
     (`--follow`, untuk systemd), serta opsi penulisan sidik jari & antrean
     JSONL untuk pengirim Fabric di Fase 3.
"""

from __future__ import annotations

import argparse
import csv
import glob
import io
import json
import logging
import os
import signal
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Pastikan modul lokal hash_chain dapat diimpor baik saat dijalankan langsung maupun sebagai paket
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hash_chain import (  # noqa: E402
    DEDICATED_COLUMNS,
    FINGERPRINT_COLUMNS,
    H0,
    compute_fingerprint_from_row,
    extract_onchain_record,
)

# Indeks kolom pada PostgreSQL 18 csvlog (26 kolom, 0-indexed)
IDX_LOG_TIME = 0
IDX_USER_NAME = 1
IDX_DATABASE_NAME = 2
IDX_CONNECTION_FROM = 4
IDX_SESSION_ID = 5
IDX_SESSION_LINE_NUM = 6
IDX_MESSAGE = 13
IDX_APPLICATION_NAME = 22

AUDIT_PREFIX = "AUDIT: "

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("pgaudit_to_csv")

_STOP_REQUESTED = False


def _handle_signal(signum: int, _frame: object) -> None:
    global _STOP_REQUESTED
    logger.info("Menerima sinyal %s, menghentikan agen dengan aman...", signum)
    _STOP_REQUESTED = True


def parse_pgaudit_message(message: str) -> Optional[List[str]]:
    """
    Mem-parsing kolom `message` berawalan `AUDIT: ` menjadi 9 field pgAudit:
    [AUDIT_TYPE, STATEMENT_ID, SUBSTATEMENT_ID, CLASS, COMMAND,
     OBJECT_TYPE, OBJECT_NAME, STATEMENT, PARAMETER]
    """
    if not message.startswith(AUDIT_PREFIX):
        return None

    payload = message[len(AUDIT_PREFIX) :]
    reader = csv.reader(io.StringIO(payload))
    try:
        fields = next(reader)
    except StopIteration:
        return None

    # Normalisasi agar selalu tepat 9 kolom
    if len(fields) < 9:
        fields.extend([""] * (9 - len(fields)))
    elif len(fields) > 9:
        # Gabungkan sisa ke Parameter jika ada edge case tak terduga
        fields = fields[:8] + [",".join(fields[8:])]
    return fields


def parse_csvlog_row(raw_record: str) -> Optional[Dict[str, str]]:
    """
    Mengonversi satu record lengkap csvlog PostgreSQL (26 kolom) menjadi
    dict 16 kolom `pgaudit_dedicated.csv`. Mengembalikan None bila bukan entri AUDIT:.
    """
    reader = csv.reader(io.StringIO(raw_record))
    try:
        cols = next(reader)
    except (StopIteration, csv.Error) as exc:
        logger.warning("Gagal mem-parsing record csvlog: %s", exc)
        return None

    if len(cols) <= IDX_APPLICATION_NAME:
        return None

    audit_fields = parse_pgaudit_message(cols[IDX_MESSAGE])
    if audit_fields is None:
        return None

    return {
        "Log_Time": cols[IDX_LOG_TIME],
        "User_Name": cols[IDX_USER_NAME],
        "Database_Name": cols[IDX_DATABASE_NAME],
        "Session_ID": cols[IDX_SESSION_ID],
        "Session_Line_Num": cols[IDX_SESSION_LINE_NUM],
        "Client_Address": cols[IDX_CONNECTION_FROM],
        "Application_Name": cols[IDX_APPLICATION_NAME],
        "Audit_Type": audit_fields[0],
        "Statement_ID": audit_fields[1],
        "Substatement_ID": audit_fields[2],
        "Class": audit_fields[3],
        "Command": audit_fields[4],
        "Object_Type": audit_fields[5],
        "Object_Name": audit_fields[6],
        "Statement": audit_fields[7],
        "Parameter": audit_fields[8],
    }


def extract_complete_csv_records(data: bytes) -> Tuple[List[str], int]:
    """
    Mengekstrak hanya record CSV yang sudah utuh dari buffer byte mentah.
    Menangani perintah SQL multi-baris (newline di dalam tanda kutip ganda)
    dan penulisan parsial di akhir berkas.

    Mengembalikan:
      - records: daftar string record lengkap
      - consumed_bytes: jumlah byte yang sudah aman dikonsumsi (untuk update offset)
    """
    records: List[str] = []
    in_quotes = False
    rec_start = 0
    i = 0
    n = len(data)
    QUOTE = ord('"')
    LF = ord("\n")

    while i < n:
        b = data[i]
        if b == QUOTE:
            if in_quotes:
                if i + 1 < n and data[i + 1] == QUOTE:
                    # Tanda kutip ganda ter-escape ("") di dalam field
                    i += 2
                    continue
                # Jika berada di byte paling akhir buffer, tunda keputusan
                # karena byte berikutnya mungkin kutip kedua ("")
                if i + 1 == n:
                    break
                in_quotes = False
            else:
                in_quotes = True
        elif b == LF and not in_quotes:
            raw_bytes = data[rec_start : i + 1]
            records.append(raw_bytes.decode("utf-8", errors="replace"))
            rec_start = i + 1
        i += 1

    return records, rec_start


class AgentState:
    """Menyimpan state posisi baca berkas csvlog & rantai sidik jari secara atomik."""

    def __init__(self, state_path: Path) -> None:
        self.state_path = state_path
        self.current_file: str = ""
        self.current_inode: int = 0
        self.byte_offset: int = 0
        self.processed_files: List[str] = []
        self.last_seq: int = 0
        self.last_hash: str = H0
        self.load()

    def load(self) -> None:
        if not self.state_path.exists():
            return
        with self.state_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        self.current_file = data.get("current_file", "")
        self.current_inode = int(data.get("current_inode", 0))
        self.byte_offset = int(data.get("byte_offset", 0))
        self.processed_files = list(data.get("processed_files", []))
        self.last_seq = int(data.get("last_seq", 0))
        self.last_hash = str(data.get("last_hash", H0))

    def save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        payload = {
            "current_file": self.current_file,
            "current_inode": self.current_inode,
            "byte_offset": self.byte_offset,
            "processed_files": self.processed_files[-365:],
            "last_seq": self.last_seq,
            "last_hash": self.last_hash,
        }
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.state_path)


def ensure_csv_header(csv_path: Path, columns: List[str]) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    if not csv_path.exists() or csv_path.stat().st_size == 0:
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns, quoting=csv.QUOTE_MINIMAL)
            writer.writeheader()


def list_csvlog_files(log_dir: Path, pattern: str) -> List[Path]:
    matched = sorted(Path(p) for p in glob.glob(str(log_dir / pattern)))
    return [p for p in matched if p.is_file()]


def process_file_from_offset(
    csvlog_path: Path,
    offset: int,
    dedicated_out: Path,
    state: AgentState,
    fingerprint_out: Optional[Path] = None,
    fabric_queue_out: Optional[Path] = None,
) -> Tuple[int, int]:
    """
    Membaca record baru dari `csvlog_path` mulai `offset`, menulis ke
    `dedicated_out` (16 kolom), dan opsional menghitung sidik jari serta
    menulis antrean JSONL untuk pengirim Fabric.

    Mengembalikan (new_offset, jumlah_baris_audit_baru).
    """
    file_size = csvlog_path.stat().st_size
    if file_size < offset:
        # Berkas mengalami truncate/reset; mulai ulang dari awal
        logger.warning("Berkas %s mengecil (%d < %d), reset offset ke 0", csvlog_path, file_size, offset)
        offset = 0
    if file_size == offset:
        return offset, 0

    with csvlog_path.open("rb") as f:
        f.seek(offset)
        chunk = f.read()

    raw_records, consumed = extract_complete_csv_records(chunk)
    if consumed == 0:
        return offset, 0

    audit_rows: List[Dict[str, str]] = []
    for raw_rec in raw_records:
        parsed = parse_csvlog_row(raw_rec)
        if parsed is not None:
            audit_rows.append(parsed)

    if audit_rows:
        ensure_csv_header(dedicated_out, DEDICATED_COLUMNS)
        with dedicated_out.open("a", encoding="utf-8", newline="") as f_ded:
            writer_ded = csv.DictWriter(f_ded, fieldnames=DEDICATED_COLUMNS, quoting=csv.QUOTE_MINIMAL)
            writer_ded.writerows(audit_rows)
            f_ded.flush()
            os.fsync(f_ded.fileno())

        if fingerprint_out is not None or fabric_queue_out is not None:
            fp_rows: List[Dict[str, object]] = []
            for row in audit_rows:
                next_seq = state.last_seq + 1
                fp = compute_fingerprint_from_row(row, nomor_urut=next_seq, prev_hash=state.last_hash)
                fp_row: Dict[str, object] = dict(row)
                fp_row["Nomor_Urut"] = next_seq
                fp_row["Sidik_Jari"] = fp
                fp_rows.append(fp_row)
                state.last_seq = next_seq
                state.last_hash = fp

            if fingerprint_out is not None:
                ensure_csv_header(fingerprint_out, FINGERPRINT_COLUMNS)
                with fingerprint_out.open("a", encoding="utf-8", newline="") as f_fp:
                    writer_fp = csv.DictWriter(f_fp, fieldnames=FINGERPRINT_COLUMNS, quoting=csv.QUOTE_MINIMAL)
                    writer_fp.writerows(fp_rows)
                    f_fp.flush()
                    os.fsync(f_fp.fileno())

            if fabric_queue_out is not None:
                fabric_queue_out.parent.mkdir(parents=True, exist_ok=True)
                with fabric_queue_out.open("a", encoding="utf-8") as f_q:
                    for fp_row in fp_rows:
                        f_q.write(json.dumps(extract_onchain_record(fp_row), ensure_ascii=False) + "\n")
                    f_q.flush()
                    os.fsync(f_q.fileno())

    return offset + consumed, len(audit_rows)


def run_cycle(
    log_dir: Path,
    pattern: str,
    dedicated_out: Path,
    state: AgentState,
    fingerprint_out: Optional[Path] = None,
    fabric_queue_out: Optional[Path] = None,
) -> int:
    """Menjalankan satu siklus pembacaan seluruh berkas csvlog baru & penanganan rotasi."""
    files = list_csvlog_files(log_dir, pattern)
    if not files:
        return 0

    total_new = 0

    # 1. Jika sedang melacak berkas sebelumnya, selesaikan dulu sisa isinya
    if state.current_file:
        cur_path = Path(state.current_file)
        if cur_path.exists():
            cur_inode = cur_path.stat().st_ino
            if cur_inode != state.current_inode:
                logger.info("Rotasi inode terdeteksi pada %s, reset offset ke 0", cur_path)
                state.current_inode = cur_inode
                state.byte_offset = 0
            new_off, count = process_file_from_offset(
                cur_path, state.byte_offset, dedicated_out, state, fingerprint_out, fabric_queue_out
            )
            if new_off != state.byte_offset:
                state.byte_offset = new_off
                state.save()
                total_new += count

    # 2. Cek apakah ada berkas lebih baru (rotasi harian) yang belum diproses
    for fpath in files:
        fpath_str = str(fpath)
        if fpath_str == state.current_file or fpath_str in state.processed_files:
            continue

        # Berkas sebelumnya sudah selesai dibaca sampai EOF; tandai selesai sebelum pindah
        if state.current_file and state.current_file not in state.processed_files:
            state.processed_files.append(state.current_file)

        logger.info("Memproses berkas csvlog: %s", fpath.name)
        state.current_file = fpath_str
        state.current_inode = fpath.stat().st_ino
        state.byte_offset = 0
        new_off, count = process_file_from_offset(
            fpath, 0, dedicated_out, state, fingerprint_out, fabric_queue_out
        )
        state.byte_offset = new_off
        state.save()
        total_new += count

    return total_new


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Agen pembaca csvlog PostgreSQL 18 -> pgaudit_dedicated.csv (16 kolom)"
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=Path("/var/lib/postgresql/18/main/log"),
        help="Direktori berkas csvlog PostgreSQL (default: /var/lib/postgresql/18/main/log)",
    )
    parser.add_argument(
        "--pattern",
        default="postgresql-*.csv",
        help="Pola nama berkas csvlog (default: postgresql-*.csv)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("/var/lib/pgaudit-agent/pgaudit_dedicated.csv"),
        help="Path keluaran pgaudit_dedicated.csv (16 kolom)",
    )
    parser.add_argument(
        "--fingerprint-output",
        type=Path,
        default=None,
        help="Opsional: langsung tulis berkas ber-sidik jari (18 kolom) secara real-time",
    )
    parser.add_argument(
        "--fabric-queue",
        type=Path,
        default=None,
        help="Opsional: tulis antrean JSONL metadata+sidik jari untuk pengirim Fabric (Fase 3)",
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        default=Path("/var/lib/pgaudit-agent/agent_state.json"),
        help="Path berkas state offset & rantai hash",
    )
    parser.add_argument(
        "--follow",
        action="store_true",
        help="Jalankan terus menerus sebagai daemon (untuk systemd)",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=0.5,
        help="Interval polling dalam detik pada mode --follow (default: 0.5)",
    )
    parser.add_argument(
        "--reset-state",
        action="store_true",
        help="Hapus state lama dan proses ulang seluruh csvlog dari awal (untuk pengujian bersih)",
    )

    args = parser.parse_args()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    if args.reset_state:
        for p in (args.state_file, args.output, args.fingerprint_output, args.fabric_queue):
            if p is not None and p.exists():
                p.unlink()

    ensure_csv_header(args.output, DEDICATED_COLUMNS)
    if args.fingerprint_output is not None:
        ensure_csv_header(args.fingerprint_output, FINGERPRINT_COLUMNS)

    state = AgentState(args.state_file)
    logger.info(
        "Agen pgaudit_to_csv dimulai | log_dir=%s | output=%s | mode=%s",
        args.log_dir,
        args.output,
        "follow" if args.follow else "once",
    )

    if not args.follow:
        n_rows = run_cycle(
            args.log_dir,
            args.pattern,
            args.output,
            state,
            args.fingerprint_output,
            args.fabric_queue,
        )
        logger.info("Selesai (mode once). Total baris AUDIT: baru diproses = %d", n_rows)
        return 0

    while not _STOP_REQUESTED:
        try:
            n_rows = run_cycle(
                args.log_dir,
                args.pattern,
                args.output,
                state,
                args.fingerprint_output,
                args.fabric_queue,
            )
            if n_rows > 0:
                logger.info(
                    "Menyalin %d baris AUDIT: baru (last_seq=%d)",
                    n_rows,
                    state.last_seq,
                )
        except Exception as exc:  # pragma: no cover - jaga stabilitas layanan daemon
            logger.exception("Kesalahan saat memproses csvlog: %s", exc)
        time.sleep(args.poll_interval)

    logger.info("Agen pgaudit_to_csv berhenti dengan bersih.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
