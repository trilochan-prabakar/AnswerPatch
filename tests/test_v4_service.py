from types import SimpleNamespace

import pytest
from sqlalchemy import select

from axiom.database import make_engine, make_session_factory
from axiom.models import (
    Answer,
    AnswerVersion,
    Base,
    Document,
    DocumentVersion,
    EvidenceChunk,
    V4ClaimLineage,
    V4ClaimVersion,
    V4ClaimOccurrence,
    V4ClaimTransition,
    V4TransitionSource,
    V4TransitionTarget,
    V4ReconciliationRun,
    V4EvidenceTransition,
    V4RepairCommit,
    Workspace,
)
from axiom.v4_service import AXIOMV4


def _service(tmp_path, validator=None):
    engine = make_engine(f"sqlite:///{tmp_path / 'service.db'}")
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    return engine, factory, AXIOMV4(factory, validator=validator)


def _answer(factory, first_text, second_text):
    with factory() as session:
        with session.begin():
            answer = Answer(question="What changed?")
            session.add(answer)
            session.flush()
            first = AnswerVersion(answer_id=answer.id, version_number=1, answer_text=first_text)
            second = AnswerVersion(answer_id=answer.id, version_number=2, answer_text=second_text)
            session.add(first)
            session.flush()
            second.parent_version_id = first.id
            session.add(second)
            session.flush()
            answer.current_version_id = second.id
            answer_id, first_id, second_id = answer.id, first.id, second.id
    return answer_id, first_id, second_id


def test_persistent_reconciliation_keeps_lineage_and_records_new_proposition_version(tmp_path):
    engine, factory, service = _service(tmp_path)
    answer_id, first_id, second_id = _answer(
        factory,
        "The service supports 12 users.",
        "The service supports 20 users.",
    )

    result = service.reconcile_answer_versions(answer_id, second_id, first_id)
    assert result["idempotent_replay"] is False
    assert result["result"]["transitions"][0]["relation"] == "FACTUAL_MODIFICATION"

    with factory() as session:
        lineages = list(session.scalars(select(V4ClaimLineage)))
        versions = list(session.scalars(select(V4ClaimVersion).order_by(V4ClaimVersion.version_number)))
        occurrences = list(session.scalars(select(V4ClaimOccurrence).order_by(V4ClaimOccurrence.answer_version_id)))
        transitions = list(session.scalars(select(V4ClaimTransition)))
        sources = list(session.scalars(select(V4TransitionSource)))
        targets = list(session.scalars(select(V4TransitionTarget)))
        runs = list(session.scalars(select(V4ReconciliationRun)))
        assert len(lineages) == 1
        assert len(versions) == 2
        assert versions[0].lineage_id == versions[1].lineage_id
        assert len(occurrences) == 2
        assert occurrences[1].surface_text == "The service supports 20 users."
        assert len(transitions) == len(sources) == len(targets) == len(runs) == 1

    replay = service.reconcile_answer_versions(answer_id, second_id, first_id)
    assert replay["idempotent_replay"] is True
    assert replay["run_id"] == result["run_id"]
    engine.dispose()


def test_missing_current_claim_is_inconclusive_without_retirement_evidence(tmp_path):
    engine, factory, service = _service(tmp_path)
    answer_id, first_id, second_id = _answer(
        factory,
        "The dashboard exposes CSV export.",
        "",
    )

    result = service.reconcile_answer_versions(answer_id, second_id, first_id)

    assert result["result"]["transitions"][0]["relation"] == "INCONCLUSIVE"
    assert result["result"]["retirement_evidence_supplied"] == {}
    engine.dispose()


def test_persistent_reconciliation_records_explicit_retirement_evidence(tmp_path):
    engine, factory, service = _service(tmp_path)
    answer_id, first_id, second_id = _answer(
        factory,
        "The dashboard exposes CSV export.",
        "",
    )
    result = service.reconcile_answer_versions(
        answer_id, second_id, first_id,
        retirement_evidence={"0": "The current product specification explicitly removes CSV export."},
    )
    assert result["result"]["transitions"][0]["relation"] == "WITHDRAWAL"
    assert result["result"]["retirement_evidence_supplied"] == {
        "0": "The current product specification explicitly removes CSV export."
    }
    engine.dispose()


