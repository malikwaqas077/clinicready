import io
import json
import subprocess
import zipfile

import numpy as np
import pytest
from cryptography.exceptions import InvalidTag
from fastapi.testclient import TestClient

from clinicready import model, service, transfer
from clinicready.catalogue import CHECKS
from clinicready.config import settings


@pytest.fixture(scope="session")
def http(tmp_path_factory):
    settings.data = tmp_path_factory.mktemp("data")
    from clinicready.api import app

    return TestClient(app)


class Console:
    def __init__(self, http, kind):
        r = http.post("/api/workspaces", json={"kind": kind}).json()
        self.http, self.head, self.view = http, {"X-Workspace": r["id"]}, r["view"]

    def do(self, path, expect=200, **body):
        r = self.http.post(f"/api/{path}", json={"who": "Waqas"} | body, headers=self.head)
        assert r.status_code == expect, r.text
        if expect == 200:
            self.view = r.json()["view"]
            return r.json()["result"]
        return r.json()["detail"]

    def upload(self, sid, blob, name="visit.csv", expect=200):
        r = self.http.post(f"/api/sites/{sid}/transfers?who=Waqas", files={"file": (name, blob)}, headers=self.head)
        assert r.status_code == expect, r.text
        if expect == 200:
            self.view = r.json()["view"]
        return r.json()["result"] if expect == 200 else r.json()["detail"]

    def site(self, sid):
        return next(s for s in self.view["sites"] if s["id"] == sid)

    def prepare(self, sid):
        for k in range(2):
            self.do(
                f"sites/{sid}/devices",
                asset_tag=f"{sid}-{k}",
                os="iPadOS",
                os_version="18.0",
                encrypted=True,
                screen_lock=True,
                managed=True,
            )
        for c in CHECKS:
            if not c[5]:
                self.do(f"sites/{sid}/checks/{c[0]}", note="Tested on the day")
        self.upload(sid, service.sample_csv())
        self.do(f"sites/{sid}/install-test")

    def resign(self, sid):
        for c in ("dcb0129", "dcb0160"):
            self.do(f"sites/{sid}/checks/{c}", note="Reviewed for this release")
        self.do(f"sites/{sid}/install-test")


@pytest.fixture
def blank(http):
    return Console(http, "blank")


@pytest.fixture
def sample(http):
    return Console(http, "sample")


# ---------- model packages ----------
def test_every_release_verifies_and_a_changed_one_does_not():
    for r in model.bundle()["releases"]:
        assert all(c["ok"] for c in model.install_checks(r))
    bad = json.loads(json.dumps(model.release("1.1.0")))
    bad["body"]["bias"] += 0.01
    assert [c["ok"] for c in model.install_checks(bad)] == [False, False, False]


def test_published_metrics_can_be_recomputed():
    p, y = model.people(), np.array(model.people()["label"])
    b = model.release("1.1.0")["body"]
    s = model.score_people(b, p["rows"])
    pairs = s[y == 1][:, None] - s[y == 0][None]
    assert round(float((pairs > 0).mean() + (pairs == 0).mean() / 2), 3) == b["metrics"]["auc"]


def test_faulty_release_scores_everyone_low():
    assert (model.score_people(model.release("1.2.0")["body"], model.people()["rows"]) < 0.2).all()


def test_monitoring_limit_separates_sound_and_faulty_releases():
    alarms = 0
    for seed in range(150):
        ws = service.blank()
        service.site(ws, "s01").update(running="1.1.0", state="live")
        for d in range(3):
            service.clinic_day(ws, "t", seed=seed * 10 + d)
        alarms += bool(ws["incidents"])
    assert alarms <= 5
    ws = service.blank()
    service.site(ws, "s01").update(running="1.2.0", state="live")
    service.clinic_day(ws, "t", seed=1)
    assert ws["incidents"]


# ---------- readiness and rollout ----------
def test_blank_programme_reaches_a_live_site(blank):
    assert "No site is live" in blank.do("clinic-day", 409)
    blank.do("rollouts", version="1.0.0", pilot="s03", approver="Priya")
    r = blank.do("sites/s03/install")
    assert not r["installed"] and len(r["missing"]) == len(CHECKS)
    blank.prepare("s03")
    assert blank.do("sites/s03/install")["installed"]
    assert "Only the pilot" in blank.do("sites/s01/install", 409)
    assert "2 clean" in blank.do("rollouts/expand", 409)
    for _ in range(2):
        blank.do("clinic-day")
    blank.do("rollouts/expand")
    blank.prepare("s01")
    assert blank.do("sites/s01/install")["installed"]
    blank.do("rollouts/close")
    assert blank.view["rollouts"][0]["state"] == "complete"


