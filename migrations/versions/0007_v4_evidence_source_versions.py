"""Associate evidence transitions with exact source-version pairs."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0007_v4_evidence_source_versions"
down_revision = "0006_v4_occurrence_surface_text"
branch_labels = None
depends_on = None


def _restore_sqlite_immutability_triggers() -> None:
    op.execute(
        "CREATE TRIGGER IF NOT EXISTS immutable_v4_evidence_transitions_update "
        "BEFORE UPDATE ON v4_evidence_transitions BEGIN "
        "SELECT RAISE(ABORT, 'v4_evidence_transitions is append-only'); END"
    )
    op.execute(
        "CREATE TRIGGER IF NOT EXISTS immutable_v4_evidence_transitions_delete "
        "BEFORE DELETE ON v4_evidence_transitions BEGIN "
        "SELECT RAISE(ABORT, 'v4_evidence_transitions is append-only'); END"
    )


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("v4_evidence_transitions")}
    additions = []
    if "previous_document_version_id" not in columns:
        additions.append(
            sa.Column(
                "previous_document_version_id",
                sa.Integer(),
                sa.ForeignKey("document_versions.id", name="fk_v4_evidence_transitions_previous_document_version"),
                nullable=True,
            )
        )
    if "current_document_version_id" not in columns:
        additions.append(
            sa.Column(
                "current_document_version_id",
                sa.Integer(),
                sa.ForeignKey("document_versions.id", name="fk_v4_evidence_transitions_current_document_version"),
                nullable=True,
            )
        )
    if additions and bind.dialect.name == "sqlite":
        # SQLite cannot ALTER TABLE ADD CONSTRAINT; rebuild the table instead.
        with op.batch_alter_table(
            "v4_evidence_transitions",
            recreate="always",
            naming_convention={
                "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
                "pk": "pk_%(table_name)s",
                "uq": "uq_%(table_name)s_%(column_0_name)s",
            },
        ) as batch:
            for column in additions:
                batch.add_column(column)
        _restore_sqlite_immutability_triggers()
    else:
        for column in additions:
            op.add_column("v4_evidence_transitions", column)

    indexes = {item["name"] for item in inspect(bind).get_indexes("v4_evidence_transitions")}
    if "ix_v4_evidence_transition_source_versions" not in indexes:
        op.create_index(
            "ix_v4_evidence_transition_source_versions",
            "v4_evidence_transitions",
            ["run_id", "previous_document_version_id", "current_document_version_id"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    indexes = {item["name"] for item in inspect(bind).get_indexes("v4_evidence_transitions")}
    if "ix_v4_evidence_transition_source_versions" in indexes:
        op.drop_index("ix_v4_evidence_transition_source_versions", table_name="v4_evidence_transitions")
    columns = {column["name"] for column in inspect(bind).get_columns("v4_evidence_transitions")}
    removable = [
        name for name in ("current_document_version_id", "previous_document_version_id")
        if name in columns
    ]
    if bind.dialect.name == "sqlite" and removable:
        naming_convention = {
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
        }
        with op.batch_alter_table(
            "v4_evidence_transitions",
            recreate="always",
            naming_convention=naming_convention,
        ) as batch:
            for name in removable:
                batch.drop_column(name)
        _restore_sqlite_immutability_triggers()
    else:
        for name in removable:
            op.drop_column("v4_evidence_transitions", name)
