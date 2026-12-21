# Changelog

## 0.1.0 — 2026-12-21

- Initial release of `dotenv-drift`.
- Zero-dependency Python CLI (`>=3.9`) with Python AST scanning plus comment-aware JS/TS/Vite/Astro/Deno/Bun, Go, Rust, Ruby, PHP, Shell, Dockerfile, and Docker Compose scanners.
- Detects missing required/optional keys, unused `.env.example` keys, duplicate keys, optional `.env` vs `.env.example` key drift, and high-confidence secret leaks in `.env.example` (without ever storing or printing values).
- Safe `--sync` mode to append missing key stubs (`KEY=`) to `.env.example`.
- Five output formats: `text`, `json`, `markdown`, `github` annotations, and `sarif` (2.1.0).
- Composite GitHub Action (`action.yml`) with sticky PR comments, inline diff annotations, job summaries, and outputs.
- Pre-commit hook definition (`.pre-commit-hooks.yaml`).
