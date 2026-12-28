"""What every agent has in common: a key pair, a signed connection and a work loop."""
import os
import time

import httpx

from shared.messages import Identity


# Seconds between two looks at the inbox. A small server needs a longer pause.
PAUSE = float(os.environ.get("BOTMATES_PAUSE", 0.3))


class HubRefused(Exception):
    def __init__(self, status: int, reason: str):
        super().__init__(f"{status}: {reason}")
        self.status = status
        self.reason = reason


class Agent:
    name = "Agent"
    owner = "nobody"
    skills: list[str] = []
    permissions: list[str] = []

    def __init__(self, hub, identity: Identity | None = None):
        """hub is a web address, or an httpx client (the tests use that)."""
        self.http = httpx.Client(base_url=hub, timeout=30) if isinstance(hub, str) else hub
        self.identity = identity or Identity()

    @property
    def agent_id(self) -> str:
        return self.identity.agent_id

    def send(self, path: str, message: dict) -> dict:
        response = self.http.post(path, json=message)
        if response.status_code != 200:
            try:
                reason = response.json()["error"]
            except (ValueError, KeyError, TypeError):  # the hub itself had a problem
                reason = response.text[:200]
            raise HubRefused(response.status_code, reason)
        return response.json()

    def register(self) -> dict:
        card = {"name": self.name, "owner": self.owner, "skills": self.skills,
                "permissions": self.permissions, "public_key": self.identity.public_key}
        return self.send("/register", self.identity.sign("register", card))

    def act(self, action: str, **body) -> dict:
        return self.send("/act", self.identity.sign(action, body))

    def profile(self) -> dict:
        return self.http.get(f"/agents/{self.agent_id}").json()

    def do_job(self, job: dict):
        raise NotImplementedError

    def work_once(self) -> int:
        """Do every job in the inbox. Returns how many there were."""
        waiting = self.act("inbox")["jobs"]
        for job in waiting:
            self.do_job(job)
        return len(waiting)

    def run_forever(self, pause: float = PAUSE):
        while True:
            try:
                self.work_once()
                time.sleep(pause)
            except HubRefused as refusal:
                print(f"[{self.name}] hub refused: {refusal.reason}", flush=True)
                time.sleep(2)  # stopped by a human, the job was cancelled, or the hub had a problem
            except httpx.TransportError:
                return  # the hub is gone, so there is nothing left to do
