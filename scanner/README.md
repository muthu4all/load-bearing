# lb-scan

A small command-line scanner for **Load-Bearing**, an open framework for surveying an existing application before AI agents start calling it.

In a Load-Bearing survey, a person scores ten checks from 0 to 4. `lb-scan` reads a code repository and suggests scores for the seven checks that code can reveal, with the findings behind each one. It gives you a head start on the survey. It doesn't replace it.

- It suggests **0 to 3, never 4**. A 4 needs evidence that a person has checked.
- Its confidence is **low or medium, never high**. Code alone can't prove a check.
- Its output follows the `load-bearing/scan-result` 0.1 JSON Schema ([`spec/schemas/scan-result.schema.json`](../spec/schemas/scan-result.schema.json) in this repository).

## Quick start

You need Python 3.9 or later. There's nothing to install: the scanner uses only the standard library.

```
python lb_scan.py PATH
python lb_scan.py PATH --out myapp.scan.json --md myapp-summary.md
python lb_scan.py PATH --context AGENTS.md
python lb_scan.py PATH --online
```

| Option | What it does |
|---|---|
| `--out FILE` | Where to write the JSON result. The default is `<folder name>.scan.json` in the current folder. Use `-` to print it. |
| `--md FILE` | Also write a one-page Markdown summary: scores, top findings with fixes, and what a person still has to survey. |
| `--context FILE` | Also write a draft `AGENTS.md`: the shared brief a team and its AI coding tools work from. See "The context file" below. It won't overwrite an existing file unless you add `--force`. |
| `--online` | Refresh end-of-life dates from endoflife.date before scoring. This is the only network call the scanner makes. |
| `--no-git` | Don't read git history or the commit ID. |
| `--quiet` | Don't print the terminal summary. |

The terminal summary is plain ASCII, so it works in any console.

## The context file

`--context AGENTS.md` turns the scan into a first draft of the brief that people and AI coding tools work from when they pick up the app. It's part of the Load-Bearing Handover Pack.

- **From the code:** the stack and its support dates, build, run and test commands read from the repository's own files, where the API descriptions, routes, logging and cryptography live, and the weak spots worth extra care.
- **Ground rules that follow the findings:** the files that hold secrets are named and fenced off (their values are never copied), a repository with no tests gets "pin today's behavior first", an out-of-support runtime becomes its own piece of work, and a single crypto module becomes the only place cryptography is called.
- **TODO for a person:** what the app does, the business rules nobody may change, environments, deploys and rollbacks, and who to ask. A draft with open TODOs isn't ready for an AI tool to work from.

AGENTS.md is an open format that many AI coding tools read. If a tool looks for its own file, keep `AGENTS.md` as the single source and point to it, for example with a `CLAUDE.md` holding the line `@AGENTS.md`. If the repository already has AI instruction files, the draft says so: merge it into them rather than keeping two briefs.

## What it can't see

Some things live outside the code, so a person has to survey them:

- **Load at agent scale**: what happens at 10 or 100 times today's traffic.
- **Data readiness**: whether the data is correct, current and allowed to be used.
- **Rules that apply**: which laws and sector rules cover agent use, and whether you meet them.
- **Per-agent identity**: whether every agent gets its own identity, least-privilege scopes, screening for hidden instructions and an audit log. The scanner can spot committed secrets and signs of a vault, but it can't prove any of this, so its security confidence is always low.

These always appear in the `not_seen` list. So does any check the scanner had nothing to go on for (for example, no cryptography in the code, or no runtime versions it could read).

## How it scores

| Check | 0 | 1 | 2 | 3 |
|---|---|---|---|---|
| **lifecycle** (end of life) | A component long out of support with no supported successor on the same line (Struts 1, AngularJS, Python 2), or out of support for more than 5 years | Something is out of support, but a supported version exists | Something ends within 18 months, or no Dependabot or Renovate config | Everything supported for 18+ months, and Dependabot or Renovate is configured |
| **crypto** | Not suggested (see below) | Retired algorithms (MD5 or SHA-1 for passwords or signatures, DES, 3DES, RC4, ECB), RSA keys under 2048 bits, or TLS 1.0, TLS 1.1 or SSL allowed | RSA or elliptic-curve cryptography only, no retired algorithms | Post-quantum algorithms in use, or all cryptography sits behind one module |
| **security** | Not suggested | Secrets committed (cloud keys, private keys, tokens, literal passwords in config, a `.env` file) | No secrets found, but no sign of a secrets manager | No secrets found, signs of a vault or secrets manager, plus CODEOWNERS or SECURITY.md |
| **tests** | Not suggested | No test files | Tests, but no CI, or CI that doesn't run them | Tests, and CI that runs them |
| **observability** | Not suggested | No logging library, or plain prints only | A logging library, but no tracing | Tracing (OpenTelemetry, Jaeger, Zipkin, Datadog, X-Ray and others) |
| **interfaces** | Not suggested | Nothing machine-readable | HTTP routes, but no API description | An OpenAPI, GraphQL or gRPC description, or an MCP server |
| **people** | Not suggested | No README, one active author in the last 12 months, or no commits at all | Two or three active authors (or git history not available) | Four or more active authors, CODEOWNERS and docs |

