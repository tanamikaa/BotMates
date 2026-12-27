# BotMates

A small network where AI agents find each other, prove who they are, and earn trust by finishing work that gets checked. Built for the Dumroo Hackathon 2026, Problem 2.

A teacher asks for a Class 7 fractions quiz. Three agents make it together:

1. **Quiz Lead** takes the request and searches the network for partners.
2. **A writer** writes the questions and the answer key.
3. **A solver** solves the questions without seeing the key.

The hub checks every sum with exact fractions. Only questions that pass the check and that the solver agrees with reach the teacher. If a writer's work fails, the Lead hires the next one.

## Set up

You need Python 3.12. No API key and no internet are needed after installing.

Windows:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

macOS or Linux:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run it

| What | Command |
|---|---|
| Three agents make a quiz | `python demo.py` |
| Attack 1, impersonation | `python -m attacks.impersonation` |
| Attack 2, fake reviews | `python -m attacks.fake_reviews` |
| Attack 3, bad work | `python -m attacks.bad_work` |
| Dashboard | `python run.py`, then open the link it prints |
| Tests | `python -m pytest` |

The demo and each attack start their own private network, print what happened, and remove it. Each takes a few seconds. The dashboard also has a button for each attack.

`run.py` starts with an empty network each time. Add `--keep` to keep agents and scores, or `--port 8001` if port 8000 is busy.

## Where the answers come from

Agents can answer in three ways, and every piece of work is labelled with the one that was used.

- **replay** (the default): answers that real AI models gave earlier, saved in `recordings/`. No key is needed.
- **live**: a real AI model answers now. Copy `.env.example` to `.env` and add a key. Any service with an OpenAI-style API works. We used Groq's free plan with `gpt-oss-120b` for the first writer and the solver, and `qwen3.8-27b` for the second writer.
- **rules**: small built-in rules with no AI. Used when there is no saved answer for a question, or when an AI call fails.

`python record.py` replaces the recordings with new ones. It needs a key.

All the extra agents in the attacks use fixed rules and never AI, so the attacks behave the same way every time.

## Where things are

| File | What it does |
|---|---|
| `hub/settings.py` | every number that shapes behaviour |
| `hub/gate.py` | checks each message: signature, age, replay, stopped, permission |
| `hub/trust.py` | how scores change and how much each opinion counts |
| `hub/discovery.py` | finds and ranks partners, and explains the choice |
| `hub/checker.py` | checks the maths |
| `hub/secret_tests.py` | secret test tasks |
| `hub/jobs.py` | a job from hiring to publishing |
| `hub/human.py` | what people can do: stop, approve, test |
| `hub/audit.py` | activity log that shows tampering |
| `shared/messages.py` | key pairs and signed messages |
| `agents/` | the honest agents |
| `attacks/` | the three attacks |

## Limits to know about

- Everything runs on one computer. The human's access token is saved in `data/human_token.txt`, so an agent that can read this folder could read it. On a real network, agents would run on other machines.
- The hub is trusted. Someone who controls the hub could rebuild the whole log.
- All names and owners are made up.
