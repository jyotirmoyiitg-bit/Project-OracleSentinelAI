"""Phase 31: the ACBS EOD tab. One row per database that GSYSTEM has checked for ACBS.

The row records whether the database hosts ACBS (the BSDTADLS schema with a version in BSDTADLS.J_SYSPF), the
version, which ACBS tables GSYSTEM can read, and the LANSA error log path an administrator saved.
"""

import sqlalchemy as sa

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "acbs_databases",
        sa.Column("target_id", sa.Uuid(), sa.ForeignKey("database_targets.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("message", sa.Text(), nullable=False, server_default=""),
        sa.Column("major_version", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("minor_version", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("service_pack", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("build_number", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("readable_tables", sa.JSON(), nullable=False),
        sa.Column("checked_at", sa.DateTime(), nullable=False),
        sa.Column("error_log_path", sa.String(length=1024), nullable=False, server_default=""),
        sa.Column("error_log_changed_by", sa.String(length=200), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_table("acbs_databases")