def test_automatic_checks_cannot_be_signed_and_evidence_is_needed(blank):
    assert "cannot be signed" in blank.do("sites/s01/checks/devices", 409, note="Trust me please")
    assert "evidence" in blank.do("sites/s01/checks/dpia", 409, note="ok")
    blank.do("sites/s01/checks/dpia", note="DPIA 14 approved")
    blank.do("sites/s01/checks/dpia/reopen")
    assert not next(c for c in blank.site("s01")["readiness"]["checks"] if c["id"] == "dpia")["done"]


def test_requester_cannot_approve_and_changes_run_one_at_a_time(sample):
    assert "different person" in sample.do("rollouts", 409, version="1.1.0", pilot="s01", approver=" waqas ")
    sample.do("rollouts", version="1.1.0", pilot="s01", approver="Priya")
    assert "open rollout" in sample.do("rollouts", 409, version="1.2.0", pilot="s02", approver="Priya")


def test_a_new_release_reopens_the_safety_checks(sample):
    sample.do("rollouts", version="1.1.0", pilot="s01", approver="Priya")
    assert {c["id"] for c in sample.site("s01")["readiness"]["checks"] if not c["done"]} >= {"dcb0129", "dcb0160", "install"}


def test_faulty_release_is_held_then_rolled_back(sample):
    fix_all(sample, "s01")
    sample.do("rollouts", version="1.2.0", pilot="s01", approver="Priya")
    sample.resign("s01")
    assert sample.site("s01")["install_test"]["ok"]  # intact, signed, and still wrong
    assert sample.do("sites/s01/install")["installed"]
    sample.do("clinic-day")
    assert sample.view["rollout"]["state"] == "held"
    inc = next(i for i in sample.view["incidents"] if "1.2.0" in i["title"])
    assert inc["priority"] == "P1"
    assert "on hold" in sample.do("sites/s02/install", 409)
    sample.do("sites/s01/rollback")
    s = sample.site("s01")
    assert s["running"] == "1.0.0" and s["readiness"]["ready"] and sample.view["rollouts"][0]["state"] == "withdrawn"
    assert "own the incident" in sample.do(f"incidents/{inc['id']}", 409, action="resolve", text="Rolled back")
    sample.do(f"incidents/{inc['id']}", action="take")
    assert "cause" in sample.do(f"incidents/{inc['id']}", 409, action="resolve", text="Rolled back")
    sample.do(f"incidents/{inc['id']}", action="cause", text="Times divided by 1000 twice")
    sample.do(f"incidents/{inc['id']}", action="resolve", text="Rolled back to 1.0.0")
    assert "is resolved" in sample.do(f"incidents/{inc['id']}", 409, action="note", text="One more thing")


def fix_all(c, sid):
    for d in c.view["devices"]:
        if d["site"] == sid and d["faults"]:
            c.do(f"devices/{d['asset_tag']}/fix")


def test_tampered_package_fails_the_install_test(sample):
    sample.do("tamper", version="1.0.0", on=True)
    sample.do("sites/s05/install-test")
    assert not sample.site("s05")["install_test"]["ok"]
    sample.do("tamper", version="1.0.0", on=False)
    sample.do("sites/s05/install-test")
    assert sample.site("s05")["install_test"]["ok"]


def test_drills_for_sensor_and_network(sample):
    sample.do("sites/s02/condition", condition="sensor")
    sample.do("sites/s03/condition", condition="offline")
    sample.do("clinic-day")
    sample.do("clinic-day")
    w = {x["key"]: x["ok"] for x in sample.site("s02")["watch"]["signals"]}
    assert not w["pressure_mean"] and w["total_time"]
    assert sum(d["waiting"] for d in sample.site("s03")["days"]) == 40
    assert sum("cannot reach" in i["title"] for i in sample.view["incidents"]) == 1
    for s in ("s02", "s03"):
        sample.do(f"sites/{s}/condition", condition="normal")
    sample.do("clinic-day")
    assert sample.site("s02")["watch"]["ok"] and not sum(d["waiting"] for d in sample.site("s03")["days"])


# ---------- devices ----------
def test_device_policy(blank):
    good = dict(asset_tag="ab-1", os="Windows", os_version="10.0.26100", encrypted=True, screen_lock=True, managed=True)
    blank.do("sites/s01/devices", **good)
    blank.do("sites/s01/devices", **good | dict(asset_tag="ab-2", os_version="10.0.19045", encrypted=False))
    faults = {d["asset_tag"]: d["faults"] for d in blank.view["devices"]}
    assert faults["AB-1"] == [] and len(faults["AB-2"]) == 2
    assert "registered at Northmoor" in blank.do("sites/s02/devices", 409, **good)
    blank.do("devices/AB-2/fix")
    assert not any(d["faults"] for d in blank.view["devices"])
    blank.do("sites/s01/devices", 422, **good | dict(os_version="latest"))


