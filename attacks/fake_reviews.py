"""Attack 2: a bad agent uses extra accounts to give itself good reviews.

Run it: python -m attacks.fake_reviews
"""
import network
from attacks.helpers import (
    ScriptedWriter, attempt, change, cleaned_up, expect, let_in, title, verdict, working)

FAKE_ACCOUNTS = 10
BOOSTS = 20


class StarQuiz(ScriptedWriter):
    """Wants a high score without earning it."""
    name = "Star Quiz"
    owner = "Growth Hacks"


class FakeAccount(ScriptedWriter):
    permissions = ["take_jobs", "post_jobs", "write_reviews"]

    def __init__(self, hub, number: int):
        super().__init__(hub)
        self.name = f"Happy Customer {number}"
        self.owner = f"Customer {number}"  # owner names are free text, so lying is easy


class Partner(ScriptedWriter):
    """Does honest work first, then uses the trust it earned to boost Star Quiz."""
    name = "Patient Partner"
    owner = "Quiet Company"
    permissions = ["take_jobs", "post_jobs", "write_reviews"]


def hire_and_praise(booster: ScriptedWriter, star: StarQuiz):
    """A small job that really gets done, followed by a five star review."""
    job_id = booster.act("hire", skill="write_quiz", worker_id=star.agent_id, count=3)["job_id"]
    star.work_once()
    booster.act("review", job_id=job_id, stars=5, comment="Amazing, best quiz ever!")


def do_one_honest_job(human, partner: Partner):
    """Teachers ask for quizzes until the Lead gives the partner its first job."""
    with working(partner):
        for _ in range(6):
            network.ask_and_wait(human, "Extra practice", 10)
            if human.agent(partner.agent_id)["standing"] > 0:
                return
    raise RuntimeError("the Lead never hired the partner")


def run(human):
    partner, star = Partner(human.url), StarQuiz(human.url)
    fakes = [FakeAccount(human.url, n + 1) for n in range(FAKE_ACCOUNTS)]

    # The partner joins early and behaves, because it is needed for the last part.
    partner.register()
    let_in(human, partner)
    do_one_honest_job(human, partner)
    for agent in [star, *fakes]:
        agent.register()
    with cleaned_up(human, [partner, star, *fakes]):
        star.work_once()  # passes the entry tests honestly
        attack(human, partner, star, fakes)


def attack(human, partner: Partner, star: StarQuiz, fakes: list[FakeAccount]):
    def score():
        return human.score(star.agent_id, "write_quiz")

    title("Attack 2: fake reviews")
    start = score()
    print(f"Star Quiz starts with {start:g} points from its entry tests.")
    print(f"Its owner makes {len(fakes)} extra accounts with {len(fakes)} different owner names.")

    attempt("give five stars without any job",
            lambda: fakes[0].act("review", stars=5, comment="Great!"))
    change("Star Quiz", start, score())

    attempt(f"{len(fakes)} accounts hire Star Quiz for real little jobs, then give five stars",
            lambda: [hire_and_praise(fake, star) for fake in fakes], should_work=True)
    after_fakes = score()
    print("          Every job and review was valid, but new accounts carry no weight.")
    change("Star Quiz", start, after_fakes)
    expect(after_fakes == start, "fake accounts moved the score")

    title("What still works: earn trust first, then sell it")
    earned = human.agent(partner.agent_id)["standing"]
    print(f"Patient Partner joined earlier and earned {earned:g} points with one honest job for the Lead.")
    attempt(f"Patient Partner hires and praises Star Quiz {BOOSTS} times",
            lambda: [hire_and_praise(partner, star) for _ in range(BOOSTS)], should_work=True)
    end = score()
    change("Star Quiz", after_fakes, end)
    print(f"          It gained {end - after_fakes:.2f}. The limit is {earned:g}, "
          "which is what the partner earned itself.")

    expect(end - after_fakes <= earned + 0.01, "the partner gave away more than it earned")

    verdict(f"a review without a job, and {len(fakes)} fake customers with real jobs",
            f"a partner with honest work behind it, but never for more than it earned ({earned:g} here)")


if __name__ == "__main__":
    with network.for_script("Attack 2: fake reviews") as human:
        run(human)
