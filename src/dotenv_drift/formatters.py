"""Output formatters: text, json, markdown, github annotations, and SARIF 2.1.0."""

from __future__ import annotations

import json
import os
import sys

from dotenv_drift.models import DriftReport

COMMENT_MARKER = "<!-- dotenv-drift-report -->"


def _use_color() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


def _c(text: str, code: str, enabled: bool) -> str:
    return f"\033[{code}m{text}\033[0m" if enabled else text


def format_text(report: DriftReport, *, color: bool | None = None) -> str:
    use_color = _use_color() if color is None else color
    lines: list[str] = []

    header = f"dotenv-drift · {report.files_scanned} files scanned · {len(report.referenced_keys)} env keys referenced"
    lines.append(_c(header, "1", use_color))

    if not report.example_exists:
        lines.append(
            _c(f"  ! Example file not found: {report.example_file}", "33", use_color)
        )

    if report.missing_in_example:
        lines.append("")
        lines.append(
            _c(f"Missing in {report.example_file} ({len(report.missing_in_example)}):", "31;1", use_color)
        )
        for item in report.missing_in_example:
            tag = _c("required", "31", use_color) if item.required else _c("optional", "33", use_color)
            first = item.references[0]
            extra = f" (+{len(item.references) - 1} more)" if len(item.references) > 1 else ""
            lines.append(f"  - {item.key}  [{tag}]  {first.path}:{first.line}{extra}")

    if report.unused_in_code:
        lines.append("")
        lines.append(
            _c(f"Unused in code ({len(report.unused_in_code)}):", "33;1", use_color)
        )
        for entry in report.unused_in_code:
            lines.append(f"  - {entry.key}  ({entry.source}:{entry.line})")

    if report.env_file_exists and (report.missing_in_env or report.extra_in_env):
        lines.append("")
        lines.append(_c(f"Drift between {report.env_file} and {report.example_file}:", "35;1", use_color))
        for k in report.missing_in_env:
            lines.append(f"  - {k}  [in {report.example_file}, missing in {report.env_file}]")
        for k in report.extra_in_env:
            lines.append(f"  - {k}  [in {report.env_file}, missing in {report.example_file}]")

    if report.duplicate_keys:
        lines.append("")
        lines.append(
            _c(f"Duplicate keys in {report.example_file} ({len(report.duplicate_keys)}):", "33;1", use_color)
        )
        for k, linenos in sorted(report.duplicate_keys.items()):
            lines.append(f"  - {k}  (lines {', '.join(str(n) for n in linenos)})")

    if report.suspicious_example_keys:
        lines.append("")
        lines.append(
            _c(
                f"Possible secret values in {report.example_file} ({len(report.suspicious_example_keys)}):",
                "31;1",
                use_color,
            )
        )
        for entry in report.suspicious_example_keys:
            lines.append(
                f"  - {entry.key}  ({entry.source}:{entry.line}) — looks like {entry.suspicious_pattern} [value redacted]"
            )

    clean = not (
        report.missing_in_example
        or report.unused_in_code
        or report.missing_in_env
        or report.extra_in_env
        or report.duplicate_keys
        or report.suspicious_example_keys
    )
    if clean:
        lines.append(_c("✓ All environment keys are in sync.", "32;1", use_color))

    if report.parse_errors:
        lines.append("")
        lines.append(_c(f"Parse warnings ({len(report.parse_errors)}):", "2", use_color))
        for err in report.parse_errors[:5]:
            lines.append(f"  - {err}")

    return "\n".join(lines) + "\n"


def format_json(report: DriftReport) -> str:
    return json.dumps(report.to_dict(), indent=2) + "\n"


