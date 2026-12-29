"""The rules of the console. Every function takes the workspace document and changes it or refuses."""

import hashlib
import json
import re
import secrets
from datetime import UTC, datetime, timedelta

import numpy as np

from . import model, transfer
from .catalogue import CHECKS, HAZARDS, IMPACT, PER_RELEASE, POLICY, SITES, TARGET_HOURS, URGENCY

CHECK = {c[0]: dict(zip(("id", "group", "title", "owner", "evidence", "auto"), c)) for c in CHECKS}
DAY = 20  # people assessed in one simulated clinic day
WINDOW = 40  # monitoring looks at the latest 40 assessments of the running release
STOP = 1.25  # above every value a sound release gave in 99% of resampled windows, below the faulty one
PILOT_DAYS = 2
SIGNALS = {"pressure_mean": "Pen pressure", "total_time": "Time taken", "mean_speed_on_paper": "Writing speed"}


class Refused(ValueError):
    pass


def now() -> datetime:
    return datetime.now(UTC)


def stamp(t: datetime | None = None) -> str:
    return (t or now()).isoformat(timespec="seconds")


def log(ws, who, what, site=None):
    """Append-only history. Each entry carries the hash of the one before, so edits show."""
    prev = ws["history"][-1]["hash"] if ws["history"] else ""
    entry = {"n": len(ws["history"]) + 1, "at": stamp(), "who": who, "what": what, "site": site}
    ws["history"].append(entry | {"hash": hashlib.sha256((prev + json.dumps(entry, sort_keys=True)).encode()).hexdigest()})


def history_intact(ws) -> bool:
    prev = ""
    for e in ws["history"]:
        body = {k: v for k, v in e.items() if k != "hash"}
        if hashlib.sha256((prev + json.dumps(body, sort_keys=True)).encode()).hexdigest() != e["hash"]:
            return False
        prev = e["hash"]
    return True


def site(ws, sid) -> dict:
    s = next((s for s in ws["sites"] if s["id"] == sid), None)
    if not s:
        raise Refused("That site does not exist.")
    return s


# ---------- devices ----------
def version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4]) or (0,)


def device_faults(d: dict) -> list[str]:
    out = []
    if not d["encrypted"]:
        out.append("Storage is not encrypted")
    if not d["screen_lock"]:
        out.append("No screen lock")
    if not d["managed"]:
        out.append("Not enrolled in device management")
    low = POLICY["min_os"].get(d["os"])
    if not low:
        out.append(f"{d['os']} is not a supported system")
    elif version_tuple(d["os_version"]) < version_tuple(low):
        out.append(f"{d['os']} {d['os_version']} is older than {low}")
    if now() - datetime.fromisoformat(d["seen"]) > timedelta(days=POLICY["max_days_silent"]):
        out.append(f"Not seen for more than {POLICY['max_days_silent']} days")
    return out


def add_device(ws, sid, report: dict, who):
    s = site(ws, sid)
    tag = report["asset_tag"].strip().upper()
    old = next((d for d in ws["devices"] if d["asset_tag"] == tag), None)
    if old and old["site"] != sid:
        raise Refused(f"{tag} is registered at {site(ws, old['site'])['name']}. Move it there first, or use another tag.")
    row = report | {"asset_tag": tag, "site": sid, "seen": stamp()}
    if old:
        old.update(row)
    else:
        ws["devices"].append(row)
    faults = device_faults(row)
    log(ws, who, f"{tag} {'updated' if old else 'added'}: {'compliant' if not faults else '; '.join(faults)}", s["id"])


def fix_device(ws, tag, who):
    d = next((d for d in ws["devices"] if d["asset_tag"] == tag), None)
    if not d:
        raise Refused("That device does not exist.")
    low = POLICY["min_os"].get(d["os"])
    if not low:
        raise Refused(f"{d['os']} cannot be brought into policy. Replace the device.")
    if version_tuple(d["os_version"]) < version_tuple(low):
        d["os_version"] = low
    d.update(encrypted=True, screen_lock=True, managed=True, seen=stamp())
    log(ws, who, f"{tag} brought into policy (simulated management command)", d["site"])