def test_paraphrase_reuses_proposition_version_but_preserves_occurrence_text(tmp_path):
    engine, factory, service = _service(tmp_path)
    answer_id, first_id, second_id = _answer(
        factory,
        "The service supports 12 users.",
        "12 users are supported by the service.",
    )
    result = service.reconcile_answer_versions(answer_id, second_id, first_id)
    assert result["result"]["transitions"][0]["relation"] == "PARAPHRASE"

    with factory() as session:
        versions = list(session.scalars(select(V4ClaimVersion)))
        occurrences = list(session.scalars(
            select(V4ClaimOccurrence).order_by(V4ClaimOccurrence.answer_version_id)
        ))
        assert len(versions) == 1
        assert len(occurrences) == 2
        assert occurrences[0].claim_version_id == occurrences[1].claim_version_id
        assert occurrences[1].surface_text == "12 users are supported by the service."
    engine.dispose()


def test_split_creates_child_lineages_and_multi_endpoint_transition(tmp_path):
    engine, factory, service = _service(tmp_path)
    answer_id, first_id, second_id = _answer(
        factory,
        "The portal is available in Chennai and Bengaluru.",
        "The portal is available in Chennai. The portal is available in Bengaluru.",
    )
    result = service.reconcile_answer_versions(answer_id, second_id, first_id)
    assert any(item["relation"] == "SPLIT" for item in result["result"]["transitions"])

    with factory() as session:
        transition = session.scalar(select(V4ClaimTransition).where(V4ClaimTransition.relation == "SPLIT"))
        source_ids = list(session.scalars(
            select(V4TransitionSource.claim_version_id).where(V4TransitionSource.transition_id == transition.id)
        ))
        target_ids = list(session.scalars(
            select(V4TransitionTarget.claim_version_id).where(V4TransitionTarget.transition_id == transition.id)
        ))
        assert len(source_ids) == 1
        assert len(target_ids) == 2
        assert len(list(session.scalars(select(V4ClaimLineage)))) == 3
    engine.dispose()


def test_evidence_groups_preserve_alternative_and_joint_support_semantics(tmp_path):
    engine, factory, service = _service(tmp_path)
    answer_id, first_id, second_id = _answer(
        factory,
        "The service supports 12 users.",
        "The service supports 12 users.",
    )
    result = service.reconcile_answer_versions(answer_id, second_id, first_id)
    with factory() as session:
        occurrence = session.scalar(select(V4ClaimOccurrence).where(
            V4ClaimOccurrence.answer_version_id == second_id
        ))
        occurrence_id = occurrence.id
        document = Document(name="policy", workspace_id=None)
        session.add(document)
        session.flush()
        version = DocumentVersion(
            document_id=document.id, version_number=1,
            content_hash="a" * 64, content="The service supports 12 users.",
        )
        session.add(version)
        session.flush()
        first = EvidenceChunk(
            document_version_id=version.id, chunk_index=0,
            content="Supports 12 users.", content_hash="b" * 64,
        )
        second = EvidenceChunk(
            document_version_id=version.id, chunk_index=1,
            content="The 12-user limit is confirmed.", content_hash="c" * 64,
        )
        session.add_all([first, second])
        session.flush()
        first_evidence_id, second_evidence_id = first.id, second.id
        session.commit()

    alternative = service.add_evidence_group(
        occurrence_id, "ALTERNATIVE",
        [{"evidence_chunk_id": first_evidence_id}, {"evidence_chunk_id": second_evidence_id}],
    )
    joint = service.add_evidence_group(
        occurrence_id, "JOINT",
        [{"evidence_chunk_id": first_evidence_id}, {"evidence_chunk_id": second_evidence_id}],
    )
    service.record_evidence_validation(alternative, first_evidence_id, "SUPPORTED", "test-oracle")
    assert service.evaluate_evidence_group(alternative)["support_state"] == "SUPPORTED"
    service.record_evidence_validation(joint, first_evidence_id, "SUPPORTED", "test-oracle")
    assert service.evaluate_evidence_group(joint)["support_state"] == "UNVALIDATED"
    service.record_evidence_validation(joint, second_evidence_id, "SUPPORTED", "test-oracle")
    assert service.evaluate_evidence_group(joint)["support_state"] == "SUPPORTED"
    engine.dispose()


