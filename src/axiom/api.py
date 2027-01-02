"""HTTP API for the AXIOM V2 application."""
from __future__ import annotations
import os
import hmac
import json
import logging
import re
import time
import uuid
import threading
from datetime import datetime, timedelta, timezone
from collections import defaultdict, deque
from pathlib import Path
from typing import Literal
from tempfile import TemporaryDirectory
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from .engine import AXIOM
from .parser import read_document_isolated
from .v2 import AXIOMV2
from .v4_service import AXIOMV4
from .nli import NLIValidator
from .claims import extract_atomic_claims
from .llm import configured as llm_configured, generate_grounded_answer, GenerationError
from .validation import validate_claim_against_any
from .audit import append_v3_audit_event, create_v3_audit_checkpoint, verify_v3_audit_chain, verify_v3_audit_checkpoints
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    Gauge,
    generate_latest,
)
from .auth import (
    ROLE_LEVEL, AuthenticationError, AuthorizationError, authenticate, create_session,
    create_user, hash_password, verify_password, require_workspace_role, resolve_session, revoke_session,
)
from .database import make_engine, make_session_factory
from .jobs import enqueue_job, JobStateError
from .models import (UserSession, Answer, AnswerVersion, Base, Claim, ClaimOccurrence, Document, DocumentVersion, EvidenceChunk, EvidenceSnapshot, MaintenanceEvent, User, Workspace, WorkspaceMembership, BackgroundJob, WorkspaceInvitation, V2Claim, V2ClaimVersion, V2ClaimOccurrence, V2ClaimLineage, V2EvidenceGroup, V2EvidenceGroupMember, V2ClaimValidation, V4ReconciliationRun, V4ClaimLineage, V4ClaimVersion, V4ClaimOccurrence, V4EvidenceGroup, V4RepairProposal)

DB_PATH = os.getenv("AXIOM_DB", "axiom.db")
MAX_V3_DOCUMENT_CHUNKS = 2000
app = FastAPI(title="AXIOM API", version="3.0.0", docs_url=None if os.getenv("AXIOM_V3_ONLY", "false").lower() == "true" else "/docs", redoc_url=None if os.getenv("AXIOM_V3_ONLY", "false").lower() == "true" else "/redoc")
v3_database_engine = make_engine()
v3_session_factory = make_session_factory(v3_database_engine)
v4_validator = NLIValidator()
bearer_scheme = HTTPBearer(auto_error=False)
_metrics_registry = CollectorRegistry()
_http_requests = Counter(
    "axiom_http_requests_total",
    "Total HTTP requests handled by this AXIOM process.",
    ("method", "route", "status_code"),
    registry=_metrics_registry,
)
_http_request_duration = Histogram(
    "axiom_http_request_duration_seconds",
    "HTTP request duration in seconds.",
    ("method", "route"),
    registry=_metrics_registry,
)
_background_jobs = Gauge(
    "axiom_background_jobs",
    "Current V3 background job count by lifecycle status.",
    ("status",),
    registry=_metrics_registry,
)


def _metrics_enabled() -> bool:
    return os.getenv("AXIOM_METRICS_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


_allowed_hosts = [host.strip() for host in os.getenv("AXIOM_ALLOWED_HOSTS", "").split(",") if host.strip()]
if _allowed_hosts:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_allowed_hosts)
_allowed_origins = [origin.strip() for origin in os.getenv("AXIOM_CORS_ORIGINS", "").split(",") if origin.strip()]
if _allowed_origins:
    app.add_middleware(CORSMiddleware, allow_origins=_allowed_origins, allow_credentials=False, allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type", "X-Bootstrap-Token", "X-Request-ID"], expose_headers=["X-Request-ID"])


_auth_attempts: dict[str, deque] = defaultdict(deque)
_auth_attempts_lock = threading.Lock()


@app.middleware("http")
async def restrict_legacy_routes(request, call_next):
    """Apply route isolation, credential throttling and structured request telemetry."""
    path = request.url.path
    supplied_id = request.headers.get("X-Request-ID", "")
    request_id = supplied_id if re.fullmatch(r"[A-Za-z0-9._-]{1,64}", supplied_id) else uuid.uuid4().hex
    started = time.perf_counter()
    response = None
    client_ip = request.client.host if request.client else "unknown"
    try:
        if (
            os.getenv("AXIOM_V3_ONLY", "false").lower() == "true"
            and path not in {"/health", "/live", "/ready"}
            and not (path == "/metrics" and _metrics_enabled())
            and not path.startswith("/v3/")
        ):
            response = JSONResponse(status_code=404, content={"detail": "Route not available in V3-only mode"})
        elif path in {"/v3/auth/login", "/v3/auth/change-password", "/v3/auth/accept-invitation", "/v3/bootstrap"}:
            limit = max(1, int(os.getenv("AXIOM_AUTH_RATE_LIMIT", "10")))
            window = max(1, int(os.getenv("AXIOM_AUTH_RATE_WINDOW_SECONDS", "60")))
            bucket = f"{client_ip}:{path}"
            now = time.monotonic()
            with _auth_attempts_lock:
                attempts = _auth_attempts[bucket]
                while attempts and now - attempts[0] >= window:
                    attempts.popleft()
                if len(attempts) >= limit:
                    retry_after = max(1, int(window - (now - attempts[0])))
                    response = JSONResponse(
                        status_code=429,
                        content={"detail": "Too many authentication attempts; retry later"},
                        headers={"Retry-After": str(retry_after)},
                    )
                else:
                    attempts.append(now)
                    if len(_auth_attempts) > 4096:
                        for key in list(_auth_attempts):
                            while _auth_attempts[key] and now - _auth_attempts[key][0] >= window:
                                _auth_attempts[key].popleft()
                            if not _auth_attempts[key]:
                                _auth_attempts.pop(key, None)
        if response is None:
            response = await call_next(request)
    except Exception as exc:
        duration_ms = round((time.perf_counter() - started) * 1000, 3)
        route_template = getattr(request.scope.get("route"), "path", "unmatched")
        if _metrics_enabled():
            _http_requests.labels(request.method, route_template, "500").inc()
            _http_request_duration.labels(request.method, route_template).observe(duration_ms / 1000)
        logging.getLogger("axiom.request").error(json.dumps({
            "event": "http_request_failed",
            "request_id": request_id,
            "method": request.method,
            "path": route_template,
            "status_code": 500,
            "duration_ms": duration_ms,
            "client_ip": client_ip,
            "error_type": type(exc).__name__,
        }, separators=(",", ":"), sort_keys=True))
        raise
    duration_ms = round((time.perf_counter() - started) * 1000, 3)
    route_template = getattr(request.scope.get("route"), "path", "unmatched")
    response.headers["X-Request-ID"] = request_id
    if _metrics_enabled():
        _http_requests.labels(request.method, route_template, str(response.status_code)).inc()
        _http_request_duration.labels(request.method, route_template).observe(duration_ms / 1000)
    logging.getLogger("axiom.request").info(json.dumps({
        "event": "http_request",
        "request_id": request_id,
        "method": request.method,
        "path": route_template,
        "status_code": response.status_code,
        "duration_ms": duration_ms,
        "client_ip": client_ip,
    }, separators=(",", ":"), sort_keys=True))
    return response


def get_v3_session():
    """Yield one request-scoped V3 ORM session with commit/rollback semantics."""
    with v3_session_factory() as session:
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_v3_session),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(401, "Bearer authentication required", headers={"WWW-Authenticate": "Bearer"})
    user = resolve_session(db, credentials.credentials)
    if user is None:
        raise HTTPException(401, "Invalid or expired session", headers={"WWW-Authenticate": "Bearer"})
    return user


def _workspace_slug(db: Session, name: str) -> str:
    import re
    base = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")[:70] or "workspace"
    import secrets
    return f"{base}-{secrets.token_hex(4)}"


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BootstrapRequest(StrictRequest):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=1024)
    workspace_name: str = Field(min_length=1, max_length=200)


class LoginRequest(StrictRequest):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


class PasswordChangeRequest(StrictRequest):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)


class WorkspaceCreateRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=200)


class WorkspaceMemberRequest(StrictRequest):
    email: str = Field(min_length=3, max_length=320)
    role: str = Field(default="member", min_length=1, max_length=20)


class AuditCheckpointRequest(StrictRequest):
    external_reference: str | None = Field(default=None, max_length=500)


class WorkspaceInvitationRequest(StrictRequest):
    email: str = Field(min_length=3, max_length=320)
    role: str = Field(default="member", min_length=1, max_length=20)


