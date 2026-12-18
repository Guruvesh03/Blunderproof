"""add openings_catalog tables

Revision ID: 0002_openings_catalog
Revises: 0001_initial_schema
Create Date: 2026-12-18 16:00:00.000000+00:00

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_openings_catalog"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create openings_catalog and openings_catalog_eco tables."""
    op.create_table(
        "openings_catalog",
        sa.Column("family_id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("eco_codes_json", sa.Text(), nullable=False),
        sa.Column("eco_range", sa.String(length=32), nullable=False),
        sa.Column("entry_pgn", sa.Text(), nullable=False),
        sa.Column("line_count", sa.Integer(), nullable=False),
        sa.Column("first_move_group", sa.String(length=16), nullable=False),
        sa.Column("chooser", sa.String(length=8), nullable=False),
        sa.Column("theory", sa.String(length=16), nullable=False),
        sa.Column("style", sa.String(length=16), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("tags_source", sa.String(length=16), nullable=False),
        sa.Column("rare", sa.Boolean(), nullable=False),
        sa.Column("has_gambit", sa.Boolean(), nullable=False),
        sa.Column("primer_status", sa.String(length=16), nullable=False),
        sa.Column("primer_json", sa.Text(), nullable=True),
        sa.Column("primer_provider", sa.String(length=64), nullable=True),
        sa.Column("primer_model", sa.String(length=128), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("family_id"),
    )
    op.create_index("ix_openings_catalog_name", "openings_catalog", ["name"])
    op.create_index(
        "ix_openings_catalog_first_move_group", "openings_catalog", ["first_move_group"]
    )
    op.create_index("ix_openings_catalog_chooser", "openings_catalog", ["chooser"])

    op.create_table(
        "openings_catalog_eco",
        sa.Column("epd", sa.String(length=128), nullable=False),
        sa.Column("family_id", sa.String(length=128), nullable=False),
        sa.ForeignKeyConstraint(["epd"], ["eco.epd"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["family_id"], ["openings_catalog.family_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("epd"),
    )
    op.create_index(
        "ix_openings_catalog_eco_family_id", "openings_catalog_eco", ["family_id"]
    )


def downgrade() -> None:
    """Drop openings_catalog and openings_catalog_eco tables."""
    op.drop_index("ix_openings_catalog_eco_family_id", table_name="openings_catalog_eco")
    op.drop_table("openings_catalog_eco")
    op.drop_index("ix_openings_catalog_chooser", table_name="openings_catalog")
    op.drop_index("ix_openings_catalog_first_move_group", table_name="openings_catalog")
    op.drop_index("ix_openings_catalog_name", table_name="openings_catalog")
    op.drop_table("openings_catalog")
