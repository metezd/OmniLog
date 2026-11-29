"""Business logic for the personal record of a chapter or episode (US-10, US-11 and US-12).

Process 4.1 (validate chapter access), 4.2 (rate chapter), 4.3 (log playtime), 4.4 (record
decision) and 4.5 (serve chapter progress) in docs/analysis/behavior/dfd-epic4-episodic.md.
"""
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import utc_now
from app.models.entities import (
    Chapter,
    ChapterKind,
    ChapterProgress,
    DecisionOption,
    DecisionPoint,
    PlaytimeLog,
    User,
    UserDecision,
    UserLibrary,
)
from app.services.diary_service import DiaryAction, record_event
from app.services.library_service import LibraryEntryNotFoundError
from app.services.stats_service import invalidate_stats_cache

# The unique constraint that two first requests for the same chapter can collide on
PROGRESS_UNIQUE_CONSTRAINT = "uq_progress_entry_chapter"
# PostgreSQL error code of a unique violation
UNIQUE_VIOLATION = "23505"

# The total playtime of one chapter. About 19 years, far below the limit of the INTEGER column.
MAX_TOTAL_PLAYTIME_MINUTES = 10_000_000


class ChapterNotFoundError(Exception):
    """The chapter does not exist, or it does not belong to the title of the library entry.

    Both cases raise the same error, so a user cannot probe the chapters of other titles.
    """


class PlaytimeLimitError(Exception):
    """The new entry would make the total playtime of the chapter too large."""


class DecisionPointNotFoundError(Exception):
    """The decision point does not exist, or it belongs to another chapter."""


class NothingToRemoveError(Exception):
    """The chapter has no rating, no playtime entry or no choice to remove (#427)."""


class DecisionNotAllowedError(Exception):
    """The choice cannot be recorded: the chapter has no usable decision point, or the choice is
    not one of its options. The message names the allowed options."""


def get_chapter_context(
    db: Session, user: User, entry_id: int, chapter_id: int
) -> tuple[UserLibrary, Chapter]:
    """Process 4.1: the entry must be the user's own, and the chapter must belong to its title.

    Raises LibraryEntryNotFoundError or ChapterNotFoundError. No data is changed (BR-11).
    """
    entry = (
        db.query(UserLibrary)
        .filter(UserLibrary.id == entry_id, UserLibrary.user_id == user.id)
        .first()
    )
    if entry is None:
        raise LibraryEntryNotFoundError("Library entry not found")

    chapter = (
        db.query(Chapter)
        .filter(Chapter.id == chapter_id, Chapter.media_item_id == entry.media_item_id)
        .first()
    )
    if chapter is None:
        raise ChapterNotFoundError("Chapter not found")
    return entry, chapter


def _find_progress(db: Session, entry_id: int, chapter_id: int) -> ChapterProgress | None:
    return (
        db.query(ChapterProgress)
        .filter(
            ChapterProgress.library_entry_id == entry_id,
            ChapterProgress.chapter_id == chapter_id,
        )
        .first()
    )


def _is_duplicate_progress(exc: IntegrityError) -> bool:
    """True only when the error is the unique violation of uq_progress_entry_chapter.

    That is the one expected race: two requests create the progress row of the same chapter at
    the same moment. A foreign key, a check constraint or any other unique violation is a real
    error.
    """
    original = exc.orig
    diag = getattr(original, "diag", None)
    return (
        getattr(original, "pgcode", None) == UNIQUE_VIOLATION
        and getattr(diag, "constraint_name", None) == PROGRESS_UNIQUE_CONSTRAINT
    )


def _get_or_create_progress(
    db: Session, entry_pk: int, chapter_pk: int, media_item_id: int, rating: int | None = None
) -> tuple[ChapterProgress, bool]:
    """Return the progress row of the entry and chapter, and whether this call created it.

    The row is created by the first rating or the first playtime entry. The new row gets the
    given rating. An existing row is returned as it is.
    """
    progress = _find_progress(db, entry_pk, chapter_pk)
    if progress is not None:
        return progress, False

    try:
        # A savepoint: when the INSERT fails, only the INSERT is undone and the session
        # stays usable. The INSERT is sent when the block ends.
        with db.begin_nested():
            progress = ChapterProgress(
                library_entry_id=entry_pk,
                chapter_id=chapter_pk,
                media_item_id=media_item_id,
                rating=rating,
            )
            db.add(progress)
        return progress, True
    except IntegrityError as exc:
        if not _is_duplicate_progress(exc):
            db.rollback()
            raise  # a real database error, not the race. The cause stays visible.
        # Another request created the row at the same moment. It exists now, so use it.
        progress = _find_progress(db, entry_pk, chapter_pk)
        if progress is None:
            db.rollback()
            raise
        return progress, False


