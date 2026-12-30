#!/usr/bin/env python3
"""
uji_f1_f2.py — Validasi Otomatis Uji 1 Fungsional Butir F1 & F2 (Tabel 8 Proposal)

Pengujian yang dijalankan:
  - Butir F1: Memastikan kelas WRITE, DDL (termasuk ALTER SYSTEM), ROLE
              (GRANT/REVOKE), dan MISC_SET (SET) tercatat, serta SELECT (READ)
              TIDAK tercatat pada pgaudit_dedicated.csv.
  - Butir F2:
      (a) Membandingkan jumlah baris AUDIT: langsung dari berkas csvlog
          PostgreSQL terhadap jumlah baris pada pgaudit_dedicated.csv.
      (b) Menjalankan `buat_sidik_jari.py` dua kali secara terpisah pada
          berkas yang sama dan memverifikasi seluruh Nomor_Urut & Sidik_Jari
          100% identik (deterministik) serta lolos verifikasi rantai.
      (c) Menguji penanganan SQL multi-baris (multiline) & rotasi berkas
          pada mode `--self-test`.

Penggunaan di Node DB (edjie-ThinkCentre-M73):
  1. Uji mandiri dengan data sintetis (tanpa perlu PostgreSQL):
     python3 tests/functional/uji_f1_f2.py --self-test
  2. Uji langsung pada csvlog aktual PostgreSQL 18 (setelah simulasi_pgaudit.sql):
     python3 tests/functional/uji_f1_f2.py \
       --log-dir /var/lib/postgresql/18/main/log \
       --work-dir /tmp/uji_f1_f2
"""

from __future__ import annotations

import argparse
import csv
import glob
import io
import json
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Set

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent"))

from buat_sidik_jari import generate_fingerprints, verify_file  # noqa: E402
from hash_chain import DEDICATED_COLUMNS, FINGERPRINT_COLUMNS  # noqa: E402
from pgaudit_to_csv import (  # noqa: E402
    AUDIT_PREFIX,
    AgentState,
    IDX_MESSAGE,
    run_cycle,
)


def count_audit_rows_in_csvlogs(log_dir: Path, pattern: str = "postgresql-*.csv") -> int:
    """Menghitung total entri berawalan AUDIT: langsung dari seluruh csvlog PostgreSQL."""
    total = 0
    for path_str in sorted(glob.glob(str(log_dir / pattern))):
        with open(path_str, "r", encoding="utf-8", errors="replace", newline="") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) > IDX_MESSAGE and row[IDX_MESSAGE].startswith(AUDIT_PREFIX):
                    total += 1
    return total


def check_f1(dedicated_csv: Path) -> Dict[str, object]:
    """Validasi Butir F1: kelas WRITE, DDL (+ALTER SYSTEM), ROLE, MISC_SET ada; READ/SELECT tidak ada."""
    classes_found: Set[str] = set()
    commands_found: Set[str] = set()
    select_audit_rows: List[Dict[str, str]] = []
    total_rows = 0

    with dedicated_csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != DEDICATED_COLUMNS:
            return {
                "passed": False,
                "reason": f"Kolom tidak sesuai 16 kolom standar: {reader.fieldnames}",
            }
        for row in reader:
            total_rows += 1
            cls = row.get("Class", "").strip().upper()
            cmd = row.get("Command", "").strip().upper()
            classes_found.add(cls)
            commands_found.add(cmd)
            if cls == "READ" or cmd == "SELECT":
                select_audit_rows.append(row)

    required_classes = {"WRITE", "DDL", "ROLE"}
    missing_classes = sorted(required_classes - classes_found)
    has_alter_system = "ALTER SYSTEM" in commands_found
    has_grant = "GRANT" in commands_found
    has_revoke = "REVOKE" in commands_found
    # Pada pgAudit 18, konfigurasi `misc_set` menulis label CLASS='MISC' dengan COMMAND='SET'/'RESET'
    has_misc_set = ("MISC_SET" in classes_found) or (
        "MISC" in classes_found and "SET" in commands_found
    )
    if not has_misc_set:
        missing_classes.append("MISC_SET (CLASS=MISC + COMMAND=SET)")
    no_select = len(select_audit_rows) == 0

    passed = (
        total_rows > 0
        and not missing_classes
        and has_alter_system
        and has_grant
        and has_revoke
        and has_misc_set
        and no_select
    )
    return {
        "butir": "F1",
        "passed": passed,
        "total_rows": total_rows,
        "classes_found": sorted(classes_found),
        "missing_classes": missing_classes,
        "has_alter_system": has_alter_system,
        "has_grant": has_grant,
        "has_revoke": has_revoke,
        "has_set_misc": has_misc_set,
        "select_count": len(select_audit_rows),
    }


