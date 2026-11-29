"""Readable status words in the saved diary events.

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-29

The diary showed the raw status, such as "Added with status PLAN_TO_WATCH". New events use the
words of the library page (#462). This changes the events that are already saved the same way.
"""
import sqlalchemy as sa
from alembic import op


# Revision identifiers used by Alembic
revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

LABELS = {
    "PLAN_TO_WATCH": "Plan to watch",
    "IN_PROGRESS": "In progress",
    "COMPLETED": "Completed",
    "DROPPED": "Dropped",
}
PREFIXES = {
    "LIBRARY_ADDED": "Added with status ",
    "STATUS_CHANGED": "Status changed to ",
}

_UPDATE = sa.text(
    "UPDATE diary_entries SET details = :new WHERE action = :action AND details = :old"
)


def _rename(to_label: bool) -> None:
    for action, prefix in PREFIXES.items():
        for value, label in LABELS.items():
            old, new = (value, label) if to_label else (label, value)
            op.execute(_UPDATE.bindparams(action=action, old=prefix + old, new=prefix + new))


def upgrade() -> None:
    _rename(to_label=True)


def downgrade() -> None:
    _rename(to_label=False)
