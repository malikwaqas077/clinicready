"""Release packages: verification and scoring in plain NumPy."""

import base64
import hashlib
import json
from functools import lru_cache

import numpy as np
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .config import settings

SCORE_EDGES = np.linspace(0, 1, 6)


def canonical(body: dict) -> bytes:
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def predict(body: dict, x: np.ndarray) -> np.ndarray:
    timed = np.array(["time" in f for f in body["features"]])
    x = np.where(timed, x / body["time_divisor"], x)
    z = (np.log1p(x) - np.array(body["mean"])) / np.array(body["scale"])
    return 1 / (1 + np.exp(-(z @ np.array(body["coef"]) + body["bias"])))


@lru_cache(1)
def bundle() -> dict:
    return json.loads((settings.assets / "releases.json").read_text())


@lru_cache(1)
def people() -> dict:
    p = json.loads((settings.assets / "people.json").read_text())
    p["rows"] = np.array(p["rows"])
    return p


def release(version: str) -> dict | None:
    return next((r for r in bundle()["releases"] if r["body"]["version"] == version), None)


def score_people(body: dict, rows: np.ndarray) -> np.ndarray:
    index = {f: i for i, f in enumerate(people()["features"])}
    return predict(body, rows[:, [index[f] for f in body["features"]]])


def install_checks(rel: dict) -> list[dict]:
    """What a clinic machine checks before it will run a package."""
    blob = canonical(rel["body"])
    checksum = hashlib.sha256(blob).hexdigest() == rel["sha256"]
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(bundle()["public_key"])).verify(
            base64.b64decode(rel["signature"]), blob
        )
        signature = True
    except InvalidSignature:
        signature = False
    golden = rel["body"]["golden"]
    got = score_people(rel["body"], people()["rows"][[g["person"] for g in golden]])
    worst = float(max(abs(a - g["score"]) for a, g in zip(got, golden)))
    return [
        {"name": "Checksum matches", "ok": checksum, "detail": rel["sha256"][:16]},
        {"name": "Signature is ours", "ok": signature, "detail": "Ed25519"},
        {
            "name": "Reference cases give the expected scores",
            "ok": worst < 1e-5,
            "detail": f"{len(golden)} cases, largest gap {worst:.1e}",
        },
    ]


def psi(expected, actual) -> float:
    """Population stability index. Half a count is added to every bin so small samples stay finite."""
    e, a = np.asarray(expected, float), np.asarray(actual, float)
    e, a = (e + 0.5 / len(e)) / (e.sum() + 0.5), (a + 0.5) / (a.sum() + 0.5 * len(a))
    return float(((a - e) * np.log(a / e)).sum())
