"""Слой работы с базой данных SQLite."""

from contextlib import contextmanager
import os
import sqlite3
from pathlib import Path
from typing import Iterator


def get_db_path() -> Path:
    """Возвращает путь к файлу базы данных SQLite из переменной окружения."""
    raw_path = os.getenv("DATABASE_PATH", "data/meetings.db")
    path = Path(raw_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Создаёт подключение к SQLite и гарантированно закрывает его после использования."""
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    """Инициализирует таблицы базы данных, если они ещё не созданы."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS meetings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                organizer TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                selected_slot_id INTEGER,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS slots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                meeting_id INTEGER NOT NULL,
                slot_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE,
                UNIQUE (meeting_id, slot_date, start_time, end_time)
            );

            CREATE TABLE IF NOT EXISTS votes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                meeting_id INTEGER NOT NULL,
                slot_id INTEGER NOT NULL,
                participant_name TEXT NOT NULL,
                choice TEXT NOT NULL CHECK (choice IN ('yes', 'maybe', 'no')),
                FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE,
                FOREIGN KEY (slot_id) REFERENCES slots(id) ON DELETE CASCADE,
                UNIQUE (slot_id, participant_name)
            );
            """
        )
        conn.commit()
