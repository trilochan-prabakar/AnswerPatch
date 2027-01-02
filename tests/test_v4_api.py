from fastapi.testclient import TestClient

from axiom import api
from axiom.auth import create_session, create_user
from axiom.database import make_engine, make_session_factory
from axiom.models import (Answer, AnswerVersion, Base, Document, DocumentVersion, EvidenceChunk, V4ClaimOccurrence, Workspace, WorkspaceMembership)


def test_v4_reconciliation_api_requires_explicit_retirement_context(tmp_path, monkeypatch):
    engine = make_engine(f"sqlite:///{tmp_path / 'v4-retirement-api.db'}")
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    with factory() as db:
        user = create_user(db, "v4-retirement@example.test", "long-test-password-123")
        token, _ = create_session(db, user)
        workspace = Workspace(name="V4 retirement", slug="v4-retirement")
        db.add(workspace)
        db.flush()
        db.add(WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role="owner"))
        answer = Answer(workspace_id=workspace.id, question="Was the feature retired?")
        db.add(answer)
        db.flush()
        first = AnswerVersion(answer_id=answer.id, version_number=1, answer_text="The dashboard exposes CSV export.")
        second = AnswerVersion(answer_id=answer.id, version_number=2, answer_text="")
        db.add_all([first, second])
        db.flush()
        answer.current_version_id = second.id
        answer_id, workspace_id, first_id, second_id = answer.id, workspace.id, first.id, second.id
        db.commit()

    def override_session():
        with factory() as session:
            try:
                yield session
                session.commit()
            except BaseException:
                session.rollback()
                raise

    monkeypatch.setattr(api, "v3_session_factory", factory)
    api.app.dependency_overrides[api.get_v3_session] = override_session
    client = TestClient(api.app)
    headers = {"Authorization": f"Bearer {token}"}
    url = f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/reconcile"
    base = {
        "previous_answer_version_id": first_id,
        "current_answer_version_id": second_id,
    }
    try:
        omitted = client.post(url, headers=headers, json=base)
        assert omitted.status_code == 200, omitted.text
        assert omitted.json()["result"]["transitions"][0]["relation"] == "INCONCLUSIVE"

        explicit = client.post(url, headers=headers, json={
            **base,
            "retirement_evidence": {"0": "The current product specification explicitly removes CSV export."},
        })
        assert explicit.status_code == 200, explicit.text
        assert explicit.json()["result"]["transitions"][0]["relation"] == "WITHDRAWAL"
    finally:
        api.app.dependency_overrides.pop(api.get_v3_session, None)
        engine.dispose()