def _kind_label(chapter: Chapter) -> str:
    return "episode" if chapter.kind == ChapterKind.EPISODE else "chapter"


def rate_chapter(
    db: Session, user: User, entry_id: int, chapter_id: int, rating: int
) -> ChapterProgress:
    """Process 4.2: save the rating of a chapter. A new rating replaces the old one.

    A CHAPTER_RATED event is written only when the rating really changes, so sending the same
    rating again changes nothing and commits nothing (updated_at stays as it was).
    """
    entry, chapter = get_chapter_context(db, user, entry_id, chapter_id)

    # Plain values are kept here, because a rollback expires the loaded objects
    user_id = user.id
    media_item_id = entry.media_item_id
    event_text = f"Rated {_kind_label(chapter)} {chapter.number} as {rating}"

    progress, created = _get_or_create_progress(
        db, entry.id, chapter.id, media_item_id, rating=rating
    )

    # A new row already holds the rating. For an existing row the rating may differ.
    changed = created
    if not created and progress.rating != rating:
        progress.rating = rating
        changed = True

    if not changed:
        return progress  # the same rating again: no event, no update, no commit

    record_event(db, user_id, DiaryAction.CHAPTER_RATED, media_item_id, event_text)
    db.commit()
    db.refresh(progress)
    invalidate_stats_cache(user_id)
    return progress


def log_playtime(
    db: Session, user: User, entry_id: int, chapter_id: int, minutes: int
) -> tuple[PlaytimeLog, ChapterProgress]:
    """Process 4.3: add one playtime entry and add its minutes to the total of the chapter.

    The entry, the new total and the PLAYTIME_LOGGED event are saved in one transaction. The
    total is raised by the database itself (SET total = total + minutes), so two entries sent at
    the same moment are both counted.
    """
    entry, chapter = get_chapter_context(db, user, entry_id, chapter_id)

    user_id = user.id
    media_item_id = entry.media_item_id
    event_text = f"Logged {minutes} min on {_kind_label(chapter)} {chapter.number}"

    progress, _ = _get_or_create_progress(db, entry.id, chapter.id, media_item_id)

    # The limit is part of the UPDATE, so the database checks it on the current total. A check on
    # the value read above let two requests at the same moment both pass it.
    progress_id = progress.id
    raised = (
        db.query(ChapterProgress)
        .filter(
            ChapterProgress.id == progress_id,
            ChapterProgress.playtime_minutes + minutes <= MAX_TOTAL_PLAYTIME_MINUTES,
        )
        .update(
            {ChapterProgress.playtime_minutes: ChapterProgress.playtime_minutes + minutes},
            synchronize_session=False,
        )
    )
    if raised == 0:
        db.rollback()
        raise PlaytimeLimitError("The total playtime of a chapter is too large")

    log = PlaytimeLog(chapter_progress_id=progress_id, minutes=minutes)
    db.add(log)
    record_event(db, user_id, DiaryAction.PLAYTIME_LOGGED, media_item_id, event_text)
    db.commit()
    db.refresh(log)
    db.refresh(progress)
    invalidate_stats_cache(user_id)
    return log, progress


def _find_decision(db: Session, entry_id: int, decision_point_id: int) -> UserDecision | None:
    return (
        db.query(UserDecision)
        .filter(
            UserDecision.library_entry_id == entry_id,
            UserDecision.decision_point_id == decision_point_id,
        )
        .first()
    )


def _resolve_decision_point(chapter: Chapter, decision_point_id: int | None) -> DecisionPoint:
    """Find the decision point of the request.

    A chapter with one decision point needs no id. With several, the request must name one.
    """
    points = chapter.decision_points
    if decision_point_id is not None:
        for point in points:
            if point.id == decision_point_id:
                return point
        raise DecisionPointNotFoundError("Decision point not found")
    if not points:
        raise DecisionNotAllowedError("This chapter has no decision point")
    if len(points) > 1:
        raise DecisionNotAllowedError(
            "This chapter has several decision points. Send decision_point_id"
        )
    return points[0]


