"""Dotenv file parser. Secret values are discarded immediately after checking."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from dotenv_drift.models import EnvFileReport, EnvKeyEntry

_KEY_LINE_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")

# High-confidence secret value patterns checked ONLY on template/example files.
# The matched value is NEVER stored, returned, or logged.
_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OpenAI/API secret key (sk-...)", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_\-]{20,}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{25,}\b")),
    ("GitHub fine-grained token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}\b")),
    ("AWS access key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b")),
    ("Stripe live key", re.compile(r"\bsk_live_[0-9A-Za-z]{20,}\b")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)

_PLACEHOLDER_HINTS = (
    "your_",
    "your-",
    "example",
    "changeme",
    "change_me",
    "placeholder",
    "replace_me",
    "dummy",
    "fake",
    "xxxx",
    "0000",
    "<",
)


def _strip_quotes(raw_value: str) -> str:
    val = raw_value.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1].strip()
    # Strip trailing inline comment for unquoted values (foo=bar # comment)
    if " #" in val:
        val = val.split(" #", 1)[0].strip()
    return val


def _detect_suspicious(value: str) -> str | None:
    if not value:
        return None
    lower = value.lower()
    if any(hint in lower for hint in _PLACEHOLDER_HINTS):
        return None
    for label, pattern in _SECRET_PATTERNS:
        if pattern.search(value):
            return label
    return None


def parse_env_file(
    path: Path,
    *,
    source_label: str | None = None,
    check_secrets: bool = False,
) -> EnvFileReport:
    """Parse key names and line numbers from a dotenv file.

    Guarantee: raw values are never retained on the returned report object.
    """
    label = source_label or path.name
    if not path.is_file():
        return EnvFileReport(path=label, exists=False)

    content = path.read_text(encoding="utf-8", errors="replace")
    entries: list[EnvKeyEntry] = []
    line_map: dict[str, list[int]] = defaultdict(list)
    suspicious: list[EnvKeyEntry] = []

    for lineno, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _KEY_LINE_RE.match(line)
        if not match:
            continue
        key = match.group(1)
        clean_value = _strip_quotes(match.group(2))
        has_value = bool(clean_value)
        suspicious_label = _detect_suspicious(clean_value) if check_secrets else None
        # Discard `clean_value` immediately — never attach it to any object.
        del clean_value

        entry = EnvKeyEntry(
            key=key,
            line=lineno,
            source=label,
            has_value=has_value,
            suspicious_pattern=suspicious_label,
        )
        entries.append(entry)
        line_map[key].append(lineno)
        if suspicious_label:
            suspicious.append(entry)

    duplicates = {k: lines for k, lines in line_map.items() if len(lines) > 1}
    return EnvFileReport(
        path=label,
        exists=True,
        keys=set(line_map.keys()),
        entries=entries,
        duplicates=duplicates,
        suspicious=suspicious,
    )
