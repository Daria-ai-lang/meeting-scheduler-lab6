"""Интеграционные тесты REST API и OpenAPI-документации."""

from pathlib import Path
import pytest
import yaml
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Создаёт тестовый клиент FastAPI с отдельной временной базой SQLite."""
    db_file = tmp_path / "api_test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    with TestClient(app) as test_client:
        yield test_client


def _create_sample_meeting(client: TestClient) -> dict:
    payload = {
        "title": "Планирование фестиваля",
        "description": "Выбираем удобный вечер для созвона",
        "organizer": "Максим",
        "slots": [
            {
                "slot_date": "2026-12-20",
                "start_time": "17:00",
                "end_time": "18:30",
                "note": "Онлайн",
            },
            {
                "slot_date": "2026-12-21",
                "start_time": "19:00",
                "end_time": "20:30",
                "note": "Аудитория 204",
            },
        ],
    }
    response = client.post("/api/meetings", json=payload)
    assert response.status_code == 201
    return response.json()


def test_health_and_frontend_page(client: TestClient) -> None:
    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json() == {"status": "ok"}

    index_resp = client.get("/")
    assert index_resp.status_code == 200
    assert "Выбор времени для общей встречи" in index_resp.text


def test_create_get_and_list_meetings(client: TestClient) -> None:
    created = _create_sample_meeting(client)
    meeting_id = created["id"]

    assert created["status"] == "open"
    assert len(created["slots"]) == 2

    detail_resp = client.get(f"/api/meetings/{meeting_id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["title"] == "Планирование фестиваля"

    list_resp = client.get("/api/meetings")
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) == 1
    assert items[0]["id"] == meeting_id
    assert items[0]["slots_count"] == 2


def test_validation_errors_on_create(client: TestClient) -> None:
    # Время окончания раньше начала
    bad_time = client.post(
        "/api/meetings",
        json={
            "title": "Неверный интервал",
            "organizer": "Олег",
            "slots": [
                {"slot_date": "2026-12-20", "start_time": "19:00", "end_time": "18:00"}
            ],
        },
    )
    assert bad_time.status_code == 422

    # Пустой список слотов
    no_slots = client.post(
        "/api/meetings",
        json={"title": "Без слотов", "organizer": "Олег", "slots": []},
    )
    assert no_slots.status_code == 422

    # Дублирующиеся слоты
    dup_slots = client.post(
        "/api/meetings",
        json={
            "title": "Дубликаты",
            "organizer": "Олег",
            "slots": [
                {"slot_date": "2026-12-20", "start_time": "18:00", "end_time": "19:00"},
                {"slot_date": "2026-12-20", "start_time": "18:00", "end_time": "19:00"},
            ],
        },
    )
    assert dup_slots.status_code == 400


def test_full_voting_and_finalization_flow(client: TestClient) -> None:
    meeting = _create_sample_meeting(client)
    meeting_id = meeting["id"]
    slot_1, slot_2 = meeting["slots"][0]["id"], meeting["slots"][1]["id"]

    # Первый участник голосует
    r1 = client.post(
        f"/api/meetings/{meeting_id}/votes",
        json={
            "participant_name": "Алина",
            "votes": [
                {"slot_id": slot_1, "choice": "maybe"},
                {"slot_id": slot_2, "choice": "yes"},
            ],
        },
    )
    assert r1.status_code == 200
    assert r1.json()["best_slot_ids"] == [slot_2]

    # Второй участник голосует
    r2 = client.post(
        f"/api/meetings/{meeting_id}/votes",
        json={
            "participant_name": "Сергей",
            "votes": [
                {"slot_id": slot_1, "choice": "no"},
                {"slot_id": slot_2, "choice": "yes"},
            ],
        },
    )
    assert r2.status_code == 200
    data = r2.json()
    assert len(data["participants"]) == 2
    assert data["best_slot_ids"] == [slot_2]

    # Фиксируем лучший слот
    fin = client.post(
        f"/api/meetings/{meeting_id}/finalize",
        json={"slot_id": slot_2},
    )
    assert fin.status_code == 200
    assert fin.json()["status"] == "finalized"
    assert fin.json()["selected_slot_id"] == slot_2

    # После финализации голосование запрещено (409 Conflict)
    late_vote = client.post(
        f"/api/meetings/{meeting_id}/votes",
        json={
            "participant_name": "Игорь",
            "votes": [{"slot_id": slot_1, "choice": "yes"}],
        },
    )
    assert late_vote.status_code == 409


def test_not_found_and_delete(client: TestClient) -> None:
    assert client.get("/api/meetings/999").status_code == 404
    assert client.delete("/api/meetings/999").status_code == 404

    meeting = _create_sample_meeting(client)
    meeting_id = meeting["id"]

    del_resp = client.delete(f"/api/meetings/{meeting_id}")
    assert del_resp.status_code == 204
    assert client.get(f"/api/meetings/{meeting_id}").status_code == 404


def test_openapi_spec_is_valid() -> None:
    spec_path = Path(__file__).resolve().parent.parent / "docs" / "openapi.yaml"
    assert spec_path.exists()
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    assert spec["openapi"].startswith("3.0")
    for expected_path in [
        "/health",
        "/api/meetings",
        "/api/meetings/{meeting_id}",
        "/api/meetings/{meeting_id}/votes",
        "/api/meetings/{meeting_id}/finalize",
    ]:
        assert expected_path in spec["paths"]
