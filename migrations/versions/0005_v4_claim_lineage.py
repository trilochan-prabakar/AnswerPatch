"""Add immutable AXIOM V4 claim-lineage and evidence tables."""
from alembic import op
from sqlalchemy import inspect

from axiom.models import (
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
)

revision = "0005_v4_claim_lineage"
down_revision = "0004_v3_audit_checkpoints"
branch_labels = None
depends_on = None

TABLES = [
    V4ClaimLineage.__table__,
    V4ClaimVersion.__table__,
    V4ClaimOccurrence.__table__,
    V4ReconciliationRun.__table__,
    V4ClaimTransition.__table__,
    V4TransitionSource.__table__,
    V4TransitionTarget.__table__,
    V4EvidenceGroup.__table__,
    V4EvidenceGroupMember.__table__,
    V4EvidenceValidation.__table__,
    V4EvidenceTransition.__table__,
]


def _create_immutability_guards(bind) -> None:
    dialect = bind.dialect.name
    names = [table.name for table in TABLES]
    if dialect == "sqlite":
        for name in names:
            op.execute(
                f"CREATE TRIGGER IF NOT EXISTS immutable_{name}_update "
                f"BEFORE UPDATE ON {name} BEGIN "
                f"SELECT RAISE(ABORT, '{name} is append-only'); END"
            )
            op.execute(
                f"CREATE TRIGGER IF NOT EXISTS immutable_{name}_delete "
                f"BEFORE DELETE ON {name} BEGIN "
                f"SELECT RAISE(ABORT, '{name} is append-only'); END"
            )
    elif dialect == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION axiom_v4_reject_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'AXIOM V4 history is append-only: %', TG_TABLE_NAME;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        for name in names:
            op.execute(
                f"CREATE TRIGGER immutable_{name} "
                f"BEFORE UPDATE OR DELETE ON {name} "
                f"FOR EACH ROW EXECUTE FUNCTION axiom_v4_reject_mutation()"
            )


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    for table in TABLES:
        if table.name not in existing:
            table.create(bind=bind, checkfirst=True)
    _create_immutability_guards(bind)


def downgrade() -> None:
    bind = op.get_bind()
    names = [table.name for table in TABLES]
    if bind.dialect.name == "sqlite":
        for name in names:
            op.execute(f"DROP TRIGGER IF EXISTS immutable_{name}_update")
            op.execute(f"DROP TRIGGER IF EXISTS immutable_{name}_delete")
    elif bind.dialect.name == "postgresql":
        for name in names:
            op.execute(f"DROP TRIGGER IF EXISTS immutable_{name} ON {name}")
        op.execute("DROP FUNCTION IF EXISTS axiom_v4_reject_mutation()")
    for table in reversed(TABLES):
        table.drop(bind=bind, checkfirst=True)
