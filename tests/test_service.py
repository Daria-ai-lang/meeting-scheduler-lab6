"""Модульные тесты бизнес-логики выбора оптимального времени встречи."""

from datetime import date, time
import os
import tempfile
import unittest

from app.database import init_db
from app.models import MeetingCreate, MeetingStatus, SlotCreate, VoteChoice, VoteItem, VoteSubmit
from app.service import (
    DuplicateSlotError,
    InvalidSlotError,
    MeetingFinalizedError,
    MeetingNotFoundError,
    create_meeting,
    delete_meeting,
    finalize_meeting,
    get_meeting,
    list_meetings,
    submit_vote,
)


class TestMeetingService(unittest.TestCase):
    """Проверка сценариев работы сервисного слоя с изолированной БД."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.old_db_path = os.environ.get("DATABASE_PATH")
        os.environ["DATABASE_PATH"] = os.path.join(self.tmp_dir.name, "test_service.db")
        init_db()

    def tearDown(self) -> None:
        if self.old_db_path is None:
            os.environ.pop("DATABASE_PATH", None)
        else:
            os.environ["DATABASE_PATH"] = self.old_db_path
        self.tmp_dir.cleanup()

    def _sample_meeting_payload(self) -> MeetingCreate:
        return MeetingCreate(
            title="Встреча команды",
            description="Обсуждение релиза",
            organizer="Иван",
            slots=[
                SlotCreate(slot_date=date(2026, 12, 16), start_time=time(18, 0), end_time=time(19, 0)),
                SlotCreate(slot_date=date(2026, 12, 17), start_time=time(18, 0), end_time=time(19, 0)),
                SlotCreate(slot_date=date(2026, 12, 18), start_time=time(18, 0), end_time=time(19, 0)),
            ],
        )

    def test_create_and_list_meeting(self) -> None:
        created = create_meeting(self._sample_meeting_payload())
        self.assertEqual(created.title, "Встреча команды")
        self.assertEqual(created.status, MeetingStatus.OPEN)
        self.assertEqual(len(created.slots), 3)
        self.assertEqual(created.best_slot_ids, [])

        summaries = list_meetings()
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0].slots_count, 3)
        self.assertEqual(summaries[0].participants_count, 0)

    def test_duplicate_slots_rejected(self) -> None:
        payload = MeetingCreate(
            title="Дубль слотов",
            organizer="Анна",
            slots=[
                SlotCreate(slot_date=date(2026, 12, 16), start_time=time(10, 0), end_time=time(11, 0)),
                SlotCreate(slot_date=date(2026, 12, 16), start_time=time(10, 0), end_time=time(11, 0)),
            ],
        )
        with self.assertRaises(DuplicateSlotError):
            create_meeting(payload)

    def test_voting_and_best_slot_calculation(self) -> None:
        meeting = create_meeting(self._sample_meeting_payload())
        s1, s2, s3 = [s.id for s in meeting.slots]

        submit_vote(
            meeting.id,
            VoteSubmit(
                participant_name="Анна",
                votes=[
                    VoteItem(slot_id=s1, choice=VoteChoice.YES),
                    VoteItem(slot_id=s2, choice=VoteChoice.YES),
                    VoteItem(slot_id=s3, choice=VoteChoice.NO),
                ],
            ),
        )
        updated = submit_vote(
            meeting.id,
            VoteSubmit(
                participant_name="Борис",
                votes=[
                    VoteItem(slot_id=s1, choice=VoteChoice.MAYBE),
                    VoteItem(slot_id=s2, choice=VoteChoice.YES),
                    VoteItem(slot_id=s3, choice=VoteChoice.NO),
                ],
            ),
        )

        self.assertEqual(len(updated.participants), 2)
        self.assertEqual(updated.best_slot_ids, [s2])
        slot2 = next(s for s in updated.slots if s.id == s2)
        self.assertTrue(slot2.is_best)
        self.assertEqual(slot2.yes_count, 2)
        self.assertEqual(slot2.score, 4)

    def test_tie_breaker_uses_maybe_and_less_no(self) -> None:
        meeting = create_meeting(self._sample_meeting_payload())
        s1, s2, s3 = [s.id for s in meeting.slots]

        # Оба слота s1 и s2 получают по 1 'yes', но s2 получает дополнительно 'maybe'
        submit_vote(
            meeting.id,
            VoteSubmit(
                participant_name="Ольга",
                votes=[
                    VoteItem(slot_id=s1, choice=VoteChoice.YES),
                    VoteItem(slot_id=s2, choice=VoteChoice.YES),
                    VoteItem(slot_id=s3, choice=VoteChoice.NO),
                ],
            ),
        )
        updated = submit_vote(
            meeting.id,
            VoteSubmit(
                participant_name="Павел",
                votes=[
                    VoteItem(slot_id=s1, choice=VoteChoice.NO),
                    VoteItem(slot_id=s2, choice=VoteChoice.MAYBE),
                    VoteItem(slot_id=s3, choice=VoteChoice.NO),
                ],
            ),
        )
        self.assertEqual(updated.best_slot_ids, [s2])

    def test_participant_can_update_existing_vote(self) -> None:
        meeting = create_meeting(self._sample_meeting_payload())
        s1, s2, _ = [s.id for s in meeting.slots]

        submit_vote(
            meeting.id,
            VoteSubmit(
                participant_name="Елена",
                votes=[VoteItem(slot_id=s1, choice=VoteChoice.YES)],
            ),
        )
        updated = submit_vote(
            meeting.id,
            VoteSubmit(
                participant_name="Елена",
                votes=[VoteItem(slot_id=s2, choice=VoteChoice.YES)],
            ),
        )
        self.assertEqual(len(updated.participants), 1)
        self.assertEqual(updated.best_slot_ids, [s2])

    def test_finalize_prevents_further_votes(self) -> None:
        meeting = create_meeting(self._sample_meeting_payload())
        s1 = meeting.slots[0].id

        finalized = finalize_meeting(meeting.id, s1)
        self.assertEqual(finalized.status, MeetingStatus.FINALIZED)
        self.assertEqual(finalized.selected_slot_id, s1)

        with self.assertRaises(MeetingFinalizedError):
            submit_vote(
                meeting.id,
                VoteSubmit(
                    participant_name="Поздний гость",
                    votes=[VoteItem(slot_id=s1, choice=VoteChoice.YES)],
                ),
            )

        with self.assertRaises(MeetingFinalizedError):
            finalize_meeting(meeting.id, s1)

    def test_error_handling_and_delete(self) -> None:
        meeting = create_meeting(self._sample_meeting_payload())

        with self.assertRaises(InvalidSlotError):
            submit_vote(
                meeting.id,
                VoteSubmit(
                    participant_name="Тест",
                    votes=[VoteItem(slot_id=9999, choice=VoteChoice.YES)],
                ),
            )

        with self.assertRaises(MeetingNotFoundError):
            finalize_meeting(9999, 1)

        self.assertTrue(delete_meeting(meeting.id))
        self.assertFalse(delete_meeting(meeting.id))
        self.assertIsNone(get_meeting(meeting.id))
