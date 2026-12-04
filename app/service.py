"""Бизнес-логика сервиса подбора времени для общей встречи."""

from datetime import datetime, timezone
import sqlite3
from typing import Dict, List, Optional, Tuple

from app.database import get_connection
from app.models import (
    MeetingCreate,
    MeetingDetail,
    MeetingStatus,
    MeetingSummary,
    ParticipantVotes,
    SlotResult,
    VoteChoice,
    VoteSubmit,
)


class MeetingNotFoundError(Exception):
    """Встреча с указанным идентификатором не найдена."""


class MeetingFinalizedError(Exception):
    """Нельзя изменять голоса или статус уже зафиксированной встречи."""


class InvalidSlotError(Exception):
    """Указан слот, не принадлежащий данной встрече."""


class DuplicateSlotError(Exception):
    """В списке слотов обнаружены повторяющиеся интервалы времени."""


def _compute_best_slot_ids(slot_stats: List[Dict]) -> List[int]:
    """Определяет лучшие слоты по результатам голосования.

    Критерии ранжирования (по убыванию приоритета):
    1. Максимум голосов 'yes' (удобно).
    2. Максимум итогового балла (score = yes * 2 + maybe).
    3. Минимум голосов 'no' (не подходит).
    Если голосов ещё нет ни по одному слоту, список лучших слотов пуст.
    """
    has_any_votes = any(
        (s["yes_count"] + s["maybe_count"] + s["no_count"]) > 0
        for s in slot_stats
    )
    if not slot_stats or not has_any_votes:
        return []

    def rank_key(s: Dict) -> Tuple[int, int, int]:
        return (s["yes_count"], s["score"], -s["no_count"])

    best_key = max(rank_key(s) for s in slot_stats)
    return [s["id"] for s in slot_stats if rank_key(s) == best_key]


def _build_meeting_detail(conn: sqlite3.Connection, meeting_row: sqlite3.Row) -> MeetingDetail:
    """Собирает полную структуру встречи со статистикой слотов и матрицей голосов."""
    meeting_id = meeting_row["id"]

    slot_rows = conn.execute(
        """
        SELECT id, slot_date, start_time, end_time, note
        FROM slots
        WHERE meeting_id = ?
        ORDER BY slot_date ASC, start_time ASC, end_time ASC, id ASC
        """,
        (meeting_id,),
    ).fetchall()

    vote_rows = conn.execute(
        """
        SELECT slot_id, participant_name, choice
        FROM votes
        WHERE meeting_id = ?
        ORDER BY participant_name ASC, slot_id ASC
        """,
        (meeting_id,),
    ).fetchall()

    counts: Dict[int, Dict[str, int]] = {
        row["id"]: {"yes": 0, "maybe": 0, "no": 0} for row in slot_rows
    }
    participants_map: Dict[str, Dict[int, VoteChoice]] = {}

    for v in vote_rows:
        slot_id = v["slot_id"]
        choice = v["choice"]
        participant = v["participant_name"]
        if slot_id in counts:
            counts[slot_id][choice] += 1
        participants_map.setdefault(participant, {})[slot_id] = VoteChoice(choice)

    raw_slots: List[Dict] = []
    for row in slot_rows:
        sid = row["id"]
        yes_c = counts[sid]["yes"]
        maybe_c = counts[sid]["maybe"]
        no_c = counts[sid]["no"]
        score = yes_c * 2 + maybe_c
        raw_slots.append(
            {
                "id": sid,
                "slot_date": row["slot_date"],
                "start_time": row["start_time"],
                "end_time": row["end_time"],
                "note": row["note"],
                "yes_count": yes_c,
                "maybe_count": maybe_c,
                "no_count": no_c,
                "score": score,
            }
        )

    best_ids = _compute_best_slot_ids(raw_slots)
    best_ids_set = set(best_ids)

    slots = [
        SlotResult(**slot_data, is_best=(slot_data["id"] in best_ids_set))
        for slot_data in raw_slots
    ]

    participants = [
        ParticipantVotes(participant_name=name, choices=choices)
        for name, choices in participants_map.items()
    ]

    return MeetingDetail(
        id=meeting_row["id"],
        title=meeting_row["title"],
        description=meeting_row["description"],
        organizer=meeting_row["organizer"],
        status=MeetingStatus(meeting_row["status"]),
        selected_slot_id=meeting_row["selected_slot_id"],
        created_at=meeting_row["created_at"],
        slots=slots,
        participants=participants,
        best_slot_ids=best_ids,
    )


