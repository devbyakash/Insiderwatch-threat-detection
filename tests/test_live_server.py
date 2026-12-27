"""Runs the real server as a separate program, the way it's used in practice."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx2
import pytest

from conftest import make_event

PROJECT = Path(__file__).resolve().parent.parent


@pytest.fixture
def live(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "INSIDERWATCH_DB": str(tmp_path / "live.db"), "INSIDERWATCH_PORT": str(port)}
    url = f"http://127.0.0.1:{port}"
    running = []

    def start():
        process = subprocess.Popen([sys.executable, "-m", "server"], cwd=PROJECT, env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        running.append(process)
        for _ in range(100):
            try:
                httpx2.get(url + "/health")
                return process
            except httpx2.TransportError:
                time.sleep(0.1)
        pytest.fail("Server did not start")

    def manage(*args):
        return subprocess.run([sys.executable, "-m", "server.manage", *args], cwd=PROJECT, env=env,
                              capture_output=True, text=True)

    yield url, start, manage
    for process in running:
        process.kill()
        process.wait()


def test_events_survive_a_crash_and_resending_is_safe(live):
    url, start, manage = live
    key = manage("add", "PC-01").stdout.split()[-1]
    headers = {"Authorization": f"Bearer {key}"}
    first, second = make_event(user="EMP001"), make_event(user="EMP006")

    server = start()
    assert httpx2.post(url + "/events", json={"events": [first]}, headers=headers).json()["saved"] == 1
    server.kill()  # Like pulling the plug on the program
    server.wait()
    with pytest.raises(httpx2.TransportError):
        httpx2.post(url + "/events", json={"events": [second]}, headers=headers)

    start()
    reply = httpx2.post(url + "/events", json={"events": [first, second]}, headers=headers).json()
    assert reply == {"saved": 1, "duplicates": 1, "rejected": []}

    shown = manage("events").stdout
    assert "EMP001" in shown and "EMP006" in shown
    assert "2 events" in manage("list").stdout

    assert manage("revoke", "PC-01").returncode == 0
    assert httpx2.post(url + "/heartbeat", headers=headers).status_code == 401
    assert manage("add", "PC-01").returncode == 1
