"""Add append-only V4 repair proposal and commit records."""
from alembic import op
from sqlalchemy import inspect

from axiom.models import V4RepairProposal, V4RepairCommit

revision = "0008_v4_repair_ledger"
down_revision = "0007_v4_evidence_source_versions"
branch_labels = None
depends_on = None

TABLES = [V4RepairProposal.__table__, V4RepairCommit.__table__]


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    for table in TABLES:
        if table.name not in existing:
            table.create(bind=bind, checkfirst=True)
    if bind.dialect.name == "sqlite":
        for table in TABLES:
            name = table.name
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
    elif bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION axiom_v4_repair_reject_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'AXIOM V4 repair history is append-only: %', TG_TABLE_NAME;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        for table in TABLES:
            op.execute(
                f"CREATE TRIGGER immutable_{table.name} "
                f"BEFORE UPDATE OR DELETE ON {table.name} "
                f"FOR EACH ROW EXECUTE FUNCTION axiom_v4_repair_reject_mutation()"
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        for table in TABLES:
            op.execute(f"DROP TRIGGER IF EXISTS immutable_{table.name}_update")
            op.execute(f"DROP TRIGGER IF EXISTS immutable_{table.name}_delete")
    elif bind.dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f"DROP TRIGGER IF EXISTS immutable_{table.name} ON {table.name}")
        op.execute("DROP FUNCTION IF EXISTS axiom_v4_repair_reject_mutation()")
    for table in reversed(TABLES):
        table.drop(bind=bind, checkfirst=True)
