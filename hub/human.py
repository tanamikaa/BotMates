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
    quiz = db.one("SELECT * FROM quizzes ORDER BY created_at DESC LIMIT 1")
    if quiz:
        quiz["questions"] = json.loads(quiz["questions"])
    jobs = db.all("SELECT job_id, skill, requester_id, worker_id, state, is_test, made_by, report, "
                  "created_at FROM jobs ORDER BY created_at DESC LIMIT 40")
    for job in jobs:
        job["report"] = json.loads(job["report"] or "null")
    log = db.all("SELECT * FROM log ORDER BY seq DESC LIMIT 200")
    for entry in log:
        entry["details"] = json.loads(entry["details"])
    return {"agents": agents, "jobs": jobs, "quiz": quiz, "log": log,
            "stopped": gate.everything_is_stopped(db), "hire_line": settings.HIRE_LINE}