def _esc_md(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def format_markdown(report: DriftReport, *, passed: bool = True) -> str:
    status = "✅ **PASS**" if passed else "❌ **FAIL**"
    lines: list[str] = [
        COMMENT_MARKER,
        "",
        "## 🔐 dotenv-drift Report",
        "",
        f"{status} · **{report.files_scanned}** files scanned · "
        f"**{len(report.referenced_keys)}** keys referenced · "
        f"comparing against `{report.example_file}`",
        "",
    ]

    if not report.example_exists:
        lines.append(f"> ⚠️ Example file `{report.example_file}` was not found.")
        lines.append("")

    if report.missing_in_example:
        lines.append(f"### Missing in `{report.example_file}` ({len(report.missing_in_example)})")
        lines.append("")
        lines.append("| Key | Type | First Reference | Count |")
        lines.append("| :--- | :---: | :--- | :---: |")
        for item in report.missing_in_example:
            badge = "🔴 required" if item.required else "🟡 optional"
            first = item.references[0]
            ref = _esc_md(f"{first.path}:{first.line}")
            lines.append(f"| `{item.key}` | {badge} | `{ref}` | {len(item.references)} |")
        lines.append("")

    if report.unused_in_code:
        lines.append(f"### Unused in code ({len(report.unused_in_code)})")
        lines.append("")
        lines.append("| Key | Location |")
        lines.append("| :--- | :--- |")
        for entry in report.unused_in_code:
            lines.append(f"| `{entry.key}` | `{entry.source}:{entry.line}` |")
        lines.append("")

    if report.env_file_exists and (report.missing_in_env or report.extra_in_env):
        lines.append(f"### Drift: `{report.env_file}` vs `{report.example_file}`")
        lines.append("")
        for k in report.missing_in_env:
            lines.append(f"- `{k}` — in `{report.example_file}`, missing in `{report.env_file}`")
        for k in report.extra_in_env:
            lines.append(f"- `{k}` — in `{report.env_file}`, missing in `{report.example_file}`")
        lines.append("")

    if report.duplicate_keys:
        lines.append(f"### Duplicate keys in `{report.example_file}`")
        lines.append("")
        for k, linenos in sorted(report.duplicate_keys.items()):
            lines.append(f"- `{k}` — lines {', '.join(str(n) for n in linenos)}")
        lines.append("")

    if report.suspicious_example_keys:
        lines.append(f"### ⚠️ Possible secrets in `{report.example_file}`")
        lines.append("")
        for entry in report.suspicious_example_keys:
            lines.append(
                f"- `{entry.key}` (`{entry.source}:{entry.line}`) — matches {entry.suspicious_pattern} *(value never read/printed)*"
            )
        lines.append("")

    if not (
        report.missing_in_example
        or report.unused_in_code
        or report.missing_in_env
        or report.extra_in_env
        or report.duplicate_keys
        or report.suspicious_example_keys
    ):
        lines.append("✨ Everything is in sync — zero missing or unused keys found.")
        lines.append("")

    lines.append(
        '<sub>Scanned by <a href="https://github.com/rishibanota/dotenv-drift">dotenv-drift</a> '
        "— zero dependencies, secret values are never stored or printed.</sub>"
    )
    return "\n".join(lines) + "\n"


def format_github_annotations(report: DriftReport) -> str:
    """Emit GitHub Actions workflow commands for inline PR diff annotations."""
    lines: list[str] = []
    for item in report.missing_in_example:
        first = item.references[0]
        level = "error" if item.required else "warning"
        kind = "Required" if item.required else "Optional"
        lines.append(
            f"::{level} file={first.path},line={first.line},title=Missing env key::"
            f"{kind} env var '{item.key}' is missing from {report.example_file}"
        )
    for entry in report.unused_in_code:
        lines.append(
            f"::warning file={entry.source},line={entry.line},title=Unused env key::"
            f"Env var '{entry.key}' in {report.example_file} is not referenced in scanned code"
        )
    for key, linenos in sorted(report.duplicate_keys.items()):
        lines.append(
            f"::warning file={report.example_file},line={linenos[0]},title=Duplicate env key::"
            f"Env var '{key}' is defined multiple times (lines {', '.join(str(n) for n in linenos)})"
        )
    for entry in report.suspicious_example_keys:
        lines.append(
            f"::error file={entry.source},line={entry.line},title=Possible secret in example file::"
            f"'{entry.key}' matches {entry.suspicious_pattern} (value redacted)"
        )
    return ("\n".join(lines) + "\n") if lines else ""


def format_sarif(report: DriftReport) -> str:
    """Emit SARIF 2.1.0 for GitHub Code Scanning / Security tab."""
    rules = [
        {
            "id": "missing-required-env",
            "shortDescription": {"text": "Required environment variable missing from example file"},
            "defaultConfiguration": {"level": "error"},
        },
        {
            "id": "missing-optional-env",
            "shortDescription": {"text": "Optional environment variable missing from example file"},
            "defaultConfiguration": {"level": "warning"},
        },
        {
            "id": "unused-env-key",
            "shortDescription": {"text": "Environment variable in example file not referenced in code"},
            "defaultConfiguration": {"level": "note"},
        },
        {
            "id": "duplicate-env-key",
            "shortDescription": {"text": "Duplicate environment variable key in example file"},
            "defaultConfiguration": {"level": "warning"},
        },
        {
            "id": "possible-secret-in-example",
            "shortDescription": {"text": "Example file key looks like a real secret"},
            "defaultConfiguration": {"level": "error"},
        },
    ]

    results = []
    for item in report.missing_in_example:
        first = item.references[0]
        rule_id = "missing-required-env" if item.required else "missing-optional-env"
        level = "error" if item.required else "warning"
        results.append({
            "ruleId": rule_id,
            "level": level,
            "message": {"text": f"'{item.key}' is referenced in code but missing from {report.example_file}."},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": first.path},
                    "region": {"startLine": first.line},
                }
            }],
        })

    for entry in report.unused_in_code:
        results.append({
            "ruleId": "unused-env-key",
            "level": "note",
            "message": {"text": f"'{entry.key}' in {report.example_file} is unused in scanned code."},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": entry.source},
                    "region": {"startLine": entry.line},
                }
            }],
        })

    for key, linenos in sorted(report.duplicate_keys.items()):
        results.append({
            "ruleId": "duplicate-env-key",
            "level": "warning",
            "message": {"text": f"'{key}' is duplicated in {report.example_file} (lines {', '.join(str(n) for n in linenos)})."},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": report.example_file},
                    "region": {"startLine": linenos[0]},
                }
            }],
        })

    for entry in report.suspicious_example_keys:
        results.append({
            "ruleId": "possible-secret-in-example",
            "level": "error",
            "message": {"text": f"'{entry.key}' in {report.example_file} matches {entry.suspicious_pattern} (value redacted)."},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": entry.source},
                    "region": {"startLine": entry.line},
                }
            }],
        })

    sarif = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {
                "driver": {
                    "name": "dotenv-drift",
                    "version": report.version,
                    "informationUri": "https://github.com/rishibanota/dotenv-drift",
                    "rules": rules,
                }
            },
            "results": results,
        }],
    }
    return json.dumps(sarif, indent=2) + "\n"
