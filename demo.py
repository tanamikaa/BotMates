"""Three agents make one quiz together: python demo.py

Exits with 1 if no quiz was published, so an automatic check can rely on it.
"""
import sys

import network


def show_log(human, after: int, names: dict):
    for entry in reversed(human.overview()["log"]):
        if entry["seq"] > after:
            who = names.get(entry["actor"], entry["actor"])
            print(f"  {who:<14} {entry['action']:<12} {entry['outcome']:<8} {entry['reason']}")


if __name__ == "__main__":
    with network.for_script("Three agents make one quiz together") as human:
        before = human.overview()
        names = {a["agent_id"]: a["name"] for a in before["agents"]}
        print("\nWho is in the network")
        for agent in before["agents"]:
            skills = ", ".join(f"{s} {p:g}" for s, p in agent["skills"].items())
            print(f"  {agent['name']:<14} owner: {agent['owner']:<18} skills and scores: {skills}")
            print(f"  {'':<14} allowed to: {', '.join(agent['permissions'])}")

        print("\nThe teacher asks for 10 fractions questions. What the agents did:")
        job = network.ask_and_wait(human, "Class 7 fractions quiz", 10)
        show_log(human, before["log"][0]["seq"], names)

        print("\nWhere the work came from")
        for step in reversed(human.overview()["jobs"]):
            if step["requester_id"] == job["worker_id"] and step["made_by"]:
                print(f"  {names[step['worker_id']]:<14} {step['skill']:<12} {step['made_by']}")
                for problem in step["report"]["problems"]:
                    print(f"  {'':<14} dropped {problem}")

        if job["state"] != "done":
            sys.exit(f"\nNo quiz was published. The request is now: {job['state']}")

        quiz = human.overview()["quiz"]
        print(f"\n{quiz['title']}  {quiz['note']}")
        for number, question in enumerate(quiz["questions"], start=1):
            print(f"  {number:>2}. {question['text']}  [{question['answer']}]")