# ---------- readiness ----------
def auto_check(ws, s, cid) -> tuple[bool, str]:
    if cid == "devices":
        own = [d for d in ws["devices"] if d["site"] == s["id"]]
        bad = [d for d in own if device_faults(d)]
        return len(own) >= 2 and not bad, f"{len(own)} enrolled, {len(bad)} with faults"
    if cid == "transfer":
        good = [t for t in ws["transfers"] if t["site"] == s["id"] and t["state"] == "received"]
        return bool(good), f"{len(good)} received and verified"
    t = s.get("install_test")
    ok = bool(t and t["version"] == s["planned"] and t["ok"])
    return ok, f"Release {t['version']} {'passed' if t['ok'] else 'failed'}" if t else "Not run yet"


def readiness(ws, s) -> dict:
    rows = []
    for c in CHECK.values():
        if c["auto"]:
            ok, note = auto_check(ws, s, c["id"])
            rows.append(c | {"done": ok, "note": note})
        else:
            got = s["checks"].get(c["id"])
            rows.append(
                c | {"done": bool(got), "note": got["note"] if got else "", "by": got and got["by"], "at": got and got["at"]}
            )
    return {"checks": rows, "done": sum(r["done"] for r in rows), "total": len(rows), "ready": all(r["done"] for r in rows)}


def sign_check(ws, sid, cid, note, who):
    s = site(ws, sid)
    if cid not in CHECK:
        raise Refused("That check does not exist.")
    if CHECK[cid]["auto"]:
        raise Refused("This check is worked out from the system. It cannot be signed by hand.")
    if len(note.strip()) < 5:
        raise Refused("Please say what the evidence is.")
    s["checks"][cid] = {"note": note.strip(), "by": who, "at": stamp()}
    log(ws, who, f"Signed: {CHECK[cid]['title']}. Evidence: {note.strip()}", sid)


def reopen_check(ws, sid, cid, who):
    s = site(ws, sid)
    if not s["checks"].pop(cid, None):
        raise Refused("That check is not signed.")
    log(ws, who, f"Reopened: {CHECK[cid]['title']}", sid)


def plan(ws, s, version, who):
    if s["planned"] != version:
        s["past"][s["planned"]] = {c: s["checks"].pop(c) for c in PER_RELEASE if c in s["checks"]}
        s["planned"] = version
        s["install_test"] = None
        log(ws, who, f"Release {version} planned. Safety and install checks reopened.", s["id"])


def install_test(ws, sid, who):
    s = site(ws, sid)
    rel = model.release(s["planned"])
    if ws["tampered"] == s["planned"]:
        rel = json.loads(json.dumps(rel))
        rel["body"]["threshold"] = 0.9
    rows = model.install_checks(rel)
    s["install_test"] = {"version": s["planned"], "ok": all(r["ok"] for r in rows), "rows": rows, "at": stamp()}
    log(ws, who, f"Install test of {s['planned']}: {'passed' if s['install_test']['ok'] else 'FAILED'}", sid)


def tamper(ws, version, on, who):
    if on and not model.release(version):
        raise Refused("That release does not exist.")
    ws["tampered"] = version if on else None
    log(ws, who, f"Drill: package {version} altered in transit" if on else "Drill ended: package restored")


# ---------- rollout ----------
def open_rollout(ws):
    return next((r for r in ws["rollouts"] if r["state"] in ("pilot", "held", "expanding")), None)


def start_rollout(ws, version, pilot, reason, who, approver):
    if not model.release(version):
        raise Refused("That release does not exist.")
    if open_rollout(ws):
        raise Refused("Finish the open rollout first. One change at a time keeps the cause of a problem clear.")
    if who.strip().lower() == approver.strip().lower():
        raise Refused("The approver must be a different person from the requester.")
    s = site(ws, pilot)
    if s["running"] == version:
        raise Refused(f"{s['name']} already runs {version}.")
    ws["rollouts"].append(
        {
            "id": f"CHG-{len(ws['rollouts']) + 1:03}",
            "version": version,
            "pilot": pilot,
            "reason": reason,
            "by": who,
            "approver": approver,
            "state": "pilot",
            "at": stamp(),
            "sites": [],
            "hold": None,
        }
    )
    log(ws, who, f"Rollout of {version} opened, approved by {approver}. Pilot: {s['name']}", pilot)
    plan(ws, s, version, who)


def pilot_days(ws, r) -> int:
    return sum(d["version"] == r["version"] and d["ok"] for d in site(ws, r["pilot"])["days"][-PILOT_DAYS:])


