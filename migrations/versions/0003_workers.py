"""Company workforce roster, separate from authenticated accounts."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.create_table(
        "workers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("org", sa.Uuid(), nullable=False),
        *(
            sa.Column(name, sa.String(500), nullable=False)
            for name in ["badge", "name", "trade", "site", "shift", "state"]
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("org", "badge"),
    )
    op.create_index("ix_workers_org", "workers", ["org"])
    op.execute("ALTER TABLE workers ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("workers")
