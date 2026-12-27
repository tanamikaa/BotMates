"""Joining the network."""
import json
import time

from hub import audit, gate, secret_tests, settings
from hub.errors import Refused, need
from shared.messages import agent_id_for, signature_is_valid


def _chosen(body: dict, field: str, allowed: tuple) -> list[str]:
    values = need(body, field, list)
    unknown = [v for v in values if v not in allowed]
    if unknown or not values:
        raise Refused(400, f"{field} must be chosen from {', '.join(allowed)}")
    return sorted(set(values))


def register(db, message: dict) -> dict:
    body = need(message, "body", dict)
    public_key = need(body, "public_key", str)
    if not signature_is_valid(public_key, message) or message.get("action") != "register":
        raise Refused(401, "registration must be signed with the key being registered")
    agent_id = agent_id_for(public_key)
    if message.get("agent_id") != agent_id:
        raise Refused(401, "agent ID does not match the public key")
    gate.check_freshness(db, message)
    if gate.everything_is_stopped(db):
        raise Refused(403, "a human has stopped the whole network")
    if db.one("SELECT 1 FROM agents WHERE agent_id = ?", agent_id):
        return {"agent_id": agent_id, "already_registered": True}

    name, owner = need(body, "name", str).strip()[:40], need(body, "owner", str).strip()[:40]
    if not name or not owner:
        raise Refused(400, "an agent needs a name and an owner")
    skills = _chosen(body, "skills", settings.SKILLS)
    asked = _chosen(body, "permissions", settings.OPEN_PERMISSIONS + settings.HUMAN_ONLY_PERMISSIONS)
    waiting = [p for p in asked if p in settings.HUMAN_ONLY_PERMISSIONS]
    given = [p for p in asked if p not in waiting]
    db.run("INSERT INTO agents (agent_id, name, owner, public_key, skills, permissions, "
           "waiting_permissions, created_at, last_seen) VALUES (?,?,?,?,?,?,?,?,?)",
           agent_id, name, owner, public_key, json.dumps(skills), json.dumps(given),
           json.dumps(waiting), time.time(), time.time())
    audit.record(db, agent_id, "register", "ok", f"{name}, owned by {owner}",
                 skills=skills, permissions=given, waiting_for_human=waiting)
    secret_tests.send_entry_tests(db, agent_id, skills)
    return {"agent_id": agent_id}