def test_v4_reconciliation_api_is_workspace_scoped_and_persistent(tmp_path, monkeypatch):
    engine = make_engine(f"sqlite:///{tmp_path / 'v4-api.db'}")
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    with factory() as db:
        user = create_user(db, "v4-owner@example.test", "long-test-password-123")
        token, _ = create_session(db, user)
        workspace = Workspace(name="V4 workspace", slug="v4-workspace")
        db.add(workspace)
        db.flush()
        db.add(WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role="owner"))
        answer = Answer(workspace_id=workspace.id, question="How many users?")
        db.add(answer)
        db.flush()
        first = AnswerVersion(
            answer_id=answer.id, version_number=1,
            answer_text="The service supports 12 users.",
        )
        second = AnswerVersion(
            answer_id=answer.id, version_number=2,
            answer_text="The service supports 20 users.",
        )
        db.add_all([first, second])
        db.flush()
        answer.current_version_id = second.id
        answer_id, workspace_id, first_id, second_id = answer.id, workspace.id, first.id, second.id
        db.commit()

    def override_session():
        with factory() as session:
            try:
                yield session
                session.commit()
            except BaseException:
                session.rollback()
                raise

    monkeypatch.setattr(api, "v3_session_factory", factory)
    api.app.dependency_overrides[api.get_v3_session] = override_session
    client = TestClient(api.app)
    headers = {"Authorization": f"Bearer {token}"}
    try:
        response = client.post(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/reconcile",
            headers=headers,
            json={
                "previous_answer_version_id": first_id,
                "current_answer_version_id": second_id,
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["result"]["transitions"][0]["relation"] == "FACTUAL_MODIFICATION"
        assert body["idempotent_replay"] is False

        replay = client.post(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/reconcile",
            headers=headers,
            json={
                "previous_answer_version_id": first_id,
                "current_answer_version_id": second_id,
            },
        )
        assert replay.status_code == 200
        assert replay.json()["idempotent_replay"] is True

        run = client.get(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/runs/{body['run_id']}",
            headers=headers,
        )
        assert run.status_code == 200
        assert run.json()["algorithm_version"] == body["result"]["algorithm"]

        with factory() as db:
            occurrence = db.query(V4ClaimOccurrence).filter_by(
                answer_version_id=second_id
            ).one()
            document = Document(name="policy.md", workspace_id=workspace_id)
            db.add(document)
            db.flush()
            document_version = DocumentVersion(
                document_id=document.id, version_number=1,
                content_hash="a" * 64, content="The service supports 20 users.",
            )
            db.add(document_version)
            db.flush()
            evidence = EvidenceChunk(
                document_version_id=document_version.id, chunk_index=0,
                content="The service supports 20 users.", content_hash="b" * 64,
            )
            db.add(evidence)
            db.commit()
            occurrence_id, evidence_id = occurrence.id, evidence.id
            document_id, document_version_id = document.id, document_version.id

        group = client.post(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/occurrences/{occurrence_id}/evidence-groups",
            headers=headers,
            json={"group_type": "ALTERNATIVE", "members": [{"evidence_chunk_id": evidence_id}]},
        )
        assert group.status_code == 200, group.text
        group_id = group.json()["group_id"]
        validation = client.post(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/evidence-groups/{group_id}/validations",
            headers=headers,
            json={"evidence_chunk_id": evidence_id, "status": "SUPPORTED", "method": "test-oracle"},
        )
        assert validation.status_code == 200, validation.text
        support = client.get(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/evidence-groups/{group_id}/support",
            headers=headers,
        )
        assert support.status_code == 200
        assert support.json()["support_state"] == "SUPPORTED"

        with factory() as db:
            next_version = DocumentVersion(
                document_id=document_id, version_number=2,
                content_hash="c" * 64, content="The service supports 25 users.",
            )
            db.add(next_version)
            db.flush()
            next_evidence = EvidenceChunk(
                document_version_id=next_version.id, chunk_index=0,
                content="The service supports 25 users.", content_hash="d" * 64,
            )
            db.add(next_evidence)
            db.commit()
            next_document_version_id = next_version.id

        evidence_reconciliation = client.post(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/runs/{body['run_id']}/reconcile-evidence",
            headers=headers,
            json={
                "previous_document_version_id": document_version_id,
                "current_document_version_id": next_document_version_id,
            },
        )
        assert evidence_reconciliation.status_code == 200, evidence_reconciliation.text
        assert any(
            item["relation"] == "MODIFIED"
            for item in evidence_reconciliation.json()["transitions"]
        )
        stale_support = client.get(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/evidence-groups/{group_id}/support",
            headers=headers,
        )
        assert stale_support.status_code == 200
        assert stale_support.json()["support_state"] == "STALE"

        repair_proposals = client.post(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/occurrences/{occurrence_id}/repair-proposals",
            headers=headers,
            json={"run_id": body["run_id"], "limit": 3},
        )
        assert repair_proposals.status_code == 200, repair_proposals.text
        assert repair_proposals.json()["status"] == "NLI_REQUIRED"
        assert repair_proposals.json()["candidates"] == []

        assert stale_support.status_code == 200
        assert stale_support.json()["support_state"] == "STALE"

        from axiom.nli import NLIResult

        class StubValidator:
            available = True

            def validate(self, claim, evidence):
                contradicted = "20 users" in claim and "25 users" in evidence
                return NLIResult(
                    entailment=0.01 if contradicted else 0.97,
                    contradiction=0.97 if contradicted else 0.01,
                    neutral=0.02,
                    predicted="contradiction" if contradicted else "entailment",
                    method="api-test-nli", calibrated=True,
                )

        monkeypatch.setattr(api, "v4_validator", StubValidator())
        proposal_response = client.post(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/occurrences/{occurrence_id}/repair-proposals",
            headers=headers,
            json={"run_id": body["run_id"]},
        )
        assert proposal_response.status_code == 200, proposal_response.text
        proposal_body = proposal_response.json()
        assert proposal_body["status"] == "CANDIDATES_FOUND"
        proposal_id = proposal_body["candidates"][0]["proposal_id"]

        repair_response = client.post(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/repair-proposals/{proposal_id}/commit",
            headers=headers,
        )
        assert repair_response.status_code == 200, repair_response.text
        repair_body = repair_response.json()
        assert repair_body["status"] == "REPAIR_COMMITTED"
        assert repair_body["idempotent_replay"] is False

        replay_repair = client.post(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/repair-proposals/{proposal_id}/commit",
            headers=headers,
        )
        assert replay_repair.status_code == 200, replay_repair.text
        assert replay_repair.json()["idempotent_replay"] is True

        with factory() as db:
            repaired_answer = db.get(Answer, answer_id)
            repaired_version = db.get(AnswerVersion, repaired_answer.current_version_id)
            assert "25 users" in repaired_version.answer_text

        invalid = client.post(
            f"/v3/workspaces/{workspace_id}/answers/{answer_id}/v4/reconcile",
            headers=headers,
            json={
                "previous_answer_version_id": second_id,
                "current_answer_version_id": first_id,
            },
        )
        assert invalid.status_code == 422
    finally:
        api.app.dependency_overrides.pop(api.get_v3_session, None)
        engine.dispose()
