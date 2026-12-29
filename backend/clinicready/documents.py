"""Site playbook and evidence pack, written from the live state of the workspace."""

import csv
import hashlib
import io
import json
import zipfile
from html import escape

from . import service
from .catalogue import CHECKS

CSS = (
    "body{font:15px/1.5 system-ui,sans-serif;max-width:820px;margin:32px auto;padding:0 20px;color:#16232b}h1{font-size:26px}h2{font-size:18px;"
    "margin-top:28px;border-bottom:1px solid #c9d3d8;padding-bottom:4px}table{border-collapse:collapse;width:100%}td,th{text-align:left;"
    "padding:6px 8px;border-bottom:1px solid #dfe6e9;vertical-align:top}.w{background:#fff4d6;padding:10px 14px}li{margin:4px 0}"
    "@media print{body{margin:0}}"
)


def table(head, rows) -> str:
    cells = "".join("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{''.join(f'<th>{escape(h)}</th>' for h in head)}</tr>{cells}</table>" if rows else "<p>None recorded.</p>"


def playbook(ws, sid) -> str:
    s = service.site(ws, sid)
    ready = service.readiness(ws, s)
    own = [d for d in ws["devices"] if d["site"] == sid]
    contact = s["checks"].get("support", {}).get("note", "Not agreed yet")
    opened = [i for i in ws["incidents"] if i["site"] == sid and i["state"] != "resolved"]
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>{escape(s["name"])} playbook</title><style>{
        CSS
    }</style>
<h1>{escape(s["name"])} site playbook</h1><p>{escape(s["nation"])}. {escape(s["note"])}</p>
<p class="w">Demonstration document. The site is invented. Not for clinical use.</p>
<h2>At a glance</h2>{
        table(
            ["Item", "Now"],
            [
                ("Running release", s["running"] or "None"),
                ("Planned release", s["planned"]),
                ("Return to", s["previous"] or "Paper procedure"),
                ("Readiness", f"{ready['done']} of {ready['total']} checks done"),
                ("Support contact", contact),
                ("Written", service.stamp()),
            ],
        )
    }
<h2>Before the first clinic</h2><ol>{
        "".join(
            f"<li>{escape(c['title'])}: <b>{'done' if c['done'] else 'to do'}</b> ({escape(c['owner'])})</li>"
            for c in ready["checks"]
        )
    }</ol>
<h2>If the tool is unavailable</h2><ol><li>Carry on with the clinic using the paper assessment.</li><li>Leave the tablet switched on. It holds
completed assessments and sends them later.</li><li>Contact support: {
        escape(contact)
    }.</li><li>Write the time and room on the paper form.</li></ol>
<h2>If scores look wrong</h2><ol><li>Stop using the score. Use clinical judgement and the paper procedure.</li><li>Report it as "clinic stopped".</li>
<li>Hub technology puts the rollout on hold and returns the site to {escape(s["previous"] or "the paper procedure")}.</li>
<li>Both clinical safety officers decide whether earlier results need review.</li></ol>
<h2>Going back a release (hub technology)</h2><ol><li>Tell the clinic lead and agree a time.</li><li>Open Releases, choose the site, then Roll back.</li>
<li>Confirm that the running release and the install test are correct.</li><li>Run one test assessment.</li><li>Record the cause in the incident.</li></ol>
<h2>Devices</h2>{
        table(
            ["Asset tag", "Type", "System", "Status"],
            [
                (d["asset_tag"], d["form"], f"{d['os']} {d['os_version']}", "; ".join(service.device_faults(d)) or "Compliant")
                for d in own
            ],
        )
    }
<h2>Open incidents</h2>{table(["Number", "Priority", "Title"], [(i["id"], i["priority"], i["title"]) for i in opened])}</html>"""


def sheet(head, rows) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(head)
    for r in rows:  # a leading = + - @ would run as a formula in Excel
        w.writerow([f"'{c}" if isinstance(c, str) and c[:1] in ("=", "+", "-", "@", "\t") else c for c in r])
    return out.getvalue()


def assets(ws) -> str:
    return sheet(
        ["asset_tag", "site", "form", "os", "os_version", "encrypted", "screen_lock", "managed", "last_seen", "faults"],
        [
            (
                d["asset_tag"],
                service.site(ws, d["site"])["name"],
                d["form"],
                d["os"],
                d["os_version"],
                d["encrypted"],
                d["screen_lock"],
                d["managed"],
                d["seen"],
                "; ".join(service.device_faults(d)),
            )
            for d in ws["devices"]
        ],
    )


def pack(ws) -> bytes:
    files = {
        "hazard-log.csv": sheet(
            ["id", "hazard", "harm", "risk_before", "control", "risk_after", "evidence_now"],
            [
                (h["id"], h["hazard"], h["harm"], h["before"], h["control"], h["after"], h["evidence"])
                for h in service.hazards(ws)
            ],
        ),
        "readiness.csv": sheet(
            ["site", *[c[2] for c in CHECKS]],
            [(s["name"], *[c["note"] if c["done"] else "" for c in service.readiness(ws, s)["checks"]]) for s in ws["sites"]],
        ),
        "asset-register.csv": assets(ws),
        "incidents.csv": sheet(
            ["id", "site", "priority", "state", "title", "cause", "fix", "raised", "resolved"],
            [
                (
                    i["id"],
                    service.site(ws, i["site"])["name"],
                    i["priority"],
                    i["state"],
                    i["title"],
                    i["cause"] or "",
                    i["fix"] or "",
                    i["at"],
                    i.get("resolved", ""),
                )
                for i in ws["incidents"]
            ],
        ),
        "history.json": json.dumps({"intact": service.history_intact(ws), "entries": ws["history"]}, indent=1),
        **{f"playbooks/{s['name'].lower().replace(' ', '-')}.html": playbook(ws, s["id"]) for s in ws["sites"]},
    }
    files["README.txt"] = (
        "ClinicReady evidence pack. Demonstration data: every site, device and incident is invented.\n"
        "This supports, and does not replace, the clinical safety case and hazard log signed by clinical safety officers.\n\n"
        + "\n".join(f"{hashlib.sha256(v.encode()).hexdigest()}  {k}" for k, v in files.items())
        + "\n"
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return out.getvalue()
