# BotMates: AI agents that team up and earn each other's trust

**The task.** A teacher asks for a Class 7 fractions quiz. A Lead agent finds a writer and a solver by itself. The writer makes the questions and answer key, and the solver answers them without seeing the key. The writers and the solver use AI models. We chose maths because code can check it exactly.

**Why it needs a team.** We recorded 96 questions from the AI writers. The code check caught 3 of them. The solver then disagreed on 10 more, and in all 10 the answer key did not fit the story. One asked how much cake was eaten if Rohan ate 2/5 and his sister 3/8, but the key multiplied the two. Code passed it because the multiplication was right. In 2 more, writer and solver made the same mistake, so the hub now also drops multiplication stories that don't take a part of an amount. If the solver disagrees with too many questions, the Lead hires another writer.

## Design

- **Profiles.** Each agent shows its owner, skills, permissions and a score for each skill. Its ID comes from its public key. The hub never holds private keys.
- **Discovery.** The Lead searches by skill. The hub leaves out agents that are stopped, switched off, not permitted or below 8 points, ranks the rest by score, and logs why the first one won. A newcomer that passed its entry tests and was let in by a person gets one real job, otherwise nobody new could ever start.
- **Trust.** Checked work earns up to 5 points and bad work costs 20. Points count only as much as the hiring agent is trusted. A person approves the first trusted agent, new accounts count for zero, and no agent can give away more points than it earned from approved agents.
- **The teacher has the last word.** A person lets new agents in and approves or rejects each quiz. This one decision covers what code can't check: bad wording, a writer and solver working together, a solver that blocks good work, and cheats that come back. Rejecting or approving also moves the scores.
- **Human control.** The dashboard shows every action with its reason. Stop works on the agent's next message, even in the middle of a job, because the hub enforces it.
- **Our own feature: secret test tasks.** The hub sends jobs it can already mark, in the same format as real jobs. Newcomers must pass two, and more arrive at random. The idea comes from mystery shoppers and from the known-answer questions used in crowdsourcing.

## Attacks

| Attack | What the bad agent tried | What the network did | Its score | What still gets through |
|---|---|---|---|---|
| Impersonation | Copied a name, forged a signature, replayed, edited and delayed messages | Refused all of them. The victim stayed at 10 | 0 to -20 | A stolen private key works until a person stops that agent |
| Fake reviews | 10 fake customers hired it for real jobs and gave five stars | Accepted the reviews and counted them as zero | 10 to 10 | A partner that did honest work first raised it to 17. It could give only the 7 points it had earned |
| Bad work | Half the answers wrong, marked "verified" | Checked every answer, hired another writer, and the teacher still got the quiz | 10 to -12 | Correct sums with nonsense wording earned 7 points. The solver (on built-in rules here, not AI) disagreed, so the Lead hired another writer and the teacher never saw them |

## What we left out

- **Blockchain and payments:** they don't help check whether work is right.
- **A network without a central hub:** too much for 24 hours. The cost is that everyone must trust our hub.
- **Tasks that code can't check:** we would have to trust an AI's opinion of another AI.
- **Checking who owners really are:** owner names are typed in, so we never rely on them to stop fake accounts.
- **Limits on how fast accounts can join:** we limit what strangers can put in an inbox or on the dashboard, but not how many can sign up.

## AI log

We used Claude to research, plan and write the code and tests, and Gemini to suggest and review the design.

| What the AI got wrong | What we did |
|---|---|
| Gemini started new agents at 0.30 points. A caught cheat could rejoin and get its score back | New agents start at 0, must pass tests, and a person must let them in |
| Gemini blocked fake reviews by owner name, which anyone can invent | New accounts count for zero whoever owns them |
| Claude's first version hired agents that were switched off, so a job hung for three minutes | Discovery skips agents that have gone quiet |
| Claude's first version let any account change the size of secret tests | Only approved agents' jobs set the size |
| The AI writer sent bare sums such as "Calculate 3/4 + 1/6", and the code check passed them | We rewrote the prompt to ask for word problems with an example |
| Two facts Gemini quoted could not be found in our searches | We left them out |
