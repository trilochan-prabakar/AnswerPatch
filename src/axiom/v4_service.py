"""Persistent V4 claim-lineage and evidence-ledger services."""
from __future__ import annotations

import hashlib
import json
import uuid
from difflib import SequenceMatcher
from dataclasses import asdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from .claims import extract_atomic_claims
from .nli import NLIValidator
from .models import (
    Answer,
    AnswerVersion,
    Document,
    DocumentVersion,
    EvidenceChunk,
    V4ClaimLineage,
    V4ClaimVersion,
    V4ClaimOccurrence,
    V4ReconciliationRun,
    V4ClaimTransition,
    V4TransitionSource,
    V4TransitionTarget,
    V4EvidenceGroup,
    V4EvidenceGroupMember,
    V4EvidenceValidation,
    V4EvidenceTransition,
    V4RepairProposal,
    V4RepairCommit,
)
from .text import normalize, tokens, overlap_score, split_sentences
from .v4 import _maximum_weight_matching, reconcile_claims, represent_claim

_CONTINUITY_RELATIONS = {
    "UNCHANGED",
    "PARAPHRASE",
    "REFINEMENT",
    "QUALIFICATION",
    "FACTUAL_MODIFICATION",
    "POLARITY_OR_MODALITY_CHANGE",
    "CONTRADICTION",
    "SUPERSESSION",
}
_EVIDENCE_RELATIONSHIPS = {"SUPPORTS", "CONTRADICTS", "CONTEXTUALIZES"}
_EVIDENCE_STATUSES = {"SUPPORTED", "UNSUPPORTED", "INCONCLUSIVE", "STALE", "CONTRADICTED"}