class AcceptInvitationRequest(StrictRequest):
    email: str = Field(min_length=3, max_length=320)
    invitation_token: str = Field(min_length=20, max_length=256)
    password: str = Field(min_length=12, max_length=1024)


class V4ReconciliationRequest(StrictRequest):
    current_answer_version_id: int = Field(gt=0)
    previous_answer_version_id: int | None = Field(default=None, gt=0)
    threshold: float = Field(default=0.48, ge=0.0, le=1.0)
    ambiguity_margin: float = Field(default=0.04, ge=0.0, le=1.0)
    retirement_evidence: dict[str, str] | None = None


class V4RepairProposalRequest(StrictRequest):
    run_id: int = Field(gt=0)
    limit: int = Field(default=5, ge=1, le=20)


class V4SourceReconciliationRequest(StrictRequest):
    previous_document_version_id: int = Field(gt=0)
    current_document_version_id: int = Field(gt=0)
    similarity_threshold: float = Field(default=0.30, ge=0.0, le=1.0)


class V4EvidenceMemberRequest(StrictRequest):
    evidence_chunk_id: int = Field(gt=0)
    relationship: Literal["SUPPORTS", "CONTRADICTS", "CONTEXTUALIZES"] = "SUPPORTS"


class V4EvidenceGroupRequest(StrictRequest):
    group_type: Literal["ALTERNATIVE", "JOINT"]
    members: list[V4EvidenceMemberRequest] = Field(min_length=1)


class V4EvidenceValidationRequest(StrictRequest):
    evidence_chunk_id: int = Field(gt=0)
    status: Literal["SUPPORTED", "UNSUPPORTED", "INCONCLUSIVE", "STALE", "CONTRADICTED"]
    method: str = Field(min_length=1, max_length=80)
    details: dict = Field(default_factory=dict)


class V3DocumentCreateRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=2_000_000)


class V3AskRequest(StrictRequest):
    question: str = Field(min_length=3, max_length=4000)
    limit: int = Field(default=5, ge=1, le=20)


class V3RevalidationRequest(StrictRequest):
    idempotency_key: str = Field(min_length=1, max_length=128)


class V3RepairRequest(StrictRequest):
    claim_ordinal: int = Field(ge=0)
    document_id: int = Field(gt=0)
    replacement_text: str = Field(min_length=1, max_length=4000)


engine = AXIOM(DB_PATH)
v2_engine = AXIOMV2(DB_PATH)

class AskRequest(StrictRequest):
    question: str = Field(min_length=3, max_length=4000)
    source: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=5, ge=1, le=20)

class SourceRevisionRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=2_000_000)


class RepairRequest(StrictRequest):
    claim_ordinal: int = Field(ge=0)
    replacement_text: str = Field(min_length=1, max_length=4000)
    source: str = Field(min_length=1, max_length=200)

class EvidenceMemberRequest(StrictRequest):
    evidence_chunk_id: int = Field(gt=0)
    relationship: str = "SUPPORTS"

class EvidenceGroupRequest(StrictRequest):
    claim_ordinal: int = Field(ge=0)
    group_type: str
    members: list[EvidenceMemberRequest] = Field(min_length=1, max_length=50)

class V2RepairCommitRequest(StrictRequest):
    claim_ordinal: int = Field(ge=0)
    evidence_chunk_id: int = Field(gt=0)


@app.get("/health")
@app.get("/live")
def liveness():
    """Liveness probe: the API process is accepting requests."""
    return {"status": "ok", "service": "axiom-v3"}


@app.get("/metrics")
def metrics(db: Session = Depends(get_v3_session)):
    """Expose low-cardinality Prometheus metrics only when explicitly enabled."""
    if not _metrics_enabled():
        raise HTTPException(404, "Metrics endpoint is disabled")
    statuses = ("queued", "running", "completed", "failed")
    counts = dict(
        db.execute(
            select(BackgroundJob.status, func.count(BackgroundJob.id))
            .group_by(BackgroundJob.status)
        ).all()
    )
    for status in statuses:
        _background_jobs.labels(status).set(counts.get(status, 0))
    return Response(generate_latest(_metrics_registry), media_type=CONTENT_TYPE_LATEST)


@app.get("/ready")
@app.get("/v3/health")
def readiness(db: Session = Depends(get_v3_session)):
    """Readiness probe: the API can reach its configured database."""
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(503, "Database is not ready") from exc
    return {"status": "ok", "service": "axiom-v3", "database": "reachable"}


@app.post("/v3/bootstrap", status_code=201)
def v3_bootstrap(
    request: BootstrapRequest,
    bootstrap_token: str | None = Header(default=None, alias="X-Bootstrap-Token"),
    db: Session = Depends(get_v3_session),
):
    """Create the first owner/workspace exactly once, guarded by an operator secret."""
    configured_token = os.getenv("AXIOM_BOOTSTRAP_TOKEN", "")
    if len(configured_token) < 32:
        raise HTTPException(503, "Initial bootstrap is disabled until a strong AXIOM_BOOTSTRAP_TOKEN is configured")
    if db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(734928104)"))
    if not bootstrap_token or not hmac.compare_digest(bootstrap_token, configured_token):
        raise HTTPException(403, "Invalid bootstrap token")
    if db.scalar(select(User.id).limit(1)) is not None:
        raise HTTPException(409, "Initial bootstrap is already complete")
    try:
        user = create_user(db, request.email, request.password)
        workspace = Workspace(name=request.workspace_name.strip(), slug=_workspace_slug(db, request.workspace_name))
        db.add(workspace)
        db.flush()
        db.add(WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role="owner"))
        append_v3_audit_event(
            db, workspace_id=workspace.id, actor_user_id=user.id,
            event_type="WORKSPACE_BOOTSTRAPPED", entity_type="workspace", entity_id=workspace.id,
            payload={"name": workspace.name, "owner_user_id": user.id},
        )
        token, _ = create_session(db, user)
        db.commit()
        return {"access_token": token, "token_type": "bearer", "user": {"id": user.id, "email": user.email},
                "workspace": {"id": workspace.id, "name": workspace.name, "role": "owner"}}
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Bootstrap could not be completed; an account may already exist") from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc


@app.post("/v3/auth/login")
def v3_login(request: LoginRequest, db: Session = Depends(get_v3_session)):
    try:
        user = authenticate(db, request.email, request.password)
        token, _ = create_session(db, user)
        db.commit()
        return {"access_token": token, "token_type": "bearer", "user": {"id": user.id, "email": user.email}}
    except AuthenticationError as exc:
        raise HTTPException(401, str(exc), headers={"WWW-Authenticate": "Bearer"}) from exc


