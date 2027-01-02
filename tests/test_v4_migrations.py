from __future__ import annotations

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError


def _upgrade(database_url: str, monkeypatch):
    monkeypatch.setenv("AXIOM_DATABASE_URL", database_url)
    command.upgrade(Config("alembic.ini"), "head")


def test_v4_tables_and_immutability_triggers_are_created(tmp_path, monkeypatch):
    path = tmp_path / "v4.db"
    _upgrade(f"sqlite:///{path}", monkeypatch)
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        tables = set(connection.execute(text(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )).scalars())
        expected = {
            "v4_claim_lineages", "v4_claim_versions", "v4_claim_occurrences",
            "v4_reconciliation_runs", "v4_claim_transitions",
            "v4_transition_sources", "v4_transition_targets",
            "v4_evidence_groups", "v4_evidence_group_members",
            "v4_evidence_validations", "v4_evidence_transitions",
            "v4_repair_proposals", "v4_repair_commits",
        }
        assert expected <= tables
        triggers = set(connection.execute(text(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
        )).scalars())
        assert "immutable_v4_claim_lineages_update" in triggers
        assert "immutable_v4_claim_lineages_delete" in triggers
        assert "immutable_v4_repair_proposals_update" in triggers
        assert "immutable_v4_repair_commits_delete" in triggers

        connection.execute(text("INSERT INTO answers(question) VALUES ('q')"))
        answer_id = connection.execute(text("SELECT id FROM answers WHERE question='q'")).scalar_one()
        connection.execute(text(
            "INSERT INTO v4_claim_lineages(answer_id, lineage_key) VALUES (:answer_id, :key)"
        ), {"answer_id": answer_id, "key": "00000000-0000-4000-8000-000000000001"})
    with pytest.raises(IntegrityError, match="append-only"):
        with engine.begin() as connection:
            connection.execute(text(
                "UPDATE v4_claim_lineages SET lineage_key='changed' WHERE id=1"
            ))
    with pytest.raises(IntegrityError, match="append-only"):
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM v4_claim_lineages WHERE id=1"))
    engine.dispose()


def test_v4_downgrade_removes_only_v4_tables(tmp_path, monkeypatch):
    path = tmp_path / "v4-downgrade.db"
    database_url = f"sqlite:///{path}"
    _upgrade(database_url, monkeypatch)
    monkeypatch.setenv("AXIOM_DATABASE_URL", database_url)
    command.downgrade(Config("alembic.ini"), "0004_v3_audit_checkpoints")
    engine = create_engine(database_url)
    with engine.connect() as connection:
        tables = set(connection.execute(text(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )).scalars())
        assert "v4_claim_lineages" not in tables
        assert "v4_reconciliation_runs" not in tables
        assert "v4_repair_proposals" not in tables
        assert "v4_repair_commits" not in tables
        assert "v3_audit_events" in tables
    engine.dispose()


def test_v4_source_version_downgrade_preserves_append_only_guards_and_reupgrades(tmp_path, monkeypatch):
    path = tmp_path / "v4-source-downgrade.db"
    database_url = f"sqlite:///{path}"
    _upgrade(database_url, monkeypatch)
    monkeypatch.setenv("AXIOM_DATABASE_URL", database_url)
    config = Config("alembic.ini")
    command.downgrade(config, "0006_v4_occurrence_surface_text")

    engine = create_engine(database_url)
    with engine.connect() as connection:
        tables = set(connection.execute(text(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )).scalars())
        assert "v4_evidence_transitions" in tables
        columns = {
            row["name"] for row in connection.execute(
                text("PRAGMA table_info(v4_evidence_transitions)")
            ).mappings()
        }
        assert "previous_document_version_id" not in columns
        assert "current_document_version_id" not in columns
        triggers = set(connection.execute(text(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
        )).scalars())
        assert "immutable_v4_evidence_transitions_update" in triggers
        assert "immutable_v4_evidence_transitions_delete" in triggers
    engine.dispose()

    command.upgrade(config, "head")
    engine = create_engine(database_url)
    with engine.connect() as connection:
        columns = {
            row["name"] for row in connection.execute(
                text("PRAGMA table_info(v4_evidence_transitions)")
            ).mappings()
        }
        assert "previous_document_version_id" in columns
        assert "current_document_version_id" in columns
    engine.dispose()
