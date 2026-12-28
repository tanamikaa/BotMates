"""What people can do. These calls need the human's token, which agents don't have."""
import json
import time

from hub import audit, gate, secret_tests, settings, trust
from hub.errors import Refused


def _agent(db, agent_id: str) -> dict:
    agent = db.one("SELECT * FROM agents WHERE agent_id = ?", agent_id)
    if not agent:
        raise Refused(404, "no such agent")
    return agent


def ask_for_quiz(db, title: str, count: int) -> dict:
    if not settings.MIN_QUIZ <= count <= settings.MAX_COUNT - 2:
        raise Refused(400, f"choose {settings.MIN_QUIZ} to {settings.MAX_COUNT - 2} questions")
    if gate.everything_is_stopped(db):
        raise Refused(409, "the network is stopped, restart it first")
    leads = [a for a in db.all("SELECT * FROM agents WHERE approved = 1 AND status = 'active' "
                               "ORDER BY created_at") if "make_quiz" in json.loads(a["skills"])]
    if not leads:
        raise Refused(409, "no approved and active agent can lead a quiz")
    job_id, now = secret_tests.new_job_id(), time.time()
    spec = {"title": title[:100], "count": count}
    db.run("INSERT INTO jobs (job_id, skill, spec, requester_id, worker_id, not_before, deadline, "
           "created_at) VALUES (?, 'make_quiz', ?, 'human', ?, ?, ?, ?)",
           job_id, json.dumps(spec), leads[0]["agent_id"], now, now + 3600, now)
    audit.record(db, "human", "ask", "ok", f"{title[:100]} ({count} questions)", job=job_id)
    return {"job_id": job_id}


def stop(db, agent_id: str) -> dict:
    """Takes effect on the agent's next message, even halfway through a job."""
    agent = _agent(db, agent_id)
    db.run("UPDATE agents SET status = 'stopped' WHERE agent_id = ?", agent_id)
    cancelled = db.run("UPDATE jobs SET state = 'cancelled' WHERE state = 'assigned' "
                       "AND (worker_id = ? OR requester_id = ?)", agent_id, agent_id).rowcount
    audit.record(db, "human", "stop", "ok", f"stopped {agent['name']}",
                 agent=agent_id, jobs_cancelled=cancelled)
    return {"jobs_cancelled": cancelled}


def resume(db, agent_id: str) -> dict:
    agent = _agent(db, agent_id)
    db.run("UPDATE agents SET status = 'active' WHERE agent_id = ?", agent_id)
    audit.record(db, "human", "resume", "ok", f"resumed {agent['name']}", agent=agent_id)
    return {"ok": True}


def stop_all(db, on: bool) -> dict:
    db.run("INSERT OR REPLACE INTO switches VALUES ('stop_all', ?)", "on" if on else "off")
    if on:
        db.run("UPDATE jobs SET state = 'cancelled' WHERE state = 'assigned'")
    audit.record(db, "human", "stop_all" if on else "resume_all", "ok",
                 "stopped the whole network" if on else "restarted the network")
    return {"ok": True}


def approve(db, agent_id: str, on: bool) -> dict:
    """Make an agent a trusted starting point, or take that back."""
    agent = _agent(db, agent_id)
    allowed = json.loads(agent["permissions"])
    waiting = json.loads(agent["waiting_permissions"])
    if on:
        allowed, waiting = allowed + waiting, []
    else:
        waiting += [p for p in allowed if p in settings.HUMAN_ONLY_PERMISSIONS]
        allowed = [p for p in allowed if p not in settings.HUMAN_ONLY_PERMISSIONS]
    db.run("UPDATE agents SET approved = ?, permissions = ?, waiting_permissions = ? "
           "WHERE agent_id = ?", int(on), json.dumps(allowed), json.dumps(waiting), agent_id)
    audit.record(db, "human", "approve" if on else "unapprove", "ok",
                 f"{'approved' if on else 'removed approval from'} {agent['name']}",
                 agent=agent_id, permissions=allowed)
    return {"permissions": allowed}


def let_in(db, agent_id: str) -> dict:
    """Allow an agent to do real work. A cheat that comes back with a new key needs this again."""
    agent = _agent(db, agent_id)
    db.run("UPDATE agents SET let_in = 1 WHERE agent_id = ?", agent_id)
    audit.record(db, "human", "let_in", "ok", f"let {agent['name']} do real work", agent=agent_id)
    return {"ok": True}


def _settle(db, job: dict, reason: str):
    """Take points for something only the teacher's decision could show."""
    counted = trust.add_from_teacher(db, job, settings.WORK_FAILED, reason)
    audit.record(db, "hub", "settle", "failed", reason, job=job["job_id"],
                 worker=job["worker_id"], points=counted)


def _finish(db, job_id: str, state: str) -> tuple[dict, dict]:
    """Close a quiz that waits for the teacher. Returns it and the job that solved it."""
    quiz = db.one("SELECT quizzes.* FROM quizzes JOIN jobs USING (job_id) "
                  "WHERE job_id = ? AND state = 'waiting'", job_id)
    if not quiz:
        raise Refused(409, "no quiz with this ID is waiting for you")
    db.run("UPDATE jobs SET state = ? WHERE job_id = ?", state, job_id)
    return quiz, db.one("SELECT * FROM jobs WHERE job_id = ?", quiz["solve_job"])