@app.post("/v3/auth/change-password")
def v3_change_password(
    request: PasswordChangeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    if not verify_password(request.current_password, user.password_hash):
        raise HTTPException(401, "Current password is incorrect")
    if request.current_password == request.new_password:
        raise HTTPException(422, "New password must differ from the current password")
    user.password_hash = hash_password(request.new_password)
    sessions = db.scalars(select(UserSession).where(
        UserSession.user_id == user.id,
        UserSession.revoked_at.is_(None),
    )).all()
    now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
    for session_record in sessions:
        session_record.revoked_at = now
    db.flush()
    return {"status": "password_changed", "sessions_revoked": len(sessions), "reauthentication_required": True}


@app.post("/v3/auth/logout")
def v3_logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    if credentials is None or not revoke_session(db, credentials.credentials):
        raise HTTPException(401, "Session is no longer active")
    return {"status": "logged_out"}


@app.get("/v3/me")
def v3_me(user: User = Depends(get_current_user)):
    return {"id": user.id, "email": user.email, "active": user.is_active}


@app.get("/v3/workspaces")
def v3_list_workspaces(user: User = Depends(get_current_user), db: Session = Depends(get_v3_session)):
    rows = db.execute(
        select(Workspace, WorkspaceMembership.role)
        .join(WorkspaceMembership, WorkspaceMembership.workspace_id == Workspace.id)
        .where(WorkspaceMembership.user_id == user.id)
        .order_by(Workspace.id)
    ).all()
    return [{"id": workspace.id, "name": workspace.name, "slug": workspace.slug, "role": role}
            for workspace, role in rows]


@app.post("/v3/workspaces", status_code=201)
def v3_create_workspace(
    request: WorkspaceCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    workspace = Workspace(name=request.name.strip(), slug=_workspace_slug(db, request.name))
    db.add(workspace)
    db.flush()
    db.add(WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role="owner"))
    db.flush()
    append_v3_audit_event(
        db, workspace_id=workspace.id, actor_user_id=user.id,
        event_type="WORKSPACE_CREATED", entity_type="workspace", entity_id=workspace.id,
        payload={"name": workspace.name, "owner_user_id": user.id},
    )
    db.commit()
    return {"id": workspace.id, "name": workspace.name, "slug": workspace.slug, "role": "owner"}


@app.post("/v3/workspaces/{workspace_id}/invitations", status_code=201)
def v3_create_invitation(
    workspace_id: int,
    request: WorkspaceInvitationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "admin")
    if request.role not in ROLE_LEVEL:
        raise HTTPException(422, "Unknown workspace role")
    actor = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id,
        WorkspaceMembership.user_id == user.id,
    ))
    if request.role in {"admin", "owner"} and actor.role != "owner":
        raise HTTPException(403, "Only a workspace owner may invite admins or owners")
    email = request.email.strip().lower()
    target = db.scalar(select(User).where(User.email == email))
    if target is not None:
        existing_member = db.scalar(select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == target.id,
        ))
        if existing_member is not None:
            raise HTTPException(409, "User is already a workspace member")
    pending = db.scalar(select(WorkspaceInvitation).where(
        WorkspaceInvitation.workspace_id == workspace_id,
        WorkspaceInvitation.email == email,
        WorkspaceInvitation.accepted_at.is_(None),
        WorkspaceInvitation.revoked_at.is_(None),
    ))
    now = datetime.now(timezone.utc)
    if pending is not None:
        pending.revoked_at = now
    raw_token = __import__("secrets").token_urlsafe(32)
    token_hash = __import__("hashlib").sha256(raw_token.encode("utf-8")).hexdigest()
    invitation = WorkspaceInvitation(
        workspace_id=workspace_id,
        email=email,
        role=request.role,
        token_hash=token_hash,
        created_by_user_id=user.id,
        expires_at=now + timedelta(days=7),
    )
    db.add(invitation)
    db.flush()
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="WORKSPACE_INVITATION_CREATED", entity_type="workspace_invitation", entity_id=invitation.id,
        payload={"email": email, "role": invitation.role, "expires_at": invitation.expires_at.isoformat()},
    )
    return {
        "invitation_id": invitation.id,
        "email": email,
        "role": invitation.role,
        "invitation_token": raw_token,
        "expires_at": invitation.expires_at,
        "delivery": "share this token with the invitee through a secure out-of-band channel",
    }


@app.post("/v3/auth/accept-invitation", status_code=201)
def v3_accept_invitation(
    request: AcceptInvitationRequest,
    db: Session = Depends(get_v3_session),
):
    email = request.email.strip().lower()
    token_hash = __import__("hashlib").sha256(request.invitation_token.encode("utf-8")).hexdigest()
    invitation = db.scalar(select(WorkspaceInvitation).where(
        WorkspaceInvitation.email == email,
        WorkspaceInvitation.token_hash == token_hash,
    ))
    if invitation is None or invitation.accepted_at is not None or invitation.revoked_at is not None:
        raise HTTPException(400, "Invitation is invalid, revoked or already used")
    expires_at = invitation.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        raise HTTPException(400, "Invitation has expired")
    target = db.scalar(select(User).where(User.email == email))
    if target is None:
        try:
            target = create_user(db, email, request.password)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    elif not target.is_active or not verify_password(request.password, target.password_hash):
        raise HTTPException(401, "Existing account credentials are invalid")
    existing = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == invitation.workspace_id,
        WorkspaceMembership.user_id == target.id,
    ))
    if existing is not None:
        raise HTTPException(409, "User is already a workspace member")
    db.add(WorkspaceMembership(
        workspace_id=invitation.workspace_id,
        user_id=target.id,
        role=invitation.role,
    ))
    append_v3_audit_event(
        db, workspace_id=invitation.workspace_id, actor_user_id=target.id,
        event_type="WORKSPACE_INVITATION_ACCEPTED", entity_type="workspace_member", entity_id=target.id,
        payload={"email": email, "role": invitation.role, "invitation_id": invitation.id},
    )
    invitation.accepted_at = datetime.now(timezone.utc)
    token, _ = create_session(db, target)
    workspace = db.get(Workspace, invitation.workspace_id)
    db.flush()
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": target.id, "email": target.email},
        "workspace": {"id": workspace.id, "name": workspace.name, "role": invitation.role},
    }


@app.post("/v3/workspaces/{workspace_id}/audit/checkpoints", status_code=201)
def v3_create_audit_checkpoint(
    workspace_id: int,
    request: AuditCheckpointRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "admin")
    try:
        checkpoint = create_v3_audit_checkpoint(db, workspace_id)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if request.external_reference:
        checkpoint.external_reference = request.external_reference
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="AUDIT_CHECKPOINT_CREATED", entity_type="audit_checkpoint", entity_id=checkpoint.id,
        payload={"sequence": checkpoint.sequence, "chain_hash": checkpoint.chain_hash,
                 "key_id": checkpoint.key_id, "external_reference": checkpoint.external_reference},
    )
    return {"id": checkpoint.id, "sequence": checkpoint.sequence, "chain_hash": checkpoint.chain_hash,
            "signature": checkpoint.signature, "key_id": checkpoint.key_id,
            "external_reference": checkpoint.external_reference}


@app.get("/v3/workspaces/{workspace_id}/audit/checkpoints/verify")
def v3_verify_audit_checkpoints(
    workspace_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "admin")
    try:
        return verify_v3_audit_checkpoints(db, workspace_id)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.get("/v3/workspaces/{workspace_id}/audit/verify")
def v3_verify_audit_chain(workspace_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_v3_session)):
    _require_workspace(db, user, workspace_id, "viewer")
    return verify_v3_audit_chain(db, workspace_id)


@app.get("/v3/workspaces/{workspace_id}/audit/events")
def v3_list_audit_events(workspace_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_v3_session)):
    _require_workspace(db, user, workspace_id, "admin")
    from .models import V3AuditEvent
    events = db.scalars(select(V3AuditEvent).where(V3AuditEvent.workspace_id == workspace_id).order_by(V3AuditEvent.sequence)).all()
    return [{"sequence": event.sequence, "actor_user_id": event.actor_user_id, "event_type": event.event_type,
             "entity_type": event.entity_type, "entity_id": event.entity_id, "payload": event.payload,
             "previous_hash": event.previous_hash, "event_hash": event.event_hash, "created_at": event.created_at}
            for event in events]


@app.get("/v3/workspaces/{workspace_id}/members")
def v3_list_members(
    workspace_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "admin")
    rows = db.execute(
        select(User.id, User.email, WorkspaceMembership.role)
        .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
        .where(WorkspaceMembership.workspace_id == workspace_id)
        .order_by(User.email)
    ).all()
    return [{"user_id": row.id, "email": row.email, "role": row.role} for row in rows]


@app.post("/v3/workspaces/{workspace_id}/members", status_code=201)
def v3_add_member(
    workspace_id: int,
    request: WorkspaceMemberRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "admin")
    if request.role not in ROLE_LEVEL:
        raise HTTPException(422, "Unknown workspace role")
    if request.role in {"admin", "owner"} and not user.is_platform_admin:
        membership = db.scalar(select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == user.id,
        ))
        if membership is None or membership.role != "owner":
            raise HTTPException(403, "Only a workspace owner may grant admin or owner roles")
    target = db.scalar(select(User).where(User.email == request.email.strip().lower()))
    if target is None or not target.is_active:
        raise HTTPException(404, "User not found")
    existing = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id,
        WorkspaceMembership.user_id == target.id,
    ))
    if existing is not None:
        raise HTTPException(409, "User is already a workspace member")
    membership = WorkspaceMembership(workspace_id=workspace_id, user_id=target.id, role=request.role)
    db.add(membership)
    db.flush()
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="WORKSPACE_MEMBER_ADDED", entity_type="workspace_member", entity_id=target.id,
        payload={"email": target.email, "role": membership.role},
    )
    return {"user_id": target.id, "email": target.email, "role": membership.role}


