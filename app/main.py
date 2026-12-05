"""Точка входа FastAPI-приложения для выбора времени общей встречи."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import List

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.database import init_db
from app.models import (
    FinalizeRequest,
    HealthResponse,
    MeetingCreate,
    MeetingDetail,
    MeetingSummary,
    VoteSubmit,
)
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

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Инициализация базы данных при запуске приложения."""
    init_db()
    yield


app = FastAPI(
    title="Выбор времени для общей встречи",
    description=(
        "Веб-приложение и REST API для организации совместных встреч: "
        "создание опросов с вариантами времени, голосование участников "
        "и автоматический подбор оптимального слота."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def allow_private_network(request: Request, call_next):
    """Разрешает запросы с HTTPS-сайта (GitHub Pages) к локальному серверу."""
    response = await call_next(request)
    response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def read_index() -> FileResponse:
    """Отдаёт главную HTML-страницу веб-интерфейса."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health", response_model=HealthResponse, tags=["Служебные"])
def health_check() -> HealthResponse:
    """Проверка доступности сервера."""
    return HealthResponse(status="ok")


@app.get("/api/meetings", response_model=List[MeetingSummary], tags=["Встречи"])
def api_list_meetings() -> List[MeetingSummary]:
    """Возвращает список всех созданных опросов."""
    return list_meetings()


@app.post(
    "/api/meetings",
    response_model=MeetingDetail,
    status_code=status.HTTP_201_CREATED,
    tags=["Встречи"],
)
def api_create_meeting(payload: MeetingCreate) -> MeetingDetail:
    """Создаёт новый опрос для выбора времени встречи."""
    try:
        return create_meeting(payload)
    except DuplicateSlotError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@app.get("/api/meetings/{meeting_id}", response_model=MeetingDetail, tags=["Встречи"])
def api_get_meeting(meeting_id: int) -> MeetingDetail:
    """Возвращает полную информацию о встрече, слотах и голосах."""
    meeting = get_meeting(meeting_id)
    if meeting is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Встреча с id={meeting_id} не найдена",
        )
    return meeting


@app.post(
    "/api/meetings/{meeting_id}/votes",
    response_model=MeetingDetail,
    tags=["Голосование"],
)
def api_submit_vote(meeting_id: int, payload: VoteSubmit) -> MeetingDetail:
    """Сохраняет или обновляет голос участника по слотам встречи."""
    try:
        return submit_vote(meeting_id, payload)
    except MeetingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except MeetingFinalizedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except InvalidSlotError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.post(
    "/api/meetings/{meeting_id}/finalize",
    response_model=MeetingDetail,
    tags=["Встречи"],
)
def api_finalize_meeting(meeting_id: int, payload: FinalizeRequest) -> MeetingDetail:
    """Фиксирует итоговый слот и завершает голосование."""
    try:
        return finalize_meeting(meeting_id, payload.slot_id)
    except MeetingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except MeetingFinalizedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except InvalidSlotError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.delete(
    "/api/meetings/{meeting_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Встречи"],
)
def api_delete_meeting(meeting_id: int) -> Response:
    """Удаляет встречу по идентификатору."""
    deleted = delete_meeting(meeting_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Встреча с id={meeting_id} не найдена",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)