def test_source_evolution_marks_changed_evidence_stale_and_records_lineage(tmp_path):
    engine, factory, service = _service(tmp_path)
    answer_id, first_answer_id, second_answer_id = _answer(
        factory,
        "Retention is 30 days.",
        "Retention is 45 days.",
    )
    run = service.reconcile_answer_versions(answer_id, second_answer_id, first_answer_id)

    with factory() as session:
        answer = session.get(Answer, answer_id)
        old_occurrence = session.scalar(select(V4ClaimOccurrence).where(
            V4ClaimOccurrence.answer_version_id == first_answer_id
        ))
        document = Document(name="retention.md", workspace_id=None)
        session.add(document)
        session.flush()
        old_document_version = DocumentVersion(
            document_id=document.id, version_number=1,
            content_hash="d" * 64, content="Retention is 30 days.",
        )
        new_document_version = DocumentVersion(
            document_id=document.id, version_number=2,
            content_hash="e" * 64, content="Retention is 45 days.",
        )
        session.add_all([old_document_version, new_document_version])
        session.flush()
        old_chunk = EvidenceChunk(
            document_version_id=old_document_version.id, chunk_index=0,
            content="Retention is 30 days.", content_hash="f" * 64,
        )
        new_chunk = EvidenceChunk(
            document_version_id=new_document_version.id, chunk_index=0,
            content="Retention is 45 days.", content_hash="g" * 64,
        )
        session.add_all([old_chunk, new_chunk])
        session.flush()
        occurrence_id = old_occurrence.id
        old_doc_version_id, new_doc_version_id = old_document_version.id, new_document_version.id
        old_chunk_id = old_chunk.id
        session.commit()

    group_id = service.add_evidence_group(
        occurrence_id, "ALTERNATIVE", [{"evidence_chunk_id": old_chunk_id}],
    )
    service.record_evidence_validation(group_id, old_chunk_id, "SUPPORTED", "test-oracle")
    assert service.evaluate_evidence_group(group_id)["support_state"] == "SUPPORTED"

    result = service.reconcile_source_evidence(
        run["run_id"], old_doc_version_id, new_doc_version_id,
    )
    assert any(item["relation"] == "MODIFIED" for item in result["transitions"])
    assert service.evaluate_evidence_group(group_id)["support_state"] == "STALE"

    with factory() as session:
        records = list(session.scalars(select(V4EvidenceTransition)))
        assert len(records) == 1
        assert records[0].from_evidence_chunk_id == old_chunk_id
    replay = service.reconcile_source_evidence(
        run["run_id"], old_doc_version_id, new_doc_version_id,
    )
    assert replay["idempotent_replay"] is True
    engine.dispose()


