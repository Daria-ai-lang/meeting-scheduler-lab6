"""Pydantic-модели запросов и ответов REST API."""

from datetime import date, time
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class VoteChoice(str, Enum):
    """Варианты ответа участника по временному слоту."""

    YES = "yes"
    MAYBE = "maybe"
    NO = "no"


class MeetingStatus(str, Enum):
    """Статус опроса по выбору времени встречи."""

    OPEN = "open"
    FINALIZED = "finalized"


class SlotCreate(BaseModel):
    """Временной слот при создании новой встречи."""

    slot_date: date = Field(..., description="Дата слота в формате YYYY-MM-DD", examples=["2026-12-15"])
    start_time: time = Field(..., description="Время начала в формате HH:MM", examples=["18:00"])
    end_time: time = Field(..., description="Время окончания в формате HH:MM", examples=["19:30"])
    note: str = Field(default="", max_length=120, description="Комментарий к слоту (необязательно)")

    @field_validator("note")
    @classmethod
    def strip_note(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_time_range(self) -> "SlotCreate":
        if self.end_time <= self.start_time:
            raise ValueError("Время окончания слота должно быть позже времени начала")
        return self


class MeetingCreate(BaseModel):
    """Данные для создания нового опроса по выбору времени встречи."""

    title: str = Field(..., min_length=2, max_length=120, description="Название встречи")
    description: str = Field(default="", max_length=500, description="Описание или повестка встречи")
    organizer: str = Field(..., min_length=1, max_length=80, description="Имя организатора")
    slots: List[SlotCreate] = Field(..., min_length=1, max_length=20, description="Предложенные временные слоты")

    @field_validator("title", "description", "organizer")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("title")
    @classmethod
    def validate_title_not_blank(cls, value: str) -> str:
        if len(value) < 2:
            raise ValueError("Название встречи должно содержать минимум 2 символа")
        return value

    @field_validator("organizer")
    @classmethod
    def validate_organizer_not_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("Имя организатора не может быть пустым")
        return value


class VoteItem(BaseModel):
    """Выбор участника для одного конкретного слота."""

    slot_id: int = Field(..., gt=0, description="Идентификатор временного слота")
    choice: VoteChoice = Field(..., description="Оценка удобства слота: yes, maybe или no")


class VoteSubmit(BaseModel):
    """Отправка или обновление голоса участника."""

    participant_name: str = Field(..., min_length=1, max_length=80, description="Имя участника")
    votes: List[VoteItem] = Field(..., min_length=1, description="Список оценок по слотам")

    @field_validator("participant_name")
    @classmethod
    def validate_participant_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Имя участника не может быть пустым")
        return cleaned

    @model_validator(mode="after")
    def validate_unique_slots(self) -> "VoteSubmit":
        slot_ids = [item.slot_id for item in self.votes]
        if len(slot_ids) != len(set(slot_ids)):
            raise ValueError("Нельзя указать несколько оценок для одного и того же слота")
        return self


class FinalizeRequest(BaseModel):
    """Запрос на фиксацию итогового времени встречи."""

    slot_id: int = Field(..., gt=0, description="Идентификатор выбранного итогового слота")


class SlotResult(BaseModel):
    """Временной слот с агрегированными результатами голосования."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    slot_date: str
    start_time: str
    end_time: str
    note: str
    yes_count: int
    maybe_count: int
    no_count: int
    score: int
    is_best: bool


class ParticipantVotes(BaseModel):
    """Сводка голосов одного участника по всем слотам встречи."""

    participant_name: str
    choices: dict[int, VoteChoice]


class MeetingSummary(BaseModel):
    """Краткая карточка встречи для списка опросов."""

    id: int
    title: str
    description: str
    organizer: str
    status: MeetingStatus
    selected_slot_id: Optional[int] = None
    created_at: str
    slots_count: int
    participants_count: int
    best_slot_ids: List[int]


class MeetingDetail(BaseModel):
    """Подробная информация о встрече, слотах и голосах участников."""

    id: int
    title: str
    description: str
    organizer: str
    status: MeetingStatus
    selected_slot_id: Optional[int] = None
    created_at: str
    slots: List[SlotResult]
    participants: List[ParticipantVotes]
    best_slot_ids: List[int]


class HealthResponse(BaseModel):
    """Ответ эндпоинта проверки работоспособности сервиса."""

    status: str
