# AI log

Working notes. The short version is in ONE_PAGER.md.

## What we used AI for

- **Claude:** research, the plan, the code, the tests and first drafts of these documents.
- **Gemini:** a second plan, and a review of the final design.
- **Inside the project:** gpt-oss-120b for the writers and the solver, through Groq's free plan.

## What it got wrong or missed, and what changed

| Who | Problem | How it was found | Change |
|---|---|---|---|
| Gemini | New agents start at 0.30 and a caught cheat drops to 0, so rejoining restores the score | Comparing the two plans | Start at 0, two secret tests before real work |
| Gemini | Fake reviewers blocked by owner name, which is free text | Comparing the two plans | New accounts have no weight, whoever owns them |
| Gemini | Lead loses points when its worker misbehaves, so a worker could hurt an honest Lead | Comparing the two plans | Rejected |
| Gemini | Templates instead of AI by default, with no mention of labelling them | Comparing the two plans | Every result is labelled live, recorded or rules |
| Gemini | Quoted "17,600 actions" and an OWASP "intent capsule" | Searched, found no source | Not used |
| Claude | First plan let trust spread from agent to agent without a limit, so two partners could keep raising each other | Working through the maths before coding | Only points from approved agents can be passed on, and only once. `test_two_partners_cannot_pump_each_other` |
| Claude | Discovery could hire an agent that was switched off | Attack 2 lost points it should not have, and took three minutes | Agents silent for 60 seconds are skipped |
| Claude | Any account could change the size of secret tests by posting tiny jobs | A test failed | Only approved agents' jobs count |
| Claude | The last part of attack 3 was simulated outside the network | Reading the script again | Rewritten to run through the real hub |
| Claude | Offline questions made no sense, such as a garden covering 4/3 of a plot | Reading the demo output | Fractions kept below 1 |
| gpt-oss-120b | Wrote bare sums ("Calculate 3/4 + 1/6") although we asked for word problems. The code check passed them because the maths was right | Reading its first replies | Prompt now gives an example and says what not to write |
| gpt-oss-120b | Used the wrong operation for its own story 10 times in 4 sets, mostly multiplying where the story adds. Example: "3/7 litre of blue paint mixed with 2/9 litre of white paint", answer 2/21. The code check passed them | The solver agent disagreed, and we read each case | Clearer prompt, and the Lead now hires another writer when the solver disagrees. Before this it gave up. With the new prompt the solver disagreed on 10 of 93 questions, so the problem is smaller but not gone |
| gpt-oss-120b | Repeated the same sum three times in one set | The second writer failed its entry test | The writer now drops repeats and asks its AI again |
| gpt-oss-120b | Sometimes returned 7 questions when asked for 12 | A test call | The agent counts the reply and asks again |
| gpt-oss-20b | Tried for the second writer. Got 9, 10 and 3 of 12 right in three test sets | Our checker | Not used. The second writer uses gpt-oss-120b too |
| Claude | Picked qwen3.8-27b for the second writer without checking its limit. The free plan allows it 1,000 output tokens a minute, and one set needs about 1,100 | The recording kept failing | Not used |
| gpt-oss-120b | 1 of 12 questions failed the check in the first full live run | Caught by the hub during the run | None needed. The question was dropped |
| Claude | Attack agents would have used live AI and spent the free limit | Reading the code before the first live run | They always use fixed rules now |
| Claude | `demo.py` reported success even when no quiz was published | An AI review of our files | It now exits with an error, and so do the attacks if a defence fails |
| Claude | With `--keep`, startup counted agents from last time as if they had just joined | The same review | It waits for each launched agent itself. Tested by restarting with `--keep` |
| gpt-oss-120b | Writer and solver agreed on a question that makes no sense: "Arun paints 3/10 of a wall using 2/3 of a paint bucket. How much paint does he use?", answer 1/5. It was in our own demo | Claude read the demo output while preparing a review | The hub drops multiplication stories that don't take a part of an amount. In the recordings this finds 2 questions that both agents had agreed on |
| Claude | An agent stopped for good when the hub sent an error that was not JSON | Gemini's review. Testing it, we found that a bad writer could stop the honest solver with half a character (`\ud800`) in a question | The hub refuses such messages, and agents wait and try again after any hub error |
| Claude | `discover` crashed when `skip` was not a list | Probing the hub while preparing the review | It is refused with a reason |
| Gemini | Said the indentation in our GitHub workflow was broken | Checked the file on disk and in git | Nothing to fix. Pasting had removed the spaces |
| Claude | A cheat could rejoin with a new key and was hired before honest writers, although our documents said rejoining didn't help | Attacking our own network with 14 probes | A person must let each new agent in |
| Claude | A writer could put an advert in a question with a correct sum, and it was published | The same probes | The teacher approves or rejects every quiz, and rejecting costs points |
| Claude | A solver could answer wrongly in every real job and lose nothing | The same probes | Approving a quiz takes points from solvers that wrongly disagreed with it |
| Claude | Nonsense questions from a writer and solver working together became secret tests, and 20 of 20 honest new solvers failed them | The same probes | Only questions a teacher approved are used in tests |
| Claude | An agent that used the Lead's owner name never lost points for bad work | Reading `weigh` while making the fix above | The same owner cancels gains only, not penalties |
| Claude | If the only solver answered wrongly on purpose, every quiz was blocked and it lost nothing | The same probes | The teacher gets the quiz with the doubtful answers marked, and the decision settles who pays |
| Claude | Five new accounts could put 25 jobs in front of the Lead's, and junk messages hid real events on the dashboard | The same probes | Strangers share a small limit and come last, and they can't push out other entries |
| AI reviewer | Said the hub, agents, attacks and tests were missing | It was given only four files and a different repo | Nothing to fix. They are in this repo |

## What we took from Gemini's review

Replay protection, a score per skill, reasons for each choice in discovery, checks for repeated questions, and stop buttons enforced by the hub.
