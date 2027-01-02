"""Preserve answer-occurrence surface wording independently of proposition versions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0006_v4_occurrence_surface_text"
down_revision = "0005_v4_claim_lineage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("v4_claim_occurrences")}
    if "surface_text" not in columns:
        with op.batch_alter_table("v4_claim_occurrences") as batch:
            batch.add_column(sa.Column("surface_text", sa.Text(), nullable=False, server_default=""))
        op.execute(
            """
            UPDATE v4_claim_occurrences
            SET surface_text = (
                SELECT claim_text FROM v4_claim_versions
                WHERE v4_claim_versions.id = v4_claim_occurrences.claim_version_id
            )
            WHERE surface_text = ''
            """
        )

        # SQLite batch table rebuilds may discard table triggers; restore the
        # append-only guards installed by revision 0005.
        if bind.dialect.name == "sqlite":
            op.execute(
                "CREATE TRIGGER IF NOT EXISTS immutable_v4_claim_occurrences_update "
                "BEFORE UPDATE ON v4_claim_occurrences BEGIN "
                "SELECT RAISE(ABORT, 'v4_claim_occurrences is append-only'); END"
            )
            op.execute(
                "CREATE TRIGGER IF NOT EXISTS immutable_v4_claim_occurrences_delete "
                "BEFORE DELETE ON v4_claim_occurrences BEGIN "
                "SELECT RAISE(ABORT, 'v4_claim_occurrences is append-only'); END"
            )


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("v4_claim_occurrences")}
    if "surface_text" in columns:
        with op.batch_alter_table("v4_claim_occurrences") as batch:
            batch.drop_column("surface_text")