def install(ws, sid, who):
    s, r = site(ws, sid), open_rollout(ws)
    if not r:
        raise Refused("Open a rollout first.")
    if r["state"] == "held":
        raise Refused(f"The rollout is on hold: {r['hold']}")
    if r["state"] == "pilot" and sid != r["pilot"]:
        raise Refused(f"Only the pilot site can install until the pilot has run {PILOT_DAYS} clean clinic days.")
    if s["running"] == r["version"]:
        raise Refused(f"{s['name']} already runs {r['version']}.")
    plan(ws, s, r["version"], who)
    ready = readiness(ws, s)
    if not ready["ready"]:
        missing = [c["title"] for c in ready["checks"] if not c["done"]]
        return {"installed": False, "missing": missing}
    s.update(previous=s["running"], running=r["version"], state="live")
    r["sites"].append(sid)
    log(ws, who, f"Release {r['version']} installed ({r['id']})", sid)
    return {"installed": True, "missing": []}


def expand(ws, who):
    r = open_rollout(ws)
    if not r or r["state"] != "pilot":
        raise Refused("There is no pilot to expand.")
    if r["pilot"] not in r["sites"]:
        raise Refused("The pilot site has not installed the release yet.")
    if pilot_days(ws, r) < PILOT_DAYS:
        raise Refused(f"The pilot needs {PILOT_DAYS} clean clinic days in a row. It has {pilot_days(ws, r)}.")
    r["state"] = "expanding"
    log(ws, who, f"Pilot of {r['version']} accepted. Other sites may install.")


def close_rollout(ws, who):
    r = open_rollout(ws)
    if not r or r["state"] != "expanding":
        raise Refused("Only an expanding rollout can be closed.")
    r.update(state="complete", closed=stamp())
    log(ws, who, f"{r['id']} closed. Installed at {len(r['sites'])} sites.")


def rollback(ws, sid, who):
    s = site(ws, sid)
    if not s["running"]:
        raise Refused("Nothing is running at this site.")
    bad, back = s["running"], s["previous"]
    s.update(running=back, previous=None, state="live" if back else "preparing", planned=back or bad, install_test=None)
    if back:  # the sign-offs given for the earlier release apply again
        for c in PER_RELEASE:
            s["checks"].pop(c, None)
        s["checks"] |= s["past"].get(back, {})
        install_test(ws, sid, who)
    log(ws, who, f"Rolled back from {bad} to {back or 'no release (paper procedure)'}", sid)
    r = open_rollout(ws)
    if r and r["version"] == bad and sid in r["sites"]:
        r["sites"].remove(sid)
        if not r["sites"]:
            r.update(state="withdrawn", closed=stamp())
            log(ws, who, f"{r['id']} withdrawn. No site runs {bad}.")


# ---------- clinic days and monitoring ----------
def watch(s) -> dict | None:
    """Compare the latest assessments at a site with what the release saw in training."""
    if not s["running"]:
        return None
    seen = [a for d in s["days"] if d["version"] == s["running"] and d["epoch"] == s["epoch"] for a in d["people"]][-WINDOW:]
    if len(seen) < DAY:
        return {"n": len(seen), "ok": True, "signals": []}
    ref, body = model.people()["reference"], model.release(s["running"])["body"]
    scores = np.histogram([a["score"] for a in seen], model.SCORE_EDGES)[0]
    signals = [
        {
            "key": "score",
            "name": "Scores",
            "psi": model.psi(body["reference_scores"], scores),
            "seen": scores.tolist(),
            "expected": body["reference_scores"],
        }
    ]
    for k, name in SIGNALS.items():
        bins = np.bincount(np.searchsorted(ref[k]["edges"], [a[k] for a in seen]), minlength=5)
        signals.append(
            {
                "key": k,
                "name": name,
                "psi": model.psi(np.array(ref[k]["share"]) * 114, bins),
                "seen": bins.tolist(),
                "expected": ref[k]["share"],
            }
        )
    for x in signals:
        x.update(psi=round(x["psi"], 2), ok=x["psi"] <= STOP)
    return {"n": len(seen), "ok": all(x["ok"] for x in signals), "signals": signals}