@app.put("/v3/workspaces/{workspace_id}/members/{member_user_id}")
def v3_change_member_role(
    workspace_id: int,
    member_user_id: int,
    request: WorkspaceMemberRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "admin")
    if request.role not in ROLE_LEVEL:
        raise HTTPException(422, "Unknown workspace role")
    actor_membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id,
        WorkspaceMembership.user_id == user.id,
    ))
    if request.role in {"admin", "owner"} and actor_membership.role != "owner" and not user.is_platform_admin:
        raise HTTPException(403, "Only a workspace owner may grant admin or owner roles")
    target = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id,
        WorkspaceMembership.user_id == member_user_id,
    ))
    if target is None:
        raise HTTPException(404, "Workspace member not found")
    if target.role == "owner" and request.role != "owner":
        owners = db.scalar(select(func.count(WorkspaceMembership.id)).where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.role == "owner",
        )) or 0
        if owners <= 1:
            raise HTTPException(409, "A workspace must retain at least one owner")
    old_role = target.role
    target.role = request.role
    db.flush()
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="WORKSPACE_MEMBER_ROLE_CHANGED", entity_type="workspace_member", entity_id=member_user_id,
        payload={"old_role": old_role, "new_role": target.role},
    )
    return {"user_id": member_user_id, "role": target.role}


@app.delete("/v3/workspaces/{workspace_id}/members/{member_user_id}", status_code=204)
def v3_remove_member(
    workspace_id: int,
    member_user_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "admin")
    target = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id,
        WorkspaceMembership.user_id == member_user_id,
    ))
    if target is None:
        raise HTTPException(404, "Workspace member not found")
    if target.role == "owner":
        owners = db.scalar(select(func.count(WorkspaceMembership.id)).where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.role == "owner",
        )) or 0
        if owners <= 1:
            raise HTTPException(409, "A workspace must retain at least one owner")
        if not user.is_platform_admin:
            actor = db.scalar(select(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == workspace_id,
                WorkspaceMembership.user_id == user.id,
            ))
            if actor is None or actor.role != "owner":
                raise HTTPException(403, "Only a workspace owner may remove another owner")
    removed_user_id = target.user_id
    removed_role = target.role
    db.delete(target)
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="WORKSPACE_MEMBER_REMOVED", entity_type="workspace_member", entity_id=removed_user_id,
        payload={"removed_role": removed_role},
    )
    return None


@app.get("/v3/workspaces/{workspace_id}")
def v3_get_workspace(
    workspace_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    try:
        membership = require_workspace_role(db, user, workspace_id, "viewer")
    except AuthorizationError as exc:
        raise HTTPException(404, "Workspace not found") from exc
    workspace = db.get(Workspace, workspace_id)
    if workspace is None:
        raise HTTPException(404, "Workspace not found")
    return {"id": workspace.id, "name": workspace.name, "slug": workspace.slug, "role": membership.role}

def _require_workspace(db: Session, user: User, workspace_id: int, minimum_role: str = "viewer"):
    try:
        membership = require_workspace_role(db, user, workspace_id, minimum_role)
    except AuthorizationError as exc:
        raise HTTPException(404, "Workspace not found") from exc
    workspace = db.get(Workspace, workspace_id)
    if workspace is None:
        raise HTTPException(404, "Workspace not found")
    return workspace, membership


def _document_chunks(content: str, chunk_size: int = 1200, overlap: int = 150) -> list[str]:
    normalized = " ".join(content.split())
    if not normalized:
        raise HTTPException(422, "Document content must contain non-whitespace text")
    chunks = []
    start = 0
    while start < len(normalized):
        end = min(start + chunk_size, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind(" ", start + chunk_size // 2, end)
            if boundary > start:
                end = boundary
        chunks.append(normalized[start:end])
        if end >= len(normalized):
            break
        start = max(end - overlap, start + 1)
    return chunks


@app.post("/v3/workspaces/{workspace_id}/documents", status_code=201)
def v3_create_document(workspace_id: int, request: V3DocumentCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_v3_session)):
    _require_workspace(db, user, workspace_id, "member")
    name, content = request.name.strip(), request.content.strip()
    if not name or not content:
        raise HTTPException(422, "Document name and content must not be blank")
    import hashlib
    chunks = _document_chunks(content)
    if len(chunks) > MAX_V3_DOCUMENT_CHUNKS:
        raise HTTPException(413, f"Document exceeds the {MAX_V3_DOCUMENT_CHUNKS}-chunk ingestion limit")
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    if db.bind.dialect.name == "postgresql":
        lock_key = f"axiom:document:{workspace_id}:{name}"
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"), {"lock_key": lock_key})
    document = db.scalar(
        select(Document).where(Document.workspace_id == workspace_id, Document.name == name).with_for_update()
    )
    if document is None:
        document = Document(workspace_id=workspace_id, name=name)
        db.add(document)
        db.flush()
    latest = db.scalar(select(func.max(DocumentVersion.version_number)).where(DocumentVersion.document_id == document.id)) or 0
    current = db.scalar(select(DocumentVersion).where(
        DocumentVersion.document_id == document.id,
        DocumentVersion.version_number == latest,
    )) if latest else None
    if current is not None and current.content_hash == digest:
        chunk_count = db.scalar(select(func.count(EvidenceChunk.id)).where(
            EvidenceChunk.document_version_id == current.id
        )) or 0
        return {"document_id": document.id, "workspace_id": workspace_id, "name": document.name,
                "version_id": current.id, "version_number": current.version_number,
                "content_hash": digest, "chunk_count": chunk_count, "unchanged": True}
    version = DocumentVersion(document_id=document.id, version_number=latest + 1, content_hash=digest, content=content)
    db.add(version)
    db.flush()
    for index, chunk in enumerate(chunks):
        db.add(EvidenceChunk(document_version_id=version.id, chunk_index=index, content=chunk, content_hash=hashlib.sha256(chunk.encode("utf-8")).hexdigest()))
    db.flush()
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="DOCUMENT_VERSION_CREATED", entity_type="document",
        entity_id=document.id,
        payload={"version_id": version.id, "version_number": version.version_number,
                 "content_hash": digest, "chunk_count": len(chunks)},
    )
    return {"document_id": document.id, "workspace_id": workspace_id, "name": document.name, "version_id": version.id, "version_number": version.version_number, "content_hash": digest, "chunk_count": len(chunks), "unchanged": False}


@app.post("/v3/workspaces/{workspace_id}/documents/upload", status_code=202)
async def v3_upload_document(
    workspace_id: int,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    """Persist a bounded upload and enqueue isolated extraction for the durable worker."""
    _require_workspace(db, user, workspace_id, "member")
    filename = (file.filename or "document.txt").replace(chr(92), "/").split("/")[-1]
    suffix = Path(filename).suffix.lower()
    if suffix not in {".txt", ".md", ".pdf", ".docx"}:
        raise HTTPException(415, "Supported formats: TXT, Markdown, PDF and DOCX")
    data = await file.read(25 * 1024 * 1024 + 1)
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(413, "File exceeds the 25 MiB upload limit")
    if suffix == ".pdf" and not data.startswith(b"%PDF-"):
        raise HTTPException(415, "File content does not match PDF format")
    if suffix == ".docx" and not data.startswith(b"PK"):
        raise HTTPException(415, "File content does not match DOCX format")
    if db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext('axiom:upload-storage'))"))
    upload_root = Path(os.getenv("AXIOM_UPLOAD_DIR", "/tmp/axiom-uploads")).resolve()
    try:
        storage_limit = int(os.getenv("AXIOM_UPLOAD_STORAGE_LIMIT_BYTES", str(1024 * 1024 * 1024)))
        if storage_limit < 1:
            raise ValueError("upload storage limit must be positive")
        upload_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        staged_bytes = sum(
            item.stat().st_size for item in upload_root.iterdir()
            if item.is_file() and not item.is_symlink()
        )
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Upload storage is unavailable or misconfigured") from exc
    if staged_bytes + len(data) > storage_limit:
        raise HTTPException(507, "Upload staging storage budget is exhausted; retry after queued uploads are processed")
    upload_path = upload_root / f"upload-{uuid.uuid4().hex}{suffix}"
    try:
        await run_in_threadpool(upload_path.write_bytes, data)
        job = enqueue_job(
            db, workspace_id=workspace_id, actor_user_id=user.id,
            job_type="ingest_document", idempotency_key=f"ingest-{uuid.uuid4().hex}",
            payload={"file_path": str(upload_path), "document_name": Path(filename).stem[:200] or "document", "suffix": suffix},
            max_attempts=3,
        )
    except Exception:
        upload_path.unlink(missing_ok=True)
        raise
    return {"status": "QUEUED", "job_id": job.id, "filename": filename,
            "message": "Upload accepted; extraction and ingestion are running in the background."}

@app.get("/v3/workspaces/{workspace_id}/documents/{document_id}/evidence")
def v3_document_evidence(
    workspace_id: int,
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "viewer")
    document = db.scalar(select(Document).where(
        Document.id == document_id, Document.workspace_id == workspace_id
    ))
    if document is None:
        raise HTTPException(404, "Document not found")
    rows = db.execute(
        select(DocumentVersion, EvidenceChunk)
        .join(EvidenceChunk, EvidenceChunk.document_version_id == DocumentVersion.id)
        .where(DocumentVersion.document_id == document_id)
        .order_by(DocumentVersion.version_number, EvidenceChunk.chunk_index)
    ).all()
    return [{
        "version_id": version.id,
        "version_number": version.version_number,
        "source_hash": version.content_hash,
        "chunk_id": chunk.id,
        "chunk_index": chunk.chunk_index,
        "content": chunk.content,
        "content_hash": chunk.content_hash,
    } for version, chunk in rows]


@app.get("/v3/workspaces/{workspace_id}/answers/{answer_id}/claims/{claim_ordinal}/evidence")
def v3_claim_evidence(
    workspace_id: int,
    answer_id: int,
    claim_ordinal: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "viewer")
    answer = db.scalar(select(Answer).where(
        Answer.id == answer_id, Answer.workspace_id == workspace_id
    ))
    if answer is None or answer.current_version_id is None:
        raise HTTPException(404, "Answer not found")
    occurrence = db.scalar(select(ClaimOccurrence).where(
        ClaimOccurrence.answer_version_id == answer.current_version_id,
        ClaimOccurrence.ordinal == claim_ordinal,
    ))
    if occurrence is None:
        raise HTTPException(404, "Claim not found")
    rows = db.execute(
        select(EvidenceSnapshot, EvidenceChunk, DocumentVersion, Document)
        .join(EvidenceChunk, EvidenceChunk.id == EvidenceSnapshot.evidence_chunk_id)
        .join(DocumentVersion, DocumentVersion.id == EvidenceChunk.document_version_id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(EvidenceSnapshot.occurrence_id == occurrence.id)
        .where(Document.workspace_id == workspace_id)
        .order_by(EvidenceSnapshot.id)
    ).all()
    return [{
        "claim": occurrence.claim_text,
        "claim_status": occurrence.status,
        "evidence_chunk_id": chunk.id,
        "document_id": document.id,
        "document_name": document.name,
        "source_version": version.version_number,
        "captured_text": snapshot.captured_text,
        "captured_hash": snapshot.captured_hash,
        "current_source_hash": chunk.content_hash,
    } for snapshot, chunk, version, document in rows]


@app.get("/v3/workspaces/{workspace_id}/documents")
def v3_list_documents(workspace_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_v3_session)):
    _require_workspace(db, user, workspace_id, "viewer")
    documents = db.scalars(select(Document).where(Document.workspace_id == workspace_id).order_by(Document.id)).all()
    result = []
    for document in documents:
        latest = db.scalar(select(func.max(DocumentVersion.version_number)).where(DocumentVersion.document_id == document.id)) or 0
        result.append({"id": document.id, "name": document.name, "latest_version": latest})
    return result


@app.get("/v3/workspaces/{workspace_id}/documents/{document_id}/versions")
def v3_document_versions(workspace_id: int, document_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_v3_session)):
    _require_workspace(db, user, workspace_id, "viewer")
    document = db.scalar(select(Document).where(Document.id == document_id, Document.workspace_id == workspace_id))
    if document is None:
        raise HTTPException(404, "Document not found")
    versions = db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == document_id).order_by(DocumentVersion.version_number)).all()
    return [{"id": v.id, "version_number": v.version_number, "content_hash": v.content_hash, "created_at": v.created_at} for v in versions]

