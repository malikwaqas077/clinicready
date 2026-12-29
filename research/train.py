"""Train the demo releases on DARWIN and write signed packages.

    cd backend && uv run --group research python ../research/train.py ~/darwin-data/data.csv

The split is fixed before fitting: 60 people are held out, and the console replays only those people.
"""

import base64
import csv
import hashlib
import json
import sys
import warnings
from pathlib import Path

import numpy as np
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore", category=FutureWarning)
OUT = Path(__file__).parents[1] / "backend" / "clinicready" / "assets"
sys.path.insert(0, str(OUT.parents[1]))
from clinicready.model import canonical, predict  # noqa: E402

rows = list(csv.reader(open(sys.argv[1])))
names = rows[0][1:-1]
X = np.array([[float(v) for v in r[1:-1]] for r in rows[1:]])
y = np.array([r[-1] == "P" for r in rows[1:]], int)
train, held = train_test_split(np.arange(len(y)), test_size=60, stratify=y, random_state=2281)


def signed(kind):  # handwriting measures that a tablet records directly, for the first n tasks
    return [
        i
        for i, n in enumerate(names)
        if n.rstrip("0123456789")
        in ("air_time", "paper_time", "total_time", "pressure_mean", "num_of_pendown", "mean_speed_on_paper")
        and int(n[len(n.rstrip("0123456789")) :]) <= kind
    ]


def fit(cols):
    best = max(
        (0.001, 0.003, 0.01, 0.03, 0.1, 0.3),
        key=lambda c: cross_val_score(
            make_pipeline(StandardScaler(), LogisticRegression(C=c, max_iter=5000)),
            np.log1p(X[np.ix_(train, cols)]),
            y[train],
            cv=StratifiedKFold(5, shuffle=True, random_state=0),
            scoring="roc_auc",
        ).mean(),
    )
    sc = StandardScaler().fit(np.log1p(X[np.ix_(train, cols)]))
    lr = LogisticRegression(C=best, max_iter=5000).fit(sc.transform(np.log1p(X[np.ix_(train, cols)])), y[train])
    return best, sc, lr


def interval(s, t, n=2000):
    rng, vals = np.random.default_rng(1), []
    while len(vals) < n:
        i = rng.integers(0, len(t), len(t))
        if 0 < t[i].sum() < len(t):
            vals.append(roc_auc_score(t[i], s[i]))
    return [round(float(v), 3) for v in np.percentile(vals, [2.5, 97.5])]


key = Ed25519PrivateKey.generate()  # the private half is never written to disk
releases = []
for version, tasks, note in (
    ("1.0.0", 10, "First release. Uses the first 10 handwriting tasks."),
    ("1.1.0", 25, "Uses all 25 handwriting tasks."),
    ("1.2.0", 25, "Refactored timing code. Same model as 1.1.0."),
):
    cols = signed(tasks)
    best, sc, lr = fit(cols)
    body = {
        "version": version,
        "note": note,
        "features": [names[i] for i in cols],
        "mean": sc.mean_.round(6).tolist(),
        "scale": sc.scale_.round(6).tolist(),
        "coef": lr.coef_[0].round(6).tolist(),
        "bias": round(float(lr.intercept_[0]), 6),
        "threshold": 0.5,
        # The planted fault: 1.2.0 divides times by 1000 although the tablets already send the expected unit.
        "time_divisor": 1000 if version == "1.2.0" else 1,
    }
    s = predict(body | {"time_divisor": 1}, X[np.ix_(held, cols)])
    t = y[held]
    metrics = {
        "auc": round(float(roc_auc_score(t, s)), 3),
        "auc_interval": interval(s, t),
        "sensitivity": round(float((s[t == 1] >= 0.5).mean()), 3),
        "specificity": round(float((s[t == 0] < 0.5).mean()), 3),
        "people": len(t),
        "C": best,
    }
    # Reference vectors come from the release's own code, so they prove the install, not the science.
    golden = [{"person": int(k), "score": round(float(predict(body, X[np.ix_([held[k]], cols)])[0]), 6)} for k in range(6)]
    body |= {
        "metrics": metrics,
        "golden": golden,
        "reference_scores": np.histogram(predict(body | {"time_divisor": 1}, X[np.ix_(train, cols)]), np.linspace(0, 1, 6))[
            0
        ].tolist(),
    }
    blob = canonical(body)
    releases.append(
        {"body": body, "sha256": hashlib.sha256(blob).hexdigest(), "signature": base64.b64encode(key.sign(blob)).decode()}
    )
    print(version, metrics)

pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
cols = signed(25)
quant = {}
for kind in ("pressure_mean", "total_time", "mean_speed_on_paper"):
    j = [i for i in cols if names[i].rstrip("0123456789") == kind]
    v = np.log1p(X[np.ix_(train, j)]).mean(1)
    edges = np.quantile(v, [0.2, 0.4, 0.6, 0.8])
    quant[kind] = {
        "edges": edges.round(5).tolist(),
        "share": (np.bincount(np.searchsorted(edges, v), minlength=5) / len(v)).round(4).tolist(),
    }
(OUT / "releases.json").write_text(json.dumps({"public_key": base64.b64encode(pub).decode(), "releases": releases}))
(OUT / "people.json").write_text(
    json.dumps(
        {
            "features": [names[i] for i in cols],
            "rows": X[np.ix_(held, cols)].tolist(),
            "label": y[held].tolist(),
            "reference": quant,
        }
    )
)
