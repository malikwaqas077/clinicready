"""Clinic to research environment: scan, pseudonymise, encrypt, receive, verify."""

import csv
import hashlib
import hmac
import io
import json
import re
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAX_ROWS = 5000
LETTERS = str.maketrans("0123456789", "ghijklmnop")
NAMES = re.compile(
    r"^(first|last|sur|fore|full|patient|given|family)?[ _-]?name$|^(dob|date[ _-]?of[ _-]?birth|birth[ _-]?date)$|"
    r"^(address|postcode|post[ _-]?code|phone|mobile|telephone|email|e-mail)$|^(nhs|chi|h&c|hcn)([ _-]?(no|num|number))?$",
    re.I,
)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
POSTCODE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}\b", re.I)
PHONE = re.compile(r"(?<!\d)(?:\+44 ?|0)\d(?:[ -]?\d){8,9}(?!\d)")
TEN = re.compile(r"(?<![\d.])(\d{3})[ -]?(\d{3})[ -]?(\d{4})(?![\d.])")


class BadFile(ValueError):
    pass


def valid_health_number(digits: str) -> bool:
    """Modulus 11 check used by NHS, CHI and H&C numbers."""
    total = sum(int(d) * w for d, w in zip(digits[:9], range(10, 1, -1)))
    check = (11 - total % 11) % 11
    return check != 10 and check == int(digits[9]) and len(set(digits)) > 1


def parse(blob: bytes) -> tuple[list[str], list[list[str]]]:
    try:
        rows = [r for r in csv.reader(io.StringIO(blob.decode("utf-8-sig"))) if any(c.strip() for c in r)]
    except (UnicodeDecodeError, csv.Error) as err:
        raise BadFile("This is not a readable CSV file.") from err
    if len(rows) < 2:
        raise BadFile("The file needs a header row and at least one record.")
    head = [h.strip() for h in rows[0]]
    if "study_id" not in head:
        raise BadFile("The file needs a study_id column.")
    if len(set(head)) != len(head):
        raise BadFile("Two columns have the same name.")
    if len(rows) > MAX_ROWS + 1:
        raise BadFile(f"Please keep test files under {MAX_ROWS} records.")
    for n, r in enumerate(rows[1:], 2):
        if len(r) != len(head):
            raise BadFile(f"Row {n} has {len(r)} values but the header has {len(head)}.")
    if any(not r[head.index("study_id")].strip() for r in rows[1:]):
        raise BadFile("Every record needs a study_id.")
    return head, rows[1:]


def scan(head, rows) -> list[dict]:
    """Findings say where and why. They never repeat the value."""
    out = [{"where": f"column {h}", "why": "The column name suggests a direct identifier"} for h in head if NAMES.match(h)]
    for n, r in enumerate(rows, 2):
        for h, v in zip(head, r):
            why = None
            if EMAIL.search(v):
                why = "Email address"
            elif any(valid_health_number("".join(m)) for m in TEN.findall(v)):
                why = "Valid NHS, CHI or H&C number"
            elif PHONE.search(v):
                why = "UK phone number"
            elif POSTCODE.search(v):
                why = "Full postcode"
            if why:
                out.append({"where": f"row {n}, {h}", "why": why})
    return out


def pseudonym(key: bytes, study_id: str) -> str:
    """Letters only. A run of digits could look like a phone or NHS number and block a clean file on arrival."""
    return hmac.new(key, study_id.strip().encode(), hashlib.sha256).hexdigest()[:16].translate(LETTERS)


def send(head, rows, key: bytes) -> tuple[bytes, dict]:
    col = head.index("study_id")
    rows = [r[:col] + [pseudonym(key, r[col])] + r[col + 1 :] for r in rows]
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows([head, *rows])
    plain = buf.getvalue().encode()
    manifest = {"records": len(rows), "columns": head, "sha256": hashlib.sha256(plain).hexdigest(), "cipher": "AES-256-GCM"}
    nonce = secrets.token_bytes(12)
    box = nonce + AESGCM(hashlib.sha256(b"transfer" + key).digest()).encrypt(
        nonce, plain, json.dumps(manifest, sort_keys=True).encode()
    )
    return box, manifest


def receive(box: bytes, manifest: dict, key: bytes) -> tuple[bytes, list[dict]]:
    """The far end decrypts, then recounts and rehashes instead of trusting the sender. Any change raises InvalidTag."""
    plain = AESGCM(hashlib.sha256(b"transfer" + key).digest()).decrypt(
        box[:12], box[12:], json.dumps(manifest, sort_keys=True).encode()
    )
    head, rows = parse(plain)
    return plain, [
        {"name": "Decrypts and is unaltered", "ok": True},
        {"name": "Record count matches", "ok": len(rows) == manifest["records"]},
        {"name": "Columns match", "ok": head == manifest["columns"]},
        {"name": "Checksum matches", "ok": hashlib.sha256(plain).hexdigest() == manifest["sha256"]},
        {"name": "No identifiers found on arrival", "ok": not scan(head, rows)},
    ]
