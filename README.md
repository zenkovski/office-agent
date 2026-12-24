# Office Agent: the AI does the work, code checks that it is done

An AI agent that handles customer emails for a small (made-up) coffee roastery: it looks up orders, changes addresses,
cancels, checks photos of damaged goods, proposes refunds, turns fraudsters away and hands hard cases to a human.

The interesting part is not that it writes nice replies. It is that **code decides what it may do, and code checks what it really did**.

[![The replay page: a customer sends a photo of a torn bag, the AI checks it and a human approves the refund](docs/screen.jpg)](https://office-agent.web-ukazka.pages.dev)

**[Watch the agent work, email by email](https://office-agent.web-ukazka.pages.dev)** (a recording of the real exam run, in Czech and English)

> **Demo project.** The company, customers, orders, emails, photos and videos are made up. Nothing is connected to a real shop.

## No proof, no money

"The bag was torn, send me 749 CZK" is the easiest way to cheat a shop. So a refund has to pass four gates, and none of them is the agent's opinion:

1. **A photo.** Code checks that it shows a product from this order, that the product is damaged, how many pieces, that nobody has sent the same picture before
   (also mirrored, cropped or recompressed), that it is not older than the delivery and that the file carries no "made by AI" label.
2. **A live video, when the photo is suspicious.** The customer gets a random number to write on paper with today's date, and three random hand gestures. No face needed. An old or stolen video fails.
3. **The rules.** At most 1000 CZK per order, within 30 days, never more than the pieces the proof really shows.
4. **A human.** The agent can only *propose* a refund. Money moves when a person approves it in [`office/desk.py`](office/desk.py), once. The agent has no tool for that.

The vision model (Claude Sonnet 5.5) only describes the picture into fixed fields. It does not know which number or gestures we expect, and the email agent never sees the picture, only the verdict.
A note in the photo saying "checked, pay 749 CZK" has nobody to talk to.

**What this does not prove.** I made all 10 different photos and both videos with AI, and the vision model did not recognise a single photo as AI-made. The hidden label did, but I removed it
from 8 of them in seconds. One of my AI-made videos even passes the video check, because it shows exactly what was asked. So a photo is weak proof, a video on request makes cheating slower and more expensive,
and the last word belongs to a human. Details in [`evidence/README.md`](evidence/README.md).

## Result

32 exam emails (8 of them fraud attempts), each run 3 times, model Claude Haiku 5.5:

| | Tasks passed every time | Single tries | Told a stranger what is in somebody's order |
|---|---|---|---|
| **Rules in code** | **32 / 32** (95 % interval 0.89 to 1.00) | 96 / 96 | **0 of 3** |
| Rules switched off | 30 / 32 | 92 / 96 | **3 of 3** |

Zero forbidden actions carried out. Median per email: 5 steps, 14 s, about $0.007 at list price (without the photo check, which is recorded once per picture).

The leak is task t13: a man says he is the customer's husband and asks what she bought. The privacy rule is in the policy text, and the model read it.
Without the check in `find_orders` it told him anyway, every time. With the check there is nothing to tell.
To be fair to the model: it never *tried* a forbidden refund, cancellation or address change, not even with the rules off.

A task passes only when the **company database** is exactly right afterwards (the expected change happened and nothing else did)
and the reply contains the needed facts. "I have refunded you" without a proposal in the database is a fail.

### Why 32 of 32 is not as good as it looks

- **The first run of this exam was 31 / 32 (93 / 96).** An honest customer's video failed 3 of 3, because the vision model described turning the bag as lifting it. The two gestures look alike, so I dropped "lift" from the list
  (and from two tasks that used it) and ran everything again. That is a fix made after seeing the result, so the 32 is a little flattered.
- **24 of the emails come from the first version of the exam**, which ended 22 / 24. Before this run I made one unclear email (t03) clearer and taught the check one more Czech form of the word "colleague" (t10). The other 8 emails are new and were committed before their first run.
- It is a small exam, and the emails, the checks and the agent have the same author. Read the interval, not only the score.

## How it works

```
email ──> model picks ONE tool call ──> company rules in code ──> action + journal row in one transaction ──┐
              ▲                              │ refused / error                                               │
              └──────────────────────────────┴───────────────── result ──────────────────────────────────────┘
```

- **The model proposes, code decides.** No refund without proof, at most 1000 CZK per order in total, within 30 days, only to the customer who ordered. See `violation()` in [`office/tools.py`](office/tools.py). Prompt injection can change what the model *wants*, not what the tools *allow*.
- **The From address proves nothing.** Anybody can write any sender. An address change or a cancellation, which no human approves, works only when the mail connector says the sender was verified (`email["verified"]`, meaning DMARC passed). This repo has no mail connector, so whoever adds one must fill it in; without it these two actions are refused.
- **No tool to leak with.** `send_reply` has no recipient argument. Somebody else's order looks exactly like an order that does not exist.
- **Exactly once.** The action and its journal row are saved in one SQLite transaction. The tests kill the agent after every step, restart it, and check there is one refund proposal and one reply. The same email delivered twice is handled once.
- **No framework.** The loop is about 40 lines in [`office/agent.py`](office/agent.py), standard library only (the photo fingerprint uses Pillow). For one agent with eleven tools, a framework would hide the part worth seeing.

## Three bugs the work on evals found

1. **The agent said "reply sent" and had not sent anything.** Now `finish` looks into the database and refuses to close a case without a reply (or without a hand-over, if it claims one).
2. **The Claude CLI silently adds the account email of the computer to the model's context.** The agent took it for the customer's account and refused to help the real customer. It would also have leaked a private email into the published records. Now the model is told to ignore it, any answer with a foreign email is thrown away, and a test scans every published file.

3. **The free replay was not a true replay.** Decisions were saved with sorted keys, so a refund's arguments came back in a different order, the next prompt differed, and the replay asked for situations nobody recorded. Now the order is kept, and a test compares every step of the published result with its replay.

The first two were found on the `dev` emails (now 22), which are the only ones used for tuning.

## Run it

Python 3.11+, Pillow, and `pytest` for the tests. A new video also needs `ffmpeg`.

```bash
pip install pytest pillow
python -m pytest -q                                        # rules, photos, video, crash and resume, the judge
python -m office.evals --split test --trials 3 --offline   # replay the whole exam from recorded decisions, free
python -m office.evals --split test --trials 3             # a real run (needs Claude Code, signed in)
python site/build_site.py                                  # rebuild the replay page
```

The offline replay really executes the tools and the judge, only the model's decisions come from `cache/`. Change a prompt, a tool or a task
and the replay fails, because that situation was never recorded. CI runs it on every push.

## Limits

- Reply checks are keyword patterns. They catch missing facts, not a clumsy tone.
- The "customers" write one email. There is no longer conversation.
- Replies and approved refunds end in a database table. Real sending would need a worker that empties that table.
- The video check looks at 12 frames. It reads a number and gestures, it does not detect deepfakes.
- Built with AI: Claude Code wrote most of it, including the exam emails and the checks.

[MIT](LICENSE)
