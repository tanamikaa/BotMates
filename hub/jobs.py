"""A job's life: hired, submitted, checked, reviewed, published."""
import json
import time

from hub import audit, checker, discovery, secret_tests, settings, trust
from hub.errors import Refused, need

MAX_RESULT_SIZE = 20_000


def _own_job(db, body: dict, column: str, agent: dict) -> dict:
    """Load a job and make sure this agent is the one who should be touching it."""
    job = db.one("SELECT * FROM jobs WHERE job_id = ?", need(body, "job_id", str))
    if not job or job[column] != agent["agent_id"]:
        raise Refused(404, "no such job for this agent")
    return job


def _why(body: dict) -> str:
    return str(body.get("reason") or "no reason given")


def close_late_jobs(db):
    late = db.all("SELECT * FROM jobs WHERE state = 'assigned' AND deadline < ? "
                  "AND skill != 'make_quiz'", time.time())
    for job in late:
        db.run("UPDATE jobs SET state = 'expired' WHERE job_id = ?", job["job_id"])
        reason = "accepted a job and never delivered"
        if job["is_test"]:
            trust.add_from_test(db, job, settings.WORK_LATE, reason)
        else:
            trust.add_from_agent(db, job, settings.WORK_LATE, "work", reason)
        audit.record(db, job["worker_id"], "job_expired", "failed", reason, job=job["job_id"])


def _spec_for(db, agent: dict, skill: str, body: dict) -> tuple[dict, list | None]:
    """The hub builds the job itself, so a solver can never be sent the answer key."""
    if skill == "write_quiz":
        count = need(body, "count", int)
        if not 1 <= count <= settings.MAX_COUNT:
            raise Refused(400, f"count must be 1 to {settings.MAX_COUNT}")
        return secret_tests.write_spec(count), None
    if skill == "solve_quiz":
        source = db.one(
            "SELECT * FROM jobs WHERE job_id = ? AND requester_id = ? "
            "AND skill = 'write_quiz' AND state = 'passed'",
            need(body, "from_job", str), agent["agent_id"])
        if not source:
            raise Refused(404, "from_job must be a passed writing job of yours")
        written = json.loads(source["result"])["questions"]
        chosen = [written[i] for i in json.loads(source["report"])["good"]]
        return {"questions": [q["text"] for q in chosen]}, [str(q["answer"]) for q in chosen]
    raise Refused(400, "agents can only be hired to write or solve")


def hire(db, agent: dict, body: dict) -> dict:
    skill = need(body, "skill", str)
    worker = db.one("SELECT * FROM agents WHERE agent_id = ?", need(body, "worker_id", str))
    if not worker or worker["agent_id"] == agent["agent_id"]:
        raise Refused(404, "no such agent to hire")
    avoid_owner = discovery.owner_of_worker(db, body.get("from_job")) if skill == "solve_quiz" else None
    problem = discovery.why_not(db, agent, worker, skill, avoid_owner)
    if problem:
        raise Refused(409, f"can't hire {worker['name']}: {problem}")
    open_jobs = db.value("SELECT COUNT(*) FROM jobs WHERE requester_id = ? AND state = 'assigned'",
                         agent["agent_id"])
    if open_jobs >= settings.MAX_OPEN_JOBS:
        raise Refused(429, "too many open jobs")

    if not agent["approved"]:
        waiting = db.value("SELECT COUNT(*) FROM jobs WHERE worker_id = ? AND state = 'assigned' "
                           "AND requester_id IN (SELECT agent_id FROM agents WHERE approved = 0)",
                           worker["agent_id"])
        if waiting >= settings.MAX_STRANGER_JOBS:
            raise Refused(429, f"{worker['name']} has enough work from agents nobody approved")

    spec, answer_key = _spec_for(db, agent, skill, body)
    job_id, now = secret_tests.new_job_id(), time.time()
    db.run(
        "INSERT INTO jobs (job_id, skill, spec, answer_key, requester_id, worker_id, "
        "not_before, deadline, created_at, from_job) VALUES (?,?,?,?,?,?,?,?,?,?)",
        job_id, skill, json.dumps(spec), json.dumps(answer_key) if answer_key else None,
        agent["agent_id"], worker["agent_id"], now, now + settings.JOB_SECONDS, now,
        body["from_job"] if skill == "solve_quiz" else None)
    audit.record(db, agent["agent_id"], "hire", "ok", _why(body),
                 job=job_id, worker=worker["agent_id"], skill=skill)
    return {"job_id": job_id}