def approve_quiz(db, job_id: str) -> dict:
    """Publish the quiz. Its questions are now known to be good, so they can be used in
    secret tests, and a solver that got them wrong earlier loses points."""
    quiz, solved = _finish(db, job_id, "done")
    audit.record(db, "human", "approve_quiz", "ok", f"approved {quiz['title']}", request=job_id)
    answers = {q["text"]: q["answer"] for q in json.loads(quiz["questions"])}
    for text, answer in answers.items():
        db.run("INSERT OR IGNORE INTO question_bank VALUES (?,?)", text, answer)
    for job in db.all("SELECT * FROM jobs WHERE from_job = ? AND state = 'disputed'", solved["from_job"]):
        good = json.loads(job["report"])["good"]
        marks = [i in good for i, text in enumerate(json.loads(job["spec"])["questions"]) if text in answers]
        if sum(marks) < settings.PASS_MARK * len(marks):
            _settle(db, job, f"got {marks.count(False)} of {len(marks)} approved questions wrong")
    return {"questions": len(answers)}


def reject_quiz(db, job_id: str, senseless: bool) -> dict:
    """The writer always loses points. The solver does too if the questions make no sense,
    unless it had disagreed with them. Bad words are not the solver's fault."""
    quiz, solved = _finish(db, job_id, "rejected")
    reason = "the teacher said the questions make no sense" if senseless \
        else "the teacher said the wording is not suitable"
    audit.record(db, "human", "reject_quiz", "rejected", f"rejected {quiz['title']}: {reason}", request=job_id)
    _settle(db, db.one("SELECT * FROM jobs WHERE job_id = ?", solved["from_job"]), reason)
    if senseless and solved["state"] == "passed":
        _settle(db, solved, reason)
    return {"ok": True}


def send_test(db, agent_id: str) -> dict:
    agent = _agent(db, agent_id)
    skills = [s for s in json.loads(agent["skills"]) if s in settings.TESTED_SKILLS]
    for skill in skills:
        secret_tests.send_test(db, agent_id, skill)
        audit.record(db, "human", "secret_test", "ok", f"tested {agent['name']}",
                     agent=agent_id, skill=skill)
    return {"tests": len(skills)}


def profile(db, agent: dict) -> dict:
    """The public profile. Other agents can see this too, so it says nothing about tests."""
    skills = json.loads(agent["skills"])
    clash = db.one("SELECT agent_id FROM agents WHERE LOWER(TRIM(name)) = LOWER(TRIM(?)) "
                   "AND created_at < ?", agent["name"], agent["created_at"])
    return {
        "agent_id": agent["agent_id"], "name": agent["name"], "owner": agent["owner"],
        "owner_checked": bool(agent["approved"]),
        "skills": {s: trust.score(db, agent["agent_id"], s) for s in skills},
        "permissions": json.loads(agent["permissions"]),
        "waiting_permissions": json.loads(agent["waiting_permissions"]),
        "status": agent["status"], "approved": bool(agent["approved"]),
        "let_in": bool(agent["let_in"] or agent["approved"]),
        "same_name_as": clash["agent_id"] if clash else None,
    }


def overview(db) -> dict:
    """Everything the dashboard shows."""
    agents = []
    for agent in db.all("SELECT * FROM agents ORDER BY created_at"):
        agents.append({**profile(db, agent),
                       "standing": round(trust.standing(db, agent["agent_id"]), 2),
                       "history": db.all("SELECT skill, points, kind, reason, created_at FROM points "
                                         "WHERE agent_id = ? ORDER BY id DESC LIMIT 30",
                                         agent["agent_id"])})
    quiz = db.one("SELECT quizzes.*, state FROM quizzes JOIN jobs USING (job_id) "
                  "ORDER BY quizzes.created_at DESC LIMIT 1")
    if quiz:
        quiz["questions"] = json.loads(quiz["questions"])
    # Strangers can create jobs and log entries, so they can't push out what matters.
    jobs = db.all(
        "SELECT job_id, skill, requester_id, worker_id, state, is_test, made_by, report, created_at FROM "
        "(SELECT *, ROW_NUMBER() OVER (PARTITION BY requester_id = 'human' OR requester_id IN "
        "(SELECT agent_id FROM agents WHERE approved = 1) ORDER BY created_at DESC) AS place FROM jobs) "
        "WHERE place <= 40 ORDER BY created_at DESC")
    for job in jobs:
        job["report"] = json.loads(job["report"] or "null")
    log = db.all(
        "SELECT * FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY CASE "
        "WHEN actor IN ('human', 'hub') THEN actor "
        "WHEN actor IN (SELECT agent_id FROM agents WHERE let_in = 1 OR approved = 1) THEN actor "
        "WHEN actor LIKE 'ag\\_% pretending to be %' ESCAPE '\\' THEN 'forgers' "
        "ELSE 'strangers' END ORDER BY seq DESC) AS place FROM log) "
        "WHERE place <= 60 ORDER BY seq DESC")
    for entry in log:
        entry["details"] = json.loads(entry["details"])
    return {"agents": agents, "jobs": jobs, "quiz": quiz, "log": log,
            "stopped": gate.everything_is_stopped(db), "hire_line": settings.HIRE_LINE}