def _rank_workspace_chunks(db: Session, workspace_id: int, question: str, limit: int):
    import re
    terms = {term for term in re.findall(r"[a-z0-9]+", question.lower()) if len(term) > 1}
    if not terms:
        return []
    rows = db.execute(
        select(EvidenceChunk, Document.name, DocumentVersion.version_number)
        .join(DocumentVersion, EvidenceChunk.document_version_id == DocumentVersion.id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(Document.workspace_id == workspace_id)
        .where(DocumentVersion.version_number == select(func.max(DocumentVersion.version_number)).where(DocumentVersion.document_id == Document.id).correlate(Document).scalar_subquery())
    ).all()
    ranked = []
    for chunk, source_name, version_number in rows:
        words = set(re.findall(r"[a-z0-9]+", chunk.content.lower()))
        overlap = len(terms & words)
        if overlap:
            ranked.append((overlap / max(len(terms), 1), chunk, source_name, version_number))
    ranked.sort(key=lambda item: (-item[0], item[2], item[1].chunk_index))
    return ranked[:limit]


@app.post("/v3/workspaces/{workspace_id}/answers", status_code=201)
def v3_create_answer(workspace_id: int, request: V3AskRequest, user: User = Depends(get_current_user), db: Session = Depends(get_v3_session)):
    _require_workspace(db, user, workspace_id, "member")
    ranked = _rank_workspace_chunks(db, workspace_id, request.question, request.limit)
    if not ranked:
        return {"status": "NO_RELEVANT_EVIDENCE", "answer_id": None, "answer": None, "evidence": []}
    evidence_items = [
        {"chunk_id": chunk.id, "source_name": source_name, "source_version": version_number,
         "content": chunk.content, "score": score}
        for score, chunk, source_name, version_number in ranked
    ]
    generation_mode = "extractive"
    if llm_configured():
        try:
            answer_text = generate_grounded_answer(request.question, evidence_items)
            generation_mode = "llm"
        except GenerationError as exc:
            raise HTTPException(502, "Configured answer provider failed; no answer was persisted") from exc
    else:
        answer_text = " ".join(item[1].content for item in ranked)
    answer = Answer(workspace_id=workspace_id, question=request.question)
    db.add(answer)
    db.flush()
    answer_version = AnswerVersion(answer_id=answer.id, version_number=1, answer_text=answer_text)
    db.add(answer_version)
    db.flush()
    ordinal = 0
    validation_summary = []
    if generation_mode == "extractive":
        claim_records = []
        seen_claims: set[str] = set()
        for _, chunk, source_name, version_number in ranked:
            atomic_claims = extract_atomic_claims(chunk.content)
            claim_texts = [item.text for item in atomic_claims] or [chunk.content]
            for claim_text in claim_texts:
                claim_key = " ".join(claim_text.lower().split())
                if claim_key in seen_claims:
                    continue
                seen_claims.add(claim_key)
                validation = validate_claim_against_any(claim_text, [chunk.content])
                claim_records.append((claim_text, validation, [chunk]))
    else:
        import re
        atomic_claims = extract_atomic_claims(answer_text)
        claim_records = []
        for item in atomic_claims:
            claim_text = item.text
            refs = [int(value) for value in re.findall(r"\[E(\d+)\]", claim_text)]
            cited = [ranked[index - 1][1] for index in refs if 1 <= index <= len(ranked)]
            clean_claim = re.sub(r"\s*\[E\d+\]", "", claim_text).strip()
            normalized_claim = " ".join(re.findall(r"[a-z0-9]+", clean_claim.lower()))
            validation = validate_claim_against_any(
                claim_text,
                [chunk.content for chunk in cited] if cited and len(cited) == len(refs) else [],
            )
            claim_records.append((claim_text, validation, cited))
    for claim_text, validation, supporting_chunks in claim_records:
        claim_status = validation["status"]
        claim = Claim()
        db.add(claim)
        db.flush()
        occurrence = ClaimOccurrence(
            claim_id=claim.id,
            answer_version_id=answer_version.id,
            claim_text=claim_text,
            ordinal=ordinal,
            status=claim_status,
        )
        db.add(occurrence)
        db.flush()
        logical_claim = V2Claim(
            answer_id=answer.id,
            logical_key=f"claim-{ordinal + 1}",
        )
        db.add(logical_claim)
        db.flush()
        claim_version = V2ClaimVersion(
            v2_claim_id=logical_claim.id,
            claim_text=claim_text,
            text_hash=__import__("hashlib").sha256(" ".join(claim_text.lower().split()).encode("utf-8")).hexdigest(),
        )
        db.add(claim_version)
        db.flush()
        v2_occurrence = V2ClaimOccurrence(
            v2_claim_version_id=claim_version.id,
            answer_version_id=answer_version.id,
            ordinal=ordinal,
            status=claim_status,
        )
        db.add(v2_occurrence)
        db.flush()
        group = None
        if supporting_chunks:
            group = V2EvidenceGroup(claim_occurrence_id=v2_occurrence.id, group_type="ALTERNATIVE")
            db.add(group)
            db.flush()
        for chunk in supporting_chunks:
            if group is not None:
                db.add(V2EvidenceGroupMember(
                    group_id=group.id,
                    evidence_chunk_id=chunk.id,
                    relationship="SUPPORTS" if claim_status == "SUPPORTED" else "CONTEXTUALIZES",
                ))
                db.add(V2ClaimValidation(
                    claim_occurrence_id=v2_occurrence.id,
                    group_id=group.id,
                    evidence_chunk_id=chunk.id,
                    entailment=float(validation.get("entailment", 0.0)),
                    contradiction=float(validation.get("contradiction", 0.0)),
                    neutral=float(validation.get("neutral", 1.0)),
                    predicted="entailment" if claim_status == "SUPPORTED" else "neutral",
                    method=validation.get("method", "unresolved"),
                    calibrated=bool(validation.get("calibrated", False)),
                ))
            db.add(EvidenceSnapshot(
                occurrence_id=occurrence.id,
                evidence_chunk_id=chunk.id,
                captured_text=chunk.content,
                captured_hash=chunk.content_hash,
            ))
        validation_summary.append({"ordinal": ordinal, **validation})
        ordinal += 1
    answer.current_version_id = answer_version.id
    db.add(MaintenanceEvent(answer_id=answer.id, event_type="V3_ANSWER_CREATED", payload=__import__("json").dumps({"workspace_id": workspace_id, "evidence_chunks": [item[1].id for item in ranked]}, sort_keys=True)))
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="ANSWER_CREATED", entity_type="answer", entity_id=answer.id,
        payload={"answer_version_id": answer_version.id, "claim_count": ordinal,
                 "generation_mode": generation_mode, "claim_validation": validation_summary,
                 "evidence_chunk_ids": [item[1].id for item in ranked]},
    )
    db.flush()
    return {"status": "ANSWERED_EXTRACTIVELY" if generation_mode == "extractive" else "ANSWERED_WITH_PROVIDER", "generation_mode": generation_mode, "answer_id": answer.id, "answer_version": 1, "answer": answer_text, "claims": validation_summary, "evidence": evidence_items}