def test_source_evidence_reconciliation_rejects_cross_workspace_documents(tmp_path):
    engine, factory, service = _service(tmp_path)
    with factory() as session:
        with session.begin():
            answer_workspace = Workspace(name="Answer workspace", slug="answer-workspace")
            source_workspace = Workspace(name="Source workspace", slug="source-workspace")
            session.add_all([answer_workspace, source_workspace])
            session.flush()
            answer = Answer(question="What changed?", workspace_id=answer_workspace.id)
            session.add(answer)
            session.flush()
            first_answer = AnswerVersion(answer_id=answer.id, version_number=1, answer_text="The service supports 12 users.")
            second_answer = AnswerVersion(answer_id=answer.id, version_number=2, answer_text="The service supports 20 users.", parent_version_id=None)
            session.add_all([first_answer, second_answer])
            session.flush()
            second_answer.parent_version_id = first_answer.id
            answer.current_version_id = second_answer.id
            answer_id, first_answer_id, second_answer_id = answer.id, first_answer.id, second_answer.id
            source = Document(name="other-workspace-source", workspace_id=source_workspace.id)
            session.add(source)
            session.flush()
            old_source = DocumentVersion(document_id=source.id, version_number=1, content_hash="a" * 64, content="Old source text.")
            new_source = DocumentVersion(document_id=source.id, version_number=2, content_hash="b" * 64, content="New source text.")
            session.add_all([old_source, new_source])
            session.flush()
            old_source_id, new_source_id = old_source.id, new_source.id

    run = service.reconcile_answer_versions(answer_id, second_answer_id, first_answer_id)
    with pytest.raises(ValueError, match="same workspace"):
        service.reconcile_source_evidence(run["run_id"], old_source_id, new_source_id)
    engine.dispose()


def test_one_reconciliation_run_can_track_multiple_source_documents(tmp_path):
    engine, factory, service = _service(tmp_path)
    answer_id, first_id, second_id = _answer(
        factory, "The service supports 12 users.", "The service supports 20 users."
    )
    run = service.reconcile_answer_versions(answer_id, second_id, first_id)
    pairs = []
    with factory() as session:
        for index in range(2):
            document = Document(name=f"source-{index}.md", workspace_id=None)
            session.add(document)
            session.flush()
            old_version = DocumentVersion(
                document_id=document.id, version_number=1,
                content_hash=str(index) * 64, content=f"Policy limit is {10 + index} users.",
            )
            new_version = DocumentVersion(
                document_id=document.id, version_number=2,
                content_hash=str(index + 2) * 64, content=f"Policy limit is {20 + index} users.",
            )
            session.add_all([old_version, new_version])
            session.flush()
            session.add_all([
                EvidenceChunk(
                    document_version_id=old_version.id, chunk_index=0,
                    content=f"Policy limit is {10 + index} users.", content_hash=str(index + 4) * 64,
                ),
                EvidenceChunk(
                    document_version_id=new_version.id, chunk_index=0,
                    content=f"Policy limit is {20 + index} users.", content_hash=str(index + 6) * 64,
                ),
            ])
            pairs.append((old_version.id, new_version.id))
        session.commit()

    for previous_id, current_id in pairs:
        first = service.reconcile_source_evidence(run["run_id"], previous_id, current_id)
        assert first["idempotent_replay"] is False
        replay = service.reconcile_source_evidence(run["run_id"], previous_id, current_id)
        assert replay["idempotent_replay"] is True
    with factory() as session:
        assert len(list(session.scalars(select(V4EvidenceTransition)))) == 2
    engine.dispose()


def test_empty_source_versions_still_record_idempotent_reconciliation(tmp_path):
    engine, factory, service = _service(tmp_path)
    answer_id, first_id, second_id = _answer(
        factory, "The service supports 12 users.", "The service supports 20 users."
    )
    run = service.reconcile_answer_versions(answer_id, second_id, first_id)
    with factory() as session:
        document = Document(name="empty.md", workspace_id=None)
        session.add(document)
        session.flush()
        old_version = DocumentVersion(
            document_id=document.id, version_number=1, content_hash="a" * 64, content="",
        )
        new_version = DocumentVersion(
            document_id=document.id, version_number=2, content_hash="b" * 64, content="",
        )
        session.add_all([old_version, new_version])
        session.flush()
        previous_id, current_id = old_version.id, new_version.id
        session.commit()
    first = service.reconcile_source_evidence(run["run_id"], previous_id, current_id)
    assert first["transitions"][0]["relation"] == "NO_PASSAGES"
    second = service.reconcile_source_evidence(run["run_id"], previous_id, current_id)
    assert second["idempotent_replay"] is True
    engine.dispose()


