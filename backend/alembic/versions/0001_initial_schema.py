"""Initial schema: users, sites, visit_sessions, events.

Revision ID: 0001
Revises:
Create Date: 2026-12-19
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "sites",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("domain", sa.String(255), nullable=False),
        sa.Column("tracking_id", sa.String(24), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sites_owner_id", "sites", ["owner_id"])
    op.create_index("ix_sites_tracking_id", "sites", ["tracking_id"], unique=True)

    op.create_table(
        "visit_sessions",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "site_id",
            sa.Uuid(),
            sa.ForeignKey("sites.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("session_key", sa.String(36), nullable=False),
        sa.Column("visitor_id", sa.String(36), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("pageviews", sa.Integer(), nullable=False),
        sa.Column("entry_path", sa.String(2048)),
        sa.Column("exit_path", sa.String(2048)),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("referrer_domain", sa.String(255)),
        sa.Column("utm_source", sa.String(255)),
        sa.Column("utm_medium", sa.String(255)),
        sa.Column("utm_campaign", sa.String(255)),
        sa.Column("country", sa.String(2)),
        sa.Column("device", sa.String(16), nullable=False),
        sa.Column("browser", sa.String(64), nullable=False),
        sa.Column("os", sa.String(64), nullable=False),
        sa.Column("is_suspect_domain", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("site_id", "session_key", name="uq_visit_sessions_site_session"),
    )
    op.create_index(
        "ix_visit_sessions_site_started", "visit_sessions", ["site_id", "started_at"]
    )

    op.create_table(
        "events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("event_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column(
            "site_id",
            sa.Uuid(),
            sa.ForeignKey("sites.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("session_key", sa.String(36), nullable=False),
        sa.Column("visitor_id", sa.String(36), nullable=False),
        sa.Column("type", sa.String(16), nullable=False),
        sa.Column("pageview_id", sa.Uuid()),
        sa.Column("path", sa.String(2048), nullable=False),
        sa.Column("title", sa.String(512)),
        sa.Column("name", sa.String(100)),
        sa.Column("props", postgresql.JSONB(astext_type=sa.Text())),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("scroll_depth", sa.SmallInteger()),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("client_ts", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_events_site_ts", "events", ["site_id", "ts"])
    op.create_index("ix_events_site_type_ts", "events", ["site_id", "type", "ts"])


def downgrade() -> None:
    op.drop_table("events")
    op.drop_table("visit_sessions")
    op.drop_table("sites")
    op.drop_table("users")