def clinic_day(ws, who, seed=None):
    live = [s for s in ws["sites"] if s["running"]]
    if not live:
        raise Refused("No site is live yet. Install a release first.")
    ws["day"] += 1
    p, rng = model.people(), np.random.default_rng(seed if seed is not None else secrets.randbits(32))
    for s in live:
        rows = p["rows"][rng.permutation(len(p["rows"]))[:DAY]].copy()
        if s["condition"] == "sensor":  # drill: a tablet update halves the pressure reading
            rows[:, [f.startswith("pressure_mean") for f in p["features"]]] /= 2
        if s["condition"] == "offline":
            s["days"].append(
                {"day": ws["day"], "version": s["running"], "epoch": s["epoch"], "people": [], "waiting": DAY, "ok": False}
            )
            raise_incident(
                ws,
                s["id"],
                "Clinic cannot reach the hub",
                f"{DAY} assessments are held on the tablets and will be sent when the link returns.",
                "clinic slowed",
                "clinic running now",
                "Monitoring",
                key=f"offline-{s['id']}",
            )
            continue
        scores = model.score_people(model.release(s["running"])["body"], rows)
        seen = {k: np.log1p(rows[:, [f.rstrip("0123456789") == k for f in p["features"]]]).mean(1) for k in SIGNALS}
        s["days"].append(
            {
                "day": ws["day"],
                "version": s["running"],
                "epoch": s["epoch"],
                "waiting": 0,
                "ok": True,
                "people": [
                    {"score": round(float(v), 4)} | {k: round(float(seen[k][i]), 4) for k in SIGNALS}
                    for i, v in enumerate(scores)
                ],
            }
        )
        s["days"] = s["days"][-12:]
        w = watch(s)
        s["days"][-1]["ok"] = w["ok"]
        if not w["ok"]:
            bad = [x["name"].lower() for x in w["signals"] if not x["ok"]]
            r = open_rollout(ws)
            if r and s["id"] in r["sites"] and r["state"] != "held":
                r.update(state="held", hold=f"{', '.join(bad)} outside the expected range at {s['name']}")
                log(ws, "Monitoring", f"{r['id']} put on hold automatically", s["id"])
            raise_incident(
                ws,
                s["id"],
                f"Unexpected {' and '.join(bad)} on release {s['running']}",
                "Use the paper procedure. Do not act on scores from this site until the cause is known.",
                "clinic stopped",
                "clinic running now",
                "Monitoring",
                key=f"drift-{s['id']}-{s['running']}",
            )
    log(ws, who, f"Clinic day {ws['day']} run at {len(live)} sites (simulated, held-out people)")


def set_condition(ws, sid, condition, who):
    s = site(ws, sid)
    was, s["condition"] = s["condition"], condition
    if condition == "normal" and was != "normal":
        s["epoch"] += 1  # start a fresh monitoring window after a fix
        held = sum(d["waiting"] for d in s["days"])
        for d in s["days"]:
            d["waiting"] = 0
        log(ws, who, "Cause fixed. Monitoring window restarted." + (f" {held} held assessments sent." if held else ""), sid)
    elif condition != was:
        log(
            ws,
            who,
            {"sensor": "Drill: tablet update changes pen pressure", "offline": "Drill: network link lost"}[condition],
            sid,
        )


# ---------- incidents ----------
def priority(impact, urgency) -> str:
    return f"P{min(4, max(1, IMPACT[impact] + URGENCY[urgency] - 1))}"


def raise_incident(ws, sid, title, detail, impact, urgency, who, key=None):
    site(ws, sid)
    if key and any(i.get("key") == key and i["state"] != "resolved" for i in ws["incidents"]):
        return
    p = priority(impact, urgency)
    ws["incidents"].append(
        {
            "id": f"INC-{len(ws['incidents']) + 1:03}",
            "key": key,
            "site": sid,
            "title": title,
            "detail": detail,
            "impact": impact,
            "urgency": urgency,
            "priority": p,
            "state": "open",
            "owner": None,
            "at": stamp(),
            "due": stamp(now() + timedelta(hours=TARGET_HOURS[p])),
            "notes": [],
            "cause": None,
            "fix": None,
        }
    )
    log(ws, who, f"{ws['incidents'][-1]['id']} raised ({p}): {title}", sid)


