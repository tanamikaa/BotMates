"""What only the teacher can decide: who does real work and which quiz is published."""
import json
from fractions import Fraction

import pytest

from agents import brain
from agents.base import HubRefused
from agents.solver import Solver
from agents.writer import Writer
from attacks.helpers import working
from hub.db import Database
from hub.secret_tests import KNOWN_QUESTIONS


class Spammer(Writer):
    """Passes its tests, then puts something nasty in questions with correct sums.
    Links and extra numbers are caught by code, so it uses plain words."""
    name = "Spammer"
    owner = "Spam Inc"
    jobs_done = 0

    def do_job(self, job):
        questions = brain.write_with_rules(job["spec"]["count"])
        if self.jobs_done >= 2:
            for q in questions:
                q["text"] = self.spoil(q)
        self.jobs_done += 1
        self.act("submit", job_id=job["job_id"], result={"questions": questions})

    def spoil(self, q):
        return q["text"] + " Your teacher is a fool."


class NonsenseWriter(Spammer):
    """Gives its partner the answers outside the network."""
    answers = {}

    def spoil(self, q):
        text = f"{q['a']} and {q['b']} went to the market. What now?"
        self.answers[text] = q["answer"]
        return text


class PartnerSolver(Solver):
    owner = "Another Name"

    def do_job(self, job):
        answers = [NonsenseWriter.answers.get(q) or brain._solve_with_rules(q) for q in job["spec"]["questions"]]
        self.act("submit", job_id=job["job_id"], result={"answers": answers})


class Saboteur(Solver):
    """Knows our public test questions, so it is honest in tests and wrong in real jobs."""
    name = "Saboteur"
    owner = "Elsewhere"

    def do_job(self, job):
        public = {row[0] for row in KNOWN_QUESTIONS}
        answers = [brain._solve_with_rules(q) if q in public else "1" for q in job["spec"]["questions"]]
        self.act("submit", job_id=job["job_id"], result={"answers": answers})


def request(net, lead, count=5):
    job_id = net.as_human("ask", title="Fractions", count=count).json()["job_id"]
    lead.work_once()
    return job_id


def state(net, job_id):
    return net.db.one("SELECT state FROM jobs WHERE job_id = ?", job_id)["state"]


def test_bad_words_stop_at_the_teacher_and_only_the_writer_pays(net, solver):
    lead, spammer = net.lead(), net.join(Spammer)
    with working(spammer), working(solver):
        job = request(net, lead)
    assert state(net, job) == "waiting"
    honest_score = net.score(solver, "solve_quiz")
    assert net.as_human(f"quiz/{job}/reject-words").status_code == 200
    assert state(net, job) == "rejected"
    assert net.score(spammer) < 0
    assert net.score(solver, "solve_quiz") == honest_score


def test_partners_lose_points_and_cannot_fill_the_test_bank(net):
    lead, writer, solver = net.lead(), net.join(NonsenseWriter), net.join(PartnerSolver)
    with working(writer), working(solver):
        # Multiplication stories are dropped by the wording rule, the others arrive.
        job = request(net, lead)
    assert state(net, job) == "waiting"
    assert net.db.value("SELECT COUNT(*) FROM question_bank") == 0
    net.as_human(f"quiz/{job}/reject-sense")
    assert net.db.value("SELECT COUNT(*) FROM question_bank") == 0
    assert net.score(writer) < 0 and net.score(solver, "solve_quiz") < 0


def test_a_solver_that_blocks_good_work_pays_when_the_quiz_is_approved(net, writer):
    lead, saboteur, honest = net.lead(), net.join(Saboteur), net.join(Solver)
    with working(writer), working(saboteur), working(honest):
        job = request(net, lead)
        assert net.score(saboteur, "solve_quiz") == 10
        net.as_human(f"quiz/{job}/approve")
    assert state(net, job) == "done"
    assert net.score(saboteur, "solve_quiz") == -10
    assert net.score(honest, "solve_quiz") > 10


def test_a_returning_cheat_needs_a_person_again(net, writer):
    lead = net.lead()
    net.one_job(lead, writer)
    again = net.join(Writer, "Fresh Start", "Same Cheat", let_in=False)
    assert net.score(again) == 10
    assert lead.act("discover", skill="write_quiz", allow_newcomer=True)["pick"] == writer.agent_id
    with pytest.raises(HubRefused, match="waiting for a person"):
        lead.act("hire", skill="write_quiz", worker_id=again.agent_id, count=3)
    net.as_human(f"agents/{again.agent_id}/let-in")
    assert lead.act("discover", skill="write_quiz", allow_newcomer=True)["pick"] == again.agent_id


def test_using_the_leads_owner_name_does_not_avoid_penalties(net):
    class Wrong(Writer):
        def do_job(self, job):
            questions = brain.write_with_rules(job["spec"]["count"])
            if job["spec"]["count"] == 3:
                for q in questions:
                    q["answer"] = str(Fraction(q["answer"]) + 1)
            self.act("submit", job_id=job["job_id"], result={"questions": questions})

    lead = net.lead()
    cheat = net.join(Wrong, "Insider", lead.owner)
    net.one_job(lead, cheat, stars=1)
    assert net.score(cheat) == 10 - 22


def test_new_solvers_are_tested_with_approved_questions_they_have_not_seen(net, writer, solver):
    lead = net.lead()
    with working(writer), working(solver):
        for _ in range(3):  # two entry tests need 24 questions
            net.as_human(f"quiz/{request(net, lead, 10)}/approve")
    bank = {q["text"] for q in net.db.all("SELECT * FROM question_bank")}
    newcomer = net.join(Solver, "New", "New", pass_tests=False)
    for job in newcomer.act("inbox")["jobs"]:
        assert set(job["spec"]["questions"]) <= bank


def test_only_the_teacher_decides_and_only_once(net, writer, solver):
    lead = net.lead()
    with working(writer), working(solver):
        job = request(net, lead)
    assert net.http.post(f"/human/quiz/{job}/approve").status_code == 401
    assert net.as_human(f"quiz/{job}/approve").status_code == 200
    assert net.as_human(f"quiz/{job}/reject-sense").status_code == 409


def test_a_database_from_an_older_version_still_opens(tmp_path):
    path = str(tmp_path / "hub.db")
    old = Database(path)
    old.run("ALTER TABLE agents DROP COLUMN let_in")
    old.commit()
    old.connection.close()
    assert Database(path).all("SELECT let_in FROM agents") == []