def check_f2(log_dir: Path, dedicated_csv: Path, work_dir: Path) -> Dict[str, object]:
    """Validasi Butir F2: jumlah baris sama dengan csvlog + sidik jari 100% deterministik (2x hitung)."""
    csvlog_count = count_audit_rows_in_csvlogs(log_dir)

    with dedicated_csv.open("r", encoding="utf-8", newline="") as f:
        dedicated_rows = list(csv.DictReader(f))
    dedicated_count = len(dedicated_rows)

    fp_run1 = work_dir / "fp_run1.csv"
    fp_run2 = work_dir / "fp_run2.csv"

    sum1 = generate_fingerprints(dedicated_csv, fp_run1)
    sum2 = generate_fingerprints(dedicated_csv, fp_run2)

    identical_bytes = fp_run1.read_bytes() == fp_run2.read_bytes()
    ver1 = verify_file(fp_run1)
    ver2 = verify_file(fp_run2)

    # Pastikan semua kolom 18 kolom valid
    with fp_run1.open("r", encoding="utf-8", newline="") as f:
        cols_ok = csv.DictReader(f).fieldnames == FINGERPRINT_COLUMNS

    count_match = csvlog_count == dedicated_count and dedicated_count > 0
    passed = count_match and identical_bytes and ver1["valid"] and ver2["valid"] and cols_ok

    return {
        "butir": "F2",
        "passed": passed,
        "csvlog_audit_count": csvlog_count,
        "dedicated_row_count": dedicated_count,
        "count_match": count_match,
        "deterministic_two_runs": identical_bytes,
        "chain_valid_run1": ver1["valid"],
        "chain_valid_run2": ver2["valid"],
        "last_seq": sum1["last_seq"],
        "last_hash": sum1["last_hash"],
    }