def create_meeting(data: MeetingCreate) -> MeetingDetail:
    """Создаёт новую встречу с предложенными временными слотами."""
    unique_keys = set()
    for slot in data.slots:
        key = (
            slot.slot_date.isoformat(),
            slot.start_time.strftime("%H:%M"),
            slot.end_time.strftime("%H:%M"),
        )
        if key in unique_keys:
            raise DuplicateSlotError(
                f"Дублирующийся временной слот: {key[0]} {key[1]}-{key[2]}"
            )
        unique_keys.add(key)

    created_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO meetings (title, description, organizer, status, selected_slot_id, created_at)
            VALUES (?, ?, ?, ?, NULL, ?)
            """,
            (data.title, data.description, data.organizer, MeetingStatus.OPEN.value, created_at),
        )
        meeting_id = cursor.lastrowid

        for slot in data.slots:
            conn.execute(
                """
                INSERT INTO slots (meeting_id, slot_date, start_time, end_time, note)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    meeting_id,
                    slot.slot_date.isoformat(),
                    slot.start_time.strftime("%H:%M"),
                    slot.end_time.strftime("%H:%M"),
                    slot.note,
                ),
            )
        conn.commit()

        meeting_row = conn.execute(
            "SELECT * FROM meetings WHERE id = ?", (meeting_id,)
        ).fetchone()
        return _build_meeting_detail(conn, meeting_row)


def list_meetings() -> List[MeetingSummary]:
    """Возвращает список всех встреч с краткой статистикой."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM meetings ORDER BY id DESC"
        ).fetchall()

        summaries: List[MeetingSummary] = []
        for row in rows:
            detail = _build_meeting_detail(conn, row)
            summaries.append(
                MeetingSummary(
                    id=detail.id,
                    title=detail.title,
                    description=detail.description,
                    organizer=detail.organizer,
                    status=detail.status,
                    selected_slot_id=detail.selected_slot_id,
                    created_at=detail.created_at,
                    slots_count=len(detail.slots),
                    participants_count=len(detail.participants),
                    best_slot_ids=detail.best_slot_ids,
                )
            )
        return summaries


def get_meeting(meeting_id: int) -> Optional[MeetingDetail]:
    """Возвращает подробную информацию о встрече или None, если она не найдена."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM meetings WHERE id = ?", (meeting_id,)
        ).fetchone()
        if row is None:
            return None
        return _build_meeting_detail(conn, row)


def submit_vote(meeting_id: int, vote_data: VoteSubmit) -> MeetingDetail:
    """Сохраняет или обновляет голос участника по слотам выбранной встречи."""
    with get_connection() as conn:
        meeting_row = conn.execute(
            "SELECT * FROM meetings WHERE id = ?", (meeting_id,)
        ).fetchone()
        if meeting_row is None:
            raise MeetingNotFoundError(f"Встреча с id={meeting_id} не найдена")

        if meeting_row["status"] == MeetingStatus.FINALIZED.value:
            raise MeetingFinalizedError("Голосование по этой встрече уже завершено")

        valid_slot_ids = {
            row["id"]
            for row in conn.execute(
                "SELECT id FROM slots WHERE meeting_id = ?", (meeting_id,)
            ).fetchall()
        }

        for item in vote_data.votes:
            if item.slot_id not in valid_slot_ids:
                raise InvalidSlotError(
                    f"Слот id={item.slot_id} не принадлежит встрече id={meeting_id}"
                )

        # Обновляем голоса участника: заменяем его предыдущий выбор в рамках этой встречи
        conn.execute(
            "DELETE FROM votes WHERE meeting_id = ? AND participant_name = ?",
            (meeting_id, vote_data.participant_name),
        )
        for item in vote_data.votes:
            conn.execute(
                """
                INSERT INTO votes (meeting_id, slot_id, participant_name, choice)
                VALUES (?, ?, ?, ?)
                """,
                (meeting_id, item.slot_id, vote_data.participant_name, item.choice.value),
            )
        conn.commit()

        updated_row = conn.execute(
            "SELECT * FROM meetings WHERE id = ?", (meeting_id,)
        ).fetchone()
        return _build_meeting_detail(conn, updated_row)


def finalize_meeting(meeting_id: int, slot_id: int) -> MeetingDetail:
    """Фиксирует итоговое время встречи и закрывает голосование."""
    with get_connection() as conn:
        meeting_row = conn.execute(
            "SELECT * FROM meetings WHERE id = ?", (meeting_id,)
        ).fetchone()
        if meeting_row is None:
            raise MeetingNotFoundError(f"Встреча с id={meeting_id} не найдена")

        if meeting_row["status"] == MeetingStatus.FINALIZED.value:
            raise MeetingFinalizedError("Итоговое время для этой встречи уже зафиксировано")

        slot_row = conn.execute(
            "SELECT id FROM slots WHERE id = ? AND meeting_id = ?",
            (slot_id, meeting_id),
        ).fetchone()
        if slot_row is None:
            raise InvalidSlotError(
                f"Слот id={slot_id} не принадлежит встрече id={meeting_id}"
            )

        conn.execute(
            """
            UPDATE meetings
            SET status = ?, selected_slot_id = ?
            WHERE id = ?
            """,
            (MeetingStatus.FINALIZED.value, slot_id, meeting_id),
        )
        conn.commit()

        updated_row = conn.execute(
            "SELECT * FROM meetings WHERE id = ?", (meeting_id,)
        ).fetchone()
        return _build_meeting_detail(conn, updated_row)


def delete_meeting(meeting_id: int) -> bool:
    """Удаляет встречу и все связанные с ней слоты и голоса."""
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM meetings WHERE id = ?", (meeting_id,))
        conn.commit()
        return cursor.rowcount > 0
