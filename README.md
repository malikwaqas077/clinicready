# ClinicReady

A console for getting clinical AI into ten clinics and keeping it working: readiness, signed releases, pilots, monitoring, rollback, devices, data transfers, incidents and safety evidence.

**[Live demo](https://waqas-thinkcentre-m91p.tail92ae0.ts.net/clinicready/)** · **[Walkthrough video](https://github.com/malikwaqas077/clinicready/releases/latest)**

![Overview](docs/overview.png)

A self-initiated demo by Waqas Ahmad. It is not connected to any university, NHS body or company. **The clinics, devices, incidents and sign-offs are invented. The model and its test people are real public research data. Not for clinical use.**

## Start here

Release 1.2.0 is signed, intact and matches its own reference cases. It also scores all 60 held-out people as healthy, including the 31 with Alzheimer's disease. The guided drill on the first page rolls it out to one pilot clinic, where monitoring stops it after a single clinic day. You then roll back and close the incident.

After that, press **Start blank** and take a clinic from nothing to live with your own device report and CSV.

## What it covers

| Need | Screen | What really happens | Test |
|---|---|---|---|
| Site readiness | Site | 13 checks with named owners. Three are worked out by the system and cannot be signed by hand | `test_blank_programme_reaches_a_live_site` |
| Release and rollback | Releases | Ed25519 signature, SHA-256, reference cases, a pilot gate, a second person to approve | `test_faulty_release_is_held_then_rolled_back` |
| Model monitoring | Monitoring | Scores and three inputs compared with training, per clinic. Out of range means automatic hold and a P1 incident | `test_monitoring_limit_separates_sound_and_faulty_releases` |
| Devices | Devices | Read-only PowerShell and Bash checks for encryption, lock, version and enrolment, judged against one policy | `test_the_shell_agent_output_is_accepted`, plus CI on Windows and macOS |
| Secure transfer | Transfers | Identifier scan with the NHS number check digit, pseudonymous IDs, AES-256-GCM, verification on arrival | `test_altered_transfer_is_rejected` |
| Support | Incidents | Priority from impact and urgency, targets, an owner and a cause before closing | `test_drills_for_sensor_and_network` |
| Assurance | Assurance | Hazards beside live evidence, DCB0129 and DCB0160 reopened for each release, hash-chained history, downloadable pack | `test_evidence_pack_and_playbook` |
| Documentation | Site, Assurance | A playbook for each site, written from its current state | same |

## The model

Logistic regression on handwriting measures from the [DARWIN dataset](https://doi.org/10.24432/C55D0K) (174 people, CC BY 4.0). 60 people were held out before fitting, and the console replays only those.

| Release | Inputs | AUC (95% interval) | Sensitivity | Specificity |
|---|---|---|---|---|
| 1.0.0 | first 10 tasks | 0.84 (0.74 to 0.93) | 68% | 79% |
| 1.1.0 | all 25 tasks | 0.92 (0.84 to 0.97) | 77% | 83% |
| 1.2.0 | as 1.1.0, with a planted timing fault | published as 1.1.0 | 0% as shipped | 100% as shipped |

The model is a realistic payload for the console. It is not a proposal for a diagnostic test.

## Limits

- 60 people replayed across clinics means the clinics are not independent, and the monitoring limit was set on the same people. A real tool needs its own limit.
- Monitoring sees changes in distribution. It cannot see a loss of accuracy without outcomes.
- The receiving end of a transfer is simulated in the same service. There is no connection to a real research environment, device management product or NHS system.
- The identifier scan finds common patterns. It does not find names in free text, so a person still has to look.
- The "Fix" button on a device stands in for a management command.
- Names in the history are typed in, not signed in. A real console needs single sign-on and roles.
- Hazard scores, policy limits and response targets are examples. Clinical safety officers and sites own the real ones.

## How it is built

```
frontend/   plain JavaScript modules, no build step
backend/    api.py -> service.py (the rules) -> model.py, transfer.py, documents.py, catalogue.py -> store.py (SQLite)
agents/     endpoint-check.ps1 (Windows), endpoint-check.sh (macOS, Linux)
research/   train.py: split, fit, sign the releases
```

FastAPI with a small front end and no external services, because a clinic tool has to be easy for site IT to inspect and run. Each visitor gets a separate workspace. A refused action leaves nothing behind.

## Run it

```bash
docker compose up --build     # http://localhost:8000
```
or
```bash
cd backend && uv sync --no-dev && uv run --no-dev uvicorn clinicready.api:app --port 8000
```

Tests: `cd backend && uv run pytest`, then `cd e2e && npm ci && npx playwright test`. The browser tests include accessibility checks in light and dark, and a phone width check.

Dataset: Fontanella, F. (2022). DARWIN. UCI Machine Learning Repository. https://doi.org/10.24432/C55D0K
