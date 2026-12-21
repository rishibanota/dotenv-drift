"""Core diffing logic and safe .env.example stub synchronization."""

from __future__ import annotations

from pathlib import Path

from dotenv_drift import __version__
from dotenv_drift.config import Config
from dotenv_drift.env_parser import parse_env_file
from dotenv_drift.models import DriftReport, MissingKey
from dotenv_drift.scanner import scan_repository


def run_check(cfg: Config) -> DriftReport:
    """Run a full drift check. Never stores or exposes secret values."""
    example_path = cfg.root / cfg.example_file
    example = parse_env_file(
        example_path,
        source_label=cfg.example_file,
        check_secrets=cfg.check_example_secrets,
    )

    env_report = None
    if cfg.env_file:
        env_path = cfg.root / cfg.env_file
        # Never run secret-pattern checks on a real .env file — it's supposed to hold secrets.
        env_report = parse_env_file(env_path, source_label=cfg.env_file, check_secrets=False)

    all_refs, files_scanned, parse_errors = scan_repository(cfg)

    ignored_keys: list[str] = []
    active_refs = {}
    for key, refs in sorted(all_refs.items()):
        if cfg.is_ignored_key(key):
            ignored_keys.append(key)
        else:
            active_refs[key] = refs

    missing_in_example: list[MissingKey] = []
    for key, refs in active_refs.items():
        if key not in example.keys:
            required = any(not r.has_default for r in refs)
            missing_in_example.append(MissingKey(key=key, required=required, references=refs))

    # Required missing keys first, then alphabetical
    missing_in_example.sort(key=lambda m: (not m.required, m.key))

    unused_in_code = [
        entry
        for entry in example.entries
        if entry.key not in active_refs and not cfg.is_ignored_key(entry.key)
    ]
    # Deduplicate unused entries by key (keep first line)
    seen_unused: set[str] = set()
    unique_unused = []
    for entry in unused_in_code:
        if entry.key not in seen_unused:
            seen_unused.add(entry.key)
            unique_unused.append(entry)

    missing_in_env: list[str] = []
    extra_in_env: list[str] = []
    if env_report and env_report.exists:
        missing_in_env = sorted(
            k for k in (example.keys - env_report.keys) if not cfg.is_ignored_key(k)
        )
        extra_in_env = sorted(
            k for k in (env_report.keys - example.keys) if not cfg.is_ignored_key(k)
        )

    return DriftReport(
        root=str(cfg.root),
        example_file=cfg.example_file,
        example_exists=example.exists,
        files_scanned=files_scanned,
        env_file=cfg.env_file,
        env_file_exists=bool(env_report and env_report.exists),
        missing_in_example=missing_in_example,
        unused_in_code=unique_unused,
        missing_in_env=missing_in_env,
        extra_in_env=extra_in_env,
        duplicate_keys=example.duplicates,
        suspicious_example_keys=example.suspicious,
        referenced_keys=active_refs,
        ignored_keys=sorted(ignored_keys),
        parse_errors=parse_errors,
        version=__version__,
    )


def sync_example_file(report: DriftReport, root: Path, *, with_hints: bool = True) -> list[str]:
    """Append missing key stubs (`KEY=`) to the example file without altering existing lines."""
    if not report.missing_in_example:
        return []

    target = root / report.example_file
    added: list[str] = []
    lines: list[str] = []

    if target.is_file():
        existing = target.read_text(encoding="utf-8", errors="replace")
        if existing and not existing.endswith("\n"):
            lines.append("")
        if existing:
            lines.append("")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        existing = ""

    lines.append("# Added by dotenv-drift")
    for item in report.missing_in_example:
        if with_hints and item.references:
            first = item.references[0]
            req = "required" if item.required else "optional"
            lines.append(f"# {req} — used in {first.path}:{first.line}")
        lines.append(f"{item.key}=")
        added.append(item.key)

    payload = existing + ("\n".join(lines) + "\n")
    target.write_text(payload, encoding="utf-8")
    return added
