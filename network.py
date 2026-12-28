"""Starts and stops a whole network (hub and four honest agents) on this computer."""
import argparse
import contextlib
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

HERE = Path(__file__).parent
TEAM = ("lead", "writer", "second_writer", "solver")
TOKEN_FILE = HERE / "data" / "human_token.txt"


class Human:
    """The person in charge. Uses the same calls as the dashboard buttons."""

    def __init__(self, url: str, token: str):
        self.url = url
        self.token = token
        self.http = httpx.Client(base_url=url, headers={"X-Human-Token": token}, timeout=30)

    def _read(self, response) -> dict:
        response.raise_for_status()
        return response.json()

    def do(self, command: str, **body) -> dict:
        return self._read(self.http.post(f"/human/{command}", json=body or None))

    def overview(self) -> dict:
        return self._read(self.http.get("/human/overview"))

    def agent(self, agent_id: str) -> dict:
        return next(a for a in self.overview()["agents"] if a["agent_id"] == agent_id)

    def score(self, agent_id: str, skill: str) -> float:
        return self.agent(agent_id)["skills"][skill]


def load_env_file():
    """Read .env without needing another package."""
    path = HERE / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            name, found, value = line.partition("=")
            if found and not line.lstrip().startswith("#"):
                os.environ.setdefault(name.strip(), value.strip())


def wait_until(ready, what: str, seconds: float = 120, process=None):
    """Repeat until ready() gives something. Stops early if the process it needs has died."""
    end = time.time() + seconds
    while time.time() < end:
        if process and process.poll() is not None:
            raise RuntimeError(f"{what}: the program stopped while starting")
        with contextlib.suppress(httpx.HTTPError):
            result = ready()
            if result:
                return result
        time.sleep(0.2)
    raise TimeoutError(f"gave up waiting for {what}")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(port: int, data: Path, extra_env: dict | None = None,
          public: bool = False) -> tuple[Human, list]:
    """Start everything, approve the Lead, and wait until the team can be hired."""
    load_env_file()
    token = os.environ.get("BOTMATES_HUMAN_TOKEN") or secrets.token_urlsafe(24)
    env = {**os.environ, **(extra_env or {}), "PYTHONIOENCODING": "utf-8"}
    env.pop("BOTMATES_HUMAN_TOKEN", None)  # only the hub gets it, never the agents
    url = f"http://127.0.0.1:{port}"

    def launch(*args, **more_env):
        return subprocess.Popen([sys.executable, "-m", *args], cwd=HERE, env={**env, **more_env})

    processes = [launch("hub", "--port", str(port), "--data", str(data),
                        *(["--public"] if public else []), BOTMATES_HUMAN_TOKEN=token)]
    human = Human(url, token)
    try:
        wait_until(human.overview, "the hub", process=processes[0])
        team = {}
        for role in TEAM:  # one by one, so ties rank the same every time
            joined = data / "keys" / f"{role}.joined"
            joined.unlink(missing_ok=True)  # with --keep there is one from last time
            processes.append(launch("agents", role, "--hub", url, "--keys", str(data / "keys")))
            team[role] = wait_until(lambda: joined.exists() and joined.read_text(), role,
                                    process=processes[-1])
        # A person has to choose the first trusted agent and let the others in. These
        # lines stand in for clicking Approve and Let in on the dashboard.
        human.do(f"agents/{team['lead']}/approve")
        for role in TEAM[1:]:
            human.do(f"agents/{team[role]}/let-in")
        wait_until(lambda: _team_is_ready(human, set(team.values())), "the entry tests", seconds=300)
    except BaseException:
        stop(processes)
        raise
    return human, processes


def _team_is_ready(human: Human, team: set[str]) -> bool:
    """Every entry test is marked. An honest agent may fail, but somebody must be hireable."""
    now = human.overview()
    if any(j["is_test"] and j["state"] == "assigned" and j["worker_id"] in team for j in now["jobs"]):
        return False
    members = [a for a in now["agents"] if a["agent_id"] in team]
    for skill in ("write_quiz", "solve_quiz"):
        if not any(a["skills"].get(skill, 0) >= now["hire_line"] for a in members):
            raise RuntimeError(f"no agent passed the entry tests for {skill}, please start again")
    return True


def stop(processes: list):
    for process in reversed(processes):
        process.terminate()
    for process in processes:
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


@contextlib.contextmanager
def for_script(description: str):
    """Give a demo or attack script a network to run in.

    Without options it starts a private one and removes it afterwards.
    With --hub it uses a network that is already running (see run.py).
    """
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--hub", help="use a running network, e.g. http://127.0.0.1:8000")
    options = parser.parse_args()
    if options.hub:
        token = os.environ.get("BOTMATES_HUMAN_TOKEN") or TOKEN_FILE.read_text().strip()
        yield Human(options.hub, token)
        return
    print("Starting a private network for this run...")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        human, processes = start(free_port(), Path(folder), {"BOTMATES_SURPRISE_RATE": "0"})
        try:
            yield human
        finally:
            stop(processes)


def ask_and_wait(human: Human, title: str, count: int) -> dict:
    """Ask for a quiz as the teacher, wait, and approve it unless the solver doubts it. A real
    teacher reads it first and clicks on the dashboard. Returns the finished job."""
    job_id = human.do("ask", title=title, count=count)["job_id"]

    def finished():
        job = next(j for j in human.overview()["jobs"] if j["job_id"] == job_id)
        return job if job["state"] != "assigned" else None
    job = wait_until(finished, "the quiz", seconds=600)
    if job["state"] == "waiting" and not any(q.get("doubt") for q in human.overview()["quiz"]["questions"]):
        human.do(f"quiz/{job_id}/approve")
        job = finished()
    return job
