"""Tests for dotenv file parsing and secret-value redaction guarantees."""

from __future__ import annotations

from pathlib import Path

from dotenv_drift.env_parser import parse_env_file


def test_parse_keys_quotes_export_comments_and_duplicates(tmp_path: Path):
    env_file = tmp_path / ".env.example"
    env_file.write_text(
        """# Database
export DATABASE_URL="postgres://localhost/app"
REDIS_URL='redis://localhost:6379'
API_KEY= # inline comment
DATABASE_URL=postgres://other
INVALID LINE WITHOUT EQUALS
""",
        encoding="utf-8",
    )
    report = parse_env_file(env_file, check_secrets=True)
    assert report.exists is True
    assert report.keys == {"DATABASE_URL", "REDIS_URL", "API_KEY"}
    assert report.duplicates == {"DATABASE_URL": [2, 5]}
    assert report.suspicious == []
    # Guarantee no value fields exist anywhere on entries
    for entry in report.entries:
        assert not hasattr(entry, "value")


def test_detects_real_secret_pattern_without_storing_secret(tmp_path: Path):
    canary = "sk-proj-ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890"
    env_file = tmp_path / ".env.example"
    env_file.write_text(
        f"OPENAI_API_KEY={canary}\n"
        "SAFE_PLACEHOLDER=your_api_key_here\n"
        "GITHUB_TOK=ghp_123456789012345678901234567890123456\n",
        encoding="utf-8",
    )
    report = parse_env_file(env_file, check_secrets=True)
    keys = [e.key for e in report.suspicious]
    assert keys == ["OPENAI_API_KEY", "GITHUB_TOK"]
    assert canary not in repr(report)
    assert "ghp_1234567890" not in repr(report)


def test_missing_file_returns_nonexistent_report(tmp_path: Path):
    report = parse_env_file(tmp_path / "does-not-exist.env")
    assert report.exists is False
    assert report.keys == set()
    assert report.entries == []
