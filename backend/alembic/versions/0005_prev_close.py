"""price_quotes: previous close, for the day's gain or loss on a holding

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-31
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("price_quotes") as b:
        b.add_column(sa.Column("prev_price_paise", sa.BigInteger(), nullable=True))
        b.add_column(sa.Column("prev_as_of", sa.Date(), nullable=True))
        b.create_check_constraint(op.f("ck_price_quotes_prev_price_positive"), "prev_price_paise IS NULL OR prev_price_paise > 0")


def downgrade() -> None:
    with op.batch_alter_table("price_quotes") as b:
        b.drop_constraint(op.f("ck_price_quotes_prev_price_positive"), type_="check")
        b.drop_column("prev_as_of")
        b.drop_column("prev_price_paise")
