# Load-Bearing

**Find the walls before agents lean on them.**

[![Load-Bearing: survey an app before AI agents start calling it](assets/og/explore.png)](https://muthu4all.github.io/load-bearing/explore/)

An open framework for existing applications facing AI agents, by **Muthukumar Subramanian** (Agentic AI Architect · [linkedin.com/in/muthu4all](https://www.linkedin.com/in/muthu4all)).

AI agents don't get tired, don't wait for office hours and retry when they're unsure. The application they call might be a 1991 mainframe ledger, a 2012 Java portal or a 2021 Node.js API. Load-Bearing surveys each app before agents lean on it: ten checks scored 0 to 4 with evidence, seven stress tests, and one verdict per app: **keep, wrap, upgrade or replace**. Then it retrofits without a rewrite, and keeps the app fit as things decay.

- **Site:** https://muthu4all.github.io/load-bearing/
- **Survey an app:** [explore/](https://muthu4all.github.io/load-bearing/explore/): four fictional apps, four verdicts; change a score and watch the walls crack
- **The Survey (v0.1):** [survey/](https://muthu4all.github.io/load-bearing/survey/)
- **Specification (draft v0.1):** [spec/](https://muthu4all.github.io/load-bearing/spec/), with JSON Schemas in [`spec/schemas`](spec/schemas) and worked examples in [`spec/examples`](spec/examples)
- **Walkthroughs:** [walkthroughs/](https://muthu4all.github.io/load-bearing/walkthroughs/): one full survey per verdict
- **The Handover Pack:** [handover/](https://muthu4all.github.io/load-bearing/handover/): a shared brief, guardrails, runbooks and a ready check for teams, and their AI coding tools, working on an existing app
- **The scanner:** [`scanner/`](scanner/): `lb-scan`, one Python file with no dependencies that reads a repository on your machine, fills in part of the Survey, and drafts an `AGENTS.md` brief with `--context`

## Survey, retrofit, keep fit

| Stage | What it does | Status |
|---|---|---|
| **1 · The Survey** | Ten checks, seven stress tests, five rules, one verdict per app, a report and a one-page verdict card | v0.1 |
| **2 · Retrofit** | For apps whose verdict is wrap: pin today's behavior, expose it to agents as tools, guard it, watch it, ship safely. A sidecar, no rewrite | Coming |
| **3 · Upkeep** | A light survey each quarter, a full one each year, alarms when things decay | Coming |

A team layer runs through all three. Its first part, the **Handover Pack** (v0.1), gives every person and AI coding tool working on the app one shared brief (`AGENTS.md`, drafted by the scanner), eight guardrails, six runbooks and a ready check before AI tools get write access.

## Ten checks

| Group | Check |
|---|---|
| Wall | Security under agents |
| Wall | Encryption and post-quantum |
| Wall | Load at agent scale |
| Wall | Dependencies and end of life |
| Wall | Rules that apply |
| Fit-out | What agents can reach |
| Fit-out | Data readiness |
| Fit-out | Testability |
| Fit-out | Traces and receipts |
| Fit-out | People and knowledge |

Scores: 0 fails with no path · 1 fails with a known path · 2 holds today, not for agents · 3 ready, with care · 4 strong, with evidence. The checks, levels, stress tests and verdicts live as data in [`spec/survey.json`](spec/survey.json).

## Five verdict rules

1. Any wall at 0 → **replace**.
2. Otherwise, any wall at 1 → **upgrade**.
3. Otherwise, tests and people both at 0 → **upgrade** (you can't pin what nobody knows).
4. Otherwise, any check below 3 → **wrap**.
5. Otherwise → **keep**, and add it to Upkeep.

The verdict is computed, never typed in. A person can override it only with a written reason, which the report keeps. The rules run in [`assets/engine.js`](assets/engine.js).

## Specification

| Document | Schema | Example |
|---|---|---|
| Survey report | [`survey-report.schema.json`](spec/schemas/survey-report.schema.json) | [`corvalle-deposit-ledger.survey.json`](spec/examples/corvalle-deposit-ledger.survey.json) |
| Verdict card | [`verdict-card.schema.json`](spec/schemas/verdict-card.schema.json) | [`corvalle-deposit-ledger.verdict.json`](spec/examples/corvalle-deposit-ledger.verdict.json) |
| Scan result | [`scan-result.schema.json`](spec/schemas/scan-result.schema.json) | written by [`scanner/lb_scan.py`](scanner/) |

Schemas follow JSON Schema 2020-12. Every example validates against its schema, and its verdict comes from the same engine as the explorer.

## Check your own files against the spec

Write your document, name it `<anything>.<kind>.json`, and run:

```
pip install jsonschema
python spec/validate.py my-file.survey.json
```

It picks the schema from the file name (or pass `--schema spec/schemas/<name>.schema.json`), lists every problem with its path, and exits non-zero if anything fails. `python spec/validate.py --examples` checks the worked examples. Needs Python 3 and jsonschema 4 or newer.

## License

- Text, pages and figures: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Share and adapt with attribution. See [`LICENSE`](LICENSE).
- The scanner, code, JSON Schemas and examples: MIT. See [`LICENSE-CODE`](LICENSE-CODE).

## How to cite

Subramanian, M. (2026). *Load-Bearing: a framework for fitting existing applications to AI agents* (v0.1). https://muthu4all.github.io/load-bearing/

See [`CITATION.cff`](CITATION.cff).

## Contributing

Questions, critiques and proposals are welcome as GitHub issues or in Discussions, and so are scanner rules for stacks it doesn't know yet. Every company and number in the examples is illustrative. This repository is generated from the Atlas source; changes are made there and published here.

## Part of the Architecture Atlas

Named, specified architectures for the agent era, by Muthukumar Subramanian: https://muthu4all.github.io/

| | | |
|---|---|---|
| [The Compile-Once Enterprise](https://muthu4all.github.io/compile-once-enterprise/) | The LLM builds, code runs: models build tested programs once, plain code runs them | [repo](https://github.com/muthu4all/compile-once-enterprise) |
| [Proven Autonomy](https://muthu4all.github.io/proven-autonomy/) | An AI agent's freedom, proven per task from verified outcomes, scoped and revocable | [repo](https://github.com/muthu4all/proven-autonomy) |
| [Proof Before Price](https://muthu4all.github.io/proof-before-price/) | Buy AI on a working preview scored against hidden tests, with the price read last | [repo](https://github.com/muthu4all/proof-before-price) |
| [Agent Motifs](https://muthu4all.github.io/agent-motifs/) | 24 small circuits that keep AI agents honest, each with an on/off simulation, plus System words for AI agents | [repo](https://github.com/muthu4all/agent-motifs) |
| [LIFT](https://muthu4all.github.io/lift-standard/) | An open standard for bringing AI into existing applications: Look, Identify, Fit, Tend, with a board record and 16 templates | [repo](https://github.com/muthu4all/lift-standard) |
| [The Legend](https://muthu4all.github.io/legend/) | Every concept in the Atlas, one address each: agents, patterns, architecture and system design, with a classic and an agent view |  |

If this is useful to you, a star on the repo helps other people find it. Questions, critiques and real-world cases are welcome in [Discussions](https://github.com/muthu4all/load-bearing/discussions).
