import re
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from . import documents, model, service, transfer
from .config import settings
from .store import Store

app = FastAPI(
    title="ClinicReady", docs_url=f"{settings.base_path}/api/docs", openapi_url=f"{settings.base_path}/api/openapi.json"
)
api = APIRouter(prefix=f"{settings.base_path}/api")
store = Store(settings.data, settings.max_workspaces)

Who = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Version = Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+$")]


class Act(BaseModel):
    who: Who


class Start(BaseModel):
    kind: Literal["sample", "blank"]


class Sign(Act):
    note: Text


class Device(Act):
    asset_tag: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 _-]{1,23}$")
    form: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=30)] = "laptop"
    os: Literal["Windows", "macOS", "iPadOS", "iOS", "Android", "Linux", "Other"]
    os_version: str = Field(pattern=r"^\d+(\.\d+){0,3}$")
    encrypted: bool
    screen_lock: bool
    managed: bool


class Rollout(Act):
    version: Version
    pilot: str
    approver: Who
    reason: Text = ""


class Condition(Act):
    condition: Literal["normal", "sensor", "offline"]


class Tamper(Act):
    version: Version
    on: bool


class Incident(Act):
    site: str
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=120)]
    detail: Text = ""
    impact: Literal["clinic stopped", "clinic slowed", "one person or device"]
    urgency: Literal["clinic running now", "before the next clinic", "can be planned"]


class Step(Act):
    action: Literal["take", "note", "cause", "resolve"]
    text: Text = ""


@app.exception_handler(service.Refused)
@app.exception_handler(transfer.BadFile)
async def refused(_: Request, err: ValueError):
    return JSONResponse({"detail": str(err)}, 409 if isinstance(err, service.Refused) else 422)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    if not request.url.path.endswith("/docs"):
        response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'"
    return response


def ident(x_workspace: Annotated[str, Header()]) -> str:
    if not re.fullmatch(r"[0-9a-f]{32}", x_workspace):
        raise HTTPException(400, "Bad workspace.")
    return x_workspace


Workspace = Annotated[str, Depends(ident)]
GONE = "This workspace has been cleared. Start again from the sample or a blank programme."


def load(w: str) -> dict:
    ws = store.read(w)
    if not ws:
        raise HTTPException(404, GONE)
    return ws


def change(w: str, action, *args):
    try:
        with store.change(w) as ws:
            result = action(ws, *args)
            return {"result": result, "view": service.view(ws)}
    except KeyError as err:
        raise HTTPException(404, GONE) from err


@api.get("/health")
def health():
    return {"ok": True, "releases": len(model.bundle()["releases"])}


@api.post("/workspaces", status_code=201)
def start(body: Start):
    w, ws = secrets.token_hex(16), service.sample() if body.kind == "sample" else service.blank()
    store.create(w, ws)
    return {"id": w, "view": service.view(ws)}


@api.get("/view")
def view(w: Workspace):
    return service.view(load(w))


@api.post("/sites/{sid}/checks/{cid}")
def sign(w: Workspace, sid: str, cid: str, body: Sign):
    return change(w, service.sign_check, sid, cid, body.note, body.who)


@api.post("/sites/{sid}/checks/{cid}/reopen")
def reopen(w: Workspace, sid: str, cid: str, body: Act):
    return change(w, service.reopen_check, sid, cid, body.who)


@api.post("/sites/{sid}/install-test")
def install_test(w: Workspace, sid: str, body: Act):
    return change(w, service.install_test, sid, body.who)


@api.post("/sites/{sid}/install")
def install(w: Workspace, sid: str, body: Act):
    return change(w, service.install, sid, body.who)


@api.post("/sites/{sid}/rollback")
def rollback(w: Workspace, sid: str, body: Act):
    return change(w, service.rollback, sid, body.who)


@api.post("/sites/{sid}/condition")
def condition(w: Workspace, sid: str, body: Condition):
    return change(w, service.set_condition, sid, body.condition, body.who)


@api.post("/sites/{sid}/devices")
def device(w: Workspace, sid: str, body: Device):
    return change(w, service.add_device, sid, body.model_dump(exclude={"who"}), body.who)


@api.post("/devices/{tag}/fix")
def fix(w: Workspace, tag: str, body: Act):
    return change(w, service.fix_device, tag, body.who)


@api.post("/rollouts")
def rollout(w: Workspace, body: Rollout):
    return change(w, service.start_rollout, body.version, body.pilot, body.reason, body.who, body.approver)


@api.post("/rollouts/expand")
def expand(w: Workspace, body: Act):
    return change(w, service.expand, body.who)


@api.post("/rollouts/close")
def close(w: Workspace, body: Act):
    return change(w, service.close_rollout, body.who)


@api.post("/tamper")
def tamper(w: Workspace, body: Tamper):
    return change(w, service.tamper, body.version, body.on, body.who)


@api.post("/clinic-day")
def clinic_day(w: Workspace, body: Act):
    return change(w, service.clinic_day, body.who)


@api.post("/incidents")
def incident(w: Workspace, body: Incident):
    return change(w, service.raise_incident, body.site, body.title, body.detail, body.impact, body.urgency, body.who)


@api.post("/incidents/{number}")
def step(w: Workspace, number: str, body: Step):
    return change(w, service.update_incident, number, body.action, body.text, body.who)


@api.post("/sites/{sid}/transfers")
def send(w: Workspace, sid: str, file: UploadFile, who: Who = "Visitor"):
    blob = file.file.read(settings.max_upload_kb * 1024 + 1)
    if len(blob) > settings.max_upload_kb * 1024:
        raise HTTPException(413, f"Please keep files under {settings.max_upload_kb} KB.")
    return change(w, service.do_transfer, sid, (file.filename or "file.csv")[-80:], blob, who)


@api.get("/samples/{name}.csv")
def sample(name: Literal["clean", "with-identifiers"]):
    return download(service.sample_csv(name == "clean"), "text/csv", f"{name}.csv")


def download(body, kind, name):
    return Response(body, media_type=kind, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@api.get("/sites/{sid}/playbook", response_class=HTMLResponse)
def playbook(w: Workspace, sid: str):
    return documents.playbook(load(w), sid)


@api.get("/assets.csv")
def assets(w: Workspace):
    return download(documents.assets(load(w)), "text/csv", "asset-register.csv")


@api.get("/evidence.zip")
def evidence(w: Workspace):
    return download(documents.pack(load(w)), "application/zip", "clinicready-evidence.zip")


@api.get("/agents/{name}")
def agent(name: Literal["endpoint-check.sh", "endpoint-check.ps1"]):
    return FileResponse(settings.agents / name, media_type="text/plain", filename=name)


app.include_router(api)
if settings.base_path:

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse(f"{settings.base_path}/")


@app.get(f"{settings.base_path}/", include_in_schema=False)
def index():
    return FileResponse(settings.web / "index.html")


app.mount(settings.base_path or "/", StaticFiles(directory=settings.web), name="web")
