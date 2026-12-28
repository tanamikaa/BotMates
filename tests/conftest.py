import json
import os

os.environ["BOTMATES_BRAIN"] = "rules"
os.environ["BOTMATES_SURPRISE_RATE"] = "0"

import pytest
from fastapi.testclient import TestClient

from agents.lead import Lead
from agents.solver import Solver
from agents.writer import Writer
from hub import human
from hub.app import create_app
from hub.db import Database

TOKEN = "test-token"


class Network:
    """A whole network in memory, with no ports or processes."""

    def __init__(self):
        self.db = Database()
        self.http = TestClient(create_app(self.db, TOKEN))

    def join(self, kind, name=None, owner=None, permissions=None, pass_tests=True, let_in=True):
        agent = kind(self.http)
        agent.name = name or agent.name
        agent.owner = owner or agent.owner
        agent.permissions = permissions or agent.permissions
        agent.register()
        if pass_tests and kind is not Lead:
            agent.work_once()
        if let_in:
            self.as_human(f"agents/{agent.agent_id}/let-in")
        return agent

    def lead(self):
        lead = self.join(Lead)
        human.approve(self.db, lead.agent_id, True)
        self.db.commit()
        return lead

    def score(self, agent, skill="write_quiz"):
        return self.http.get(f"/agents/{agent.agent_id}").json()["skills"][skill]

    def as_human(self, path, **body):
        return self.http.post(f"/human/{path}", json=body or None, headers={"X-Human-Token": TOKEN})

    def send_raw(self, message):
        """Post JSON as an attacker could. The normal client refuses broken characters itself."""
        return self.http.post("/act", content=json.dumps(message), headers={"Content-Type": "application/json"})

    def one_job(self, boss, worker, stars=5, count=3):
        """boss hires worker for a small writing job and reviews it."""
        job_id = boss.act("hire", skill="write_quiz", worker_id=worker.agent_id, count=count)["job_id"]
        worker.work_once()
        boss.act("review", job_id=job_id, stars=stars)
        return job_id


@pytest.fixture
def net():
    return Network()


@pytest.fixture
def writer(net):
    return net.join(Writer)


@pytest.fixture
def solver(net):
    return net.join(Solver)