def test_the_shell_agent_output_is_accepted(blank):
    out = subprocess.run([settings.agents / "endpoint-check.sh", "CI-01"], capture_output=True, text=True, check=True).stdout
    blank.do("sites/s01/devices", **json.loads(out))
    assert blank.view["devices"][0]["asset_tag"] == "CI-01"


# ---------- transfers ----------
def test_identifiers_block_a_file_and_are_not_repeated(blank):
    r = blank.upload("s01", service.sample_csv(clean=False))
    assert r["state"] == "blocked" and {f["why"] for f in r["findings"]} == {"Valid NHS, CHI or H&C number", "UK phone number"}
    text = json.dumps(blank.view)
    assert "943 476" not in text and "900123" not in text


@pytest.mark.parametrize(
    "cell,hit",
    [
        ("9434765919", True),
        ("9434765918", False),
        ("someone@example.org", True),
        ("EX4 4QJ", True),
        ("pressure 1500", False),
        ("2026-12-29", False),
        ("0.9434765919", False),
    ],
)
def test_scan(cell, hit):
    assert bool(transfer.scan(["study_id", "note"], [["A1", cell]])) is hit


def test_clean_file_arrives_with_pseudonyms_and_cannot_be_sent_twice(blank):
    r = blank.upload("s01", service.sample_csv())
    assert r["state"] == "received" and all(c["ok"] for c in r["checks"]) and "BHC-100" not in "".join(r["preview"])
    assert "already been received" in blank.upload("s01", service.sample_csv(), expect=409)


def test_altered_transfer_is_rejected():
    head, rows = transfer.parse(service.sample_csv())
    box, manifest = transfer.send(head, rows, b"k" * 32)
    with pytest.raises(InvalidTag):
        transfer.receive(box[:-1] + bytes([box[-1] ^ 1]), manifest, b"k" * 32)
    with pytest.raises(InvalidTag):
        transfer.receive(box, manifest | {"records": 11}, b"k" * 32)


@pytest.mark.parametrize(
    "blob",
    [b"", b"study_id\n", b"name,x\n1,2\n", b"study_id,a,a\n1,2,3\n", b"study_id,a\n1\n", b"study_id,a\n,2\n", b"\xff\xfe\x00"],
)
def test_bad_files_are_explained(blank, blob):
    assert len(blank.upload("s01", blob, expect=422)) > 10


# ---------- documents, history, limits ----------
def test_evidence_pack_and_playbook(sample):
    z = zipfile.ZipFile(io.BytesIO(sample.http.get("/api/evidence.zip", headers=sample.head).content))
    assert len([n for n in z.namelist() if n.startswith("playbooks/")]) == 10 and json.loads(z.read("history.json"))["intact"]
    sample.do("sites/s01/checks/support", note="<script>alert(1)</script>")
    page = sample.http.get("/api/sites/s01/playbook", headers=sample.head).text
    assert "<script>" not in page and "&lt;script&gt;" in page
    assert sample.http.get("/api/assets.csv", headers=sample.head).text.count("\n") == len(sample.view["devices"]) + 1


def test_formulas_are_neutralised():
    from clinicready.documents import sheet

    assert "'=1+1" in sheet(["a"], [["=1+1"]])


def test_history_shows_edits():
    ws = service.sample()
    assert service.history_intact(ws)
    ws["history"][3]["what"] = "Nothing to see"
    assert not service.history_intact(ws)


def test_workspaces_are_separate_and_refusals_leave_no_trace(http, sample, blank):
    before = len(sample.view["history"])
    sample.do("rollouts", 409, version="1.1.0", pilot="nowhere", approver="Priya")
    assert len(http.get("/api/view", headers=sample.head).json()["history"]) == before
    assert not blank.view["devices"] and sample.view["devices"]
    assert http.get("/api/view", headers={"X-Workspace": "0" * 32}).status_code == 404
    assert http.get("/api/view", headers={"X-Workspace": "../etc"}).status_code == 400
    assert http.get("/api/health").json()["ok"] and http.get("/").status_code == 200


def test_pseudonyms_never_look_like_identifiers():
    head, rows = transfer.parse(service.sample_csv())
    for n in range(2000):
        key = n.to_bytes(32, "big")
        _, checks = transfer.receive(*transfer.send(head, rows, key), key)
        assert all(c["ok"] for c in checks)