def test_repair_proposal_requires_fresh_evidence_and_commit_is_idempotent(tmp_path):
    from axiom.nli import NLIResult

    class StubValidator:
        available = True

        def validate(self, claim, evidence):
            assert claim.strip()
            assert evidence.strip()
            contradicted = "12 users" in claim and "20 users" in evidence
            return NLIResult(
                entailment=0.01 if contradicted else 0.97,
                contradiction=0.97 if contradicted else 0.01,
                neutral=0.02,
                predicted="contradiction" if contradicted else "entailment",
                method="stub-nli",
                calibrated=True,
            )

    class UncalibratedValidator(StubValidator):
        def validate(self, claim, evidence):
            result = super().validate(claim, evidence)
            return NLIResult(
                entailment=result.entailment,
                contradiction=result.contradiction,
                neutral=result.neutral,
                predicted=result.predicted,
                method=result.method,
                calibrated=False,
            )

    engine, factory, _ = _service(tmp_path)
    service = AXIOMV4(factory, validator=StubValidator())
    answer_id, first_id, second_id = _answer(
        factory,
        "The service supports 12 users.",
        "The service supports 12 users.",
    )
    with factory() as session:
        answer = session.get(Answer, answer_id)
        answer.current_version_id = second_id
        document = Document(name="capacity-policy.md", workspace_id=None)
        session.add(document)
        session.flush()
        old_version = DocumentVersion(
            document_id=document.id,
            version_number=1,
            content_hash="1" * 64,
            content="The service supports 12 users.",
        )
        current_version = DocumentVersion(
            document_id=document.id,
            version_number=2,
            content_hash="2" * 64,
            content="The service now supports up to 20 users.",
        )
        session.add_all([old_version, current_version])
        session.flush()
        old_chunk = EvidenceChunk(
            document_version_id=old_version.id,
            chunk_index=0,
            content=old_version.content,
            content_hash="3" * 64,
        )
        current_chunk = EvidenceChunk(
            document_version_id=current_version.id,
            chunk_index=0,
            content=current_version.content,
            content_hash="4" * 64,
        )
        session.add_all([old_chunk, current_chunk])
        session.flush()
        old_chunk_id = old_chunk.id
        current_chunk_id = current_chunk.id
        session.commit()

    run = service.reconcile_answer_versions(answer_id, second_id, first_id)
    with factory() as session:
        old_occurrence = session.scalar(
            select(V4ClaimOccurrence).where(
                V4ClaimOccurrence.answer_version_id == second_id
            )
        )
        assert old_occurrence is not None
        occurrence_id = old_occurrence.id
    group_id = service.add_evidence_group(
        occurrence_id,
        "ALTERNATIVE",
        [{"evidence_chunk_id": old_chunk_id}],
    )
    service.record_evidence_validation(
        group_id, old_chunk_id, "STALE", "source-version-reconciliation"
    )

    uncalibrated = AXIOMV4(factory, validator=UncalibratedValidator())
    rejected = uncalibrated.propose_repair_candidates(run["run_id"], occurrence_id)
    assert rejected["status"] == "NLI_CALIBRATION_REQUIRED"

    proposals = service.propose_repair_candidates(run["run_id"], occurrence_id)
    assert proposals["status"] == "CANDIDATES_FOUND"
    assert proposals["requires_human_approval"] is True
    assert proposals["candidates"][0]["evidence_chunk_id"] == current_chunk_id
    proposal_id = proposals["candidates"][0]["proposal_id"]

    import pytest
    with pytest.raises(ValueError, match="NLI_CALIBRATION_REQUIRED"):
        uncalibrated.commit_repair(proposal_id)

    committed = service.commit_repair(proposal_id)
    assert committed["status"] == "REPAIR_COMMITTED"
    assert committed["idempotent_replay"] is False

    with factory() as session:
        answer = session.get(Answer, answer_id)
        repaired = session.get(AnswerVersion, answer.current_version_id)
        assert repaired.id == committed["new_answer_version_id"]
        assert "up to 20 users" in repaired.answer_text
        assert "12 users" not in repaired.answer_text
        assert session.scalar(select(V4RepairCommit.id)) == committed["commit_id"]

    replay = service.commit_repair(proposal_id)
    assert replay["status"] == "REPAIR_COMMITTED"
    assert replay["idempotent_replay"] is True
    assert replay["commit_id"] == committed["commit_id"]
    engine.dispose()


