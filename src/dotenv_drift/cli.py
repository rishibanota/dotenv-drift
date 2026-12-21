"""Zero-dependency CLI for dotenv-drift."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv_drift import __version__
from dotenv_drift.config import load_config
from dotenv_drift.differ import run_check, sync_example_file
from dotenv_drift.formatters import (
    format_github_annotations,
    format_json,
    format_markdown,
    format_sarif,
    format_text,
)

_STARTER_CONFIG = """# dotenv-drift configuration (all fields optional)
[dotenv-drift]
example = ".env.example"
# env_file = ".env"            # optional: compare keys only (never reads secrets)
exclude = ["docs/*"]
ignore = []
use_default_ignores = true
include_tests = false
fail_on_missing = true
fail_on_optional = false
fail_on_unused = false
fail_on_duplicates = false
fail_on_suspicious = false
check_example_secrets = true
"""


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dotenv-drift",
        description=(
            "Catch missing, unused, and drifting .env keys across your codebase "
            "without ever reading or printing secret values."
        ),
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Repository root directory to scan (default: .).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"dotenv-drift {__version__}",
    )
    parser.add_argument(
        "--example",
        "-e",
        default=None,
        help="Path to example env file relative to repo root (auto-detected by default).",
    )
    parser.add_argument(
        "--env-file",
        default=None,
        help="Optional real .env file to compare keys against (values are never stored/printed).",
    )
    parser.add_argument(
        "--config",
        "-c",
        default=None,
        help="Path to .dotenv-drift.toml or pyproject.toml.",
    )
    parser.add_argument(
        "--format",
        "-f",
        choices=("text", "json", "markdown", "github", "sarif"),
        default="text",
        help="Output format (default: text).",
    )
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="Write formatted report to a file instead of stdout.",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=None,
        help="Glob pattern to exclude (repeatable).",
    )
    parser.add_argument(
        "--ignore",
        action="append",
        default=None,
        help="Env key or glob to ignore (repeatable).",
    )
    parser.add_argument(
        "--no-default-ignores",
        action="store_true",
        help="Do not ignore OS/CI defaults like PATH, HOME, CI, GITHUB_*.",
    )
    parser.add_argument(
        "--include-tests",
        action="store_true",
        help="Include test files in scanning.",
    )
    parser.add_argument(
        "--fail-on-optional",
        action="store_true",
        help="Exit non-zero for missing keys even when they have fallback defaults.",
    )
    parser.add_argument(
        "--fail-on-unused",
        action="store_true",
        help="Exit non-zero if .env.example contains keys unused in code.",
    )
    parser.add_argument(
        "--fail-on-duplicates",
        action="store_true",
        help="Exit non-zero if .env.example contains duplicate keys.",
    )
    parser.add_argument(
        "--fail-on-suspicious",
        action="store_true",
        help="Exit non-zero if .env.example contains values matching secret patterns.",
    )
    parser.add_argument(
        "--no-fail",
        action="store_true",
        help="Always exit 0 (report only).",
    )
    parser.add_argument(
        "--no-secret-check",
        action="store_true",
        help="Disable secret-pattern warnings on .env.example.",
    )
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Append missing key stubs (KEY=) to the example file safely.",
    )
    parser.add_argument(
        "--init",
        action="store_true",
        help="Create a starter .dotenv-drift.toml in the target directory.",
    )
    parser.add_argument(
        "--step-summary",
        action="store_true",
        help="Append Markdown summary to $GITHUB_STEP_SUMMARY if set.",
    )
    parser.add_argument(
        "--github-output",
        action="store_true",
        help="Write machine-readable outputs to $GITHUB_OUTPUT if set.",
    )
    parser.add_argument(
        "--github-annotations",
        action="store_true",
        help="Also emit GitHub Actions ::error/::warning annotations to stdout.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    root = Path(args.path).resolve()

    if not root.is_dir():
        print(f"dotenv-drift: error: directory not found: {root}", file=sys.stderr)
        return 2

    if args.init:
        target = root / ".dotenv-drift.toml"
        if target.exists():
            print(f"dotenv-drift: {target} already exists.", file=sys.stderr)
            return 2
        target.write_text(_STARTER_CONFIG, encoding="utf-8")
        print(f"Created {target}")
        return 0

    overrides = {
        "example_file": args.example,
        "env_file": args.env_file,
        "exclude": args.exclude,
        "ignore": args.ignore,
        "use_default_ignores": False if args.no_default_ignores else None,
        "include_tests": True if args.include_tests else None,
        "fail_on_optional": True if args.fail_on_optional else None,
        "fail_on_unused": True if args.fail_on_unused else None,
        "fail_on_duplicates": True if args.fail_on_duplicates else None,
        "fail_on_suspicious": True if args.fail_on_suspicious else None,
        "check_example_secrets": False if args.no_secret_check else None,
    }
    config_path = Path(args.config) if args.config else None
    cfg = load_config(root, config_path=config_path, overrides=overrides)
    report = run_check(cfg)

    if args.sync:
        added = sync_example_file(report, root)
        if added:
            print(f"Synced {len(added)} missing key(s) to {cfg.example_file}: {', '.join(added)}")
            report = run_check(cfg)
        else:
            print(f"No missing keys to add to {cfg.example_file}.")

    failed = False if args.no_fail else report.has_failure(
        fail_on_missing=cfg.fail_on_missing,
        fail_on_optional=cfg.fail_on_optional,
        fail_on_unused=cfg.fail_on_unused,
        fail_on_duplicates=cfg.fail_on_duplicates,
        fail_on_env_drift=cfg.fail_on_env_drift,
        fail_on_suspicious=cfg.fail_on_suspicious,
    )
    passed = not failed

    if args.format == "json":
        rendered = format_json(report)
    elif args.format == "markdown":
        rendered = format_markdown(report, passed=passed)
    elif args.format == "github":
        rendered = format_github_annotations(report)
    elif args.format == "sarif":
        rendered = format_sarif(report)
    else:
        rendered = format_text(report)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
    elif rendered:
        sys.stdout.write(rendered)

    if args.github_annotations and args.format != "github":
        ann = format_github_annotations(report)
        if ann:
            sys.stdout.write(ann)

    if args.step_summary and os.environ.get("GITHUB_STEP_SUMMARY"):
        md = format_markdown(report, passed=passed)
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(md)

    if args.github_output and os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"missing-required={len(report.missing_required)}\n")
            fh.write(f"missing-optional={len(report.missing_optional)}\n")
            fh.write(f"unused-count={len(report.unused_in_code)}\n")
            fh.write(f"duplicate-count={len(report.duplicate_keys)}\n")
            fh.write(f"suspicious-count={len(report.suspicious_example_keys)}\n")
            fh.write(f"passed={'true' if passed else 'false'}\n")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
