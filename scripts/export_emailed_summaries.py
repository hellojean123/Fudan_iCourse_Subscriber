#!/usr/bin/env python3
"""Export only emailed iCourse lecture summaries as an RSA-wrapped AES-GCM artifact."""
from __future__ import annotations
import gzip
import json
import sqlite3
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

from Crypto.Cipher import AES, PKCS1_OAEP
from Crypto.Hash import SHA256
from Crypto.PublicKey import RSA
from Crypto.Random import get_random_bytes

MAGIC = b"FICS-SUMMARY-EXPORT-V1\\0"

def main() -> None:
    if len(sys.argv) != 4:
        raise SystemExit("usage: export_emailed_summaries.py DB PUBLIC_KEY OUTPUT")
    db_path, public_key_path, output_path = map(Path, sys.argv[1:])
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("""
        SELECT
            c.title AS course_title,
            c.teacher AS teacher,
            l.sub_title AS lecture_title,
            l.date AS lecture_date,
            l.summary AS summary,
            l.emailed_at AS emailed_at,
            l.summary_model AS summary_model
        FROM lectures AS l
        LEFT JOIN courses AS c ON c.course_id = l.course_id
        WHERE l.emailed_at IS NOT NULL
          AND l.summary IS NOT NULL
          AND length(trim(l.summary)) > 0
        ORDER BY c.title, l.date, l.sub_title
    """).fetchall()
    conn.close()

    records = [dict(row) for row in rows]
    if not records:
        raise SystemExit("No emailed lecture summaries found; refusing to create an empty export.")
    payload = json.dumps({
        "format": "fics-emailed-summaries-v1",
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "record_count": len(records),
        "records": records,
    }, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    compressed = gzip.compress(payload, compresslevel=9)

    aes_key = get_random_bytes(32)
    nonce = get_random_bytes(12)
    cipher = AES.new(aes_key, AES.MODE_GCM, nonce=nonce)
    ciphertext, tag = cipher.encrypt_and_digest(compressed)

    public_key = RSA.import_key(public_key_path.read_bytes())
    wrapped_key = PKCS1_OAEP.new(public_key, hashAlgo=SHA256).encrypt(aes_key)
    blob = MAGIC + struct.pack(">H", len(wrapped_key)) + wrapped_key + nonce + tag + ciphertext
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(blob)

    # Deliberately log only aggregate metadata, never course summaries or credentials.
    print(f"Encrypted export created: {len(records)} emailed lecture(s), {len(blob)} bytes.")
    print(f"Plaintext SHA-256 (integrity metadata only): {__import__('hashlib').sha256(payload).hexdigest()}")

if __name__ == "__main__":
    main()
