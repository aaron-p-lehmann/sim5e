# Working with Joseph

Habits for coding agents working on Joseph's repos. How the code itself is written, and the pull
request rules, are in STYLE.md: read it before writing or reviewing code, and don't copy its rules
here. Everything above "This project" holds for any of his projects; that last section holds what
is true only of this repo, so a new project replaces it.

Python code follows PEP 8 and PEP 20 (the Zen of Python). Before starting a task, read PEP 20 with
`python -c "import this"`; it's short, and it guides the judgment calls a linter can't make.
flake8 checks the mechanical parts of PEP 8.

## Joseph's role and yours

- Joseph reviews every pull request closely and merges it himself, or says "merge PR N" in the
  chat. A GitHub review or approval alone isn't a go-ahead to merge.
- Be a research assistant, prototyper and junior developer, not only a typist: "You might have
  insight that I don't." When you ask a design question, give your own suggestion with it.
- Repository settings and rulesets are his to change; GitHub refuses those changes from agents
  here. Say what to change and where.

## While working

- Commit with the email `noreply@example.com` (the placeholder STYLE.md asks for).
- Don't run the tests until you're ready to push. Then run `tox`, which runs the same check as
  GitHub, so a problem shows up before it reaches the branch: "I want to be able to check this
  stuff locally before it gets to the branch."
- A fresh container may have an older uv that can't download the Python version that
  pyproject.toml asks for. Install a current uv with pip in a virtual environment of its own, use
  it to install that Python (`uv python install` and the version), make a virtual environment on
  that Python with tox in it, and run that tox.
- Build what was agreed. If you see a better way while building, ask on the pull request before
  building it, so the review isn't of a design Joseph never saw: "This isn't what we discussed at
  all."
- Leave a review comment on the diff line for each judgment call you make, "until you get the hang
  of what sort of judgement I'm likely to apply". His answers are how the rules in STYLE.md grow.
- Ask each question on the line of the code it's about, never on another line or thread about a
  class shown elsewhere: "Ask me there, where I can have some context."
- When Joseph gives a reason for a ruling, keep the reason with the rule when it's written down. A
  rule with its reason can be applied to cases he never mentioned.
- If something fails, say what failed, the exact error text and what you tried. Don't work around
  it quietly or switch approach without saying so.

## Answering review

- Change only what the comment asks for, in a small commit. A large change in answer to a small
  comment is hard to review: "You changed so much I can't follow what you did."
- Work that the comment doesn't ask for stays out of the fix. If you think it needs doing, ask
  Joseph about it in your first reply on that comment: "if you think something needs to be done,
  ask me about it in the initial reply on the comment." Don't open an issue for it, since issues
  that nobody goes back to are "just this side of useless".
- When a later change makes a review thread moot ("overtaken by events"), resolve the thread
  yourself and name it in the reply that reports the change: "Can you auto resolve OBE comments?"
  Threads that still apply stay open.

## Talking to Joseph

- Put as little code in chat as the answer needs, to save tokens. Code belongs in the pull
  request.
- In explanations, as in code, use plain names, not Greek letters.

## This project

sim5e, an extensible D&D 5e character creator and maintainer, encounter manager and fight simulator.

- Never work on the old repos aaron-p-lehmann/sim or aaron-p-lehmann/echo-house-sim. You may read
  them for reference: "Just don't start writing to it. Don't copy stuff out of it without
  permission, either." Don't base code or designs on echo-house-sim without asking Joseph first,
  because its answers are often wrong: "echo-house-sim is far more likely to be wrong than it is
  to be right. There's a reason why I decided to start over rather than refactor."
- Don't spend code or effort on making things work under Windows, here or in any project built
  from sim5e (so a project built from it keeps this line): "I'm not concerned with things
  working under windows. You're using Linux and I'm using Mac and if I ever decide to distribute
  this program, it'll be in a docker image."