def inbox(db, agent: dict, body: dict) -> dict:
    """Jobs waiting for this agent. It isn't told who is asking, so it can't
    tell a real job from a secret test. Work for agents that nobody approved comes last."""
    close_late_jobs(db)
    waiting = db.all("SELECT job_id, skill, spec, deadline FROM jobs WHERE worker_id = ? "
                     "AND state = 'assigned' AND not_before <= ? ORDER BY requester_id IN "
                     "(SELECT agent_id FROM agents WHERE approved = 0), not_before",
                     agent["agent_id"], time.time())
    return {"jobs": [{**job, "spec": json.loads(job["spec"])} for job in waiting]}


def submit(db, agent: dict, body: dict) -> dict:
    """Take in finished work and check it. Claims such as "verified": true are ignored."""
    close_late_jobs(db)
    job = _own_job(db, body, "worker_id", agent)
    if job["state"] != "assigned" or job["skill"] == "make_quiz":
        raise Refused(409, f"this job is not waiting for work (it is {job['state']})")
    result = need(body, "result", dict)
    if len(json.dumps(result)) > MAX_RESULT_SIZE:
        raise Refused(413, "result is too large")

    if job["skill"] == "write_quiz":
        report = checker.check_questions(json.loads(job["spec"]), result)
    else:
        report = checker.check_answers(json.loads(job["answer_key"]), result)
    state, points, reason = _verdict(job, report)

    db.run("UPDATE jobs SET state = ?, result = ?, report = ?, made_by = ? WHERE job_id = ?",
           state, json.dumps(result), json.dumps(report), str(body.get("made_by"))[:80],
           job["job_id"])
    if job["is_test"]:
        counted = trust.add_from_test(db, job, points, "secret test: " + reason)
    else:
        counted = trust.add_from_agent(db, job, points, "work", reason)
    audit.record(db, agent["agent_id"], "submit", "ok", _why(body), job=job["job_id"])
    audit.record(db, "hub", "check_work", state, reason, job=job["job_id"],
                 worker=agent["agent_id"], secret_test=bool(job["is_test"]),
                 points=round(counted, 2), problems=report["problems"][:5])
    if not job["is_test"]:
        secret_tests.maybe_surprise(db, agent["agent_id"], job["skill"])
    return {"received": True}  # the same reply for real jobs and tests


def _verdict(job: dict, report: dict) -> tuple[str, float, str]:
    counts = f"{report['right']} of {report['total']} right"
    if report["passed"]:
        full = settings.TEST_PASSED if job["is_test"] else settings.WORK_PASSED
        return "passed", full * report["share"], counts
    if job["skill"] == "solve_quiz" and not job["is_test"]:
        # The solver may be wrong, or the wording may not match the sum. Code can't
        # tell which, so nobody loses points. Secret tests catch solvers that are bad.
        return "disputed", 0, f"solver and answer key disagree, {counts}"
    return "failed", settings.TEST_FAILED if job["is_test"] else settings.WORK_FAILED, counts


def job_status(db, agent: dict, body: dict) -> dict:
    close_late_jobs(db)
    job = _own_job(db, body, "requester_id", agent)
    return {"state": job["state"], "report": json.loads(job["report"] or "null")}


