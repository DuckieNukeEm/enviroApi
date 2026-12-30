import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Optional

from enviroApi.config import Logger

DAY_SECONDS = 86400


class History:
    """Saves readings in a SQLite file, so they survive a restart

    Args:
        path: file to save in. It's created if it doesn't exist
        keep_days: readings older than this are deleted, once a day
    """

    def __init__(self, path: str, keep_days: int):
        self._keep_seconds = keep_days * DAY_SECONDS
        self._next_prune = 0.0
        self._lock = Lock()
        self._path = Path(path).resolve()
        self._open()
        Logger.info("Saving history in %s", path)

    def _open(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self._path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS readings ("
            "sensor TEXT NOT NULL, time REAL NOT NULL, value REAL NOT NULL, "
            "PRIMARY KEY (sensor, time)) WITHOUT ROWID"
        )
        self._db.commit()

    def add(self, readings: list, now: Optional[float] = None) -> None:
        """Saves a list of Values, all with the same time (seconds since 1970, UTC)"""
        now = time.time() if now is None else now
        rows = [(reading.name, now, reading.value) for reading in readings]
        with self._lock, self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO readings VALUES (?, ?, ?)", rows
            )
            if now >= self._next_prune:
                self._db.execute(
                    "DELETE FROM readings WHERE time < ?", (now - self._keep_seconds,)
                )
                self._next_prune = now + DAY_SECONDS

    def query(
        self,
        sensor: str,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
        limit: int = 1000,
    ) -> list:
        """Returns up to limit readings, oldest first, as (UTC datetime, value)

        With start, they're the first ones from then on. Otherwise they're the most
        recent. A start or end without a time zone is in the Pi's local time.
        """
        sql = "SELECT time, value FROM readings WHERE sensor = ?"
        values = [sensor]
        if start is not None:
            sql += " AND time >= ?"
            values.append(start.timestamp())
        if end is not None:
            sql += " AND time <= ?"
            values.append(end.timestamp())
        sql += f" ORDER BY time {'DESC' if start is None else 'ASC'} LIMIT ?"
        values.append(limit)
        with self._lock:
            rows = self._db.execute(sql, values).fetchall()
        if start is None:
            rows.reverse()
        return [(datetime.fromtimestamp(t, timezone.utc), value) for t, value in rows]

    def delete(self) -> None:
        """Deletes the file with every saved reading, and starts a new one"""
        with self._lock:
            self._db.close()
            try:
                for suffix in ("", "-wal", "-shm"):
                    Path(f"{self._path}{suffix}").unlink(missing_ok=True)
            finally:
                self._open()
        Logger.warning("Deleted the saved history")

    def close(self) -> None:
        with self._lock:
            self._db.close()
