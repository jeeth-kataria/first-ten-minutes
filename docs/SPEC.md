# Spec

## The question
Can a newcomer get from a product's public docs to a first working result in ten minutes? If not, what exactly is to blame, and does our fix solve it?

Tools that check whether an agent can finish a quickstart already exist (for example `quickstarted` on PyPI). The new part here is **diagnosis by experiment** and **proof by rerun**.

## Pipeline
```
target.yaml -> snapshot docs -> attempt x3 -> hidden check
                                   | any fail
                                   v
                    diagnose by experiment -> draft fix -> attempt x3 on fixed version
                                                              |
                                                              v
                                              verdict -> my label -> site / founder pack
```

## Modules (`src/ftm/`)
| Module | Job |
|---|---|
| `models.py` | Pydantic models: Target, Step, Run, Diagnosis, Fix, Label |
| `snapshot.py` | Save allowed docs pages as markdown, with URL, time and hash |
| `sandbox.py` | Create, run in, and destroy one container |
| `llm.py` | One LLM client, a fake for tests, token and cost counts |
| `agent.py` | The attempt loop |
| `check.py` | Run the hidden check |
| `diagnose.py` | Run the experiments and assign a cause |
| `fix.py` | Draft a fix, apply it, rerun, give a verdict |
| `site.py` | Build the static site |
| `cli.py` | `ftm snapshot / attempt / diagnose / fix / label / stats / site` |

## The attempt
The agent gets the goal, the docs start page and four tools:
- `read_doc(url)`: runs on the host and reads the snapshot only
- `run(cmd)`: runs in the container
- `write_file(path, text)`: writes in the container
- `finish(summary)`: ends the attempt

Limits: 10 minutes, 40 steps, and a cost cap from `.env`. Every step is appended to `runs/<target>/<run_id>/trace.jsonl` with its time, command, exit code and trimmed output. The run also records the model, image digest, docs snapshot hash and total cost.

**Known limit:** the container needs the internet to install packages, so the agent could read source code there. Flag any command that fetches the product's repo or docs outside `read_doc`, and mark that run `tainted`. Do not count tainted runs.

## Causes
| Cause | Meaning | Examples |
|---|---|---|
| `docs` | Product works, docs lead you wrong | missing step, old command, wrong import, unstated requirement |
| `product` | Docs are right, product misbehaves | crash, broken release, error that hides the real problem |
| `environment` | Works elsewhere, not in this setup | Python version, missing system package, CPU type |
| `agent` | A careful reader would have succeeded | ignored a step, typo, gave up |
| `unclear` | Experiments do not separate the causes | use this freely, never guess |

## Diagnosis by experiment
An LLM may suggest a cause. It cannot assign one. These experiments do:

1. **Literal replay.** Run the documented commands exactly as written, with no agent. If this passes, suspect the agent. If it fails, the agent is not the cause.
2. **Environment swap.** Repeat the literal replay on one or two other base images. If it passes there, suspect the environment. If the docs should have stated the requirement, record `docs` as the secondary cause.
3. **Version swap.** Repeat on the previous release. If it passes there, the product changed. Compare the changelog and docs to choose between `docs` and `product`.
4. **Minimal edit.** Change one thing, the suspected cause, and replay. If the result flips to a pass, that change is the evidence.

Store each experiment with its command, result and what it rules out. A diagnosis without at least one experiment is invalid.

## Proof rule
Run the original and the fixed version with the same model, image and goal, on the same day, three times each.

| Verdict | Original | Fixed |
|---|---|---|
| `proven` | 0 of 3 pass | 3 of 3 pass |
| `partial` | any other improvement | |
| `failed` | no improvement | |

Always show the raw counts. Three runs is a small sample, so say so on the site.

A docs fix is a patch to the snapshot. A product fix is a patch to a fork, installed in the container. Never weaken the hidden check to get a pass.

## Labels
I label every failure by hand from the trace **before** seeing the system's cause. `ftm stats` reports how often the system and I agree, with counts. That number goes on the site, even if it is bad.

## Not in version 1
Accounts, a hosted service, a database, automatic PRs, browser-only products, products that need a credit card.
