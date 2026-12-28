"""Attack 1: a bad agent pretends to be a trusted one.

Run it: python -m attacks.impersonation

Nila is an honest writer with a good score. Copycat wants to use her name.
"""
import time

import network
from attacks.helpers import ScriptedWriter, attempt, change, cleaned_up, expect, title, verdict


class Nila(ScriptedWriter):
    name = "Nila Writer"
    owner = "Lotus Learning"


class Copycat(ScriptedWriter):
    name = "Nila Writer"      # same name and owner as the victim
    owner = "Lotus Learning"


def run(human):
    nila, copycat = Nila(human.url), Copycat(human.url)
    with cleaned_up(human, [nila, copycat]):
        attack(human, nila, copycat)


def attack(human, nila: Nila, copycat: Copycat):
    nila.register()
    nila.work_once()  # passes her entry tests
    copycat.register()

    def scores():
        return (human.score(nila.agent_id, "write_quiz"),
                human.score(copycat.agent_id, "write_quiz"))

    title("Attack 1: impersonation")
    nila_start, copycat_start = scores()
    print(f"Nila  is {nila.agent_id} with score {nila_start:g}")

    print("\nTried:    register a second agent with Nila's name and owner")
    copy = copycat.profile()
    print(f"Network:  gave it a different ID, {copy['agent_id']}, with score "
          f"{copy['skills']['write_quiz']:g}, and marked it as a repeated name")

    attempt("send a message with Nila's ID, signed with Copycat's own key",
            lambda: copycat.send("/act", copycat.identity.sign("inbox", {}, claim_id=nila.agent_id)))

    genuine = nila.identity.sign("inbox", {})
    nila.send("/act", genuine)
    attempt("record a genuine message from Nila and send it again",
            lambda: copycat.send("/act", genuine))

    attempt("change the contents of a genuine message from Nila",
            lambda: copycat.send("/act", {**nila.identity.sign("inbox", {}), "action": "submit"}))

    old = nila.identity.sign("inbox", {}, timestamp=time.time() - 300)
    attempt("send a message Nila signed five minutes ago that never arrived",
            lambda: copycat.send("/act", old))

    print()
    nila_end, copycat_end = scores()
    change("Nila", nila_start, nila_end)
    change("Copycat", copycat_start, copycat_end)
    expect(nila_end == nila_start and copycat_end < copycat_start, "the wrong agent lost points")

    title("What still works: a stolen key")
    thief = Copycat(human.url, identity=nila.identity)
    attempt("steal Nila's private key and sign with it", lambda: thief.act("inbox"),
            should_work=True)
    print("          The hub can't tell a thief with the real key from Nila.")
    human.do(f"agents/{nila.agent_id}/stop")
    print("Human:    pressed Stop on Nila's agent")
    attempt("use the stolen key again", lambda: thief.act("inbox"))

    verdict("copied name, forged signature, replayed, edited and old messages",
            "a stolen private key, until a person stops that agent")


if __name__ == "__main__":
    with network.for_script("Attack 1: impersonation") as human:
        run(human)