@app.get("/v3/workspaces/{workspace_id}/answers")
def v3_list_answers(workspace_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_v3_session)):
    _require_workspace(db, user, workspace_id, "viewer")
    answers = db.scalars(select(Answer).where(Answer.workspace_id == workspace_id).order_by(Answer.id.desc())).all()
    return [{"id": item.id, "question": item.question, "current_version_id": item.current_version_id, "created_at": item.created_at} for item in answers]


@app.get("/v3/workspaces/{workspace_id}/answers/{answer_id}")
def v3_get_answer(workspace_id: int, answer_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_v3_session)):
    _require_workspace(db, user, workspace_id, "viewer")
    answer = db.scalar(select(Answer).where(Answer.id == answer_id, Answer.workspace_id == workspace_id))
    if answer is None:
        raise HTTPException(404, "Answer not found")
    version = db.get(AnswerVersion, answer.current_version_id)
    occurrences = db.scalars(select(ClaimOccurrence).where(ClaimOccurrence.answer_version_id == version.id).order_by(ClaimOccurrence.ordinal)).all()
    return {"id": answer.id, "question": answer.question, "version": version.version_number, "answer": version.answer_text, "claims": [{"text": occurrence.claim_text, "status": occurrence.status} for occurrence in occurrences]}


@app.post("/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/reconcile")
def v3_v4_reconcile(
    workspace_id: int,
    answer_id: int,
    request: V4ReconciliationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "member")
    answer = db.scalar(select(Answer).where(
        Answer.id == answer_id, Answer.workspace_id == workspace_id
    ))
    if answer is None:
        raise HTTPException(404, "Answer not found")
    try:
        service = AXIOMV4(make_session_factory(db.get_bind()), validator=v4_validator)
        result = service.reconcile_answer_versions(
            answer_id,
            request.current_answer_version_id,
            request.previous_answer_version_id,
            threshold=request.threshold,
            ambiguity_margin=request.ambiguity_margin,
            retirement_evidence=request.retirement_evidence,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    append_v3_audit_event(
        db,
        workspace_id=workspace_id,
        actor_user_id=user.id,
        event_type="V4_RECONCILIATION_COMPLETED",
        entity_type="v4_reconciliation_run",
        entity_id=result["run_id"],
        payload={
            "input_hash": result["input_hash"],
            "idempotent_replay": result["idempotent_replay"],
            "algorithm": result["result"]["algorithm"],
        },
    )
    db.flush()
    return result


@app.get("/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/runs/{run_id}")
def v3_v4_get_run(
    workspace_id: int,
    answer_id: int,
    run_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "viewer")
    run = db.scalar(select(V4ReconciliationRun).where(
        V4ReconciliationRun.id == run_id,
        V4ReconciliationRun.answer_id == answer_id,
        V4ReconciliationRun.workspace_id == workspace_id,
    ))
    if run is None:
        raise HTTPException(404, "V4 reconciliation run not found")
    return {
        "run_id": run.id,
        "answer_id": run.answer_id,
        "previous_answer_version_id": run.previous_answer_version_id,
        "current_answer_version_id": run.current_answer_version_id,
        "algorithm_version": run.algorithm_version,
        "input_hash": run.input_hash,
        "configuration": run.configuration,
        "result": run.result,
        "created_at": run.created_at,
    }


@app.post("/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/occurrences/{occurrence_id}/repair-proposals")
def v3_v4_propose_repair(
    workspace_id: int,
    answer_id: int,
    occurrence_id: int,
    request: V4RepairProposalRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "editor")
    occurrence = db.get(V4ClaimOccurrence, occurrence_id)
    version = db.get(V4ClaimVersion, occurrence.claim_version_id) if occurrence else None
    lineage = db.get(V4ClaimLineage, version.lineage_id) if version else None
    run = db.get(V4ReconciliationRun, request.run_id)
    if (
        lineage is None or lineage.answer_id != answer_id or lineage.workspace_id != workspace_id
        or run is None or run.answer_id != answer_id or run.workspace_id != workspace_id
    ):
        raise HTTPException(404, "V4 claim occurrence or reconciliation run not found")
    try:
        result = AXIOMV4(make_session_factory(db.get_bind()), validator=v4_validator).propose_repair_candidates(
            request.run_id, occurrence_id, limit=request.limit,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="V4_REPAIR_PROPOSALS_GENERATED",
        entity_type="v4_claim_occurrence", entity_id=occurrence_id,
        payload={"run_id": request.run_id, "status": result["status"],
                 "proposal_ids": [item["proposal_id"] for item in result.get("candidates", [])]},
    )
    db.flush()
    return result


@app.post("/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/repair-proposals/{proposal_id}/commit")
def v3_v4_commit_repair(
    workspace_id: int,
    answer_id: int,
    proposal_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "editor")
    proposal = db.get(V4RepairProposal, proposal_id)
    run = db.get(V4ReconciliationRun, proposal.run_id) if proposal else None
    occurrence = db.get(V4ClaimOccurrence, proposal.claim_occurrence_id) if proposal else None
    version = db.get(V4ClaimVersion, occurrence.claim_version_id) if occurrence else None
    lineage = db.get(V4ClaimLineage, version.lineage_id) if version else None
    if (
        lineage is None or lineage.answer_id != answer_id or lineage.workspace_id != workspace_id
        or run is None or run.answer_id != answer_id or run.workspace_id != workspace_id
    ):
        raise HTTPException(404, "V4 repair proposal not found")
    try:
        result = AXIOMV4(make_session_factory(db.get_bind()), validator=v4_validator).commit_repair(proposal_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    if not result.get("idempotent_replay"):
        append_v3_audit_event(
            db, workspace_id=workspace_id, actor_user_id=user.id,
            event_type="V4_REPAIR_COMMITTED", entity_type="v4_repair_commit",
            entity_id=result["commit_id"],
            payload={
                "proposal_id": proposal_id,
                "new_answer_version_id": result["new_answer_version_id"],
                "reconciliation_run_id": result["reconciliation_run_id"],
            },
        )
        db.flush()
    return result


@app.post("/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/runs/{run_id}/reconcile-evidence")
def v3_v4_reconcile_evidence(
    workspace_id: int,
    answer_id: int,
    run_id: int,
    request: V4SourceReconciliationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "editor")
    run = db.scalar(select(V4ReconciliationRun).where(
        V4ReconciliationRun.id == run_id,
        V4ReconciliationRun.answer_id == answer_id,
        V4ReconciliationRun.workspace_id == workspace_id,
    ))
    if run is None:
        raise HTTPException(404, "V4 reconciliation run not found")
    previous_version = db.get(DocumentVersion, request.previous_document_version_id)
    current_version = db.get(DocumentVersion, request.current_document_version_id)
    previous_document = db.get(Document, previous_version.document_id) if previous_version else None
    current_document = db.get(Document, current_version.document_id) if current_version else None
    if (
        previous_document is None or current_document is None
        or previous_document.workspace_id != workspace_id
        or current_document.workspace_id != workspace_id
    ):
        raise HTTPException(404, "Source document version not found")
    try:
        result = AXIOMV4(make_session_factory(db.get_bind()), validator=v4_validator).reconcile_source_evidence(
            run_id,
            request.previous_document_version_id,
            request.current_document_version_id,
            similarity_threshold=request.similarity_threshold,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="V4_SOURCE_EVIDENCE_RECONCILED",
        entity_type="v4_reconciliation_run", entity_id=run_id,
        payload={
            "previous_document_version_id": request.previous_document_version_id,
            "current_document_version_id": request.current_document_version_id,
            "transition_count": len(result["transitions"]),
            "idempotent_replay": result["idempotent_replay"],
        },
    )
    db.flush()
    return result


@app.post("/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/occurrences/{occurrence_id}/evidence-groups")
def v3_v4_add_evidence_group(
    workspace_id: int,
    answer_id: int,
    occurrence_id: int,
    request: V4EvidenceGroupRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "editor")
    occurrence = db.get(V4ClaimOccurrence, occurrence_id)
    version = db.get(V4ClaimVersion, occurrence.claim_version_id) if occurrence else None
    lineage = db.get(V4ClaimLineage, version.lineage_id) if version else None
    if lineage is None or lineage.answer_id != answer_id or lineage.workspace_id != workspace_id:
        raise HTTPException(404, "V4 claim occurrence not found")
    try:
        group_id = AXIOMV4(make_session_factory(db.get_bind()), validator=v4_validator).add_evidence_group(
            occurrence_id,
            request.group_type,
            [item.model_dump() for item in request.members],
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="V4_EVIDENCE_GROUP_CREATED", entity_type="v4_evidence_group",
        entity_id=group_id, payload={"answer_id": answer_id, "occurrence_id": occurrence_id,
                                     "group_type": request.group_type},
    )
    db.flush()
    return {"group_id": group_id, "group_type": request.group_type}


@app.post("/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/evidence-groups/{group_id}/validations")
def v3_v4_record_evidence_validation(
    workspace_id: int,
    answer_id: int,
    group_id: int,
    request: V4EvidenceValidationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "member")
    group = db.get(V4EvidenceGroup, group_id)
    occurrence = db.get(V4ClaimOccurrence, group.claim_occurrence_id) if group else None
    version = db.get(V4ClaimVersion, occurrence.claim_version_id) if occurrence else None
    lineage = db.get(V4ClaimLineage, version.lineage_id) if version else None
    if lineage is None or lineage.answer_id != answer_id or lineage.workspace_id != workspace_id:
        raise HTTPException(404, "V4 evidence group not found")
    try:
        validation_id = AXIOMV4(make_session_factory(db.get_bind()), validator=v4_validator).record_evidence_validation(
            group_id, request.evidence_chunk_id, request.status, request.method, request.details,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="V4_EVIDENCE_VALIDATED", entity_type="v4_evidence_validation",
        entity_id=validation_id, payload={"answer_id": answer_id, "group_id": group_id,
                                           "evidence_chunk_id": request.evidence_chunk_id,
                                           "status": request.status, "method": request.method},
    )
    db.flush()
    return {"validation_id": validation_id, "status": request.status}


@app.get("/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/evidence-groups/{group_id}/support")
def v3_v4_evaluate_evidence_group(
    workspace_id: int,
    answer_id: int,
    group_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "viewer")
    group = db.get(V4EvidenceGroup, group_id)
    occurrence = db.get(V4ClaimOccurrence, group.claim_occurrence_id) if group else None
    version = db.get(V4ClaimVersion, occurrence.claim_version_id) if occurrence else None
    lineage = db.get(V4ClaimLineage, version.lineage_id) if version else None
    if lineage is None or lineage.answer_id != answer_id or lineage.workspace_id != workspace_id:
        raise HTTPException(404, "V4 evidence group not found")
    try:
        return AXIOMV4(make_session_factory(db.get_bind()), validator=v4_validator).evaluate_evidence_group(group_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/v3/workspaces/{workspace_id}/answers/{answer_id}/versions")
def v3_answer_versions(
    workspace_id: int,
    answer_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "viewer")
    answer = db.scalar(select(Answer).where(
        Answer.id == answer_id, Answer.workspace_id == workspace_id
    ))
    if answer is None:
        raise HTTPException(404, "Answer not found")
    versions = db.scalars(
        select(AnswerVersion).where(AnswerVersion.answer_id == answer_id)
        .order_by(AnswerVersion.version_number)
    ).all()
    result = []
    for version in versions:
        claims = db.scalars(
            select(ClaimOccurrence).where(ClaimOccurrence.answer_version_id == version.id)
            .order_by(ClaimOccurrence.ordinal)
        ).all()
        result.append({
            "id": version.id,
            "version_number": version.version_number,
            "answer_text": version.answer_text,
            "parent_version_id": version.parent_version_id,
            "claims": [{"ordinal": claim.ordinal, "text": claim.claim_text, "status": claim.status} for claim in claims],
            "created_at": version.created_at,
        })
    return result


@app.get("/v3/workspaces/{workspace_id}/answers/{answer_id}/events")
def v3_answer_events(
    workspace_id: int,
    answer_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "viewer")
    answer = db.scalar(select(Answer).where(
        Answer.id == answer_id, Answer.workspace_id == workspace_id
    ))
    if answer is None:
        raise HTTPException(404, "Answer not found")
    events = db.scalars(
        select(MaintenanceEvent).where(MaintenanceEvent.answer_id == answer_id)
        .order_by(MaintenanceEvent.id)
    ).all()
    return [{"id": event.id, "event_type": event.event_type, "payload": event.payload, "created_at": event.created_at} for event in events]


@app.post("/v3/workspaces/{workspace_id}/answers/{answer_id}/revalidate", status_code=202)
def v3_enqueue_revalidation(workspace_id: int, answer_id: int, request: V3RevalidationRequest, user: User = Depends(get_current_user), db: Session = Depends(get_v3_session)):
    _require_workspace(db, user, workspace_id, "member")
    answer = db.scalar(select(Answer).where(Answer.id == answer_id, Answer.workspace_id == workspace_id))
    if answer is None:
        raise HTTPException(404, "Answer not found")
    try:
        job = enqueue_job(db, workspace_id=workspace_id, actor_user_id=user.id, job_type="revalidate_answer", idempotency_key=request.idempotency_key, payload={"answer_id": answer_id})
    except JobStateError as exc:
        raise HTTPException(409, str(exc)) from exc
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="ANSWER_REVALIDATION_QUEUED", entity_type="answer", entity_id=answer.id,
        payload={"job_id": job.id, "idempotency_key": job.idempotency_key},
    )
    return {"job_id": job.id, "status": job.status, "idempotency_key": job.idempotency_key}


@app.get("/v3/workspaces/{workspace_id}/jobs/{job_id}")
def v3_get_job(workspace_id: int, job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_v3_session)):
    _require_workspace(db, user, workspace_id, "viewer")
    job = db.scalar(select(BackgroundJob).where(BackgroundJob.id == job_id, BackgroundJob.workspace_id == workspace_id))
    if job is None:
        raise HTTPException(404, "Job not found")
    return {"id": job.id, "type": job.job_type, "status": job.status, "attempts": job.attempts, "max_attempts": job.max_attempts, "last_error": job.last_error, "created_at": job.created_at}

@app.post("/v3/workspaces/{workspace_id}/answers/{answer_id}/repair")
def v3_approve_repair(
    workspace_id: int,
    answer_id: int,
    request: V3RepairRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_v3_session),
):
    _require_workspace(db, user, workspace_id, "editor")
    answer = db.scalar(select(Answer).where(
        Answer.id == answer_id, Answer.workspace_id == workspace_id
    ))
    if answer is None or answer.current_version_id is None:
        raise HTTPException(404, "Answer not found")
    current = db.get(AnswerVersion, answer.current_version_id)
    occurrences = db.scalars(
        select(ClaimOccurrence)
        .where(ClaimOccurrence.answer_version_id == current.id)
        .order_by(ClaimOccurrence.ordinal)
    ).all()
    target = next((item for item in occurrences if item.ordinal == request.claim_ordinal), None)
    if target is None:
        raise HTTPException(404, "Claim not found")
    if target.status != "UNRESOLVED":
        raise HTTPException(409, "Repair requires an unresolved claim in the current answer version")
    document = db.scalar(select(Document).where(
        Document.id == request.document_id, Document.workspace_id == workspace_id
    ))
    if document is None:
        raise HTTPException(404, "Source document not found")
    latest = db.scalar(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document.id)
        .order_by(DocumentVersion.version_number.desc())
        .limit(1)
    )
    if latest is None:
        raise HTTPException(409, "Source has no current version")
    chunks = db.scalars(
        select(EvidenceChunk)
        .where(EvidenceChunk.document_version_id == latest.id)
        .order_by(EvidenceChunk.chunk_index)
    ).all()
    import re
    def normalized(value: str) -> str:
        return " ".join(re.findall(r"[a-z0-9]+", value.lower()))
    replacement = normalized(request.replacement_text)
    matched = next((chunk for chunk in chunks if replacement and replacement in normalized(chunk.content)), None)
    if matched is None:
        raise HTTPException(422, "Replacement must match text in the selected document's latest source version")
    replacement_text = request.replacement_text.strip()
    target_start = current.answer_text.find(target.claim_text)
    if target_start < 0 or current.answer_text.find(target.claim_text, target_start + 1) >= 0:
        raise HTTPException(409, "Claim text is ambiguous in the answer; automatic replacement is unsafe")
    updated_text = current.answer_text[:target_start] + replacement_text + current.answer_text[target_start + len(target.claim_text):]
    if updated_text == current.answer_text:
        raise HTTPException(422, "Repair would not change the answer")
    next_version = AnswerVersion(
        answer_id=answer.id,
        version_number=current.version_number + 1,
        answer_text=updated_text,
        parent_version_id=current.id,
    )
    db.add(next_version)
    db.flush()
    for occurrence in occurrences:
        if occurrence.id == target.id:
            new_claim = Claim()
            db.add(new_claim)
            db.flush()
            new_occurrence = ClaimOccurrence(
                claim_id=new_claim.id,
                answer_version_id=next_version.id,
                claim_text=replacement_text,
                ordinal=occurrence.ordinal,
                status="REPAIRED",
            )
            db.add(new_occurrence)
            db.flush()
            db.add(EvidenceSnapshot(
                occurrence_id=new_occurrence.id,
                evidence_chunk_id=matched.id,
                captured_text=matched.content,
                captured_hash=matched.content_hash,
            ))
        else:
            new_occurrence = ClaimOccurrence(
                claim_id=occurrence.claim_id,
                answer_version_id=next_version.id,
                claim_text=occurrence.claim_text,
                ordinal=occurrence.ordinal,
                status=occurrence.status,
            )
            db.add(new_occurrence)
            db.flush()
            snapshots = db.scalars(select(EvidenceSnapshot).where(
                EvidenceSnapshot.occurrence_id == occurrence.id
            )).all()
            for snapshot in snapshots:
                db.add(EvidenceSnapshot(
                    occurrence_id=new_occurrence.id,
                    evidence_chunk_id=snapshot.evidence_chunk_id,
                    captured_text=snapshot.captured_text,
                    captured_hash=snapshot.captured_hash,
                ))
    answer.current_version_id = next_version.id
    db.add(MaintenanceEvent(
        answer_id=answer.id,
        event_type="V3_CLAIM_REPAIR_APPROVED",
        payload=__import__("json").dumps({
            "workspace_id": workspace_id,
            "actor_user_id": user.id,
            "claim_ordinal": request.claim_ordinal,
            "source_document_id": document.id,
            "source_version_id": latest.id,
            "evidence_chunk_id": matched.id,
            "previous_claim": target.claim_text,
            "replacement_claim": replacement_text,
            "answer_version": next_version.version_number,
        }, sort_keys=True),
    ))
    append_v3_audit_event(
        db, workspace_id=workspace_id, actor_user_id=user.id,
        event_type="CLAIM_REPAIR_APPROVED", entity_type="answer", entity_id=answer.id,
        payload={"claim_ordinal": request.claim_ordinal, "source_document_id": document.id,
                 "source_version_id": latest.id, "evidence_chunk_id": matched.id,
                 "previous_claim": target.claim_text, "replacement_claim": replacement_text,
                 "answer_version": next_version.version_number},
    )
    db.flush()
    return {"status": "REPAIR_COMMITTED", "answer_id": answer.id, "answer_version": next_version.version_number, "answer": updated_text, "repaired_claim": replacement_text, "evidence_chunk_id": matched.id}


