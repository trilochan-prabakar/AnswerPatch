"""Portable SQLAlchemy 2.x schema for V3 infrastructure and V1/V2 records."""
from __future__ import annotations

from datetime import datetime
from sqlalchemy import (
    Boolean, DateTime, ForeignKey, Index, Integer, JSON, LargeBinary, String,
    Text, UniqueConstraint, func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    memberships: Mapped[list["WorkspaceMembership"]] = relationship(back_populates="workspace")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    memberships: Mapped[list["WorkspaceMembership"]] = relationship(back_populates="user")


class WorkspaceMembership(Base):
    __tablename__ = "workspace_memberships"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", name="uq_workspace_member"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="member")
    workspace: Mapped[Workspace] = relationship(back_populates="memberships")
    user: Mapped[User] = relationship(back_populates="memberships")


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int | None] = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("workspace_id", "name", name="uq_document_workspace_name"),)


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("document_id", "version_number", name="uq_document_version"),)


class EvidenceChunk(Base):
    __tablename__ = "evidence_chunks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_version_id: Mapped[int] = mapped_column(ForeignKey("document_versions.id"), nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    __table_args__ = (UniqueConstraint("document_version_id", "chunk_index", name="uq_chunk_position"),)


class Answer(Base):
    __tablename__ = "answers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int | None] = mapped_column(ForeignKey("workspaces.id"), index=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    current_version_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AnswerVersion(Base):
    __tablename__ = "answer_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey("answers.id"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    parent_version_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("answer_id", "version_number", name="uq_answer_version"),)


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClaimOccurrence(Base):
    __tablename__ = "claim_occurrences"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id"), nullable=False)
    answer_version_id: Mapped[int] = mapped_column(ForeignKey("answer_versions.id"), nullable=False, index=True)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="SUPPORTED")
    __table_args__ = (UniqueConstraint("answer_version_id", "ordinal", name="uq_claim_occurrence_ordinal"),)


class EvidenceSnapshot(Base):
    __tablename__ = "evidence_snapshots"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    occurrence_id: Mapped[int] = mapped_column(ForeignKey("claim_occurrences.id"), nullable=False)
    evidence_chunk_id: Mapped[int] = mapped_column(ForeignKey("evidence_chunks.id"), nullable=False)
    captured_text: Mapped[str] = mapped_column(Text, nullable=False)
    captured_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class MaintenanceEvent(Base):
    __tablename__ = "maintenance_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey("answers.id"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BackgroundJob(Base):
    __tablename__ = "background_jobs"
    __table_args__ = (Index("ix_jobs_claimable", "status", "available_at"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id"), nullable=False, index=True)
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    job_type: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    lease_token: Mapped[str | None] = mapped_column(String(64), unique=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditCheckpoint(Base):
    __tablename__ = "audit_checkpoints"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    chain_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    signature: Mapped[bytes | None] = mapped_column(LargeBinary)
    external_reference: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V2Claim(Base):
    __tablename__ = "v2_claims"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey("answers.id"), nullable=False, index=True)
    logical_key: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V2ClaimVersion(Base):
    __tablename__ = "v2_claim_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    v2_claim_id: Mapped[int] = mapped_column(ForeignKey("v2_claims.id"), nullable=False, index=True)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    text_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V2ClaimOccurrence(Base):
    __tablename__ = "v2_claim_occurrences"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    v2_claim_version_id: Mapped[int] = mapped_column(ForeignKey("v2_claim_versions.id"), nullable=False)
    answer_version_id: Mapped[int] = mapped_column(ForeignKey("answer_versions.id"), nullable=False, index=True)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="PENDING")
    start_offset: Mapped[int | None] = mapped_column(Integer)
    end_offset: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint("answer_version_id", "ordinal", name="uq_v2_occurrence_ordinal"),)


class V2ClaimLineage(Base):
    __tablename__ = "v2_claim_lineage"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey("answers.id"), nullable=False, index=True)
    from_claim_version_id: Mapped[int | None] = mapped_column(ForeignKey("v2_claim_versions.id"))
    to_claim_version_id: Mapped[int | None] = mapped_column(ForeignKey("v2_claim_versions.id"))
    relation: Mapped[str] = mapped_column(String(40), nullable=False)
    score: Mapped[float] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V2EvidenceGroup(Base):
    __tablename__ = "v2_evidence_groups"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim_occurrence_id: Mapped[int] = mapped_column(ForeignKey("v2_claim_occurrences.id"), nullable=False, index=True)
    group_type: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V2EvidenceGroupMember(Base):
    __tablename__ = "v2_evidence_group_members"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("v2_evidence_groups.id"), nullable=False)
    evidence_chunk_id: Mapped[int] = mapped_column(ForeignKey("evidence_chunks.id"), nullable=False)
    relationship: Mapped[str] = mapped_column(String(20), nullable=False)
    __table_args__ = (UniqueConstraint("group_id", "evidence_chunk_id", name="uq_v2_group_chunk"),)