def record_decision(
    db: Session,
    user: User,
    entry_id: int,
    chapter_id: int,
    choice: str,
    decision_point_id: int | None = None,
) -> tuple[DecisionPoint, DecisionOption, UserDecision]:
    """Process 4.4: record the option the user chose at a decision point.

    A user has one decision per decision point. A new choice replaces the old one (BR-13). A
    DECISION_RECORDED event is written only when the choice changes, so sending the same choice
    again changes nothing and commits nothing.
    """
    entry, chapter = get_chapter_context(db, user, entry_id, chapter_id)

    # Plain values are kept here, because a rollback expires the loaded objects
    user_id = user.id
    entry_pk = entry.id
    media_item_id = entry.media_item_id

    point = _resolve_decision_point(chapter, decision_point_id)
    if not point.options:
        raise DecisionNotAllowedError("This decision point has no options")
    option = next((item for item in point.options if item.label == choice), None)
    if option is None:
        allowed = ", ".join(item.label for item in point.options)
        raise DecisionNotAllowedError(f"Choice must be one of: {allowed}")

    point_pk = point.id
    option_pk = option.id
    event_text = f"Chose {option.label} in {_kind_label(chapter)} {chapter.number}"

    decision = _find_decision(db, entry_pk, point_pk)
    if decision is not None and decision.option_id == option_pk:
        return point, option, decision  # the same choice again: nothing to save

    try:
        if decision is None:
            # The first choice. ON CONFLICT also covers two first choices sent at the same
            # moment: the one that comes second replaces the choice of the first.
            db.execute(
                pg_insert(UserDecision)
                .values(
                    library_entry_id=entry_pk,
                    media_item_id=media_item_id,
                    decision_point_id=point_pk,
                    option_id=option_pk,
                )
                .on_conflict_do_update(
                    constraint="uq_user_decision_entry_point",
                    set_={"option_id": option_pk, "decided_at": utc_now()},
                )
            )
        else:
            decision.option_id = option_pk
        record_event(db, user_id, DiaryAction.DECISION_RECORDED, media_item_id, event_text)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise  # a real database error. The cause stays visible.

    invalidate_stats_cache(user_id)
    return point, option, _find_decision(db, entry_pk, point_pk)


@dataclass
class ChapterProgressView:
    """What the user has recorded for a chapter. The progress is None when there is no rating and
    no playtime yet. A decision is a tuple of (decision point id, option label, time)."""

    library_entry_id: int
    chapter_id: int
    progress: ChapterProgress | None
    decisions: list[tuple[int, str, datetime]]


def get_chapter_progress(
    db: Session, user: User, entry_id: int, chapter_id: int
) -> ChapterProgressView:
    """Process 4.5: what the user has recorded for a chapter. Nothing is created or changed by
    reading."""
    entry, chapter = get_chapter_context(db, user, entry_id, chapter_id)
    decisions = (
        db.query(DecisionPoint.id, DecisionOption.label, UserDecision.decided_at)
        .join(UserDecision, UserDecision.decision_point_id == DecisionPoint.id)
        .join(DecisionOption, DecisionOption.id == UserDecision.option_id)
        .filter(DecisionPoint.chapter_id == chapter.id, UserDecision.library_entry_id == entry.id)
        .order_by(DecisionPoint.position, DecisionPoint.id)
        .all()
    )
    return ChapterProgressView(
        library_entry_id=entry.id,
        chapter_id=chapter.id,
        progress=_find_progress(db, entry.id, chapter.id),
        decisions=[tuple(row) for row in decisions],
    )


