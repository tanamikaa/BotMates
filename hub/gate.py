"""Every agent action passes through check() before anything happens.
The rules live here, outside the agents, so no agent can talk its way past them."""
import json
import sqlite3
import time

from hub import settings
from hub.errors import Refused, need
from shared.messages import signature_is_valid

PERMISSION_NEEDED = {
    "discover": "post_jobs",
    "hire": "post_jobs",
    "job_status": "post_jobs",
    "inbox": "take_jobs",
    "submit": "take_jobs",
    "review": "write_reviews",
    "publish": "publish_quiz",
    "give_up": "publish_quiz",
}


def check_text(message: dict):
    """Refuse text that can't be sent on. JSON can carry half a character (\\ud800), and
    passing one to another agent would break that agent's inbox, not the sender's."""
    try:
        json.dumps(message, ensure_ascii=False).encode()
    except UnicodeEncodeError:
        raise Refused(400, "the message contains a broken character")


def everything_is_stopped(db) -> bool:
    return bool(db.one("SELECT 1 FROM switches WHERE name = 'stop_all' AND value = 'on'"))


def check_freshness(db, message: dict):
    """Refuse old messages and messages the hub has already seen."""
    timestamp = message.get("timestamp")
    nonce = need(message, "nonce", str)
    if not isinstance(timestamp, (int, float)):
        raise Refused(400, "'timestamp' is missing or has the wrong type")
    if not abs(time.time() - timestamp) <= settings.MESSAGE_LIFETIME:
        raise Refused(401, "message is too old (possible replay)")
    db.run("DELETE FROM nonces WHERE seen_at < ?", time.time() - 3 * settings.MESSAGE_LIFETIME)
    try:
        db.run("INSERT INTO nonces VALUES (?,?,?)", message["agent_id"], nonce[:64], time.time())
    except sqlite3.IntegrityError:
        raise Refused(401, "message was already used once (replay)")
    db.run("UPDATE agents SET last_seen = ? WHERE agent_id = ?", time.time(), message["agent_id"])
    db.commit()


def find_real_signer(db, message: dict) -> str | None:
    """If a forged message was signed by another registered agent, say which one."""
    for agent in db.all("SELECT agent_id, public_key FROM agents"):
        if signature_is_valid(agent["public_key"], message):
            return agent["agent_id"]
    return None


def check(db, message: dict) -> dict:
    """Return the agent if it may do this action, otherwise refuse."""
    claimed_id = need(message, "agent_id", str)
    action = need(message, "action", str)
    need(message, "body", dict)

    agent = db.one("SELECT * FROM agents WHERE agent_id = ?", claimed_id)
    if not agent:
        raise Refused(401, "unknown agent")
    if not signature_is_valid(agent["public_key"], message):
        raise Refused(401, "signature does not match this agent",
                      forged_by=find_real_signer(db, message))
    check_freshness(db, message)

    recent = db.value("SELECT COUNT(*) FROM nonces WHERE agent_id = ? AND seen_at > ?",
                      claimed_id, time.time() - 60)
    if recent > settings.MAX_MESSAGES:
        raise Refused(429, "too many messages, slow down")
    if everything_is_stopped(db):
        raise Refused(403, "a human has stopped the whole network")
    if agent["status"] == "stopped":
        raise Refused(403, "a human has stopped this agent")

    permission = PERMISSION_NEEDED.get(action)
    if not permission:
        raise Refused(400, "no such action")
    if permission not in json.loads(agent["permissions"]):
        raise Refused(403, f"this agent does not have the '{permission}' permission")
    return agent
