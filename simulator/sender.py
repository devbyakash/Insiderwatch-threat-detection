"""Sends events to the server the way a real computer would."""

from collections import deque

import httpx2

BATCH = 500


class ServerUnreachable(Exception):
    pass


class ServerRefused(Exception):
    pass


class Sender:
    """Keeps each computer's events in a queue until the server confirms them."""

    def __init__(self, client: httpx2.Client, keys: dict[str, str]):
        self.client, self.keys = client, keys
        self.queues: dict[str, deque] = {name: deque() for name in keys}
        self.saved = self.duplicates = 0
        self.rejected: list[dict] = []

    @property
    def waiting(self) -> int:
        return sum(len(q) for q in self.queues.values())

    def add(self, event: dict) -> None:
        self.queues[event["computer"]].append(event)

    def _post(self, computer: str, path: str, body: dict | None = None) -> dict:
        try:
            reply = self.client.post(path, json=body, headers={"Authorization": f"Bearer {self.keys[computer]}"})
        except httpx2.TransportError as error:
            raise ServerUnreachable(str(error)) from error
        if reply.status_code >= 500:
            raise ServerUnreachable(f"server error {reply.status_code}")
        if reply.status_code != 200:
            raise ServerRefused(f"{computer}: {reply.status_code} {reply.text[:200]}")
        return reply.json()

    def flush(self) -> None:
        """Send everything waiting. If it fails, the unsent events stay in the queue."""
        for computer, queue in self.queues.items():
            while queue:
                batch = [queue[i] for i in range(min(BATCH, len(queue)))]
                result = self._post(computer, "/events", {"events": batch})
                for _ in batch:
                    queue.popleft()
                self.saved += result["saved"]
                self.duplicates += result["duplicates"]
                self.rejected += [{**r, "event": batch[r["index"]]} for r in result["rejected"]]

    def heartbeat(self, computer: str) -> None:
        self._post(computer, "/heartbeat")
