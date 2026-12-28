"""Finds a partner for a job and explains the choice.

Order: newcomers waiting for a first real job (if the hiring agent allows it),
then the highest score, then the best pass rate, then the longest membership.
"""
import json
import time

from hub import audit, settings, trust
from hub.errors import need


def _track_record(db, agent_id: str, skill: str) -> tuple[int, int]:
    """Jobs finished and passed for human-approved agents. Other jobs don't count."""
    row = db.one(
        "SELECT COUNT(*) AS done, COALESCE(SUM(state = 'passed'), 0) AS passed FROM jobs "
        "WHERE worker_id = ? AND skill = ? AND is_test = 0 "
        "AND state IN ('passed', 'failed', 'disputed', 'expired') "
        "AND requester_id IN (SELECT agent_id FROM agents WHERE approved = 1)", agent_id, skill)
    return row["done"], row["passed"]


def owner_of_worker(db, job_id) -> str | None:
    """Who owns the agent that did this job. Used so nobody checks their own work."""
    row = db.one("SELECT owner FROM agents JOIN jobs ON worker_id = agent_id "
                 "WHERE job_id = ?", str(job_id))
    return row["owner"] if row else None


def why_not(db, hirer: dict, worker: dict, skill: str, avoid_owner: str | None = None) -> str | None:
    """The reason this agent can't be hired, or None if it can."""
    if skill not in json.loads(worker["skills"]):
        return "does not offer this skill"
    if worker["status"] == "stopped":
        return "stopped by a human"
    if time.time() - worker["last_seen"] > settings.ONLINE_SECONDS:
        return "is switched off"
    if "take_jobs" not in json.loads(worker["permissions"]):
        return "is not allowed to take jobs"
    if avoid_owner and worker["owner"].lower() == avoid_owner.lower():
        return "has the same owner as the agent whose work it would check"
    if hirer["approved"] and not (worker["let_in"] or worker["approved"]):
        return "is waiting for a person to let it in"
    points = trust.score(db, worker["agent_id"], skill)
    if points < settings.HIRE_LINE:
        return f"score {points:g} is below the hiring line of {settings.HIRE_LINE}"
    return None


def _explain(ranked: list[dict]) -> str:
    first = ranked[0]
    if first["first_job_due"]:
        text = f"{first['name']} (score {first['score']:g}) passed the entry tests and is due a first real job"
    else:
        text = (f"{first['name']} has the best record: score {first['score']:g}, "
                f"{first['passed']} of {first['done']} jobs passed")
    if len(ranked) == 1:
        return text + ". Nobody else could be hired."
    second = ranked[1]
    return text + f". Next was {second['name']} with score {second['score']:g}."


def discover(db, agent: dict, body: dict) -> dict:
    skill = need(body, "skill", str)
    skip = need(body, "skip", list) if body.get("skip") else []
    allow_newcomer = body.get("allow_newcomer") is True
    avoid_owner = owner_of_worker(db, body.get("checks_job"))

    ranked, passed_over = [], []
    for worker in db.all("SELECT * FROM agents WHERE agent_id != ?", agent["agent_id"]):
        reason = why_not(db, agent, worker, skill, avoid_owner)
        if not reason and worker["agent_id"] in skip:
            reason = "already tried for this task"
        if reason:
            passed_over.append({"agent_id": worker["agent_id"], "name": worker["name"],
                                "reason": reason})
            continue
        done, passed = _track_record(db, worker["agent_id"], skill)
        ranked.append({
            "agent_id": worker["agent_id"], "name": worker["name"], "owner": worker["owner"],
            "score": trust.score(db, worker["agent_id"], skill),
            "done": done, "passed": passed,
            "first_job_due": allow_newcomer and done == 0,
            "since": worker["created_at"],
        })
    ranked.sort(key=lambda w: (not w["first_job_due"], -w["score"],
                               -(w["passed"] / w["done"] if w["done"] else 0), w["since"]))
    why = _explain(ranked) if ranked else f"nobody can be hired for {skill}"
    audit.record(db, agent["agent_id"], "discover", "ok" if ranked else "nobody", why,
                 skill=skill, ranked=[{"name": w["name"], "score": w["score"]} for w in ranked],
                 passed_over=passed_over)
    return {"pick": ranked[0]["agent_id"] if ranked else None, "why": why,
            "ranked": ranked, "passed_over": passed_over}