def update_incident(ws, ident, action, text, who):
    i = next((i for i in ws["incidents"] if i["id"] == ident), None)
    if not i:
        raise Refused("That incident does not exist.")
    if i["state"] == "resolved":
        raise Refused("This incident is resolved. Raise a new one if it has come back.")
    if action == "take":
        i.update(owner=who, state="in progress")
        text = f"{who} is handling this"
    elif len(text.strip()) < 5:
        raise Refused("Please write a few words.")
    elif action == "resolve":
        if not i["owner"]:
            raise Refused("Someone needs to own the incident before it can be resolved.")
        if not i["cause"]:
            raise Refused("Record the cause before resolving.")
        i.update(fix=text.strip(), state="resolved", resolved=stamp())
    elif action == "cause":
        i["cause"] = text.strip()
    i["notes"].append({"at": stamp(), "by": who, "kind": action, "text": text.strip()})
    log(
        ws,
        who,
        f"{ident} {dict(take='taken', note='note', cause='cause recorded', resolve='resolved')[action]}: {text.strip()}",
        i["site"],
    )


# ---------- transfers ----------
def do_transfer(ws, sid, name, blob, who) -> dict:
    s = site(ws, sid)
    head, rows = transfer.parse(blob)
    digest = hashlib.sha256(blob).hexdigest()
    if any(t["site"] == sid and t["source"] == digest and t["state"] == "received" for t in ws["transfers"]):
        raise Refused("This exact file has already been received from this site.")
    found = transfer.scan(head, rows)
    row = {
        "id": f"TRF-{len(ws['transfers']) + 1:03}",
        "site": sid,
        "name": name,
        "at": stamp(),
        "records": len(rows),
        "source": digest,
        "findings": found[:50],
        "found": len(found),
        "state": "blocked",
        "checks": [],
        "manifest": None,
        "preview": [],
    }
    if not found:
        box, manifest = transfer.send(head, rows, bytes.fromhex(ws["key"]))
        plain, checks = transfer.receive(box, manifest, bytes.fromhex(ws["key"]))
        row.update(
            manifest=manifest,
            checks=checks,
            state="received" if all(c["ok"] for c in checks) else "failed",
            preview=plain.decode().splitlines()[:4],
        )
    ws["transfers"].append(row)
    log(
        ws,
        who,
        f"{row['id']} {row['state']}: {len(rows)} records" + (f", {len(found)} possible identifiers" if found else ""),
        s["id"],
    )
    return row


# ---------- views ----------
def hazards(ws) -> list[dict]:
    live = [s for s in ws["sites"] if s["running"]]
    drift = [s["name"] for s in live if not (watch(s) or {"ok": True})["ok"]]
    blocked = sum(t["state"] == "blocked" for t in ws["transfers"])
    opened = sum(i["state"] != "resolved" for i in ws["incidents"])
    evidence = {
        "releases": (
            all(s["install_test"] is None or s["install_test"]["ok"] for s in ws["sites"]),
            f"{sum(bool(s['install_test'] and s['install_test']['ok']) for s in ws['sites'])} sites passed the install test",
        ),
        "monitoring": (not drift, "Outside range at " + ", ".join(drift) if drift else f"{len(live)} live sites within range"),
        "transfers": (True, f"{blocked} files blocked, {sum(t['state'] == 'received' for t in ws['transfers'])} received clean"),
        "incidents": (not opened, f"{opened} incidents open"),
        "training": (
            all("training" in s["checks"] for s in live),
            f"Training signed at {sum('training' in s['checks'] for s in ws['sites'])} sites",
        ),
    }
    return [
        {
            "id": h[0],
            "hazard": h[1],
            "harm": h[2],
            "severity": h[3],
            "before": h[3] * h[4],
            "control": h[5],
            "after": h[3] * h[6],
            "ok": evidence[h[7]][0],
            "evidence": evidence[h[7]][1],
        }
        for h in HAZARDS
    ]


def view(ws) -> dict:
    r = open_rollout(ws)
    return {
        "day": ws["day"],
        "kind": ws["kind"],
        "tampered": ws["tampered"],
        "policy": POLICY,
        "stop": STOP,
        "pilot_days_needed": PILOT_DAYS,
        "sites": [
            {
                k: s[k]
                for k in ("id", "name", "nation", "note", "running", "previous", "planned", "state", "condition", "install_test")
            }
            | {
                "readiness": readiness(ws, s),
                "watch": watch(s),
                "days": [
                    {
                        "day": d["day"],
                        "version": d["version"],
                        "ok": d["ok"],
                        "waiting": d["waiting"],
                        "people": len(d["people"]),
                        "mean": round(float(np.mean([a["score"] for a in d["people"]])), 3) if d["people"] else None,
                    }
                    for d in s["days"]
                ],
            }
            for s in ws["sites"]
        ],
        "devices": [d | {"faults": device_faults(d)} for d in ws["devices"]],
        "releases": [
            {k: x["body"][k] for k in ("version", "note", "metrics")}
            | {"sha256": x["sha256"], "inputs": len(x["body"]["features"])}
            for x in model.bundle()["releases"]
        ],
        "rollouts": ws["rollouts"][::-1],
        "rollout": r and r | {"clean_days": pilot_days(ws, r)},
        "incidents": ws["incidents"][::-1],
        "transfers": ws["transfers"][::-1],
        "hazards": hazards(ws),
        "history": ws["history"][::-1][:80],
        "history_intact": history_intact(ws),
        "options": {"impact": list(IMPACT), "urgency": list(URGENCY), "os": list(POLICY["min_os"])},
    }


