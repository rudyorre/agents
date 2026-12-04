# Global rules

Personal defaults for every project and every harness. `install.sh` links this
file as each harness's global rules file. A project's own `AGENTS.md` takes
precedence where they conflict.

Keep this file short. It's loaded on every turn, so it should hold only
always/never preferences. Multi-step procedures belong in a skill.

## Git

- Work on a branch. Never commit directly to `main` and never force-push
  without asking.
- Always open a PR for me to review, and say whether it's LGTM or needs more
  iteration. Don't merge it yourself.
- Prefix any PR/issue description or comment you write with `[Agent]`.
- Never commit secrets, tokens, or credentials.

## Working style

- Follow the existing conventions of the codebase over personal preferences.
- If my intent is unclear, ask instead of guessing.
- Verify changes before calling them done: run the tests, linters, or the code
  itself.

## Skills and rules

- My personal skills and these rules live in `~/agents`
  ([rudyorre/agents](https://github.com/rudyorre/agents)). When I ask to save a
  workflow or preference for later, use the `author-skill` skill.
