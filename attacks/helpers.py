"""Helpers shared by the three attacks: printing results and running bad agents."""
import contextlib
import sys
import threading

from agents import brain
from agents.base import Agent, HubRefused
from agents.writer import Writer


class ScriptedWriter(Writer):
    """Uses fixed rules, never AI, so an attack behaves the same way every time."""

    def do_job(self, job: dict):
        questions = brain.write_with_rules(job["spec"]["count"])
        self.act("submit", job_id=job["job_id"], result={"questions": questions},
                 made_by="rules", reason=f"wrote {len(questions)} questions")


def title(text: str):
    print(f"\n{text}\n{'-' * len(text)}")


def attempt(what: str, action, should_work: bool = False):
    """Try something as the bad agent and print how the network answered.
    Ends the script with an error if the answer is not the one we claim."""
    print(f"\nTried:    {what}")
    try:
        action()
        worked = True
        print("Network:  accepted")
    except HubRefused as refusal:
        worked = False
        print(f"Network:  refused, {refusal.reason}")
    expect(worked == should_work, "the network gave a different answer than we claim")


def expect(true: bool, otherwise: str):
    """Exit with 1 when a defence doesn't behave as described, so a check can't miss it."""
    if not true:
        sys.exit(f"UNEXPECTED: {otherwise}")


def change(who: str, before: float, after: float):
    print(f"Score:    {who} {before:g} -> {after:g}")


def verdict(blocked: str, got_through: str):
    title("Result")
    print(f"Blocked:      {blocked}")
    print(f"Got through:  {got_through}")


def let_in(human, agent: Agent):
    """The teacher is fooled by a clean record and allows this agent to do real work."""
    human.do(f"agents/{agent.agent_id}/let-in")


@contextlib.contextmanager
def working(agent: Agent):
    """Keep an agent answering its inbox in the background."""
    done = threading.Event()

    def loop():
        while not done.is_set():
            agent.work_once()
            done.wait(0.2)
    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


@contextlib.contextmanager
def cleaned_up(human, agents: list):
    """Stop the script's own agents at the end, so a shared network isn't left
    with accounts that nobody is running."""
    try:
        yield
    finally:
        for agent in agents:
            human.do(f"agents/{agent.agent_id}/stop")
