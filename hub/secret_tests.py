"""Secret test tasks (our bonus feature).

A test reaches the agent through the same inbox, with the same fields, as a
real job. Only the hub's own database knows which jobs are tests.
"""
import json
import random
import secrets
import time
from pathlib import Path

from hub import audit, settings

KNOWN_QUESTIONS = json.loads(
    (Path(__file__).parent / "known_questions.json").read_text(encoding="utf-8"))


def _usual_count(db, skill: str) -> int:
    """Copy the size of the latest real job, so a test doesn't stand out.
    Only jobs from approved agents count, or a fake account could shape the tests."""
    latest = db.one("SELECT spec FROM jobs WHERE skill = ? AND is_test = 0 AND requester_id IN "
                    "(SELECT agent_id FROM agents WHERE approved = 1) "
                    "ORDER BY created_at DESC LIMIT 1", skill)
    if not latest:
        return settings.USUAL_COUNT
    spec = json.loads(latest["spec"])
    return spec["count"] if skill == "write_quiz" else len(spec["questions"])


def _pick_questions(db, count: int, worker_id: str) -> list[tuple[str, str]]:
    """Use questions from quizzes a teacher approved, if there are enough that this agent
    has never seen. Our prepared ones are public, so an agent could recognise them."""
    seen = {text for job in db.all("SELECT spec FROM jobs WHERE worker_id = ? AND skill = 'solve_quiz'", worker_id)
            for text in json.loads(job["spec"])["questions"]}
    approved = {q["text"]: q["answer"] for q in db.all("SELECT * FROM question_bank")}
    pool = {text: answer for text, answer in approved.items() if text not in seen}
    if len(pool) < count:
        pool = {**approved, **{text: answer for text, _, _, _, answer in KNOWN_QUESTIONS}}
    return random.sample(sorted(pool.items()), min(count, len(pool)))


def send_test(db, worker_id: str, skill: str, delay: float = 0):
    count = _usual_count(db, skill)
    answer_key = None
    if skill == "write_quiz":
        spec = write_spec(count)
    else:
        questions = _pick_questions(db, count, worker_id)
        spec = {"questions": [text for text, _ in questions]}
        answer_key = json.dumps([answer for _, answer in questions])
    now = time.time()
    db.run(
        "INSERT INTO jobs (job_id, skill, spec, answer_key, requester_id, worker_id, is_test, "
        "not_before, deadline, created_at) VALUES (?,?,?,?,'hub',?,1,?,?,?)",
        new_job_id(), skill, json.dumps(spec), answer_key, worker_id,
        now + delay, now + delay + settings.JOB_SECONDS, now)


def write_spec(count: int) -> dict:
    """The one format for writing jobs. Real jobs and tests both use it."""
    return {"topic": "fractions", "class": 7, "count": count}


def new_job_id() -> str:
    return "job_" + secrets.token_hex(6)


def send_entry_tests(db, agent_id: str, skills: list[str]):
    for skill in skills:
        if skill in settings.TESTED_SKILLS:
            for _ in range(settings.ENTRY_TESTS):
                send_test(db, agent_id, skill)
            audit.record(db, "hub", "secret_test", "ok",
                         f"newcomer must pass {settings.ENTRY_TESTS} tests before real work",
                         agent=agent_id, skill=skill)


def maybe_surprise(db, worker_id: str, skill: str):
    """After a real job, sometimes send a test at an unpredictable moment."""
    if random.random() < settings.SURPRISE_TEST_RATE:
        send_test(db, worker_id, skill, delay=random.uniform(3, 30))
        audit.record(db, "hub", "secret_test", "ok", "random surprise test",
                     agent=worker_id, skill=skill)