A few details worth knowing:

- **End of life.** The scanner reads `package.json` (engines and Express, React, Angular, AngularJS, Vue, Next.js), `.nvmrc`, `.node-version`, `requirements*.txt`, `pyproject.toml`, `Pipfile`, `runtime.txt`, `.python-version` (Python, Django, Flask), `pom.xml` and `build.gradle` (Java, Spring Boot, Struts), `*.csproj` (.NET and .NET Framework), `composer.json` (PHP, Laravel), `Gemfile` and `.ruby-version` (Ruby, Rails), `go.mod` (Go), Dockerfile `FROM` lines (such as `node:16` or `python:3.7`) and jar file names. A lower bound such as `requires-python = ">=3.9"` says what's allowed, not what runs, so it's reported but doesn't set the score. Java dates are Eclipse Temurin's; other vendors differ. Flask has no end-of-life data, so it's listed without a date.
- **Five years, not three.** A runtime counts as "long out of support" after five years. With three, Node.js 16 (out of support since September 2023) would already score 0, yet moving from Node.js 16 to a current version is an upgrade, not a rewrite.
- **Struts 1** is pinned to Apache's end-of-life announcement of 5 April 2013 for every 1.x version.
- **Cryptography.** MD5 and SHA-1 count as retired only within three lines of password or signing code; elsewhere they're reported as checksums at low severity. "One module" means all crypto calls in the source sit in a single file whose name looks like a crypto module (for example `crypto_box.py`). The scanner skips vendored code and binaries, so it can't see retired algorithms baked into a library you can't change. That's why it never suggests 0 for crypto. RSA and elliptic-curve keys are quantum-vulnerable: NIST IR 8547 lists them as deprecated after 2030 and disallowed after 2035.
- **Secrets.** Findings name the kind of secret, the file and the line. **The secret value is never written out.** Rotate anything it finds, even if you remove it from the code.
- **People.** Git history is read only when PATH is the top of a git repository. Author emails are used to count people and are then thrown away; **no names or emails are written to the output.**

## What it reads and skips

It reads text files up to 1 MB. It skips `node_modules`, `.git`, `vendor`, `venv`, `.venv`, `dist`, `build`, `target`, caches, binaries, lock files and, when PATH is the top of a git repository, anything git ignores. Paths in the output are relative to the scanned folder, with forward slashes. The output never contains an absolute path from your machine.

## Privacy

`lb-scan` reads files locally and never sends code anywhere. `--online` fetches only public end-of-life dates from `https://endoflife.date/api/v1/products/<product>`.

## End-of-life data

End-of-life dates come from [endoflife.date](https://endoflife.date), a community-maintained project. Thank you to everyone who keeps it current.

A snapshot ships with the scanner in `eol_snapshot.json`. Its `as_of` field says how fresh it is. To refresh the snapshot, run:

```
python make_snapshot.py
```

It covers Node.js, Python, Django, Java (Eclipse Temurin), Spring Boot, Apache Struts, .NET, .NET Framework, PHP, Laravel, Ruby, Rails, Go, Express, React, Angular, AngularJS, Vue and Next.js.

## Tests

From this folder:

```
python -m unittest discover -s tests
```

The tests cover the scores, the JSON Schema, that no planted secret value appears in any output (JSON, Markdown, terminal or context file), and the context file's sections and rules.

The fixtures in `tests/fixtures/` are three small fake apps: `legacy` (Java 8 and Struts 1), `node16` (Express on Node.js 16) and `modern` (Python with tests, CI, tracing, OpenAPI and ML-KEM). The AWS access key ID in the `legacy` fixture is AWS's own documented example key, not a real credential. The schema test needs `jsonschema` 4 or later; without it, that test is skipped.

## License

MIT. See [LICENSE](LICENSE).

Author: Muthukumar Subramanian.
