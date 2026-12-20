"""Conversion funnels: how many sessions complete a sequence of steps, in order.

Definition
----------
* Step 1 is always "visited the site": every session that STARTED in the date range
  (a session row only exists because a page view arrived, so a session = a visit).
* Steps 2..N are custom events (e.g. add_to_cart, then checkout_click).
* A session reaches step k only if it performed step k AFTER reaching step k-1, within
  the SAME session. Repeating a step does not count twice; doing steps out of order or
  skipping one does not count.

Order comes from the server receive time (`events.ts`, with `events.id` as a tie-breaker).
Events of one batch are spaced by microseconds at ingestion, so their order is preserved.

`checkout_click` only means a checkout button was clicked: it is NOT a completed purchase.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models import Event, VisitSession
from app.services.stats import Window

DEFAULT_STEPS = ("add_to_cart", "checkout_click")
MAX_EVENT_STEPS = 4
STEP_NAME_RE = re.compile(r"^[\w .:/-]{1,100}$")  # same rule as custom event names at ingestion
VISIT_STEP_LABEL = "Visited the site"
# Sessions last minutes; events slightly after the range end still belong to a session that
# started inside it. One day of slack keeps the indexed time filter tight.
SESSION_SLACK = timedelta(days=1)


def parse_steps(raw: str | None) -> list[str]:
    """'add_to_cart, checkout_click' -> ['add_to_cart', 'checkout_click'] (validated)."""
    if raw is None or not raw.strip():
        return list(DEFAULT_STEPS)
    steps = [s.strip() for s in raw.split(",")]
    if any(not STEP_NAME_RE.match(s) for s in steps):
        raise ValueError("Each step must be a custom event name (letters, numbers, _ . : / -)")
    if not 1 <= len(steps) <= MAX_EVENT_STEPS:
        raise ValueError(f"Use between 1 and {MAX_EVENT_STEPS} event steps")
    if len(set(steps)) != len(steps):
        raise ValueError("Each step can only appear once")
    return steps


def furthest_step_reached(event_names_in_order: Iterable[str], steps: list[str]) -> int:
    """How many event steps one session completed, in order (0..len(steps)).

    Walk the session's events oldest-first; each time the NEXT expected step appears,
    advance. Anything else (repeats, steps out of order) is ignored.

    >>> furthest_step_reached(["checkout_click", "add_to_cart"], ["add_to_cart", "checkout_click"])
    1
    """
    reached = 0
    for name in event_names_in_order:
        if reached < len(steps) and name == steps[reached]:
            reached += 1
    return reached


@dataclass(frozen=True)
class FunnelStepResult:
    name: str
    label: str
    sessions: int
    conversion_from_previous_pct: float | None
    dropoff_sessions: int
    dropoff_pct: float | None


def _pct(part: int, whole: int) -> float | None:
    return round(100.0 * part / whole, 1) if whole else None


def build_funnel(total_sessions: int, reached_counts: list[int], steps: list[str]) -> dict:
    """Turn 'sessions that reached at least step k' into the numbers the dashboard shows."""
    names = ["visit", *steps]
    labels = [VISIT_STEP_LABEL, *steps]
    counts = [total_sessions, *reached_counts]
    results: list[FunnelStepResult] = []
    for i, (name, label, count) in enumerate(zip(names, labels, counts, strict=True)):
        prev = counts[i - 1] if i else None
        results.append(
            FunnelStepResult(
                name=name,
                label=label,
                sessions=count,
                conversion_from_previous_pct=_pct(count, prev) if prev is not None else None,
                dropoff_sessions=(prev - count) if prev is not None else 0,
                dropoff_pct=_pct(prev - count, prev) if prev is not None else None,
            )
        )
    return {
        "steps": [r.__dict__ for r in results],
        "total_sessions": total_sessions,
        "completed_sessions": counts[-1],
        "overall_conversion_pct": _pct(counts[-1], total_sessions),
    }


def funnel(db: Session, site_id: uuid.UUID, w: Window, steps: list[str]) -> dict:
    """Funnel for one website (the caller has already checked ownership) and date window."""
    in_window = and_(
        VisitSession.site_id == site_id,
        VisitSession.started_at >= w.start_utc,
        VisitSession.started_at < w.end_utc,
    )
    total_sessions = db.scalar(select(func.count()).select_from(VisitSession).where(in_window)) or 0

    # The funnel events of sessions that started in the window, oldest first per session.
    rows = db.execute(
        select(Event.session_key, Event.name)
        .join(
            VisitSession,
            and_(VisitSession.site_id == Event.site_id, VisitSession.session_key == Event.session_key),
        )
        .where(
            in_window,
            Event.site_id == site_id,
            Event.type == "custom",
            Event.name.in_(steps),
            Event.ts >= w.start_utc,
            Event.ts < w.end_utc + SESSION_SLACK,
            Event.ts >= VisitSession.started_at,
        )
        .order_by(Event.session_key, Event.ts, Event.id)
    ).all()

    # Group per session (rows are sorted by session), then walk each session's events.
    reached_counts = [0] * len(steps)
    current_key: str | None = None
    names: list[str] = []

    def finish(session_names: list[str]) -> None:
        for k in range(furthest_step_reached(session_names, steps)):
            reached_counts[k] += 1

    for session_key, name in rows:
        if session_key != current_key:
            if current_key is not None:
                finish(names)
            current_key, names = session_key, []
        names.append(name)
    if current_key is not None:
        finish(names)

    return build_funnel(total_sessions, reached_counts, steps)
