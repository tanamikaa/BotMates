"""The demo and attack scripts must not report success when something went wrong."""
import contextlib
import runpy
import subprocess
import sys

import pytest

import network
from attacks.helpers import attempt, expect


class StuckHuman:
    """A network where the quiz request ends up needing a person."""

    def do(self, command, **body):
        return {"job_id": "job_1"}

    def overview(self):
        job = {"job_id": "job_1", "worker_id": "ag_1", "requester_id": "human",
               "state": "needs_human", "made_by": None, "report": None}
        return {"agents": [], "jobs": [job], "log": [{"seq": 1}], "quiz": None}


def test_demo_fails_when_no_quiz_is_published(monkeypatch):
    monkeypatch.setattr(network, "for_script", lambda text: contextlib.nullcontext(StuckHuman()))
    with pytest.raises(SystemExit) as stopped:
        runpy.run_path("demo.py", run_name="__main__")
    assert "No quiz was published" in str(stopped.value.code)


def test_attack_fails_when_a_defence_stops_working():
    with pytest.raises(SystemExit):
        attempt("something the hub should refuse", lambda: None)
    with pytest.raises(SystemExit):
        expect(False, "score moved")


def test_starting_notices_a_program_that_died():
    dead = subprocess.Popen([sys.executable, "-c", "raise SystemExit(3)"])
    dead.wait()
    with pytest.raises(RuntimeError, match="stopped while starting"):
        network.wait_until(lambda: None, "the writer", process=dead)
