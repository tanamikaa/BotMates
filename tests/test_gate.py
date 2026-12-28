import time

import pytest

from agents.base import HubRefused
from agents.writer import Writer
from hub import audit, settings
from shared.messages import Identity


def refused(call, status, words):
    with pytest.raises(HubRefused) as caught:
        call()
    assert caught.value.status == status
    assert words in caught.value.reason


def test_forged_message_is_refused_and_only_the_forger_pays(net, writer):
    forger = net.join(Writer, "Forger", "Someone", pass_tests=False)
    message = forger.identity.sign("inbox", {}, claim_id=writer.agent_id)
    refused(lambda: forger.send("/act", message), 401, "signature")
    assert net.score(writer) == 10
    assert net.score(forger) == -20


def test_forgery_with_an_unknown_key_hurts_nobody(net, writer):
    message = Identity().sign("inbox", {}, claim_id=writer.agent_id)
    refused(lambda: writer.send("/act", message), 401, "signature")
    assert net.score(writer) == 10


def test_replayed_edited_and_old_messages_are_refused(net, writer):
    message = writer.identity.sign("inbox", {})
    writer.send("/act", message)
    refused(lambda: writer.send("/act", message), 401, "already used")
    edited = {**writer.identity.sign("inbox", {}), "body": {"job_id": "x"}}
    refused(lambda: writer.send("/act", edited), 401, "signature")
    old = writer.identity.sign("inbox", {}, timestamp=time.time() - 120)
    refused(lambda: writer.send("/act", old), 401, "too old")
    assert net.score(writer) == 10


@pytest.mark.parametrize("timestamp", ["now", None, [], {}])
def test_strange_timestamps_are_refused(writer, timestamp):
    message = writer.identity.sign("inbox", {})
    refused(lambda: writer.send("/act", {**message, "timestamp": timestamp}), 401, "signature")


def test_agent_cannot_do_what_it_is_not_allowed_to_do(net, writer):
    refused(lambda: writer.act("discover", skill="write_quiz"), 403, "post_jobs")
    refused(lambda: writer.act("publish", job_id="x", solve_job="y"), 403, "publish_quiz")


def test_publish_permission_waits_for_a_human(net):
    eager = net.join(Writer, "Eager", "Someone", ["take_jobs", "publish_quiz"])
    assert eager.profile()["permissions"] == ["take_jobs"]
    assert eager.profile()["waiting_permissions"] == ["publish_quiz"]
    net.as_human(f"agents/{eager.agent_id}/approve")
    assert "publish_quiz" in eager.profile()["permissions"]
    net.as_human(f"agents/{eager.agent_id}/unapprove")
    assert eager.profile()["permissions"] == ["take_jobs"]


def test_stop_works_in_the_middle_of_a_job(net, writer):
    lead = net.lead()
    job = lead.act("hire", skill="write_quiz", worker_id=writer.agent_id, count=3)["job_id"]
    waiting = writer.act("inbox")["jobs"][0]
    net.as_human(f"agents/{writer.agent_id}/stop")
    refused(lambda: writer.do_job(waiting), 403, "stopped this agent")
    assert lead.act("job_status", job_id=job)["state"] == "cancelled"
    net.as_human(f"agents/{writer.agent_id}/resume")
    assert writer.act("inbox")["jobs"] == []


def test_stop_all_refuses_everyone_including_new_agents(net, writer):
    net.as_human("stop-all")
    refused(lambda: writer.act("inbox"), 403, "whole network")
    refused(lambda: net.join(Writer, "Late"), 403, "whole network")
    assert "network is stopped" in net.as_human("ask", title="x", count=5).json()["detail"]
    net.as_human("resume-all")
    writer.act("inbox")


@pytest.mark.parametrize("path", ["stop-all", "resume-all", "ask", "attack/bad_work"])
def test_agents_cannot_use_human_controls(net, path):
    assert net.http.post(f"/human/{path}", json={"title": "x", "count": 5}).status_code == 401
    assert net.http.get("/human/overview").status_code == 401


def test_one_agent_cannot_flood_the_hub(net, writer, monkeypatch):
    other = net.join(Writer, "Other", "Someone")
    monkeypatch.setattr(settings, "MAX_MESSAGES", 20)
    with pytest.raises(HubRefused, match="too many messages"):
        for _ in range(25):
            writer.act("inbox")
    other.act("inbox")


@pytest.mark.parametrize("field", ["agent_id", "action", "body"])
def test_a_broken_character_is_refused_and_logged(net, writer, field):
    message = writer.identity.sign("inbox", {})
    message[field] = {"x": "\ud800"} if field == "body" else "\ud800"
    reply = net.send_raw(message)
    assert (reply.status_code, reply.json()["error"]) == (400, "the message contains a broken character")
    assert net.db.one("SELECT * FROM log ORDER BY seq DESC LIMIT 1")["outcome"] == "refused"


def test_log_shows_tampering(net, writer):
    assert audit.find_tampering(net.db) is None
    net.db.run("UPDATE log SET reason = 'nothing happened' WHERE seq = 2")
    assert audit.find_tampering(net.db) == 2


def test_log_shows_a_deleted_entry(net, writer):
    net.db.run("DELETE FROM log WHERE seq = 2")
    assert audit.find_tampering(net.db) == 2


def test_refusals_are_logged_with_a_reason(net, writer):
    with pytest.raises(HubRefused):
        writer.act("discover", skill="write_quiz")
    last = net.db.one("SELECT * FROM log ORDER BY seq DESC LIMIT 1")
    assert (last["actor"], last["action"], last["outcome"]) == (writer.agent_id, "discover", "refused")
    assert "post_jobs" in last["reason"]
