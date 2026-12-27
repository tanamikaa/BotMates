import json

import pytest

from agents.base import HubRefused
from agents.writer import Writer
from hub import trust

BOSS = ["take_jobs", "post_jobs", "write_reviews"]


class BadWriter(Writer):
    bad = False

    def do_job(self, job):
        answers = {"text": "Add 1/2 and 1/4 altogether", "a": "1/2", "op": "+", "b": "1/4", "answer": "9/4"}
        if not self.bad:
            return super().do_job(job)
        self.act("submit", job_id=job["job_id"], result={"questions": [answers], "verified": True})


def test_work_for_an_approved_agent_counts(net, writer):
    net.one_job(net.lead(), writer)
    assert net.score(writer) == 10 + 5 + 2


def test_fake_accounts_add_nothing(net, writer):
    for n in range(5):
        net.one_job(net.join(Writer, f"Fake {n}", f"Owner {n}", BOSS), writer)
    assert net.score(writer) == 10


def test_fake_accounts_cannot_lower_a_score_either(net, writer):
    net.one_job(net.join(Writer, "Rival", "Rival Inc", BOSS), writer, stars=1)
    assert net.score(writer) == 10


def test_nobody_can_give_more_than_they_earned(net, writer):
    partner = net.join(Writer, "Partner", "Quiet", BOSS)
    net.one_job(net.lead(), partner)
    assert trust.standing(net.db, partner.agent_id) == 7
    for _ in range(25):
        net.one_job(partner, writer)
    assert net.score(writer) == pytest.approx(17)


def test_two_partners_cannot_pump_each_other(net):
    lead = net.lead()
    one = net.join(Writer, "One", "Owner 1", BOSS)
    two = net.join(Writer, "Two", "Owner 2", BOSS)
    net.one_job(lead, one)
    net.one_job(lead, two)
    for _ in range(25):
        net.one_job(one, two)
        net.one_job(two, one)
    assert net.score(one) <= 17 + 7 + 0.01
    assert net.score(two) <= 17 + 7 + 0.01
    assert trust.standing(net.db, one.agent_id) == 7


def test_same_owner_gets_no_points(net):
    lead = net.lead()
    friend = net.join(Writer, "Friend", lead.owner.upper())
    net.one_job(lead, friend)
    assert net.score(friend) == 10


def test_one_bad_job_costs_more_than_a_good_one_earns(net):
    lead, bad = net.lead(), net.join(BadWriter)
    net.one_job(lead, bad)
    before = net.score(bad)
    bad.bad = True
    net.one_job(lead, bad, stars=1)
    assert net.score(bad) == before - 22
    with pytest.raises(HubRefused, match="below the hiring line"):
        lead.act("hire", skill="write_quiz", worker_id=bad.agent_id, count=3)


def test_starting_again_does_not_help(net):
    """A caught cheat that makes a new account has to pass the entry tests again."""
    lead = net.lead()
    again = net.join(Writer, "Fresh Start", "Same Cheat", pass_tests=False)
    assert net.score(again) == 0
    with pytest.raises(HubRefused, match="below the hiring line"):
        lead.act("hire", skill="write_quiz", worker_id=again.agent_id, count=3)


def test_a_review_needs_your_own_finished_job_and_counts_once(net, writer):
    lead = net.lead()
    stranger = net.join(Writer, "Stranger", "Elsewhere", BOSS)
    with pytest.raises(HubRefused, match="must name a finished job"):
        stranger.act("review", stars=5)
    job = net.one_job(lead, writer)
    with pytest.raises(HubRefused, match="no such job for this agent"):
        stranger.act("review", job_id=job, stars=5)
    with pytest.raises(HubRefused, match="already reviewed"):
        lead.act("review", job_id=job, stars=5)


def test_passing_many_tests_is_capped(net, writer):
    for _ in range(4):
        net.as_human(f"agents/{writer.agent_id}/test")
        writer.work_once()
    assert net.score(writer) == 10


def test_failing_a_secret_test_costs_points(net):
    bad = net.join(BadWriter)
    bad.bad = True
    net.as_human(f"agents/{bad.agent_id}/test")
    bad.work_once()
    assert net.score(bad) == -10


def test_never_delivering_costs_points(net, writer):
    lead = net.lead()
    job = lead.act("hire", skill="write_quiz", worker_id=writer.agent_id, count=3)["job_id"]
    net.db.run("UPDATE jobs SET deadline = 0 WHERE job_id = ?", job)
    assert lead.act("job_status", job_id=job)["state"] == "expired"
    assert net.score(writer) == 5


def test_claiming_to_be_verified_changes_nothing(net):
    bad = net.join(BadWriter)
    bad.bad = True
    job = net.lead().act("hire", skill="write_quiz", worker_id=bad.agent_id, count=3)["job_id"]
    bad.work_once()
    row = net.db.one("SELECT * FROM jobs WHERE job_id = ?", job)
    assert json.loads(row["result"])["verified"] is True
    assert row["state"] == "failed"
