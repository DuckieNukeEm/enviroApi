import re
import time
from datetime import datetime, timedelta, timezone

import pytest

from enviroApi import api
from enviroApi.api import app
from enviroApi.background import Repeater
from enviroApi.data import SensorData, Values
from enviroApi.data.history import DAY_SECONDS, History


def wait_for(condition, seconds=5):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.02)


def light(value):
    return [Values(value, "Lux", "light")]


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "new folder" / "history.db")


def test_survives_restart(path):
    history = History(path, 1)
    history.add(light(1.5))
    history.close()
    history = History(path, 1)
    assert [value for _, value in history.query("light")] == [1.5]
    history.close()


def test_old_readings_are_deleted_daily(path):
    history = History(path, 2)
    now = time.time()
    history.add(light(1), now - 3 * DAY_SECONDS)
    history.add(light(2), now - DAY_SECONDS)
    history.add(light(3), now)
    assert [value for _, value in history.query("light")] == [2, 3]
    history.close()


def test_query(path):
    history = History(path, 1)
    first = datetime.now(timezone.utc) - timedelta(minutes=10)
    times = [first + timedelta(minutes=i) for i in range(5)]
    for i, when in enumerate(times):
        history.add(light(i), when.timestamp())

    def query(**kwargs):
        return [value for _, value in history.query("light", **kwargs)]

    assert query() == [0, 1, 2, 3, 4]
    assert query(limit=2) == [3, 4]
    assert query(start=times[1], limit=2) == [1, 2]
    assert query(start=times[1], end=times[3]) == [1, 2, 3]
    assert query(end=times[2], limit=2) == [1, 2]
    # No time zone means local time
    assert query(start=times[3].astimezone().replace(tzinfo=None)) == [3, 4]
    assert history.query("cpu") == []
    history.close()


def test_history_endpoint(make_client, path):
    with make_client(db=path) as client:
        wait_for(lambda: app.state.history.query("temperature"))
        body = client.get("/history?sensor=temperature").json()
        assert (body["sensor"], body["unit"]) == ("temperature", "C")
        assert [r["value"] for r in body["readings"]] == [27.0]
        assert datetime.fromisoformat(
            body["readings"][0]["time"].replace("Z", "+00:00")
        ).utcoffset() == timedelta(0)
        # Only scheduled readings are saved
        client.get("/temperature")
        assert len(client.get("/history?sensor=temperature").json()["readings"]) == 1
        for query in ("", "?sensor=nope", "?sensor=light&limit=10001"):
            assert client.get(f"/history{query}").status_code == 422
        early = client.get("/history?sensor=light&start=0001-01-01T00:00:00")
        assert early.status_code in (200, 422)
    with make_client(db=path) as client:
        assert client.get("/history?sensor=pm2.5").json()["readings"]


def test_history_off_or_unusable(make_client, tmp_path):
    with make_client() as client:
        assert client.get("/history?sensor=light").status_code == 503
    with make_client(db=str(tmp_path)) as client:  # a folder, not a file
        assert client.get("/history?sensor=light").status_code == 503
        assert client.get("/light").status_code == 200


def test_delete_starts_a_new_file(path):
    history = History(path, 1)
    history.add(light(1))
    history.delete()
    assert history.query("light") == []
    history.add(light(2))
    history.close()
    history = History(path, 1)
    assert [value for _, value in history.query("light")] == [2]
    history.close()


def test_deleting_needs_the_code(make_client, path, monkeypatch):
    def saved():
        return [value for _, value in app.state.history.query("light")]

    def delete(code=None):
        return client.delete("/history", params={"confirm": code} if code else {})

    with make_client(db=path) as client:
        wait_for(saved)
        first = delete()
        assert first.status_code == 202
        old = first.json()["confirm"]
        assert first.json() == {
            "deleted": False,
            "confirm": old,
            "expires_in_seconds": 60,
        }
        assert re.fullmatch("[0-9a-f]{8}", old)
        code = delete().json()["confirm"]
        for wrong in (old, "00", "é", "confirm"):
            assert delete(wrong).status_code == 400
        assert client.delete("/history?confirm=").status_code == 400
        assert saved()

        assert delete(code.upper()).json()["deleted"] is True
        assert saved() == []
        assert delete(code).status_code == 400
        app.state.history.add(light(5))
        assert saved() == [5]

        # Too late, and then just in time
        now = time.monotonic()
        clock = [now]
        monkeypatch.setattr(api.time, "monotonic", lambda: clock[0])
        code = delete().json()["confirm"]
        clock[0] = now + 61
        assert delete(code).status_code == 400
        assert saved() == [5]
        code = delete().json()["confirm"]
        clock[0] += 59
        assert delete(code).status_code == 200
        assert saved() == []


def test_deleting_without_history(make_client):
    with make_client() as client:
        assert client.delete("/history").status_code == 503


def test_memory_is_limited():
    data = SensorData()
    for value in range(2500):
        data.add_data("light", value)
    assert len(data.history["light"]) <= 1000
    assert data.get_log("light").value == 2499


def test_repeater_continues_after_an_error():
    runs = []

    def action():
        runs.append(1)
        raise RuntimeError("broken")

    repeater = Repeater("test", 0.01, action)
    repeater.start()
    wait_for(lambda: len(runs) >= 3)
    repeater.stop()
    stopped_at = len(runs)
    time.sleep(0.3)
    assert len(runs) == stopped_at