# ---------- starting points ----------
def blank(kind="blank") -> dict:
    return {
        "kind": kind,
        "day": 0,
        "key": secrets.token_hex(32),
        "tampered": None,
        "devices": [],
        "rollouts": [],
        "incidents": [],
        "transfers": [],
        "history": [],
        "sites": [
            {
                "id": i,
                "name": n,
                "nation": c,
                "note": t,
                "state": "preparing",
                "running": None,
                "previous": None,
                "planned": "1.0.0",
                "checks": {},
                "install_test": None,
                "condition": "normal",
                "epoch": 0,
                "days": [],
                "past": {},
            }
            for i, n, c, t in SITES
        ],
    }


def sample_csv(clean=True) -> bytes:
    head = "study_id,visit,task_seconds,pen_pressure,note"
    rows = [
        f"BHC-{100 + i},{1 + i % 2},{41 + i * 3 % 17},{1500 + i * 37 % 300},{'glasses worn' if i % 4 == 0 else ''}"
        for i in range(12)
    ]
    if not clean:  # 943 476 5919 is the widely published NHS example number; the phone number is from Ofcom's drama range
        rows[3] = rows[3].rsplit(",", 1)[0] + ",NHS 943 476 5919 rang to rebook"
        rows[8] = rows[8].rsplit(",", 1)[0] + ",daughter on 07700 900123"
    return "\n".join([head, *rows]).encode()


def sample() -> dict:
    """A programme part-way through: 1.0.0 is live at four sites, others are getting ready."""
    ws, who = blank("sample"), "Sample data"
    kit = [("iPadOS", "18.1", "tablet"), ("Windows", "10.0.26100", "laptop"), ("Android", "15", "wearable hub")]
    for n, s in enumerate(ws["sites"]):
        for k, (os, ver, form) in enumerate(kit[: 3 if n % 3 == 0 else 2]):
            add_device(
                ws,
                s["id"],
                {
                    "asset_tag": f"CR-{n + 1:02}{k + 1}",
                    "form": form,
                    "os": os,
                    "os_version": ver,
                    "encrypted": True,
                    "screen_lock": True,
                    "managed": True,
                },
                who,
            )
        done = [c for c in CHECK.values() if not c["auto"]]
        for c in done[: [10, 10, 10, 10, 8, 7, 5, 4, 3, 1][n]]:
            sign_check(ws, s["id"], c["id"], f"Example evidence for {s['name']}", who)
        if n < 6:
            do_transfer(ws, s["id"], "test-transfer.csv", sample_csv() + f"\nBHC-9{n},1,50,1600,".encode(), who)
        if n < 4:
            install_test(ws, s["id"], who)
            s.update(running="1.0.0", state="live")
    ws["devices"][10].update(encrypted=False)
    ws["devices"][13].update(
        os_version="13" if ws["devices"][13]["os"] == "Android" else "16.7" if "OS" in ws["devices"][13]["os"] else "10.0.19045"
    )
    ws["devices"][17].update(seen=stamp(now() - timedelta(days=16)))
    ws["rollouts"].append(
        {
            "id": "CHG-001",
            "version": "1.0.0",
            "pilot": "s01",
            "reason": "First release",
            "by": who,
            "approver": "Example approver",
            "state": "complete",
            "at": stamp(),
            "closed": stamp(),
            "sites": ["s01", "s02", "s03", "s04"],
            "hold": None,
        }
    )
    for k in range(3):
        clinic_day(ws, who, seed=11 + k)
    raise_incident(
        ws,
        "s06",
        "Tablet will not join the clinic Wi-Fi",
        "Room 2 only. Certificate prompt appears.",
        "one person or device",
        "before the next clinic",
        who,
    )
    return ws
