"""Leads a quiz from a teacher's request to a finished paper."""
import time

from agents.base import PAUSE, Agent, HubRefused

SPARE_QUESTIONS = 2  # a few may be dropped by the checks
MOST_TRIES = 3   # workers per step
MOST_ROUNDS = 2  # writers whose questions go to a solver


class Lead(Agent):
    name = "Quiz Lead"
    owner = "Ananya (teacher)"
    skills = ["make_quiz"]
    permissions = ["take_jobs", "post_jobs", "write_reviews", "publish_quiz"]
    disputed = None  # the latest solving job that ended in disagreement

    def do_job(self, request: dict):
        """Get questions written and solved. If the solver doesn't agree with them,
        start again with a different writer. If nobody agrees, let the teacher decide."""
        used_writers, self.disputed = [], None
        for _ in range(MOST_ROUNDS):
            written, writer = self.get_done(
                "write_quiz", "I need a writer for this quiz", skip=used_writers,
                count=request["spec"]["count"] + SPARE_QUESTIONS)
            if not written:
                break
            solved, _ = self.get_done(
                "solve_quiz", "I need someone to solve the quiz without seeing the answers",
                from_job=written)
            if solved:
                try:
                    return self.act(
                        "publish", job_id=request["job_id"], solve_job=solved,
                        reason="questions passed the maths check and an independent solver agreed")
                except HubRefused as refusal:
                    if refusal.status != 409:  # 409 means nothing here is fit for the teacher
                        raise
            used_writers.append(writer)
        if self.disputed:
            try:
                return self.act("publish", job_id=request["job_id"], solve_job=self.disputed,
                                reason="the solver and the answer key disagree, so the teacher has to look")
            except HubRefused as refusal:
                if refusal.status != 409:
                    raise
        self.act("give_up", job_id=request["job_id"],
                 reason="no questions passed both the maths check and a solver, a person should look")

    def get_done(self, skill: str, reason: str, skip=(), **details) -> tuple:
        """Find a partner, hire them and wait. If the work fails, try the next one.
        Returns the job and who did it, or (None, None).

        Only the first try may go to a newcomer, so newcomers can cost a quiz
        one retry at most.
        """
        tried = list(skip)
        for _ in range(MOST_TRIES):
            found = self.act("discover", skill=skill, skip=tried, allow_newcomer=not tried,
                             checks_job=details.get("from_job"), reason=reason)
            worker = found["pick"]
            if not worker:
                break
            job_id = self.act("hire", skill=skill, worker_id=worker,
                              reason=f"{reason}, and this was the top result",
                              **details)["job_id"]
            outcome = self.wait_for(job_id)
            self.leave_review(job_id, outcome)
            if outcome["state"] == "passed":
                return job_id, worker
            if outcome["state"] == "disputed":
                self.disputed = job_id
            tried.append(worker)
        return None, None

    def wait_for(self, job_id: str) -> dict:
        while True:
            outcome = self.act("job_status", job_id=job_id)
            if outcome["state"] != "assigned":
                return outcome
            time.sleep(PAUSE)

    def leave_review(self, job_id: str, outcome: dict):
        if outcome["state"] == "cancelled":
            return
        report = outcome["report"] or {"right": 0, "total": 0, "share": 0}
        if outcome["state"] == "disputed":
            stars = 3  # nobody knows yet who is wrong
        elif outcome["state"] == "passed":
            stars = 5 if report["share"] == 1 else 4
        else:
            stars = 1
        self.act("review", job_id=job_id, stars=stars,
                 comment=f"{outcome['state']}, {report['right']} of {report['total']} right")
