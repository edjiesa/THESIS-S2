#!/usr/bin/env python3
"""
Modul inti perhitungan rantai sidik jari SHA-256 (Single Source of Truth).

Mengimplementasikan Persamaan (2) dan Persamaan (3) dari Proposal Tesis:
    H_i = SHA256(D_i || H_{i-1}),   H_0 = '0' * 64
    D_i = Nomor_Urut || Session_ID || Session_Line_Num || Log_Time ||
          User_Name || Command || Statement

Pemisah antarbagian data (||) adalah karakter ASCII Unit Separator 0x1F (\x1f).
Modul ini dipakai bersama oleh:
  - agent/buat_sidik_jari.py (agen pengirim log)
  - baseline/local_signer.py (sistem pembanding lokal ECDSA P-256)
  - auditor-dashboard/verifier/verifikasi.py (pemeriksaan Cek 1–3 auditor)
"""

from __future__ import annotations

import hashlib
from typing import Dict, Iterable, List, Mapping, Tuple

# Konstanta kriptografi (Persamaan 2 & 3)
SEP: str = "\x1f"
H0: str = "0" * 64

# 16 kolom standar pgaudit_dedicated.csv (Subbab 3.3.3)
DEDICATED_COLUMNS: List[str] = [
    "Log_Time",
    "User_Name",
    "Database_Name",
    "Session_ID",
    "Session_Line_Num",
    "Client_Address",
    "Application_Name",
    "Audit_Type",
    "Statement_ID",
    "Substatement_ID",
    "Class",
    "Command",
    "Object_Type",
    "Object_Name",
    "Statement",
    "Parameter",
]

# 18 kolom setelah penambahan Nomor_Urut dan Sidik_Jari oleh buat_sidik_jari.py
FINGERPRINT_COLUMNS: List[str] = DEDICATED_COLUMNS + [
    "Nomor_Urut",
    "Sidik_Jari",
]

# Field metadata yang dikirim ke Hyperledger Fabric (on-chain, tanpa teks SQL/parameter/alamat klien)
ONCHAIN_FIELDS: List[str] = [
    "Nomor_Urut",
    "Session_ID",
    "Session_Line_Num",
    "Log_Time",
    "User_Name",
    "Command",
    "Sidik_Jari",
]


def build_payload(
    nomor_urut: int | str,
    session_id: str,
    session_line_num: int | str,
    log_time: str,
    user_name: str,
    command: str,
    statement: str,
    prev_hash: str = H0,
) -> bytes:
    """Membentuk payload kanonik UTF-8 dengan pemisah 0x1F."""
    parts = [
        str(nomor_urut),
        "" if session_id is None else str(session_id),
        str(session_line_num),
        "" if log_time is None else str(log_time),
        "" if user_name is None else str(user_name),
        "" if command is None else str(command),
        "" if statement is None else str(statement),
        prev_hash,
    ]
    return SEP.join(parts).encode("utf-8")


def compute_fingerprint(
    nomor_urut: int | str,
    session_id: str,
    session_line_num: int | str,
    log_time: str,
    user_name: str,
    command: str,
    statement: str,
    prev_hash: str = H0,
) -> str:
    """Menghitung sidik jari SHA-256 (64 karakter hex huruf kecil)."""
    payload = build_payload(
        nomor_urut=nomor_urut,
        session_id=session_id,
        session_line_num=session_line_num,
        log_time=log_time,
        user_name=user_name,
        command=command,
        statement=statement,
        prev_hash=prev_hash,
    )
    return hashlib.sha256(payload).hexdigest()


def compute_fingerprint_from_row(
    row: Mapping[str, object],
    nomor_urut: int | str,
    prev_hash: str = H0,
) -> str:
    """Menghitung sidik jari SHA-256 dari satu baris dict pgaudit_dedicated.csv."""
    return compute_fingerprint(
        nomor_urut=nomor_urut,
        session_id=str(row.get("Session_ID", "")),
        session_line_num=str(row.get("Session_Line_Num", "")),
        log_time=str(row.get("Log_Time", "")),
        user_name=str(row.get("User_Name", "")),
        command=str(row.get("Command", "")),
        statement=str(row.get("Statement", "")),
        prev_hash=prev_hash,
    )


def extract_onchain_record(row: Mapping[str, object]) -> Dict[str, object]:
    """Mengekstrak hanya sidik jari & metadata yang boleh dikirim ke Hyperledger Fabric."""
    return {
        "nomorUrut": int(row["Nomor_Urut"]),
        "sessionId": str(row.get("Session_ID", "")),
        "sessionLineNum": int(row["Session_Line_Num"]),
        "logTime": str(row.get("Log_Time", "")),
        "userName": str(row.get("User_Name", "")),
        "command": str(row.get("Command", "")),
        "sidikJari": str(row["Sidik_Jari"]),
    }


def verify_local_chain(
    rows: Iterable[Mapping[str, object]],
    initial_prev_hash: str = H0,
) -> Tuple[bool, List[Dict[str, object]]]:
    """
    Memverifikasi konsistensi internal rantai sidik jari pada kumpulan baris.
    Mengembalikan (is_valid, daftar_ketidakcocokan).
    """
    prev_hash = initial_prev_hash
    mismatches: List[Dict[str, object]] = []

    for idx, row in enumerate(rows, start=1):
        seq = row.get("Nomor_Urut", idx)
        expected = compute_fingerprint_from_row(row, nomor_urut=seq, prev_hash=prev_hash)
        actual = str(row.get("Sidik_Jari", ""))
        if expected != actual:
            mismatches.append(
                {
                    "row_index": idx,
                    "nomor_urut": seq,
                    "session_id": row.get("Session_ID", ""),
                    "session_line_num": row.get("Session_Line_Num", ""),
                    "expected": expected,
                    "actual": actual,
                }
            )
        prev_hash = expected

    return (len(mismatches) == 0, mismatches)
