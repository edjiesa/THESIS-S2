#!/usr/bin/env python3
"""
buat_sidik_jari.py — Generator Rantai Sidik Jari SHA-256 (Persamaan 2 & 3)

Membaca berkas `pgaudit_dedicated.csv` (16 kolom), menambahkan kolom:
  - `Nomor_Urut` (nomor urut global 1, 2, 3, ...)
  - `Sidik_Jari` (SHA-256 hex 64 karakter)

Rumus (diimpor dari hash_chain.py):
  H_i = SHA256(D_i || H_{i-1}),  H_0 = '0' * 64
  D_i = Nomor_Urut || Session_ID || Session_Line_Num || Log_Time ||
        User_Name || Command || Statement
  Pemisah antarbagian: karakter ASCII 0x1F (\x1f)

Mode penggunaan:
  1. Batch (default, cocok untuk Uji 1 Butir F2):
     python3 buat_sidik_jari.py --input pgaudit_dedicated.csv --output pgaudit_fingerprinted.csv
  2. Verifikasi konsistensi internal rantai:
     python3 buat_sidik_jari.py --verify pgaudit_fingerprinted.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hash_chain import (  # noqa: E402
    FINGERPRINT_COLUMNS,
    H0,
    compute_fingerprint_from_row,
    verify_local_chain,
)


def generate_fingerprints(
    input_csv: Path,
    output_csv: Path,
    start_seq: int = 1,
    initial_hash: str = H0,
) -> Dict[str, object]:
    """Menghitung Nomor_Urut dan Sidik_Jari untuk seluruh baris di input_csv."""
    if not input_csv.exists():
        raise FileNotFoundError(f"Berkas masukan tidak ditemukan: {input_csv}")

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    prev_hash = initial_hash
    seq = start_seq - 1
    rows_out: List[Dict[str, object]] = []

    with input_csv.open("r", encoding="utf-8", newline="") as f_in:
        reader = csv.DictReader(f_in)
        for row in reader:
            seq += 1
            sidik_jari = compute_fingerprint_from_row(
                row=row,
                nomor_urut=seq,
                prev_hash=prev_hash,
            )
            out_row: Dict[str, object] = {col: row.get(col, "") for col in FINGERPRINT_COLUMNS}
            out_row["Nomor_Urut"] = seq
            out_row["Sidik_Jari"] = sidik_jari
            rows_out.append(out_row)
            prev_hash = sidik_jari

    with output_csv.open("w", encoding="utf-8", newline="") as f_out:
        writer = csv.DictWriter(f_out, fieldnames=FINGERPRINT_COLUMNS, quoting=csv.QUOTE_MINIMAL)
        writer.writeheader()
        writer.writerows(rows_out)

    return {
        "input": str(input_csv),
        "output": str(output_csv),
        "total_rows": len(rows_out),
        "first_seq": start_seq if rows_out else None,
        "last_seq": seq if rows_out else None,
        "last_hash": prev_hash,
    }


def verify_file(fingerprinted_csv: Path) -> Dict[str, object]:
    """Memverifikasi rantai SHA-256 internal sebuah berkas hasil buat_sidik_jari.py."""
    if not fingerprinted_csv.exists():
        raise FileNotFoundError(f"Berkas tidak ditemukan: {fingerprinted_csv}")

    with fingerprinted_csv.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    is_valid, mismatches = verify_local_chain(rows, initial_prev_hash=H0)
    return {
        "file": str(fingerprinted_csv),
        "total_rows": len(rows),
        "valid": is_valid,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches[:10],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generator & verifier rantai sidik jari SHA-256 untuk pgaudit_dedicated.csv"
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("/var/lib/pgaudit-agent/pgaudit_dedicated.csv"),
        help="Path berkas pgaudit_dedicated.csv (16 kolom)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("/var/lib/pgaudit-agent/pgaudit_fingerprinted.csv"),
        help="Path keluaran berkas ber-sidik jari (18 kolom)",
    )
    parser.add_argument(
        "--verify",
        type=Path,
        default=None,
        help="Mode verifikasi rantai sidik jari pada berkas yang sudah ada",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Cetak ringkasan hasil dalam format JSON",
    )

    args = parser.parse_args()

    if args.verify is not None:
        result = verify_file(args.verify)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            status = "VALID" if result["valid"] else "TIDAK VALID"
            print(f"[{status}] {result['file']} | baris={result['total_rows']} | mismatch={result['mismatch_count']}")
        return 0 if result["valid"] else 1

    summary = generate_fingerprints(args.input, args.output)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"[OK] {summary['total_rows']} baris diberi sidik jari -> {summary['output']} "
            f"(seq {summary['first_seq']}..{summary['last_seq']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
