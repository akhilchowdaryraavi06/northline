from pathlib import Path
import uuid

from fastapi import APIRouter, Depends, File, Header, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.catalog import DEMO_PASSWORD
from app.clock import utcnow
from app.models import Attachment, AuditLog, DecisionRule, IntegrationLog, User
from app.present import (
    build_dashboard,
    build_directory,
    build_dossier,
    iso,
    list_requests,
    public_user,
    queue_for,
    serialize_rule,
    user_brief,
)
from app.security import make_token, read_token, verify_password
from app.workflow import (
    WorkflowError,
    add_audit,
    cancel,
    comment,
    complete_task,
    create_request,
    escalate,
    get_request,
    recover,
    run_bot,
    save_rule,
    simulate,
    submit_request,
    update_request,
)

ALLOWED_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".csv", ".doc", ".docx", ".xlsx"}
MAX_UPLOAD = 5 * 1024 * 1024


def register_routes(app, get_db):
    router = APIRouter(prefix="/api")

    def uploads():
        return Path(app.state.settings.uploads_dir)

    def current_user(
        request: Request,
        authorization: str | None = Header(default=None),
        db: Session = Depends(get_db),
    ):
        if not authorization or not authorization.startswith("Bearer "):
            raise WorkflowError("Sign in required", 401)
        try:
            payload = read_token(request.app.state.settings.secret, authorization.split(" ", 1)[1])
        except ValueError as exc:
            raise WorkflowError("Sign in required", 401) from exc
        user = db.get(User, int(payload["uid"]))
        if user is None:
            raise WorkflowError("Sign in required", 401)
        return user

    @router.get("/health")
    def health():
        return {"status": "ok", "service": "northline"}

    @router.get("/auth/personas")
    def personas(db: Session = Depends(get_db)):
        people = db.query(User).order_by(User.id.asc()).all()
        return {"password": DEMO_PASSWORD, "people": [public_user(db, person) for person in people]}

    @router.post("/auth/login")
    def login(payload: dict, request: Request, db: Session = Depends(get_db)):
        email = str(payload.get("email") or "").strip().lower()
        password = str(payload.get("password") or "")
        user = db.query(User).filter(User.email == email).first()
        if user is None or not verify_password(password, user.password_hash):
            raise WorkflowError("Email or password is incorrect", 401)
        add_audit(db, user, "User", user.id, "SIGN_IN", user.email)
        token = make_token(request.app.state.settings.secret, user.id, user.role)
        return {"token": token, "user": public_user(db, user)}

    @router.get("/me")
    def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
        return public_user(db, user)

    @router.get("/dashboard")
    def dashboard(user: User = Depends(current_user), db: Session = Depends(get_db)):
        return build_dashboard(db, user)

    @router.get("/requests")
    def requests(
        status: str | None = None,
        category: str | None = None,
        q: str | None = None,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ):
        return {"requests": list_requests(db, user, status, category, q)}

    @router.post("/requests")
    def create(payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
        item = create_request(db, user, payload)
        if payload.get("submit"):
            submit_request(db, item, user)
        return build_dossier(db, item, user)

    @router.get("/requests/{request_id}")
    def read_request(request_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
        return build_dossier(db, get_request(db, user, request_id), user)

    @router.patch("/requests/{request_id}")
    def patch_request(request_id: int, payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
        item = get_request(db, user, request_id)
        update_request(db, item, user, payload)
        if payload.get("submit"):
            submit_request(db, item, user)
        return build_dossier(db, item, user)

    @router.post("/requests/{request_id}/submit")
    def submit(request_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
        item = get_request(db, user, request_id)
        submit_request(db, item, user)
        return build_dossier(db, item, user)

    @router.post("/requests/{request_id}/comment")
    def add_comment(request_id: int, payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
        item = get_request(db, user, request_id)
        comment(db, item, user, payload.get("comment"))
        return build_dossier(db, item, user)

    @router.post("/requests/{request_id}/cancel")
    def cancel_request(request_id: int, payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
        item = get_request(db, user, request_id)
        cancel(db, item, user, payload.get("comment"))
        return build_dossier(db, item, user)

    @router.post("/requests/{request_id}/escalate")
    def escalate_request(request_id: int, payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
        item = get_request(db, user, request_id)
        escalate(db, item, user, payload.get("comment"))
        return build_dossier(db, item, user)

    @router.post("/requests/{request_id}/recover")
    def recover_request(request_id: int, payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
        item = get_request(db, user, request_id)
        recover(db, item, user, payload.get("mode"), payload.get("comment"))
        return build_dossier(db, item, user)

    @router.post("/requests/{request_id}/attachments")
    def upload(
        request_id: int,
        file: UploadFile = File(...),
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ):
        item = get_request(db, user, request_id)
        if item.status in {"CLOSED", "REJECTED", "CANCELLED"}:
            raise WorkflowError("This request is finished and cannot take files")
        original = Path(file.filename or "attachment").name
        suffix = Path(original).suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise WorkflowError("Upload a PDF, image, spreadsheet, or text file")
        content = file.file.read()
        if not content:
            raise WorkflowError("That file is empty")
        if len(content) > MAX_UPLOAD:
            raise WorkflowError("Files need to be 5 MB or smaller")
        stored = f"{uuid.uuid4().hex}{suffix}"
        folder = uploads()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / stored).write_bytes(content)
        db.add(
            Attachment(
                request_id=item.id,
                filename=original[:180],
                stored_name=stored,
                content_type=file.content_type or "application/octet-stream",
                size=len(content),
                uploaded_by_id=user.id,
                created_at=utcnow(),
            )
        )
        item.updated_at = utcnow()
        add_audit(db, user, "Request", item.id, "ATTACH", original[:180])
        return build_dossier(db, item, user)

    @router.get("/attachments/{attachment_id}")
    def download(attachment_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
        attachment = db.get(Attachment, attachment_id)
        if attachment is None:
            raise WorkflowError("File not found", 404)
        get_request(db, user, attachment.request_id)
        root = uploads().resolve()
        path = (root / attachment.stored_name).resolve()
        if root not in path.parents or not path.exists():
            raise WorkflowError("File not found", 404)
        return FileResponse(path, filename=attachment.filename, media_type=attachment.content_type)

    @router.get("/tasks")
    def tasks(user: User = Depends(current_user), db: Session = Depends(get_db)):
        return {"tasks": queue_for(db, user)}

    @router.post("/tasks/{task_id}/complete")
    def complete(task_id: int, payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
        item = complete_task(db, user, task_id, payload.get("decision"), payload.get("comment"))
        return build_dossier(db, item, user)

    @router.get("/rules")
    def rules(user: User = Depends(current_user), db: Session = Depends(get_db)):
        rows = db.query(DecisionRule).order_by(DecisionRule.sort_order.asc(), DecisionRule.id.asc()).all()
        return {"rules": [serialize_rule(rule) for rule in rows]}

    @router.post("/rules")
    def create_rule(payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
        return serialize_rule(save_rule(db, user, payload))

    @router.put("/rules/{rule_id}")
    def update_rule(rule_id: int, payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
        rule = db.get(DecisionRule, rule_id)
        if rule is None:
            raise WorkflowError("Rule not found", 404)
        return serialize_rule(save_rule(db, user, payload, rule))

    @router.post("/rules/simulate")
    def simulate_rule(payload: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
        return simulate(db, payload)

    @router.post("/integrations/uipath/callback")
    def callback(
        payload: dict,
        request: Request,
        x_integration_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
        db: Session = Depends(get_db),
    ):
        settings = request.app.state.settings
        actor = None
        if x_integration_key == settings.integration_key:
            actor = None
        elif authorization and authorization.startswith("Bearer "):
            try:
                token = read_token(settings.secret, authorization.split(" ", 1)[1])
            except ValueError as exc:
                raise WorkflowError("Invalid integration key", 401) from exc
            actor = db.get(User, int(token["uid"]))
            if actor is None:
                raise WorkflowError("Invalid integration key", 401)
        else:
            raise WorkflowError("Invalid integration key", 401)
        item = run_bot(
            db,
            actor,
            int(payload.get("task_id") or 0),
            str(payload.get("outcome") or ""),
            payload.get("detail") or "",
        )
        if actor is None:
            return {"reference": item.reference, "status": item.status}
        return build_dossier(db, item, actor)

    @router.get("/integrations")
    def integrations(user: User = Depends(current_user), db: Session = Depends(get_db)):
        if user.role not in ("AGENT", "ADMIN"):
            raise WorkflowError("The integration log is limited to the service desk and CoE admin", 403)
        rows = db.query(IntegrationLog).order_by(IntegrationLog.created_at.desc(), IntegrationLog.id.desc()).limit(150).all()
        return {
            "integrations": [
                {
                    "id": item.id,
                    "request_id": item.request_id,
                    "system": item.system,
                    "direction": item.direction,
                    "endpoint": item.endpoint,
                    "status_code": item.status_code,
                    "success": item.success,
                    "request_body": item.request_body,
                    "response_body": item.response_body,
                    "created_at": iso(item.created_at),
                }
                for item in rows
            ]
        }

    @router.get("/audit")
    def audit(user: User = Depends(current_user), db: Session = Depends(get_db)):
        if user.role != "ADMIN":
            raise WorkflowError("The audit log is limited to the CoE admin", 403)
        rows = db.query(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(150).all()
        people = {person.id: person for person in db.query(User).all()}
        return {
            "audit": [
                {
                    "id": item.id,
                    "entity": item.entity,
                    "entity_id": item.entity_id,
                    "action": item.action,
                    "detail": item.detail,
                    "created_at": iso(item.created_at),
                    "actor": user_brief(people.get(item.actor_id)),
                }
                for item in rows
            ]
        }

    @router.get("/directory")
    def directory(user: User = Depends(current_user), db: Session = Depends(get_db)):
        return {"departments": build_directory(db)}

    app.include_router(router)