def list_chapter_progress(db: Session, user: User, entry_id: int) -> list[ChapterProgressView]:
    """What the user has recorded for every chapter of one library entry, in two queries (#419).

    Only chapters with a rating, playtime or a choice are returned, ordered by chapter id. A chapter
    that is not in the list has no data. The title page used one request per chapter before, which
    was 300 requests and 1800 queries for a series with 300 episodes. Raises
    LibraryEntryNotFoundError for an entry of another user.
    """
    entry = (
        db.query(UserLibrary)
        .filter(UserLibrary.id == entry_id, UserLibrary.user_id == user.id)
        .first()
    )
    if entry is None:
        raise LibraryEntryNotFoundError("Library entry not found")

    progress_by_chapter = {
        progress.chapter_id: progress
        for progress in db.query(ChapterProgress).filter(ChapterProgress.library_entry_id == entry.id)
    }
    decisions_by_chapter: dict[int, list[tuple[int, str, datetime]]] = {}
    rows = (
        db.query(DecisionPoint.chapter_id, DecisionPoint.id, DecisionOption.label, UserDecision.decided_at)
        .join(UserDecision, UserDecision.decision_point_id == DecisionPoint.id)
        .join(DecisionOption, DecisionOption.id == UserDecision.option_id)
        .filter(UserDecision.library_entry_id == entry.id)
        .order_by(DecisionPoint.chapter_id, DecisionPoint.position, DecisionPoint.id)
        .all()
    )
    for chapter_id, point_id, label, decided_at in rows:
        decisions_by_chapter.setdefault(chapter_id, []).append((point_id, label, decided_at))

    chapter_ids = sorted(set(progress_by_chapter) | set(decisions_by_chapter))
    return [
        ChapterProgressView(
            library_entry_id=entry.id,
            chapter_id=chapter_id,
            progress=progress_by_chapter.get(chapter_id),
            decisions=decisions_by_chapter.get(chapter_id, []),
        )
        for chapter_id in chapter_ids
    ]


# ---------------------------------------------------------------- remove what was logged (#427)
def remove_rating(db: Session, user: User, entry_id: int, chapter_id: int) -> None:
    """Remove the rating of a chapter. The playtime and the choices stay. Raises
    NothingToRemoveError when the chapter has no rating."""
    entry, chapter = get_chapter_context(db, user, entry_id, chapter_id)
    progress = _find_progress(db, entry.id, chapter.id)
    if progress is None or progress.rating is None:
        raise NothingToRemoveError("This chapter has no rating")
    progress.rating = None
    record_event(
        db, user.id, DiaryAction.CHAPTER_RATING_REMOVED, entry.media_item_id,
        f"Removed the rating of {_kind_label(chapter)} {chapter.number}",
    )
    db.commit()
    invalidate_stats_cache(user.id)


def remove_last_playtime(db: Session, user: User, entry_id: int, chapter_id: int) -> ChapterProgress:
    """Remove the newest playtime entry of a chapter and lower its total by the same minutes.

    The entry and the total change in one transaction, and the total is lowered by the database
    itself, like it is raised when an entry is logged. Raises NothingToRemoveError when the
    chapter has no entry.
    """
    entry, chapter = get_chapter_context(db, user, entry_id, chapter_id)
    progress = _find_progress(db, entry.id, chapter.id)
    log = None
    if progress is not None:
        log = (
            db.query(PlaytimeLog)
            .filter(PlaytimeLog.chapter_progress_id == progress.id)
            .order_by(PlaytimeLog.logged_at.desc(), PlaytimeLog.id.desc())
            .with_for_update()
            .first()
        )
    if log is None:
        raise NothingToRemoveError("This chapter has no playtime entry")
    minutes = log.minutes
    db.delete(log)
    db.query(ChapterProgress).filter(ChapterProgress.id == progress.id).update(
        {ChapterProgress.playtime_minutes: ChapterProgress.playtime_minutes - minutes},
        synchronize_session=False,
    )
    record_event(
        db, user.id, DiaryAction.PLAYTIME_REMOVED, entry.media_item_id,
        f"Removed {minutes} min from {_kind_label(chapter)} {chapter.number}",
    )
    db.commit()
    db.refresh(progress)
    invalidate_stats_cache(user.id)
    return progress


def remove_decision(
    db: Session, user: User, entry_id: int, chapter_id: int, decision_point_id: int | None = None
) -> None:
    """Remove the choice at a decision point. A chapter with several decision points needs
    `decision_point_id`, like recording a choice. Raises NothingToRemoveError when nothing was
    chosen there."""
    entry, chapter = get_chapter_context(db, user, entry_id, chapter_id)
    point = _resolve_decision_point(chapter, decision_point_id)
    decision = _find_decision(db, entry.id, point.id)
    if decision is None:
        raise NothingToRemoveError("Nothing was chosen at this decision point")
    db.delete(decision)
    record_event(
        db, user.id, DiaryAction.DECISION_REMOVED, entry.media_item_id,
        f"Removed the choice in {_kind_label(chapter)} {chapter.number}",
    )
    db.commit()
    invalidate_stats_cache(user.id)