class V2ClaimValidation(Base):
    __tablename__ = "v2_claim_validations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim_occurrence_id: Mapped[int] = mapped_column(ForeignKey("v2_claim_occurrences.id"), nullable=False, index=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("v2_evidence_groups.id"))
    evidence_chunk_id: Mapped[int] = mapped_column(ForeignKey("evidence_chunks.id"), nullable=False)
    entailment: Mapped[float] = mapped_column(nullable=False)
    contradiction: Mapped[float] = mapped_column(nullable=False)
    neutral: Mapped[float] = mapped_column(nullable=False)
    predicted: Mapped[str] = mapped_column(String(20), nullable=False)
    method: Mapped[str] = mapped_column(String(80), nullable=False)
    calibrated: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V2AuditEvent(Base):
    __tablename__ = "v2_audit_events"
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[int | None] = mapped_column(ForeignKey("answers.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    previous_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WorkspaceInvitation(Base):
    __tablename__ = "workspace_invitations"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_workspace_invitation_token_hash"),
        Index("ix_workspace_invitation_lookup", "workspace_id", "email"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V3AuditEvent(Base):
    __tablename__ = "v3_audit_events"
    __table_args__ = (
        UniqueConstraint("workspace_id", "sequence", name="uq_v3_audit_workspace_sequence"),
        Index("ix_v3_audit_workspace_created", "workspace_id", "created_at"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V3AuditCheckpoint(Base):
    __tablename__ = "v3_audit_checkpoints"
    __table_args__ = (
        UniqueConstraint("workspace_id", "sequence", name="uq_v3_checkpoint_workspace_sequence"),
        Index("ix_v3_checkpoint_workspace_created", "workspace_id", "created_at"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    chain_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    signature: Mapped[str] = mapped_column(String(64), nullable=False)
    key_id: Mapped[str] = mapped_column(String(100), nullable=False)
    external_reference: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4ClaimLineage(Base):
    """Persistent identity of a factual thread, independent of its wording."""
    __tablename__ = "v4_claim_lineages"
    __table_args__ = (Index("ix_v4_lineage_answer_created", "answer_id", "created_at"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey("answers.id"), nullable=False)
    workspace_id: Mapped[int | None] = mapped_column(ForeignKey("workspaces.id"), index=True)
    lineage_key: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4ClaimVersion(Base):
    """Immutable proposition version within a persistent claim lineage."""
    __tablename__ = "v4_claim_versions"
    __table_args__ = (UniqueConstraint("lineage_id", "version_number", name="uq_v4_claim_version"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lineage_id: Mapped[int] = mapped_column(ForeignKey("v4_claim_lineages.id"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    proposition: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4ClaimOccurrence(Base):
    """A claim version's occurrence in one immutable answer version."""
    __tablename__ = "v4_claim_occurrences"
    __table_args__ = (UniqueConstraint("answer_version_id", "ordinal", name="uq_v4_occurrence_ordinal"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim_version_id: Mapped[int] = mapped_column(ForeignKey("v4_claim_versions.id"), nullable=False, index=True)
    answer_version_id: Mapped[int] = mapped_column(ForeignKey("answer_versions.id"), nullable=False, index=True)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    surface_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    start_offset: Mapped[int | None] = mapped_column(Integer)
    end_offset: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="PENDING")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4ReconciliationRun(Base):
    """Immutable record of one deterministic reconciliation execution."""
    __tablename__ = "v4_reconciliation_runs"
    __table_args__ = (
        UniqueConstraint(
            "answer_id", "previous_answer_version_id", "current_answer_version_id",
            "algorithm_version", "input_hash", name="uq_v4_reconciliation_input",
        ),
        Index("ix_v4_run_workspace_created", "workspace_id", "created_at"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey("answers.id"), nullable=False, index=True)
    workspace_id: Mapped[int | None] = mapped_column(ForeignKey("workspaces.id"), index=True)
    previous_answer_version_id: Mapped[int | None] = mapped_column(ForeignKey("answer_versions.id"))
    current_answer_version_id: Mapped[int] = mapped_column(ForeignKey("answer_versions.id"), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(100), nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    configuration: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    result: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4ClaimTransition(Base):
    """A typed transition that can have multiple source and target versions."""
    __tablename__ = "v4_claim_transitions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("v4_reconciliation_runs.id"), nullable=False, index=True)
    relation: Mapped[str] = mapped_column(String(50), nullable=False)
    score: Mapped[float] = mapped_column(nullable=False)
    score_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    rationale: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    qualifier_delta: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4TransitionSource(Base):
    __tablename__ = "v4_transition_sources"
    __table_args__ = (
        UniqueConstraint("transition_id", "ordinal", name="uq_v4_transition_source_ordinal"),
        UniqueConstraint("transition_id", "claim_version_id", name="uq_v4_transition_source_version"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transition_id: Mapped[int] = mapped_column(ForeignKey("v4_claim_transitions.id"), nullable=False, index=True)
    claim_version_id: Mapped[int] = mapped_column(ForeignKey("v4_claim_versions.id"), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)


class V4TransitionTarget(Base):
    __tablename__ = "v4_transition_targets"
    __table_args__ = (
        UniqueConstraint("transition_id", "ordinal", name="uq_v4_transition_target_ordinal"),
        UniqueConstraint("transition_id", "claim_version_id", name="uq_v4_transition_target_version"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transition_id: Mapped[int] = mapped_column(ForeignKey("v4_claim_transitions.id"), nullable=False, index=True)
    claim_version_id: Mapped[int] = mapped_column(ForeignKey("v4_claim_versions.id"), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)


class V4EvidenceGroup(Base):
    """Explicit AND/OR support group for a V4 claim occurrence."""
    __tablename__ = "v4_evidence_groups"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim_occurrence_id: Mapped[int] = mapped_column(ForeignKey("v4_claim_occurrences.id"), nullable=False, index=True)
    group_type: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4EvidenceGroupMember(Base):
    __tablename__ = "v4_evidence_group_members"
    __table_args__ = (UniqueConstraint("group_id", "evidence_chunk_id", name="uq_v4_group_chunk"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("v4_evidence_groups.id"), nullable=False, index=True)
    evidence_chunk_id: Mapped[int] = mapped_column(ForeignKey("evidence_chunks.id"), nullable=False, index=True)
    relationship: Mapped[str] = mapped_column(String(20), nullable=False)


class V4EvidenceValidation(Base):
    __tablename__ = "v4_evidence_validations"
    __table_args__ = (Index("ix_v4_validation_group_created", "group_id", "created_at"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("v4_evidence_groups.id"), nullable=False, index=True)
    evidence_chunk_id: Mapped[int] = mapped_column(ForeignKey("evidence_chunks.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    method: Mapped[str] = mapped_column(String(80), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4EvidenceTransition(Base):
    """Version-to-version evidence passage correspondence."""
    __tablename__ = "v4_evidence_transitions"
    __table_args__ = (Index("ix_v4_evidence_transition_source_versions", "run_id", "previous_document_version_id", "current_document_version_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("v4_reconciliation_runs.id"), nullable=False, index=True)
    previous_document_version_id: Mapped[int | None] = mapped_column(ForeignKey("document_versions.id", name="fk_v4_evidence_transitions_previous_document_version"))
    current_document_version_id: Mapped[int | None] = mapped_column(ForeignKey("document_versions.id", name="fk_v4_evidence_transitions_current_document_version"))
    from_evidence_chunk_id: Mapped[int | None] = mapped_column(ForeignKey("evidence_chunks.id"))
    to_evidence_chunk_id: Mapped[int | None] = mapped_column(ForeignKey("evidence_chunks.id"))
    relation: Mapped[str] = mapped_column(String(30), nullable=False)
    score: Mapped[float] = mapped_column(nullable=False)
    rationale: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4RepairProposal(Base):
    """Evidence-grounded repair candidate requiring explicit human approval."""
    __tablename__ = "v4_repair_proposals"
    __table_args__ = (
        UniqueConstraint(
            "run_id", "claim_occurrence_id", "evidence_chunk_id", "proposed_text",
            name="uq_v4_repair_proposal_candidate",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("v4_reconciliation_runs.id"), nullable=False, index=True)
    claim_occurrence_id: Mapped[int] = mapped_column(ForeignKey("v4_claim_occurrences.id"), nullable=False, index=True)
    answer_version_id: Mapped[int] = mapped_column(ForeignKey("answer_versions.id"), nullable=False, index=True)
    evidence_chunk_id: Mapped[int] = mapped_column(ForeignKey("evidence_chunks.id"), nullable=False, index=True)
    proposed_text: Mapped[str] = mapped_column(Text, nullable=False)
    entailment_score: Mapped[float] = mapped_column(nullable=False)
    contradiction_score: Mapped[float] = mapped_column(nullable=False)
    method: Mapped[str] = mapped_column(String(100), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4RepairCommit(Base):
    """Append-only record linking an approved repair to its new answer version."""
    __tablename__ = "v4_repair_commits"
    __table_args__ = (UniqueConstraint("proposal_id", name="uq_v4_repair_commit_proposal"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("v4_repair_proposals.id"), nullable=False, index=True)
    previous_answer_version_id: Mapped[int] = mapped_column(ForeignKey("answer_versions.id"), nullable=False)
    new_answer_version_id: Mapped[int] = mapped_column(ForeignKey("answer_versions.id"), nullable=False)
    reconciliation_run_id: Mapped[int] = mapped_column(ForeignKey("v4_reconciliation_runs.id"), nullable=False)
    evidence_group_id: Mapped[int] = mapped_column(ForeignKey("v4_evidence_groups.id"), nullable=False)
    before_text_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    after_text_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