def _content_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class AXIOMV4:
    """Append-only SQLAlchemy-backed claim lineage and evidence ledger."""

    def __init__(self, session_factory: sessionmaker[Session], validator=None):
        self.session_factory = session_factory
        self.validator = validator or NLIValidator()

    @staticmethod
    def _new_lineage(session: Session, answer: Answer) -> V4ClaimLineage:
        lineage = V4ClaimLineage(
            answer_id=answer.id,
            workspace_id=answer.workspace_id,
            lineage_key=str(uuid.uuid4()),
        )
        session.add(lineage)
        session.flush()
        return lineage

    @classmethod
    def _new_claim_version(
        cls,
        session: Session,
        answer: Answer,
        answer_version: AnswerVersion,
        claim_text: str,
        ordinal: int,
        start_offset: int,
        end_offset: int,
        lineage: V4ClaimLineage | None = None,
    ) -> tuple[V4ClaimVersion, V4ClaimOccurrence]:
        lineage = lineage or cls._new_lineage(session, answer)
        previous_number = session.scalar(
            select(func.max(V4ClaimVersion.version_number)).where(
                V4ClaimVersion.lineage_id == lineage.id
            )
        ) or 0
        proposition = asdict(represent_claim(claim_text))
        version = V4ClaimVersion(
            lineage_id=lineage.id,
            version_number=previous_number + 1,
            claim_text=claim_text,
            content_hash=_content_hash(normalize(claim_text)),
            proposition=proposition,
        )
        session.add(version)
        session.flush()
        occurrence = V4ClaimOccurrence(
            claim_version_id=version.id,
            answer_version_id=answer_version.id,
            ordinal=ordinal,
            surface_text=claim_text,
            start_offset=start_offset if start_offset >= 0 else None,
            end_offset=end_offset if end_offset >= 0 else None,
        )
        session.add(occurrence)
        session.flush()
        return version, occurrence

    @classmethod
    def _ensure_previous_occurrences(
        cls,
        session: Session,
        answer: Answer,
        answer_version: AnswerVersion,
        claims: list,
    ) -> list[V4ClaimOccurrence]:
        existing = list(session.scalars(
            select(V4ClaimOccurrence)
            .where(V4ClaimOccurrence.answer_version_id == answer_version.id)
            .order_by(V4ClaimOccurrence.ordinal)
        ))
        if existing:
            if len(existing) != len(claims):
                raise ValueError("stored V4 occurrences do not match extracted prior claims")
            for occurrence, claim in zip(existing, claims):
                version = session.get(V4ClaimVersion, occurrence.claim_version_id)
                stored_text = occurrence.surface_text or (version.claim_text if version else "")
                if version is None or stored_text != claim.text:
                    raise ValueError("stored V4 occurrence text differs from prior answer version")
            return existing
        occurrences = []
        for claim in claims:
            _, occurrence = cls._new_claim_version(
                session, answer, answer_version, claim.text, claim.ordinal,
                claim.start_offset, claim.end_offset,
            )
            occurrences.append(occurrence)
        return occurrences

    def reconcile_answer_versions(
        self,
        answer_id: int,
        current_answer_version_id: int,
        previous_answer_version_id: int | None = None,
        *,
        threshold: float = 0.48,
        ambiguity_margin: float = 0.04,
        retirement_evidence: dict[int | str, str] | None = None,
    ) -> dict:
        """Reconcile two immutable answer versions and persist all lineage edges.

        One-to-one continuity preserves a lineage ID. Split, merge, new and
        inconclusive targets receive new lineage IDs; the transition graph
        records their multi-endpoint relationship without forcing identity.
        """
        with self.session_factory() as session:
            with session.begin():
                answer = session.get(Answer, answer_id)
                if answer is None:
                    raise ValueError(f"unknown answer id: {answer_id}")
                current_version = session.get(AnswerVersion, current_answer_version_id)
                if current_version is None or current_version.answer_id != answer_id:
                    raise ValueError("current answer version does not belong to answer")
                previous_version = None
                if previous_answer_version_id is not None:
                    previous_version = session.get(AnswerVersion, previous_answer_version_id)
                    if previous_version is None or previous_version.answer_id != answer_id:
                        raise ValueError("previous answer version does not belong to answer")
                    if previous_version.version_number >= current_version.version_number:
                        raise ValueError("previous answer version must precede current version")

                previous_claims = extract_atomic_claims(previous_version.answer_text) if previous_version else []
                current_claims = extract_atomic_claims(current_version.answer_text)
                payload = {
                    "answer_id": answer_id,
                    "previous_answer_version_id": previous_answer_version_id,
                    "current_answer_version_id": current_answer_version_id,
                    "previous": [item.text for item in previous_claims],
                    "current": [item.text for item in current_claims],
                    "threshold": threshold,
                    "ambiguity_margin": ambiguity_margin,
                    "retirement_evidence": retirement_evidence or {},
                }
                input_hash = _content_hash(json.dumps(payload, sort_keys=True, separators=(",", ":")))
                existing_run = session.scalar(
                    select(V4ReconciliationRun).where(
                        V4ReconciliationRun.answer_id == answer_id,
                        V4ReconciliationRun.previous_answer_version_id == previous_answer_version_id,
                        V4ReconciliationRun.current_answer_version_id == current_answer_version_id,
                        V4ReconciliationRun.algorithm_version == "axiom-v4-qualifier-sensitive-heuristic-0.4",
                        V4ReconciliationRun.input_hash == input_hash,
                    )
                )
                if existing_run is not None:
                    return {
                        "run_id": existing_run.id,
                        "input_hash": existing_run.input_hash,
                        "idempotent_replay": True,
                        "result": existing_run.result,
                    }

                prior_occurrences = []
                if previous_version is not None:
                    prior_occurrences = self._ensure_previous_occurrences(
                        session, answer, previous_version, previous_claims
                    )
                current_existing = session.scalar(
                    select(V4ClaimOccurrence.id).where(
                        V4ClaimOccurrence.answer_version_id == current_answer_version_id
                    ).limit(1)
                )
                if current_existing is not None:
                    raise ValueError("current answer version already has V4 claim occurrences")

                result = reconcile_claims(
                    [item.text for item in previous_claims],
                    [item.text for item in current_claims],
                    threshold=threshold,
                    ambiguity_margin=ambiguity_margin,
                    retirement_evidence=retirement_evidence,
                )
                run = V4ReconciliationRun(
                    answer_id=answer_id,
                    workspace_id=answer.workspace_id,
                    previous_answer_version_id=previous_answer_version_id,
                    current_answer_version_id=current_answer_version_id,
                    algorithm_version=result["algorithm"],
                    input_hash=input_hash,
                    configuration={
                        "threshold": threshold,
                        "ambiguity_margin": ambiguity_margin,
                        "retirement_evidence": retirement_evidence or {},
                    },
                    result=result,
                )
                session.add(run)
                session.flush()

                prior_versions = [
                    session.get(V4ClaimVersion, occurrence.claim_version_id)
                    for occurrence in prior_occurrences
                ]
                target_versions: dict[int, V4ClaimVersion] = {}
                transitions_persisted = []
                for item in result["transitions"]:
                    source_indices = list(item["source_indices"])
                    target_indices = list(item["target_indices"])
                    relation = item["relation"]
                    source_versions = [
                        prior_versions[index] for index in source_indices
                        if index < len(prior_versions) and prior_versions[index] is not None
                    ]
                    for target_index in target_indices:
                        if target_index in target_versions:
                            continue
                        one_to_one = (
                            len(source_versions) == 1
                            and len(target_indices) == 1
                            and len(source_indices) == 1
                        )
                        continuity = relation in _CONTINUITY_RELATIONS and one_to_one
                        claim = current_claims[target_index]
                        if relation in {"UNCHANGED", "PARAPHRASE"} and one_to_one:
                            # Same proposition version, new answer occurrence wording.
                            version = source_versions[0]
                            session.add(V4ClaimOccurrence(
                                claim_version_id=version.id,
                                answer_version_id=current_version.id,
                                ordinal=claim.ordinal,
                                surface_text=claim.text,
                                start_offset=claim.start_offset if claim.start_offset >= 0 else None,
                                end_offset=claim.end_offset if claim.end_offset >= 0 else None,
                            ))
                            session.flush()
                        else:
                            lineage = (
                                session.get(V4ClaimLineage, source_versions[0].lineage_id)
                                if continuity else None
                            )
                            version, _ = self._new_claim_version(
                                session, answer, current_version, claim.text, claim.ordinal,
                                claim.start_offset, claim.end_offset, lineage,
                            )
                        target_versions[target_index] = version

                    transition = V4ClaimTransition(
                        run_id=run.id,
                        relation=relation,
                        score=float(item["score"]),
                        score_kind=item["score_kind"],
                        rationale=list(item["rationale"]),
                        qualifier_delta=list(item.get("qualifier_delta", [])),
                    )
                    session.add(transition)
                    session.flush()
                    for ordinal, source_version in enumerate(source_versions):
                        session.add(V4TransitionSource(
                            transition_id=transition.id,
                            claim_version_id=source_version.id,
                            ordinal=ordinal,
                        ))
                    for ordinal, target_index in enumerate(target_indices):
                        target_version = target_versions.get(target_index)
                        if target_version is not None:
                            session.add(V4TransitionTarget(
                                transition_id=transition.id,
                                claim_version_id=target_version.id,
                                ordinal=ordinal,
                            ))
                    transitions_persisted.append({
                        "transition_id": transition.id,
                        "relation": relation,
                        "source_claim_version_ids": [item.id for item in source_versions],
                        "target_claim_version_ids": [
                            target_versions[index].id for index in target_indices
                            if index in target_versions
                        ],
                    })

                # Guard against an implementation defect that leaves a current
                # claim occurrence without a persisted lineage.
                for claim in current_claims:
                    if claim.ordinal not in target_versions:
                        version, _ = self._new_claim_version(
                            session, answer, current_version, claim.text, claim.ordinal,
                            claim.start_offset, claim.end_offset,
                        )
                        target_versions[claim.ordinal] = version

                session.flush()
                return {
                    "run_id": run.id,
                    "input_hash": input_hash,
                    "idempotent_replay": False,
                    "result": result,
                    "persisted_transitions": transitions_persisted,
                    "current_claim_version_ids": {
                        str(index): version.id for index, version in sorted(target_versions.items())
                    },
                }

    def propose_repair_candidates(
        self,
        run_id: int,
        claim_occurrence_id: int,
        *,
        limit: int = 5,
    ) -> dict:
        """Generate current-source repair proposals; never modify an answer."""
        if limit < 1:
            raise ValueError("limit must be positive")
        with self.session_factory() as session:
            run = session.get(V4ReconciliationRun, run_id)
            occurrence = session.get(V4ClaimOccurrence, claim_occurrence_id)
            if run is None or occurrence is None:
                raise ValueError("unknown V4 run or claim occurrence")
            if occurrence.answer_version_id != run.current_answer_version_id:
                raise ValueError("repair occurrence must belong to the run's current answer version")
            claim_version = session.get(V4ClaimVersion, occurrence.claim_version_id)
            answer_version = session.get(AnswerVersion, occurrence.answer_version_id)
            answer_version_id = answer_version.id if answer_version else None
            answer = session.get(Answer, run.answer_id)
            lineage = session.get(V4ClaimLineage, claim_version.lineage_id) if claim_version else None
            if claim_version is None or answer_version is None or answer is None or lineage is None:
                raise ValueError("repair claim lineage is incomplete")
            if answer.current_version_id != answer_version.id:
                raise ValueError("answer changed after reconciliation; revalidate before proposing repairs")
            group_ids = list(session.scalars(
                select(V4EvidenceGroup.id).where(
                    V4EvidenceGroup.claim_occurrence_id == claim_occurrence_id
                )
            ))
            if not group_ids:
                return {"status": "NO_EVIDENCE", "claim": occurrence.surface_text, "candidates": []}
            document_ids = set(session.scalars(
                select(DocumentVersion.document_id)
                .join(EvidenceChunk, EvidenceChunk.document_version_id == DocumentVersion.id)
                .join(V4EvidenceGroupMember, V4EvidenceGroupMember.evidence_chunk_id == EvidenceChunk.id)
                .where(V4EvidenceGroupMember.group_id.in_(group_ids))
            ))
            workspace_id = lineage.workspace_id
            claim_text = occurrence.surface_text
        states = [self.evaluate_evidence_group(group_id)["support_state"] for group_id in group_ids]
        if "SUPPORTED" in states:
            return {"status": "ALREADY_SUPPORTED", "claim": claim_text, "support_states": states, "candidates": []}
        if not self.validator.available:
            return {
                "status": "NLI_REQUIRED",
                "claim": claim_text,
                "support_states": states,
                "candidates": [],
                "reason": "Configure AXIOM_NLI_MODEL before proposing semantic repairs.",
            }

        with self.session_factory() as session:
            latest_version_number = (
                select(func.max(DocumentVersion.version_number))
                .where(DocumentVersion.document_id == Document.id)
                .correlate(Document)
                .scalar_subquery()
            )
            rows = session.execute(
                select(EvidenceChunk, DocumentVersion, Document)
                .join(DocumentVersion, EvidenceChunk.document_version_id == DocumentVersion.id)
                .join(Document, Document.id == DocumentVersion.document_id)
                .where(
                    Document.id.in_(document_ids),
                    Document.workspace_id == workspace_id,
                    DocumentVersion.version_number == latest_version_number,
                )
                .order_by(Document.name, EvidenceChunk.chunk_index)
            ).all()
            candidates = []
            for chunk, source_version, document in rows:
                # A repair is only appropriate when current evidence contradicts
                # the old proposition. Neutral evidence is insufficient to rewrite it.
                prior_validation = self.validator.validate(claim_text, chunk.content)
                if prior_validation.contradiction < 0.20:
                    continue
                sentences = split_sentences(chunk.content) or [chunk.content.strip()]
                for sentence in sentences:
                    if not sentence or normalize(sentence) == normalize(claim_text):
                        continue
                    overlap = overlap_score(claim_text, sentence)
                    if overlap < 0.25:
                        continue
                    candidates.append({
                        "score": overlap,
                        "sentence": sentence,
                        "chunk": chunk,
                        "source_version": source_version,
                        "document": document,
                        "prior_validation": prior_validation,
                    })
            candidates.sort(key=lambda item: (-item["score"], item["document"].name,
                                                item["chunk"].chunk_index, item["sentence"]))
            proposals = []
            for candidate in candidates:
                if len(proposals) >= limit:
                    break
                validation = self.validator.validate(
                    candidate["sentence"], candidate["chunk"].content
                )
                if not validation.calibrated:
                    return {
                        "status": "NLI_CALIBRATION_REQUIRED",
                        "claim": claim_text,
                        "support_states": states,
                        "candidates": [],
                        "reason": "Repair proposals require a calibrated NLI validator.",
                    }
                if validation.entailment < 0.80 or validation.contradiction >= 0.20:
                    continue
                existing = session.scalar(
                    select(V4RepairProposal).where(
                        V4RepairProposal.run_id == run_id,
                        V4RepairProposal.claim_occurrence_id == claim_occurrence_id,
                        V4RepairProposal.evidence_chunk_id == candidate["chunk"].id,
                        V4RepairProposal.proposed_text == candidate["sentence"],
                    )
                )
                if existing is None:
                    existing = V4RepairProposal(
                        run_id=run_id,
                        claim_occurrence_id=claim_occurrence_id,
                        answer_version_id=answer_version_id,
                        evidence_chunk_id=candidate["chunk"].id,
                        proposed_text=candidate["sentence"],
                        entailment_score=float(validation.entailment),
                        contradiction_score=float(validation.contradiction),
                        method=validation.method,
                        details={
                            "neutral": float(validation.neutral),
                            "calibrated": bool(validation.calibrated),
                            "prior_claim_entailment": float(candidate["prior_validation"].entailment),
                            "prior_claim_contradiction": float(candidate["prior_validation"].contradiction),
                            "overlap_score": float(candidate["score"]),
                            "source_document_id": candidate["document"].id,
                            "source_document_version_id": candidate["source_version"].id,
                            "source_version_number": candidate["source_version"].version_number,
                        },
                    )
                    session.add(existing)
                    session.flush()
                proposals.append({
                    "proposal_id": existing.id,
                    "evidence_chunk_id": existing.evidence_chunk_id,
                    "replacement": existing.proposed_text,
                    "entailment": existing.entailment_score,
                    "contradiction": existing.contradiction_score,
                    "method": existing.method,
                    "source": existing.details,
                })
            session.commit()
        return {
            "status": "CANDIDATES_FOUND" if proposals else "NO_SAFE_CANDIDATE",
            "claim": claim_text,
            "support_states": states,
            "requires_human_approval": True,
            "candidates": proposals,
        }

    def commit_repair(self, proposal_id: int) -> dict:
        """Commit a human-approved, NLI-validated, single-claim answer repair."""
        if not self.validator.available:
            raise ValueError("NLI_REQUIRED: configure AXIOM_NLI_MODEL before committing a repair")
        with self.session_factory() as session:
            with session.begin():
                proposal = session.get(V4RepairProposal, proposal_id)
                if proposal is None:
                    raise ValueError("unknown V4 repair proposal")
                committed = session.scalar(
                    select(V4RepairCommit).where(V4RepairCommit.proposal_id == proposal_id)
                )
                if committed is not None:
                    return {
                        "status": "REPAIR_COMMITTED",
                        "commit_id": committed.id,
                        "new_answer_version_id": committed.new_answer_version_id,
                        "reconciliation_run_id": committed.reconciliation_run_id,
                        "idempotent_replay": True,
                    }
                occurrence = session.get(V4ClaimOccurrence, proposal.claim_occurrence_id)
                previous_version = session.get(AnswerVersion, proposal.answer_version_id)
                answer = session.get(Answer, previous_version.answer_id) if previous_version else None
                evidence = session.get(EvidenceChunk, proposal.evidence_chunk_id)
                source_version = session.get(DocumentVersion, evidence.document_version_id) if evidence else None
                document = session.get(Document, source_version.document_id) if source_version else None
                if occurrence is None or previous_version is None or answer is None or evidence is None or source_version is None or document is None:
                    raise ValueError("repair proposal references incomplete source or answer records")
                answer_id_value = answer.id
                previous_version_id = previous_version.id
                previous_answer_text = previous_version.answer_text
                workspace_id_value = answer.workspace_id
                proposal_evidence_chunk_id = proposal.evidence_chunk_id
                proposal_text = proposal.proposed_text
                if answer.current_version_id != previous_version_id:
                    raise ValueError("answer changed after proposal; reconcile and propose again")
                latest_version_number = session.scalar(
                    select(func.max(DocumentVersion.version_number)).where(
                        DocumentVersion.document_id == document.id
                    )
                )
                if source_version.version_number != latest_version_number:
                    raise ValueError("repair evidence is not from the current source version")
                if document.workspace_id != workspace_id_value:
                    raise ValueError("repair evidence and answer must belong to the same workspace")
                old_text = previous_answer_text
                start_offset, end_offset = occurrence.start_offset, occurrence.end_offset
                if start_offset is None or end_offset is None or old_text[start_offset:end_offset] != occurrence.surface_text:
                    raise ValueError("claim occurrence span no longer matches answer text")
                replacement = proposal_text
                if len(split_sentences(replacement)) != 1:
                    raise ValueError("repair replacement must be exactly one sentence")
                validation = self.validator.validate(replacement, evidence.content)
                if not validation.calibrated:
                    raise ValueError("NLI_CALIBRATION_REQUIRED: calibrated NLI is required to commit repairs")
                if validation.entailment < 0.80 or validation.contradiction >= 0.20:
                    raise ValueError("repair rejected: current NLI validation is insufficient")
                new_text = old_text[:start_offset] + replacement + old_text[end_offset:]
                if new_text == old_text or not extract_atomic_claims(new_text):
                    raise ValueError("repair does not produce a changed answer with extractable claims")
                existing_version = session.scalar(
                    select(AnswerVersion).where(
                        AnswerVersion.answer_id == answer_id_value,
                        AnswerVersion.parent_version_id == previous_version_id,
                        AnswerVersion.answer_text == new_text,
                    )
                )
                if existing_version is None:
                    next_number = (session.scalar(
                        select(func.max(AnswerVersion.version_number)).where(
                            AnswerVersion.answer_id == answer_id_value
                        )
                    ) or 0) + 1
                    new_version = AnswerVersion(
                        answer_id=answer_id_value,
                        version_number=next_number,
                        answer_text=new_text,
                        parent_version_id=previous_version_id,
                    )
                    session.add(new_version)
                    session.flush()
                    new_version_id = new_version.id
                else:
                    new_version_id = existing_version.id

        reconciliation = self.reconcile_answer_versions(
            answer_id_value, new_version_id, previous_version_id
        )
        new_claims = extract_atomic_claims(new_text)
        repaired_index = next(
            (item.ordinal for item in new_claims
             if item.start_offset <= start_offset < item.end_offset),
            None,
        )
        if repaired_index is None:
            raise ValueError("repaired claim could not be located in new answer version")
        with self.session_factory() as session:
            occurrence = session.scalar(
                select(V4ClaimOccurrence).where(
                    V4ClaimOccurrence.answer_version_id == new_version_id,
                    V4ClaimOccurrence.ordinal == repaired_index,
                )
            )
            if occurrence is None:
                raise ValueError("repaired claim occurrence was not persisted")
            occurrence_id_value = occurrence.id
            group_id = session.scalar(
                select(V4EvidenceGroup.id)
                .join(V4EvidenceGroupMember, V4EvidenceGroupMember.group_id == V4EvidenceGroup.id)
                .where(
                    V4EvidenceGroup.claim_occurrence_id == occurrence_id_value,
                    V4EvidenceGroupMember.evidence_chunk_id == proposal_evidence_chunk_id,
                )
                .limit(1)
            )
        if group_id is None:
            group_id = self.add_evidence_group(
                occurrence_id_value, "ALTERNATIVE",
                [{"evidence_chunk_id": proposal_evidence_chunk_id, "relationship": "SUPPORTS"}],
            )
        existing_validation = None
        with self.session_factory() as session:
            existing_validation = session.scalar(
                select(V4EvidenceValidation.id).where(
                    V4EvidenceValidation.group_id == group_id,
                    V4EvidenceValidation.evidence_chunk_id == proposal_evidence_chunk_id,
                    V4EvidenceValidation.status == "SUPPORTED",
                    V4EvidenceValidation.method == validation.method,
                ).limit(1)
            )
        if existing_validation is None:
            self.record_evidence_validation(
                group_id, proposal_evidence_chunk_id, "SUPPORTED", validation.method,
                {"entailment": validation.entailment, "contradiction": validation.contradiction,
                 "repair_proposal_id": proposal_id, "repair_commit_validation": True},
            )

        with self.session_factory() as session:
            with session.begin():
                answer = session.get(Answer, answer_id_value)
                committed = session.scalar(
                    select(V4RepairCommit).where(V4RepairCommit.proposal_id == proposal_id)
                )
                if committed is not None:
                    return {
                        "status": "REPAIR_COMMITTED", "commit_id": committed.id,
                        "new_answer_version_id": committed.new_answer_version_id,
                        "reconciliation_run_id": committed.reconciliation_run_id,
                        "idempotent_replay": True,
                    }
                if answer.current_version_id not in {previous_version_id, new_version_id}:
                    raise ValueError("answer changed during repair; current version was not modified")
                answer.current_version_id = new_version_id
                commit = V4RepairCommit(
                    proposal_id=proposal_id,
                    previous_answer_version_id=previous_version_id,
                    new_answer_version_id=new_version_id,
                    reconciliation_run_id=reconciliation["run_id"],
                    evidence_group_id=group_id,
                    before_text_hash=_content_hash(previous_answer_text),
                    after_text_hash=_content_hash(new_text),
                )
                session.add(commit)
                session.flush()
                return {
                    "status": "REPAIR_COMMITTED",
                    "commit_id": commit.id,
                    "new_answer_version_id": new_version_id,
                    "reconciliation_run_id": reconciliation["run_id"],
                    "evidence_group_id": group_id,
                    "idempotent_replay": False,
                }

    def reconcile_source_evidence(
        self,
        run_id: int,
        previous_document_version_id: int,
        current_document_version_id: int,
        *,
        similarity_threshold: float = 0.30,
    ) -> dict:
        """Reconcile evidence passages across source versions and stale old support.

        Exact passage hashes preserve their evidence identity. Matched but
        changed passages are recorded as MODIFIED or REPLACED; withdrawn
        passages invalidate their prior validation records. New passages are
        recorded but are never automatically assumed to support a claim.
        """
        if not 0.0 <= similarity_threshold <= 1.0:
            raise ValueError("similarity_threshold must be between 0 and 1")
        with self.session_factory() as session:
            with session.begin():
                run = session.get(V4ReconciliationRun, run_id)
                if run is None:
                    raise ValueError("unknown V4 reconciliation run")
                previous_version = session.get(DocumentVersion, previous_document_version_id)
                current_version = session.get(DocumentVersion, current_document_version_id)
                if previous_version is None or current_version is None:
                    raise ValueError("source document version not found")
                if previous_version.document_id != current_version.document_id:
                    raise ValueError("source versions must belong to the same document")
                if previous_version.version_number >= current_version.version_number:
                    raise ValueError("previous source version must precede current source version")
                source_document = session.get(Document, previous_version.document_id)
                if source_document is None or source_document.workspace_id != run.workspace_id:
                    raise ValueError("source document and reconciliation run must belong to the same workspace")

                existing = list(session.scalars(
                    select(V4EvidenceTransition).where(
                        V4EvidenceTransition.run_id == run_id,
                        V4EvidenceTransition.previous_document_version_id == previous_document_version_id,
                        V4EvidenceTransition.current_document_version_id == current_document_version_id,
                    )
                ))
                if existing:
                    return {
                        "run_id": run_id,
                        "idempotent_replay": True,
                        "transitions": [
                            {"id": item.id, "from": item.from_evidence_chunk_id,
                             "to": item.to_evidence_chunk_id, "relation": item.relation,
                             "score": item.score}
                            for item in existing
                        ],
                    }

                previous_chunks = list(session.scalars(
                    select(EvidenceChunk)
                    .where(EvidenceChunk.document_version_id == previous_document_version_id)
                    .order_by(EvidenceChunk.chunk_index)
                ))
                current_chunks = list(session.scalars(
                    select(EvidenceChunk)
                    .where(EvidenceChunk.document_version_id == current_document_version_id)
                    .order_by(EvidenceChunk.chunk_index)
                ))
                used_previous: set[int] = set()
                used_current: set[int] = set()
                transitions: list[dict] = []

                current_by_hash: dict[str, list[int]] = {}
                for index, chunk in enumerate(current_chunks):
                    current_by_hash.setdefault(chunk.content_hash, []).append(index)
                for old_index, old in enumerate(previous_chunks):
                    matches = current_by_hash.get(old.content_hash, [])
                    new_index = next((index for index in matches if index not in used_current), None)
                    if new_index is not None:
                        used_previous.add(old_index)
                        used_current.add(new_index)
                        transitions.append({
                            "from": old.id, "to": current_chunks[new_index].id,
                            "relation": "UNCHANGED", "score": 1.0,
                            "rationale": "exact evidence content hash match",
                        })

                old_remaining = [i for i in range(len(previous_chunks)) if i not in used_previous]
                new_remaining = [i for i in range(len(current_chunks)) if i not in used_current]
                score_matrix = []
                for old_index in old_remaining:
                    row = []
                    old_tokens = tokens(previous_chunks[old_index].content)
                    for new_index in new_remaining:
                        new_tokens = tokens(current_chunks[new_index].content)
                        union = old_tokens | new_tokens
                        lexical = len(old_tokens & new_tokens) / len(union) if union else 0.0
                        sequence = SequenceMatcher(
                            None,
                            normalize(previous_chunks[old_index].content),
                            normalize(current_chunks[new_index].content),
                        ).ratio()
                        row.append(round(0.65 * lexical + 0.35 * sequence, 6))
                    score_matrix.append(row)
                assignments = _maximum_weight_matching(score_matrix, similarity_threshold)
                for local_old, local_new in assignments:
                    old_index, new_index = old_remaining[local_old], new_remaining[local_new]
                    score = score_matrix[local_old][local_new]
                    relation = "MODIFIED" if score >= 0.65 else "REPLACED"
                    used_previous.add(old_index)
                    used_current.add(new_index)
                    transitions.append({
                        "from": previous_chunks[old_index].id,
                        "to": current_chunks[new_index].id,
                        "relation": relation,
                        "score": score,
                        "rationale": "best one-to-one passage correspondence above threshold",
                    })

                for old_index, old in enumerate(previous_chunks):
                    if old_index not in used_previous:
                        transitions.append({
                            "from": old.id, "to": None, "relation": "WITHDRAWN",
                            "score": 1.0, "rationale": "no current passage successor",
                        })
                for new_index, new in enumerate(current_chunks):
                    if new_index not in used_current:
                        transitions.append({
                            "from": None, "to": new.id, "relation": "ADDED",
                            "score": 1.0, "rationale": "no prior passage predecessor",
                        })

                if not transitions:
                    transitions.append({
                        "from": None, "to": None, "relation": "NO_PASSAGES",
                        "score": 1.0, "rationale": "neither source version contains evidence passages",
                    })
                persisted = []
                for item in transitions:
                    record = V4EvidenceTransition(
                        run_id=run_id,
                        previous_document_version_id=previous_document_version_id,
                        current_document_version_id=current_document_version_id,
                        from_evidence_chunk_id=item["from"],
                        to_evidence_chunk_id=item["to"],
                        relation=item["relation"],
                        score=float(item["score"]),
                        rationale={"description": item["rationale"]},
                    )
                    session.add(record)
                    session.flush()
                    item["id"] = record.id
                    persisted.append(item)
                    if item["relation"] in {"MODIFIED", "REPLACED", "WITHDRAWN"}:
                        affected_members = list(session.scalars(
                            select(V4EvidenceGroupMember).where(
                                V4EvidenceGroupMember.evidence_chunk_id == item["from"]
                            )
                        ))
                        for member in affected_members:
                            session.add(V4EvidenceValidation(
                                group_id=member.group_id,
                                evidence_chunk_id=member.evidence_chunk_id,
                                status="STALE",
                                method="source-version-reconciliation",
                                details={
                                    "run_id": run_id,
                                    "transition_id": record.id,
                                    "source_relation": item["relation"],
                                    "current_document_version_id": current_document_version_id,
                                },
                            ))
                session.flush()
                return {
                    "run_id": run_id,
                    "idempotent_replay": False,
                    "transitions": persisted,
                }

    def add_evidence_group(
        self,
        claim_occurrence_id: int,
        group_type: str,
        members: list[dict[str, Any]],
    ) -> int:
        if group_type not in {"ALTERNATIVE", "JOINT"}:
            raise ValueError("group_type must be ALTERNATIVE or JOINT")
        if not members:
            raise ValueError("at least one evidence member is required")
        evidence_ids = [int(item["evidence_chunk_id"]) for item in members]
        if len(set(evidence_ids)) != len(evidence_ids):
            raise ValueError("duplicate evidence chunk in group")
        for item in members:
            if item.get("relationship", "SUPPORTS") not in _EVIDENCE_RELATIONSHIPS:
                raise ValueError("invalid evidence relationship")

        with self.session_factory() as session:
            with session.begin():
                occurrence = session.get(V4ClaimOccurrence, claim_occurrence_id)
                if occurrence is None:
                    raise ValueError("unknown V4 claim occurrence")
                lineage = session.scalar(
                    select(V4ClaimLineage)
                    .join(V4ClaimVersion, V4ClaimVersion.lineage_id == V4ClaimLineage.id)
                    .where(V4ClaimVersion.id == occurrence.claim_version_id)
                )
                if lineage is None:
                    raise ValueError("claim lineage not found")
                for evidence_id in evidence_ids:
                    evidence = session.get(EvidenceChunk, evidence_id)
                    if evidence is None:
                        raise ValueError(f"unknown evidence chunk id: {evidence_id}")
                    document_version = session.get(DocumentVersion, evidence.document_version_id)
                    document = session.get(Document, document_version.document_id) if document_version else None
                    if document is None or document.workspace_id != lineage.workspace_id:
                        raise ValueError("evidence and claim must belong to the same workspace")
                group = V4EvidenceGroup(claim_occurrence_id=claim_occurrence_id, group_type=group_type)
                session.add(group)
                session.flush()
                for item in members:
                    session.add(V4EvidenceGroupMember(
                        group_id=group.id,
                        evidence_chunk_id=int(item["evidence_chunk_id"]),
                        relationship=item.get("relationship", "SUPPORTS"),
                    ))
                session.flush()
                return group.id

    def record_evidence_validation(
        self,
        group_id: int,
        evidence_chunk_id: int,
        status: str,
        method: str,
        details: dict | None = None,
    ) -> int:
        if status not in _EVIDENCE_STATUSES:
            raise ValueError("invalid evidence validation status")
        if not method.strip():
            raise ValueError("validation method must not be empty")
        with self.session_factory() as session:
            with session.begin():
                member = session.scalar(
                    select(V4EvidenceGroupMember).where(
                        V4EvidenceGroupMember.group_id == group_id,
                        V4EvidenceGroupMember.evidence_chunk_id == evidence_chunk_id,
                    )
                )
                if member is None:
                    raise ValueError("evidence chunk is not a member of the selected group")
                validation = V4EvidenceValidation(
                    group_id=group_id,
                    evidence_chunk_id=evidence_chunk_id,
                    status=status,
                    method=method,
                    details=details or {},
                )
                session.add(validation)
                session.flush()
                return validation.id

    def evaluate_evidence_group(self, group_id: int) -> dict:
        with self.session_factory() as session:
            group = session.get(V4EvidenceGroup, group_id)
            if group is None:
                raise ValueError("unknown V4 evidence group")
            members = list(session.scalars(
                select(V4EvidenceGroupMember).where(V4EvidenceGroupMember.group_id == group_id)
            ))
            latest_statuses = []
            for member in members:
                latest = session.scalar(
                    select(V4EvidenceValidation)
                    .where(
                        V4EvidenceValidation.group_id == group_id,
                        V4EvidenceValidation.evidence_chunk_id == member.evidence_chunk_id,
                    )
                    .order_by(V4EvidenceValidation.created_at.desc(), V4EvidenceValidation.id.desc())
                    .limit(1)
                )
                latest_statuses.append({
                    "evidence_chunk_id": member.evidence_chunk_id,
                    "relationship": member.relationship,
                    "status": latest.status if latest else "UNVALIDATED",
                })
            supporting = [
                item for item in latest_statuses if item["relationship"] == "SUPPORTS"
            ]
            statuses = [item["status"] for item in supporting]
            if not supporting:
                state = "UNSUPPORTED"
            elif group.group_type == "ALTERNATIVE":
                if "SUPPORTED" in statuses:
                    state = "SUPPORTED"
                elif all(status == "UNVALIDATED" for status in statuses):
                    state = "UNVALIDATED"
                elif "INCONCLUSIVE" in statuses or "UNVALIDATED" in statuses:
                    state = "INCONCLUSIVE"
                elif "STALE" in statuses:
                    state = "STALE"
                elif "CONTRADICTED" in statuses:
                    state = "CONTRADICTED"
                else:
                    state = "UNSUPPORTED"
            else:
                if all(status == "SUPPORTED" for status in statuses):
                    state = "SUPPORTED"
                elif "UNVALIDATED" in statuses:
                    state = "UNVALIDATED"
                elif "CONTRADICTED" in statuses:
                    state = "CONTRADICTED"
                elif "STALE" in statuses:
                    state = "STALE"
                elif "INCONCLUSIVE" in statuses:
                    state = "INCONCLUSIVE"
                else:
                    state = "UNSUPPORTED"
            return {
                "group_id": group_id,
                "group_type": group.group_type,
                "support_state": state,
                "members": latest_statuses,
            }
