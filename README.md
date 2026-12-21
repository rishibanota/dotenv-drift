# 🔐 dotenv-drift

[![PyPI](https://img.shields.io/pypi/v/dotenv-drift-cli.svg?style=flat-square&color=blue)](https://pypi.org/project/dotenv-drift-cli/)
[![CI](https://github.com/rishibanota/dotenv-drift/actions/workflows/ci.yml/badge.svg)](https://github.com/rishibanota/dotenv-drift/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/github/license/rishibanota/dotenv-drift.svg?style=flat-square)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776ab?style=flat-square&logo=python&logoColor=white)](https://github.com/rishibanota/dotenv-drift)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-0-success?style=flat-square)](#why-dotenv-drift)
[![Privacy: Never Reads Secrets](https://img.shields.io/badge/secrets-never%20stored-brightgreen?style=flat-square)](SECURITY.md)

**Catch missing, unused, and drifting `.env` keys before they crash production — without ever reading or printing secret values.**

Zero runtime dependencies. Sub-second scans. Works across **Python (AST)**, **JS/TS/Vite/Deno/Bun**, **Go**, **Rust**, **Ruby**, **PHP**, **Shell**, **Dockerfile**, and **Docker Compose**.

```text
dotenv-drift · 24 files scanned · 9 env keys referenced

Missing in .env.example (2):
  - STRIPE_WEBHOOK_SECRET  [required]  src/payments.py:18 (+1 more)
  - LOG_LEVEL              [optional]  src/config.ts:7

Unused in code (1):
  - OLD_REDIS_URL          (.env.example:11)

Duplicate keys in .env.example (1):
  - DATABASE_URL           (lines 2, 14)

Possible secret values in .env.example (1):
  - OPENAI_API_KEY         (.env.example:6) — looks like OpenAI/API secret key (sk-...) [value redacted]
```

---

## Why `dotenv-drift`?

- **Zero dependencies, zero network calls:** Pure Python stdlib (`>=3.9`). Installs in under a second.
- **Secret values are never kept:** When reading `.env` or `.env.example`, values are discarded immediately after extracting key names. No value ever enters memory models, logs, JSON, Markdown, or SARIF output.
- **Real Python AST + comment-aware scanners:** Commented-out `process.env.OLD_KEY` lines won't trigger false positives.
- **Required vs. optional aware:** Distinguishes `os.environ["API_KEY"]` (fails CI) from `os.getenv("LOG_LEVEL", "info")` (warning unless `--fail-on-optional`).
- **One-command fix:** `--sync` safely appends missing `KEY=` stubs to `.env.example` without modifying existing lines.

---

## GitHub Action (1-file setup)

Add `.github/workflows/dotenv-drift.yml`:

```yaml
name: dotenv-drift
on: [pull_request]

permissions:
  contents: read
  pull-requests: write

jobs:
  env-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: rishibanota/dotenv-drift@v0.1.0
```

Every pull request gets:
- Inline `::error` / `::warning` diff annotations
- A single sticky PR comment (updated in place on new pushes)
- A clean Job Summary table (`$GITHUB_STEP_SUMMARY`)

| Input | Default | Description |
| :--- | :--- | :--- |
| `path` | `.` | Directory to scan |
| `example` | auto | Example env file (`.env.example`, `.env.sample`, `.env.template`) |
| `env-file` | `""` | Optional `.env` file to compare keys against (values never read/printed) |
| `ignore` | `""` | Comma-separated keys or globs to ignore |
| `exclude` | `""` | Comma-separated path globs to exclude |
| `fail-on-optional` | `false` | Fail when keys with fallback defaults are missing |
| `fail-on-unused` | `false` | Fail when `.env.example` has unused keys |
| `fail-on-duplicates` | `false` | Fail when `.env.example` has duplicate keys |
| `fail-on-suspicious` | `false` | Fail when `.env.example` matches secret patterns |
| `include-tests` | `false` | Also scan test files |
| `annotations` | `true` | Emit inline PR annotations |
| `comment` | `true` | Post/update sticky PR comment |

Outputs: `missing-required`, `missing-optional`, `unused-count`, `duplicate-count`, `suspicious-count`, `passed`.

---

## CLI Install & Usage

```bash
pip install dotenv-drift-cli
# (or from GitHub)
pip install git+https://github.com/rishibanota/dotenv-drift.git
```

```bash
dotenv-drift                          # check current repo
dotenv-drift --env-file .env          # also diff keys between .env and .env.example
dotenv-drift --sync                   # safely append missing KEY= stubs to .env.example
dotenv-drift --fail-on-unused         # strict CI mode
dotenv-drift --format json            # machine-readable output
dotenv-drift --format markdown        # PR comment / docs table
dotenv-drift --format github          # inline workflow annotations
dotenv-drift --format sarif -o r.sarif # GitHub Code Scanning upload
dotenv-drift --init                   # generate .dotenv-drift.toml
```

### Pre-commit hook

```yaml
repos:
  - repo: https://github.com/rishibanota/dotenv-drift
    rev: v0.1.0
    hooks:
      - id: dotenv-drift
```

### Configuration (`.dotenv-drift.toml` or `[tool.dotenv-drift]` in `pyproject.toml`)

```toml
[dotenv-drift]
example = ".env.example"
exclude = ["docs/*", "scripts/legacy/*"]
ignore = ["CUSTOM_RUNTIME_*"]
fail_on_missing = true
fail_on_optional = false
fail_on_unused = false
fail_on_duplicates = false
fail_on_suspicious = false
check_example_secrets = true
```

---

## Supported languages & patterns

| Language | Patterns detected |
| :--- | :--- |
| **Python** *(AST)* | `os.environ["K"]`, `os.environ.get("K", d)`, `os.getenv("K", d)`, `setdefault`, `pop`, `"K" in os.environ`, `from os import getenv, environ`, `decouple.config("K")` |
| **JS / TS / JSX / TSX / Astro / Svelte / Vue** | `process.env.K`, `process.env["K"]`, `import.meta.env.K`, `Deno.env.get("K")`, `Bun.env.K`, destructuring `{ A, B = "x" } = process.env` |
| **Go** | `os.Getenv("K")`, `os.LookupEnv("K")` |
| **Rust** | `env::var("K")`, `std::env::var_os("K")`, `env!("K")`, `option_env!("K")` |
| **Ruby** | `ENV["K"]`, `ENV.fetch("K")` |
| **PHP** | `getenv("K")`, `$_ENV["K"]`, `$_SERVER["K"]` *(ignores CGI vars)* |
| **Shell** | `${VAR}`, `${VAR:-default}`, `$VAR` *(ignores local assignments)* |
| **Docker / Compose** | `ARG VAR` (Dockerfiles), `${VAR}` and pass-through `- VAR` under `environment:` (Compose) |

---

## Exit codes

- `0` — clean (or only non-failing warnings)
- `1` — policy failure (missing required key, `.env` drift, or enabled strict flag)
- `2` — invalid invocation (missing directory, existing config on `--init`)

---

## Sponsors

If `dotenv-drift` saves your team from a broken deploy, consider supporting development via [GitHub Sponsors](https://github.com/sponsors/rishibanota).

- **Top Sponsor (#1):** Featured logo & website link at the top of this README and on [build-me-a-pc.vercel.app](https://build-me-a-pc.vercel.app/).
- **Supporter:** Listed with your link on the Hall of Legends supporter wall.

## License

MIT — [Rishi Banota](https://github.com/rishibanota)
