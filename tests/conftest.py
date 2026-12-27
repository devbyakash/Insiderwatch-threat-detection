import os
from itertools import count

import pytest

os.environ["INSIDERWATCH_LLM"] = "off"  # Tests must not depend on the real model
from fastapi.testclient import TestClient

from server.app import create_app
from server.database import Database

_ids = count(1)


def make_event(**changes):
    event = {
        "event_id": f"evt-{next(_ids)}",
        "computer": "PC-01",
        "user": "EMP001",
        "time": "2026-12-25T02:14:00Z",
        "type": "login",
        "details": {},
    }
    event.update(changes)
    return event


class Computer:
    """A pretend computer that sends events with its own key."""

    def __init__(self, client, key):
        self.client = client
        self.headers = {"Authorization": f"Bearer {key}"}

    def send(self, *events):
        return self.client.post("/events", json={"events": list(events)}, headers=self.headers)


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "test.db")


@pytest.fixture
def client(db):
    with TestClient(create_app(db.path)) as client:
        yield client


@pytest.fixture
def pc1(client, db):
    return Computer(client, db.add_computer("PC-01"))


@pytest.fixture
def pc2(client, db):
    return Computer(client, db.add_computer("PC-02"))
