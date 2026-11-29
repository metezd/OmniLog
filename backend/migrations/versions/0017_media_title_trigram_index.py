"""Trigram index on media_items.title for the saved-title search.

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-29

When IGDB or TMDB is down, a search answers with the saved titles that contain the text
(`title ILIKE '%text%'`). A B-tree index cannot serve a pattern that starts with %, so the query
read the whole table. A GIN index with pg_trgm serves it (#458).
"""
from alembic import op


# Revision identifiers used by Alembic
revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_index(
        "ix_media_items_title_trgm",
        "media_items",
        ["title"],
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )


def downgrade() -> None:
    # The extension stays: dropping it could break another object that uses it
    op.drop_index("ix_media_items_title_trgm", table_name="media_items")