def test_repair_proposal_requires_nli_and_commit_creates_a_new_lineage_version(tmp_path):
    class FakeNLI:
        available = True

        def validate(self, claim, evidence):
            contradicted = "30 days" in claim and "45 days" in evidence
            return SimpleNamespace(
                entailment=0.01 if contradicted else 0.96,
                contradiction=0.96 if contradicted else 0.01,
                neutral=0.03,
                method="test-fake-nli", calibrated=True,
            )

    engine, factory, service = _service(tmp_path, validator=FakeNLI())
    answer_id, first_answer_id, second_answer_id = _answer(
        factory,
        "The retention period is 30 days.",
        "The retention period is 30 days.",
    )
    run = service.reconcile_answer_versions(answer_id, second_answer_id, first_answer_id)

    with factory() as session:
        occurrence = session.scalar(select(V4ClaimOccurrence).where(
            V4ClaimOccurrence.answer_version_id == second_answer_id
        ))
        document = Document(name="retention.md", workspace_id=None)
        session.add(document)
        session.flush()
        old_source = DocumentVersion(
            document_id=document.id, version_number=1,
            content_hash="a" * 64, content="The retention period is 30 days.",
        )
        current_source = DocumentVersion(
            document_id=document.id, version_number=2,
            content_hash="b" * 64, content="The retention period is 45 days.",
        )
        session.add_all([old_source, current_source])
        session.flush()
        old_chunk = EvidenceChunk(
            document_version_id=old_source.id, chunk_index=0,
            content="The retention period is 30 days.", content_hash="c" * 64,
        )
        current_chunk = EvidenceChunk(
            document_version_id=current_source.id, chunk_index=0,
            content="The retention period is 45 days.", content_hash="d" * 64,
        )
        session.add_all([old_chunk, current_chunk])
        session.flush()
        occurrence_id, old_chunk_id = occurrence.id, old_chunk.id
        session.commit()

    group_id = service.add_evidence_group(
        occurrence_id, "ALTERNATIVE", [{"evidence_chunk_id": old_chunk_id}],
    )
    service.record_evidence_validation(group_id, old_chunk_id, "STALE", "source-update")
    proposals = service.propose_repair_candidates(run["run_id"], occurrence_id)
    assert proposals["status"] == "CANDIDATES_FOUND"
    assert proposals["requires_human_approval"] is True
    assert proposals["candidates"][0]["replacement"] == "The retention period is 45 days."

    committed = service.commit_repair(proposals["candidates"][0]["proposal_id"])
    assert committed["status"] == "REPAIR_COMMITTED"
    with factory() as session:
        answer = session.get(Answer, answer_id)
        new_version = session.get(AnswerVersion, committed["new_answer_version_id"])
        repair_commit = session.scalar(select(V4RepairCommit))
        assert answer.current_version_id == new_version.id
        assert new_version.answer_text == "The retention period is 45 days."
        assert repair_commit.proposal_id == proposals["candidates"][0]["proposal_id"]
        assert repair_commit.reconciliation_run_id == committed["reconciliation_run_id"]
        assert len(list(session.scalars(select(V4ClaimLineage)))) == 1
        assert len(list(session.scalars(select(V4ClaimVersion)))) == 2

    replay = service.commit_repair(proposals["candidates"][0]["proposal_id"])
    assert replay["idempotent_replay"] is True
    engine.dispose()