def run_self_test() -> int:
    """Uji mandiri sintetis (termasuk SQL multiline, pesan non-audit, dan rotasi 2 hari)."""
    def make_csvlog_row(
        log_time: str,
        user: str,
        db: str,
        sess_id: str,
        line_num: int,
        message: str,
        app: str = "psql",
        addr: str = "[local]",
    ) -> List[str]:
        cols = [""] * 26
        cols[0] = log_time
        cols[1] = user
        cols[2] = db
        cols[3] = "12345"
        cols[4] = addr
        cols[5] = sess_id
        cols[6] = str(line_num)
        cols[11] = "LOG"
        cols[13] = message
        cols[22] = app
        return cols

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        log_dir = tmp_path / "pg_log"
        log_dir.mkdir()

        # Hari 1 (berisi pesan non-audit, DDL multiline, WRITE, ROLE)
        day1 = log_dir / "postgresql-2026-12-30.csv"
        multiline_create = (
            'AUDIT: SESSION,1,1,DDL,CREATE TABLE,TABLE,public.simulasi_rekening,'
            '"CREATE TABLE public.simulasi_rekening (\n    id SERIAL PRIMARY KEY,\n    saldo NUMERIC(15,2)\n);","<not logged>"'
        )
        rows_day1 = [
            make_csvlog_row("2026-12-30 10:00:00.100 WIB", "postgres", "core_db", "6953a1b2.1001", 1, "database system is ready to accept connections"),
            make_csvlog_row("2026-12-30 10:00:01.200 WIB", "postgres", "core_db", "6953a1b2.1001", 2, multiline_create),
            make_csvlog_row("2026-12-30 10:00:02.300 WIB", "app_service", "core_db", "6953a1b2.1002", 1, 'AUDIT: SESSION,1,1,WRITE,INSERT,TABLE,public.simulasi_rekening,"INSERT INTO public.simulasi_rekening (saldo) VALUES (15000000), (27500000);","<not logged>"', app="core_app", addr="192.168.1.50:51234"),
            make_csvlog_row("2026-12-30 10:00:03.400 WIB", "postgres", "core_db", "6953a1b2.1001", 4, 'AUDIT: SESSION,2,1,ROLE,GRANT,TABLE,public.simulasi_rekening,"GRANT SELECT ON public.simulasi_rekening TO app_service;","<not logged>"'),
            make_csvlog_row("2026-12-30 10:00:04.500 WIB", "postgres", "core_db", "6953a1b2.1001", 5, 'AUDIT: SESSION,3,1,ROLE,REVOKE,TABLE,public.simulasi_rekening,"REVOKE INSERT ON public.simulasi_rekening FROM app_service;","<not logged>"'),
        ]
        with day1.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows_day1)

        # Hari 2 (simulasi rotasi harian: MISC_SET -> CLASS=MISC, COMMAND=SET & ALTER SYSTEM)
        day2 = log_dir / "postgresql-2026-12-31.csv"
        rows_day2 = [
            make_csvlog_row("2026-12-31 00:01:00.050 WIB", "postgres", "core_db", "6954b2c3.2001", 1, 'AUDIT: SESSION,1,1,MISC,SET,,,"SET work_mem = ''16MB'';","<not logged>"'),
            make_csvlog_row("2026-12-31 00:01:05.120 WIB", "postgres", "core_db", "6954b2c3.2001", 2, 'AUDIT: SESSION,2,1,DDL,ALTER SYSTEM,,,"ALTER SYSTEM SET work_mem = ''8MB'';","<not logged>"'),
        ]
        with day2.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows_day2)

        dedicated = tmp_path / "pgaudit_dedicated.csv"
        state_file = tmp_path / "state.json"
        state = AgentState(state_file)
        run_cycle(log_dir, "postgresql-*.csv", dedicated, state)

        res_f1 = check_f1(dedicated)
        res_f2 = check_f2(log_dir, dedicated, tmp_path)

        print(json.dumps({"mode": "self-test", "F1": res_f1, "F2": res_f2}, indent=2))
        return 0 if (res_f1["passed"] and res_f2["passed"]) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Validasi otomatis Uji 1 Butir F1 & F2")
    parser.add_argument("--self-test", action="store_true", help="Jalankan uji mandiri sintetis (multiline + rotasi)")
    parser.add_argument("--log-dir", type=Path, default=Path("/var/lib/postgresql/18/main/log"))
    parser.add_argument("--work-dir", type=Path, default=Path("/tmp/uji_f1_f2"))
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    args.work_dir.mkdir(parents=True, exist_ok=True)
    dedicated = args.work_dir / "pgaudit_dedicated.csv"
    state_file = args.work_dir / "state.json"
    for p in (dedicated, state_file):
        if p.exists():
            p.unlink()

    state = AgentState(state_file)
    run_cycle(args.log_dir, "postgresql-*.csv", dedicated, state)

    res_f1 = check_f1(dedicated)
    res_f2 = check_f2(args.log_dir, dedicated, args.work_dir)
    print(json.dumps({"mode": "live", "F1": res_f1, "F2": res_f2}, indent=2))
    return 0 if (res_f1["passed"] and res_f2["passed"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
