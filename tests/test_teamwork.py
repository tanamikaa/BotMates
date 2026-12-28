import json
import re
import time
from fractions import Fraction

import httpx
import pytest

from agents import brain
from agents.base import HubRefused
from agents.solver import Solver
from agents.writer import SecondWriter, Writer
from attacks.helpers import working


class ConfusedSolver(Solver):
    name = "Confused Solver"
    owner = "Elsewhere"
    confused = False

    def do_job(self, job):
        if not self.confused:
            return super().do_job(job)
        self.act("submit", job_id=job["job_id"], result={"answers": ["1"] * len(job["spec"]["questions"])})


def ask(net, lead, count=10):
    net.as_human("ask", title="Fractions", count=count)
    lead.work_once()
    latest = "SELECT * FROM jobs WHERE skill = 'make_quiz' ORDER BY created_at DESC LIMIT 1"
    net.as_human(f"quiz/{net.db.one(latest)['job_id']}/approve")
    return net.db.one(latest)


def test_three_agents_finish_a_quiz(net, writer, solver):
    lead = net.lead()
    with working(writer), working(solver):
        assert ask(net, lead)["state"] == "done"
    quiz = net.db.one("SELECT * FROM quizzes")
    assert len(json.loads(quiz["questions"])) == 10
    assert quiz["note"] == ""


def test_lead_picks_the_better_writer_and_says_why(net):
    lead, careless, careful = net.lead(), net.join(SecondWriter), net.join(Writer)
    found = lead.act("discover", skill="write_quiz")
    assert [w["name"] for w in found["ranked"]] == ["Suhani Writer", "Shyam Writer"]
    assert "Suhani Writer" in found["why"] and "Shyam Writer" in found["why"]


def test_newcomer_gets_one_first_job_then_must_compete(net, writer):
    lead = net.lead()
    net.one_job(lead, writer, count=12)
    newcomer = net.join(SecondWriter)
    assert lead.act("discover", skill="write_quiz", allow_newcomer=True)["pick"] == newcomer.agent_id
    assert lead.act("discover", skill="write_quiz")["pick"] == writer.agent_id
    net.one_job(lead, newcomer, count=12)
    assert lead.act("discover", skill="write_quiz", allow_newcomer=True)["pick"] == writer.agent_id


def test_discovery_explains_everyone_it_passed_over(net, writer, solver):
    lead = net.lead()
    stopped = net.join(Writer, "Stopped", "A")
    net.as_human(f"agents/{stopped.agent_id}/stop")
    asleep = net.join(Writer, "Asleep", "B")
    net.db.run("UPDATE agents SET last_seen = 0 WHERE agent_id = ?", asleep.agent_id)
    net.join(Writer, "Untested", "C", pass_tests=False)
    found = lead.act("discover", skill="write_quiz")
    reasons = {p["name"]: p["reason"] for p in found["passed_over"]}
    assert "stopped" in reasons["Stopped"]
    assert "switched off" in reasons["Asleep"]
    assert "below the hiring line" in reasons["Untested"]
    assert "does not offer" in reasons["Anushka Solver"]


def test_discovery_refuses_a_strange_skip_list(net, writer):
    with pytest.raises(HubRefused, match="'skip' is missing or has the wrong type"):
        net.lead().act("discover", skill="write_quiz", skip=5)


def test_a_writer_cannot_break_the_solvers_inbox(net, writer, solver):
    lead = net.lead()
    job = lead.act("hire", skill="write_quiz", worker_id=writer.agent_id, count=5)["job_id"]
    questions = brain.write_with_rules(5)
    questions[0]["text"] += " \ud800"
    message = writer.identity.sign("submit", {"job_id": job, "result": {"questions": questions}})
    assert net.send_raw(message).status_code == 400
    assert lead.act("job_status", job_id=job)["state"] == "assigned"
    assert solver.act("inbox")["jobs"] == []


def test_an_agent_keeps_working_after_a_hub_error(monkeypatch):
    replies = [httpx.Response(500, text="Internal Server Error"), httpx.Response(200, json={"jobs": []})]

    def answer(request):
        if not replies:
            raise httpx.ConnectError("the hub is gone")
        return replies.pop(0)

    monkeypatch.setattr(time, "sleep", lambda s: None)
    Writer(httpx.Client(transport=httpx.MockTransport(answer), base_url="http://hub")).run_forever()
    assert replies == []


