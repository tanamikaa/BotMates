"""Reputation.

1. A score is the sum of rows in the points table, one score per skill.
2. Points come from work the hub has checked. Reviews move a score only a little.
3. Points count only as much as the hiring agent is trusted:
     - an agent approved by a human counts fully
     - a new account counts for nothing
     - anyone else counts in proportion to its "standing", the points it earned
       directly from human-approved agents
4. An agent can never hand out more points in total than its own standing.
   So a group of fake accounts can't create trust. It can only pass on, once,
   what one of them earned with real work.
5. The teacher's decision about a finished quiz settles what code can't check.
"""
import time

from hub import settings


def score(db, agent_id: str, skill: str) -> float:
    total = db.value(
        "SELECT COALESCE(SUM(points), 0) FROM points "
        "WHERE agent_id = ? AND skill IN (?, '*')", agent_id, skill)
    return round(total, 2)


def is_approved(db, agent_id: str) -> bool:
    return bool(db.one("SELECT 1 FROM agents WHERE agent_id = ? AND approved = 1", agent_id))


def standing(db, agent_id: str) -> float:
    """Points earned directly from human-approved agents, minus every penalty."""
    total = db.value(
        "SELECT COALESCE(SUM(points), 0) FROM points WHERE agent_id = ? AND (points < 0 OR "
        "from_agent IN (SELECT agent_id FROM agents WHERE approved = 1))", agent_id)
    return max(0.0, total)


def weigh(db, giver_id: str, receiver_id: str, points: float) -> float:
    """How much of these points really counts, given who is behind them."""
    owners = db.all("SELECT owner FROM agents WHERE agent_id IN (?, ?)", giver_id, receiver_id)
    if points > 0 and len(owners) == 2 and owners[0]["owner"].lower() == owners[1]["owner"].lower():
        return 0.0
    if is_approved(db, giver_id):
        return points
    own = standing(db, giver_id)
    already_given = db.value(
        "SELECT COALESCE(SUM(ABS(points)), 0) FROM points WHERE from_agent = ?", giver_id)
    weight = min(1.0, own / settings.FULL_WEIGHT_AT)
    size = min(abs(points) * weight, max(0.0, own - already_given))
    return size if points > 0 else -size


def _save(db, agent_id, skill, points, kind, from_agent, job_id, reason) -> float:
    db.run(
        "INSERT INTO points (agent_id, skill, points, kind, from_agent, job_id, reason, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        agent_id, skill, points, kind, from_agent, job_id, reason, time.time())
    return points


def add_from_agent(db, job: dict, points: float, kind: str, reason: str) -> float:
    """Points that exist because another agent hired or reviewed this one."""
    counted = weigh(db, job["requester_id"], job["worker_id"], points)
    return _save(db, job["worker_id"], job["skill"], counted, kind,
                 job["requester_id"], job["job_id"], reason)


def add_from_test(db, job: dict, points: float, reason: str) -> float:
    """Points from a secret test. Passing is capped, failing is not."""
    if points > 0:
        so_far = db.value(
            "SELECT COALESCE(SUM(points), 0) FROM points "
            "WHERE agent_id = ? AND skill = ? AND kind = 'test' AND points > 0",
            job["worker_id"], job["skill"])
        points = min(points, max(0.0, settings.MAX_TEST_POINTS - so_far))
    return _save(db, job["worker_id"], job["skill"], points, "test", "hub", job["job_id"], reason)


def add_from_teacher(db, job: dict, points: float, reason: str) -> float:
    """Points from the person who read the finished quiz. They always count in full."""
    return _save(db, job["worker_id"], job["skill"], points, "teacher", "human", job["job_id"], reason)


def punish_forgery(db, agent_id: str, claimed_id: str):
    """Charged to whoever really signed the message, never to the agent it named."""
    _save(db, agent_id, "*", settings.FORGERY, "forgery", "hub", None,
          f"signed a message pretending to be {claimed_id}")
