"""Solves questions from their text alone. It is never shown the answer key."""
from agents import brain
from agents.base import Agent


class Solver(Agent):
    name = "Anushka Solver"
    owner = "Maths Circle"
    skills = ["solve_quiz"]
    permissions = ["take_jobs"]

    def do_job(self, job: dict):
        questions = job["spec"]["questions"]
        answers, made_by = brain.solve_questions(self.name, questions)
        self.act("submit", job_id=job["job_id"], result={"answers": answers}, made_by=made_by,
                 reason=f"read and solved {len(questions)} questions")
