# First Ten Minutes

Can you get a developer tool working in ten minutes using only its docs? An agent tries. When it fails, this project finds the cause by experiment and proves the fix by rerunning from scratch.

**Status:** not built yet. No results so far.

## Start
1. Install Python 3.11+, [uv](https://docs.astral.sh/uv/), Docker and Claude Code.
2. Run `git init`, then `cp .env.example .env` and fill it in.
3. Open Claude Code in this folder and paste prompt 0 from `PROMPTS.md`.

## Files
- `CLAUDE.md`: rules Claude Code follows
- `docs/SPEC.md`: the design
- `PROMPTS.md`: the build, one prompt at a time
- `targets/_template.yaml`: copy this for each startup
- `outreach/EMAIL_TEMPLATE.md`: founder email and checklist
