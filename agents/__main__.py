"""Run one agent as its own process: python -m agents writer --hub http://127.0.0.1:8000"""
import argparse
from pathlib import Path

from agents.lead import Lead
from agents.solver import Solver
from agents.writer import SecondWriter, Writer
from shared.messages import Identity

TEAM = {"lead": Lead, "writer": Writer, "second_writer": SecondWriter, "solver": Solver}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=TEAM)
    parser.add_argument("--hub", default="http://127.0.0.1:8000")
    parser.add_argument("--keys", type=Path, default=Path("data/keys"))
    options = parser.parse_args()

    agent = TEAM[options.role](options.hub, Identity.load_or_create(options.keys / f"{options.role}.key"))
    agent.register()
    # Tells network.py that this very process has joined. The ID is public.
    (options.keys / f"{options.role}.joined").write_text(agent.agent_id)
    print(f"[{agent.name}] joined as {agent.agent_id}", flush=True)
    agent.run_forever()