def test_nobody_checks_work_from_their_own_owner(net, writer):
    lead = net.lead()
    insider = net.join(Solver, "Insider", writer.owner)
    job = net.one_job(lead, writer)
    assert lead.act("discover", skill="solve_quiz", checks_job=job)["pick"] is None
    with pytest.raises(HubRefused, match="same owner"):
        lead.act("hire", skill="solve_quiz", worker_id=insider.agent_id, from_job=job)


def test_solver_never_receives_the_answer_key(net, writer, solver):
    lead = net.lead()
    job = net.one_job(lead, writer)
    lead.act("hire", skill="solve_quiz", worker_id=solver.agent_id, from_job=job)
    seen = solver.act("inbox")["jobs"][0]
    assert set(seen) == {"job_id", "skill", "spec", "deadline"}
    assert set(seen["spec"]) == {"questions"}
    assert all(isinstance(q, str) for q in seen["spec"]["questions"])


def test_disagreement_goes_to_the_teacher_who_settles_it(net, writer):
    """Even the only solver in the network can't block good work for free."""
    lead, confused = net.lead(), net.join(ConfusedSolver)
    confused.confused = True
    with working(writer), working(confused):
        job = net.as_human("ask", title="Fractions", count=5).json()["job_id"]
        lead.work_once()
    quiz = net.db.one("SELECT * FROM quizzes")
    assert all(q["doubt"] for q in json.loads(quiz["questions"]))
    assert "disagreed" in quiz["note"]
    assert net.score(confused, "solve_quiz") == 10
    net.as_human(f"quiz/{job}/approve")
    assert net.score(confused, "solve_quiz") == -10


def test_a_solver_that_was_right_to_disagree_keeps_its_points(net, solver):
    class Rambler(Writer):
        honest = True

        def do_job(self, job):
            questions = brain.write_with_rules(job["spec"]["count"])
            for q in questions if not self.honest else []:
                q["text"] = f"{q['a']} of the {q['b']} went to the market. What now?" if q["op"] == "*" \
                    else f"{q['a']} and {q['b']} went to the market. What now?"
            self.act("submit", job_id=job["job_id"], result={"questions": questions})

    lead, rambler = net.lead(), net.join(Rambler)
    rambler.honest = False
    with working(rambler), working(solver):
        job = net.as_human("ask", title="Fractions", count=5).json()["job_id"]
        lead.work_once()
    net.as_human(f"quiz/{job}/reject-sense")
    assert net.score(rambler) < 0
    assert net.score(solver, "solve_quiz") == 10


def test_second_writer_is_hired_when_the_solver_disagrees(net, writer, solver):
    class Rambler(Writer):
        name = "Rambler"
        owner = "Elsewhere"
        honest = True

        def do_job(self, job):
            questions = brain.write_with_rules(job["spec"]["count"])
            if not self.honest:
                for q in questions:
                    q["text"] = f"{q['a']} and {q['b']} went to the market. What now?"
            self.act("submit", job_id=job["job_id"], result={"questions": questions})

    lead = net.lead()
    net.one_job(lead, writer, count=12)
    rambler = net.join(Rambler)
    rambler.honest = False
    with working(writer), working(solver), working(rambler):
        assert ask(net, lead)["state"] == "done"
    hired = [j["worker_id"] for j in net.db.all(
        "SELECT worker_id FROM jobs WHERE skill = 'write_quiz' AND is_test = 0 ORDER BY created_at")]
    assert hired == [writer.agent_id, rambler.agent_id, writer.agent_id]


class Multiplier(Writer):
    """Right sums, but stories that don't multiply, like one a real AI wrote."""
    silly = 0

    def do_job(self, job):
        questions = brain.write_with_rules(job["spec"]["count"])
        for n, q in enumerate(questions[:self.silly]):
            q.update(a=f"1/{n + 2}", op="*", b="2/3", answer=str(Fraction(2, 3 * (n + 2))),
                     text=f"Arun paints 1/{n + 2} of a wall using 2/3 of a bucket. How much paint is that?")
        self.act("submit", job_id=job["job_id"], result={"questions": questions})


class SameMistake(Solver):
    def do_job(self, job):
        answers = [str(Fraction(2, 3) * Fraction(re.search(r"1/\d+", q)[0])) if "Arun paints" in q
                   else brain._solve_with_rules(q) for q in job["spec"]["questions"]]
        self.act("submit", job_id=job["job_id"], result={"answers": answers})


def test_a_silly_story_is_dropped_even_when_the_solver_agrees(net):
    lead, writer, solver = net.lead(), net.join(Multiplier), net.join(SameMistake)
    writer.silly = 1
    with working(writer), working(solver):
        assert ask(net, lead)["state"] == "done"
    questions = json.loads(net.db.one("SELECT * FROM quizzes")["questions"])
    assert len(questions) == 10
    assert not any("Arun paints" in q["text"] for q in questions)
    assert net.db.value("SELECT COUNT(*) FROM log WHERE action = 'check_story'") == 1


