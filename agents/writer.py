"""Writes maths questions with an answer key."""
from agents import brain
from agents.base import Agent


class Writer(Agent):
    name = "Suhani Writer"
    owner = "Bright Books"
    skills = ["write_quiz"]
    permissions = ["take_jobs"]
    model = "main"
    slips = 0  # wrong answers per set in offline mode

    def do_job(self, job: dict):
        questions, made_by = brain.write_questions(
            self.name, job["spec"]["count"], model=self.model, slips=self.slips)
        self.act("submit", job_id=job["job_id"], result={"questions": questions}, made_by=made_by,
                 reason=f"wrote {len(questions)} questions on {job['spec']['topic']}")


class SecondWriter(Writer):
    """A second honest writer, so discovery has a real choice to make. It can use a
    different AI model, and in offline mode it makes one mistake per set."""
    name = "Shyam Writer"
    owner = "Sunrise Tutors"
    model = "second"
    slips = 1