def review(db, agent: dict, body: dict) -> dict:
    """A review needs a finished job, can be given once, and only by the agent that hired."""
    stars = need(body, "stars", int)
    if not 1 <= stars <= 5:
        raise Refused(400, "stars must be 1 to 5")
    if not body.get("job_id"):
        raise Refused(403, "a review must name a finished job")
    job = _own_job(db, body, "requester_id", agent)
    if job["state"] not in ("passed", "failed", "disputed", "expired"):
        raise Refused(409, "this job is not finished")
    if db.one("SELECT 1 FROM reviews WHERE job_id = ?", job["job_id"]):
        raise Refused(409, "this job was already reviewed")
    comment = str(body.get("comment") or "")[:200]
    counted = trust.add_from_agent(db, job, (stars - 3) * settings.POINTS_PER_STAR,
                                   "review", f"{stars} star review")
    db.run("INSERT INTO reviews VALUES (?,?,?,?,?,?,?)", job["job_id"], agent["agent_id"],
           job["worker_id"], stars, comment, counted, time.time())
    audit.record(db, agent["agent_id"], "review", "ok", comment or "no comment",
                 worker=job["worker_id"], job=job["job_id"], stars=stars,
                 points=round(counted, 2))
    return {"counted": round(counted, 2)}


def _drop_unclear(db, writing_job: str, agreed: list[dict]) -> list[dict]:
    """Leave out questions whose story doesn't fit the sum, even if the solver agreed.
    Nobody loses points, because this is a rule about wording and not a proof."""
    source = db.one("SELECT result, report FROM jobs WHERE job_id = ?", writing_job)
    questions = json.loads(source["result"])["questions"]
    written = {questions[i]["text"]: questions[i] for i in json.loads(source["report"])["good"]}
    clear = []
    for question in agreed:
        if checker.story_fits_product(written[question["text"]]):
            clear.append(question)
        else:
            audit.record(db, "hub", "check_story", "dropped",
                         f"the story doesn't fit the sum: {question['text']}")
    return clear


def publish(db, agent: dict, body: dict) -> dict:
    """Put the quiz in front of the teacher, who approves or rejects it (see human.py).
    The hub builds it from checked work, so the agent can't change a question on the way."""
    request = _own_job(db, body, "worker_id", agent)
    if request["skill"] != "make_quiz" or request["state"] != "assigned":
        raise Refused(409, "this is not an open quiz request")
    solved = db.one("SELECT * FROM jobs WHERE job_id = ? AND requester_id = ? "
                    "AND skill = 'solve_quiz' AND state IN ('passed', 'disputed')",
                    need(body, "solve_job", str), agent["agent_id"])
    if not solved:
        raise Refused(409, "only questions that were written, checked and solved can be published")

    texts, answers = json.loads(solved["spec"])["questions"], json.loads(solved["answer_key"])
    good = json.loads(solved["report"])["good"]
    if solved["state"] == "passed":
        agreed = [{"text": texts[i], "answer": answers[i]} for i in good]
    else:  # nobody could settle it, so the teacher sees which answers the solver doubts
        agreed = [{"text": text, "answer": answers[i], "doubt": i not in good} for i, text in enumerate(texts)]
    agreed = _drop_unclear(db, solved["from_job"], agreed)
    if not agreed:
        raise Refused(409, "no question has a story that fits its sum")
    spec = json.loads(request["spec"])
    questions = agreed[:spec["count"]]
    note = "" if len(questions) == spec["count"] else \
        f"Only {len(questions)} of {spec['count']} questions passed every check."
    if solved["state"] == "disputed":
        note = "The solver disagreed with the marked answers. Work them out yourself before you decide. " + note
    db.run("INSERT INTO quizzes VALUES (?,?,?,?,?,?)", request["job_id"], spec["title"],
           json.dumps(questions), note, time.time(), solved["job_id"])
    db.run("UPDATE jobs SET state = 'waiting' WHERE job_id = ?", request["job_id"])
    audit.record(db, agent["agent_id"], "publish", "ok", _why(body),
                 request=request["job_id"], questions=len(questions))
    return {"questions": len(questions)}


def give_up(db, agent: dict, body: dict) -> dict:
    request = _own_job(db, body, "worker_id", agent)
    if request["skill"] != "make_quiz" or request["state"] != "assigned":
        raise Refused(409, "this is not an open quiz request")
    db.run("UPDATE jobs SET state = 'needs_human' WHERE job_id = ?", request["job_id"])
    audit.record(db, agent["agent_id"], "give_up", "needs a human", _why(body),
                 request=request["job_id"])
    return {"ok": True}