@app.get("/sources")
def sources():
    return engine.list_sources()

@app.post("/sources")
async def upload_source(file: UploadFile = File(...), name: str | None = None):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".txt", ".md", ".pdf", ".docx"}:
        raise HTTPException(415, "Supported formats: TXT, Markdown, PDF and DOCX")
    data = await file.read(25 * 1024 * 1024 + 1)
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(413, "File exceeds the 25 MiB limit")
    try:
        with TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir) / ("upload" + suffix)
            temp_path.write_bytes(data)
            content = await run_in_threadpool(read_document_isolated, temp_path)
        source_name = (name or Path(file.filename or "document").stem).strip()
        version_id = engine.add_source(source_name, content)
        return {"source": source_name, "version_id": version_id}
    except (ValueError, OSError) as exc:
        raise HTTPException(400, str(exc)) from exc

@app.get("/sources/{source_name}/versions")
def source_versions(source_name: str):
    try:
        return engine.source_versions(source_name)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/ask")
def ask(request: AskRequest):
    try:
        return engine.answer_question(request.question, request.source, request.limit)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc

@app.post("/sources/revise")
def revise(request: SourceRevisionRequest):
    try:
        return engine.revise_source(request.name, request.content)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc

@app.post("/answers/{answer_id}/maintain")
def maintain(answer_id: int):
    try:
        return engine.maintain(answer_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc

@app.post("/answers/{answer_id}/repair")
def approve_repair(answer_id: int, request: RepairRequest):
    try:
        return engine.approve_repair(
            answer_id, request.claim_ordinal, request.replacement_text, request.source
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/answers/{answer_id}")
def answer(answer_id: int):
    try:
        return engine.show_answer(answer_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc

@app.get("/answers/{answer_id}/versions")
def answer_versions(answer_id: int):
    try:
        return engine.answer_versions(answer_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/answers/{answer_id}/events")
def events(answer_id: int):
    return engine.events(answer_id)

@app.post("/v2/answers/{answer_id}/claims")
def v2_register_claims(answer_id: int):
    try:
        return v2_engine.register_answer_claims(answer_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

@app.post("/v2/answers/{answer_id}/evidence-groups")
def v2_add_evidence_group(answer_id: int, request: EvidenceGroupRequest):
    try:
        return {"group_id": v2_engine.add_evidence_group(
            answer_id, request.claim_ordinal, request.group_type,
            [member.model_dump() for member in request.members])}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

@app.post("/v2/answers/{answer_id}/claims/{claim_ordinal}/validate")
def v2_validate_claim(answer_id: int, claim_ordinal: int, use_nli: bool = True):
    try:
        return v2_engine.validate_claim(answer_id, claim_ordinal, use_nli)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

@app.post("/v2/answers/{answer_id}/revalidate")
def v2_revalidate_answer(answer_id: int):
    try:
        return v2_engine.revalidate_answer(answer_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

@app.post("/v2/answers/{answer_id}/claims/{claim_ordinal}/repair-proposals")
def v2_repair_proposals(answer_id: int, claim_ordinal: int, limit: int = 5, use_nli: bool = True):
    try:
        return v2_engine.propose_repairs(answer_id, claim_ordinal, limit, use_nli)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

@app.get("/v2/audit/verify")
def v2_audit_verify():
    return v2_engine.verify_audit()

@app.get("/v2/audit/events")
def v2_audit_events(answer_id: int | None = None):
    return v2_engine.audit_events(answer_id)

@app.post("/v2/answers/{answer_id}/repair")
def v2_commit_repair(answer_id: int, request: V2RepairCommitRequest):
    try:
        return v2_engine.commit_repair(answer_id, request.claim_ordinal, request.evidence_chunk_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