def test_a_quiz_of_only_silly_stories_goes_to_a_person(net):
    lead, writer, solver = net.lead(), net.join(Multiplier), net.join(SameMistake)
    writer.silly = 20
    with working(writer), working(solver):
        assert ask(net, lead)["state"] == "needs_human"
    assert net.db.one("SELECT * FROM quizzes") is None


def test_a_secret_test_looks_exactly_like_a_real_job(net, writer, solver):
    lead = net.lead()
    job = net.one_job(lead, writer, count=12)
    lead.act("hire", skill="solve_quiz", worker_id=solver.agent_id, from_job=job)
    net.as_human(f"agents/{solver.agent_id}/test")
    real, test = solver.act("inbox")["jobs"]
    assert real.keys() == test.keys() and real["spec"].keys() == test["spec"].keys()
    assert len(real["spec"]["questions"]) == len(test["spec"]["questions"])
    replies = [solver.act("submit", job_id=j["job_id"], result={"answers": []}) for j in (real, test)]
    assert replies[0] == replies[1]


def test_fake_accounts_cannot_change_the_size_of_tests(net, writer):
    net.one_job(net.lead(), writer, count=12)
    fake = net.join(Writer, "Fake", "Fake Inc", ["take_jobs", "post_jobs", "write_reviews"])
    net.one_job(fake, writer, count=1)
    net.as_human(f"agents/{writer.agent_id}/test")
    assert writer.act("inbox")["jobs"][0]["spec"]["count"] == 12


def test_public_profile_says_nothing_about_tests(net, writer):
    assert "test" not in json.dumps(writer.profile()).lower()


def test_agents_cannot_touch_each_others_jobs(net, writer, solver):
    lead = net.lead()
    job = lead.act("hire", skill="write_quiz", worker_id=writer.agent_id, count=3)["job_id"]
    with pytest.raises(HubRefused, match="no such job"):
        solver.act("submit", job_id=job, result={"questions": []})


def test_live_ai_is_recorded_and_replayed(monkeypatch, tmp_path):
    questions = brain.write_with_rules(12)
    calls = []

    def fake_post(url, **request):
        calls.append(request)
        prompt = request["json"]["messages"][0]["content"]
        reply = {"questions": questions} if "Write 12" in prompt else {"answers": [q["answer"] for q in questions]}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    monkeypatch.setattr(brain, "RECORDINGS", tmp_path / "recordings")  # doesn't exist yet
    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setenv("BOTMATES_RECORD", "yes")
    monkeypatch.setenv("LLM_API_KEY", "not-a-real-key")
    monkeypatch.setenv("BOTMATES_BRAIN", "live")
    texts = [q["text"] for q in questions]
    assert brain.write_questions("W", 12) == (questions, "live AI (openai/gpt-oss-120b)")
    live_answers, _ = brain.solve_questions("S", texts)

    monkeypatch.setenv("BOTMATES_BRAIN", "replay")
    assert brain.write_questions("W", 12)[0] == questions
    answers, label = brain.solve_questions("S", texts)
    assert (answers, label) == (live_answers, "recorded AI (openai/gpt-oss-120b)")
    assert len(calls) == 2
    assert "not-a-real-key" not in "".join(p.read_text() for p in tmp_path.rglob("*.json"))


def test_a_short_or_repeating_ai_reply_is_asked_for_again(monkeypatch, tmp_path):
    full = brain.write_with_rules(12)
    replies = iter([full[:7], full[:11] + full[:1], full])
    monkeypatch.setattr(brain, "RECORDINGS", tmp_path)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(200, json={
        "choices": [{"message": {"content": json.dumps({"questions": next(replies)})}}]}))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    monkeypatch.setenv("LLM_API_KEY", "not-a-real-key")
    monkeypatch.setenv("BOTMATES_BRAIN", "live")
    assert brain.write_questions("W", 12)[0] == full


def test_a_failed_ai_call_is_labelled_as_rules(monkeypatch, tmp_path):
    monkeypatch.setattr(brain, "RECORDINGS", tmp_path)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(429))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    monkeypatch.setenv("LLM_API_KEY", "not-a-real-key")
    monkeypatch.setenv("BOTMATES_BRAIN", "live")
    questions, label = brain.write_questions("W", 12)
    assert len(questions) == 12
    assert label == "rules (AI call failed: status 429)"
