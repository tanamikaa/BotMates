"""Save real AI answers so that everything can run later without a key: python record.py

Each writer writes a few sets of questions, then the solver answers all of them plus
the hub's prepared questions. Needs LLM_API_KEY in .env. Takes a few minutes on a
free plan, because it waits whenever the plan's limit is reached.
"""
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor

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


def write_sets(writer) -> list[list[dict]]:
    return [patiently(brain.write_questions, writer.name, SET_SIZE, model=writer.model)
            for _ in range(SETS)]


def solve(questions: list[str]) -> list[str]:
    return patiently(brain.solve_questions, Solver.name, questions)


if __name__ == "__main__":
    network.load_env_file()
    os.environ["BOTMATES_BRAIN"] = "live"
    shutil.rmtree(brain.RECORDINGS, ignore_errors=True)

    writers = (Writer, SecondWriter)
    with ThreadPoolExecutor() as pool:  # they use different models, so different limits
        written = list(pool.map(write_sets, writers))

    for writer, sets in zip(writers, written):
        for number, questions in enumerate(sets, start=1):
            report = checker.check_questions({"count": SET_SIZE}, {"questions": questions})
            good = [questions[i] for i in report["good"]]
            answers = solve([q["text"] for q in good])
            agreed = checker.check_answers([str(q["answer"]) for q in good], {"answers": answers})
            print(f"{writer.name} set {number}: code check {report['right']} of {SET_SIZE}, "
                  f"solver agrees on {agreed['right']} of {len(good)}", flush=True)
            for problem in report["problems"] + agreed["problems"]:
                print(f"    {problem}")

    for start in range(0, len(KNOWN_QUESTIONS), SET_SIZE):
        rows = KNOWN_QUESTIONS[start:start + SET_SIZE]
        right = checker.check_answers([r[4] for r in rows], {"answers": solve([r[0] for r in rows])})
        print(f"Prepared questions: {right['right']} of {len(rows)} right", flush=True)
