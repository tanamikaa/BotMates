"""Save real AI answers so that everything can run later without a key: python record.py

Each writer writes a few sets of questions, then the solver answers all of them plus
the hub's prepared questions. Needs LLM_API_KEY in .env. Only missing answers are
asked for, so it can be stopped and started again.
"""
import os
import time

import network
from agents import brain
from agents.solver import Solver
from agents.writer import SecondWriter, Writer
from hub import checker
from hub.secret_tests import KNOWN_QUESTIONS

SETS = 4
SET_SIZE = 12


def patiently(ask, *args, **options) -> list:
    """Repeat until a live answer arrives. Built-in rules must not end up in a recording."""
    for _ in range(6):
        answer, label = ask(*args, **options)
        if label.startswith("live"):
            return answer
        print(f"    waiting a minute: {label}", flush=True)
        time.sleep(60)
    raise SystemExit("The AI service kept refusing. Try again later.")


def solve_missing(questions: list[str]):
    """Ask only about questions that have no recorded answer yet."""
    done = {s["question"] for s in brain.load_recording(Solver.name).get("solved", [])}
    missing = [q for q in questions if q not in done]
    if missing:
        patiently(brain.solve_questions, Solver.name, missing)


def recorded_answers(questions: list[str]) -> dict:
    solved = {s["question"]: s["answer"] for s in brain.load_recording(Solver.name)["solved"]}
    return {"answers": [solved[q] for q in questions]}


if __name__ == "__main__":
    network.load_env_file()
    os.environ.update(BOTMATES_BRAIN="live", BOTMATES_RECORD="yes")

    for writer in (Writer, SecondWriter):
        while len(brain.load_recording(writer.name).get("written", [])) < SETS:
            patiently(brain.write_questions, writer.name, SET_SIZE, model=writer.model)
        for number, saved in enumerate(brain.load_recording(writer.name)["written"], start=1):
            report = checker.check_questions({"count": SET_SIZE}, saved)
            good = [saved["questions"][i] for i in report["good"]]
            texts = [q["text"] for q in good]
            solve_missing(texts)
            agreed = checker.check_answers([str(q["answer"]) for q in good], recorded_answers(texts))
            print(f"{writer.name} set {number}: code check {report['right']} of {SET_SIZE}, "
                  f"solver agrees on {agreed['right']} of {len(good)}", flush=True)
            for problem in report["problems"] + agreed["problems"]:
                print(f"    {problem}", flush=True)

    for start in range(0, len(KNOWN_QUESTIONS), SET_SIZE):
        rows = KNOWN_QUESTIONS[start:start + SET_SIZE]
        texts = [row[0] for row in rows]
        solve_missing(texts)
        report = checker.check_answers([row[4] for row in rows], recorded_answers(texts))
        print(f"Prepared questions: {report['right']} of {len(rows)} right", flush=True)
