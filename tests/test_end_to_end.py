"""End-to-end tests for diffing, sync, config, formatters, CLI, and privacy."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import yaml

from dotenv_drift.cli import main as cli_main
from dotenv_drift.config import load_config
from dotenv_drift.differ import run_check, sync_example_file
from dotenv_drift.formatters import (
    COMMENT_MARKER,
    format_github_annotations,
    format_json,
    format_markdown,
    format_sarif,
    format_text,
)


def _make_sample_repo(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir(parents=True, exist_ok=True)
    (tmp_path / "src" / "app.py").write_text(
        "import os\n"
        "DB = os.environ['DATABASE_URL']\n"
        "SECRET = os.environ['STRIPE_KEY']\n"
        "LEVEL = os.getenv('LOG_LEVEL', 'info')\n"
        "CI_FLAG = os.getenv('CI')\n",
        encoding="utf-8",
    )
    (tmp_path / ".env.example").write_text(
        "DATABASE_URL=postgres://localhost/dev\n"
        "UNUSED_KEY=abc\n"
        "DATABASE_URL=postgres://dup\n",
        encoding="utf-8",
    )
    return tmp_path


def test_diff_and_all_formatters_never_leak_secrets(tmp_path: Path):
    repo = _make_sample_repo(tmp_path)
    secret_canary = "SUPER_PRIVATE_CANARY_987654321"
    (repo / ".env").write_text(
        f"DATABASE_URL={secret_canary}\nEXTRA_LOCAL_KEY={secret_canary}\n",
        encoding="utf-8",
    )

    cfg = load_config(repo, overrides={"env_file": ".env"})
    report = run_check(cfg)

    assert [m.key for m in report.missing_required] == ["STRIPE_KEY"]
    assert [m.key for m in report.missing_optional] == ["LOG_LEVEL"]
    assert [e.key for e in report.unused_in_code] == ["UNUSED_KEY"]
    assert report.missing_in_env == ["UNUSED_KEY"]
    assert report.extra_in_env == ["EXTRA_LOCAL_KEY"]
    assert report.duplicate_keys == {"DATABASE_URL": [1, 3]}
    assert "CI" in report.ignored_keys

    outputs = [
        format_text(report, color=False),
        format_json(report),
        format_markdown(report, passed=False),
        format_github_annotations(report),
        format_sarif(report),
    ]
    for out in outputs:
        assert secret_canary not in out

    assert COMMENT_MARKER in outputs[2]
    assert "::error file=src/app.py,line=3" in outputs[3]
    sarif_obj = json.loads(outputs[4])
    assert sarif_obj["version"] == "2.1.0"
    assert len(sarif_obj["runs"][0]["results"]) >= 4
    json_obj = json.loads(outputs[1])
    assert json_obj["summary"]["missing_required"] == 1


def test_sync_appends_stubs_and_is_idempotent(tmp_path: Path):
    repo = _make_sample_repo(tmp_path)
    cfg = load_config(repo)
    report = run_check(cfg)
    added = sync_example_file(report, repo)
    assert added == ["STRIPE_KEY", "LOG_LEVEL"]

    updated = (repo / ".env.example").read_text(encoding="utf-8")
    assert "DATABASE_URL=postgres://localhost/dev" in updated
    assert "STRIPE_KEY=" in updated
    assert "LOG_LEVEL=" in updated

    report2 = run_check(cfg)
    assert report2.missing_in_example == []
    assert sync_example_file(report2, repo) == []


def test_config_from_toml_and_pyproject(tmp_path: Path):
    (tmp_path / ".dotenv-drift.toml").write_text(
        '[dotenv-drift]\nignore = ["CUSTOM_*"]\nfail_on_unused = true\n',
        encoding="utf-8",
    )
    cfg = load_config(tmp_path)
    assert cfg.is_ignored_key("CUSTOM_FOO") is True
    assert cfg.fail_on_unused is True

    sub = tmp_path / "pyproj"
    sub.mkdir()
    (sub / "pyproject.toml").write_text(
        '[tool.dotenv-drift]\nexample = ".env.sample"\nexclude = ["legacy/*"]\n',
        encoding="utf-8",
    )
    cfg2 = load_config(sub)
    assert cfg2.example_file == ".env.sample"
    assert cfg2.is_excluded_path("legacy/old.py") is True


def test_toml_fallback_parser(tmp_path: Path, monkeypatch):
    import sys

    from dotenv_drift import config as config_mod

    toml_file = tmp_path / ".dotenv-drift.toml"
    toml_file.write_text(
        '# comment\n'
        '[dotenv-drift]\n'
        'example = ".env.tpl"\n'
        'fail_on_unused = true\n'
        'max_file_bytes = 50000\n'
        'ignore = ["FOO_*", "BAR"]\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "version_info", (3, 10, 0, "final", 0))
    parsed = config_mod._load_toml(toml_file)
    sec = parsed["dotenv-drift"]
    assert sec["example"] == ".env.tpl"
    assert sec["fail_on_unused"] is True
    assert sec["max_file_bytes"] == 50000
    assert sec["ignore"] == ["FOO_*", "BAR"]


def test_cli_exit_codes_github_outputs_and_init(tmp_path: Path, monkeypatch, capsys):
    repo = _make_sample_repo(tmp_path)
    summary_file = tmp_path / "summary.md"
    gh_out = tmp_path / "gh_out.txt"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_file))
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh_out))

    # Missing required key -> exit 1
    rc = cli_main([
        str(repo),
        "--format", "markdown",
        "--step-summary",
        "--github-output",
    ])
    assert rc == 1
    assert summary_file.is_file()
    out_txt = gh_out.read_text(encoding="utf-8")
    assert "passed=false" in out_txt
    assert "missing-required=1" in out_txt

    # --no-fail -> exit 0
    assert cli_main([str(repo), "--no-fail"]) == 0

    # --sync fixes missing keys -> next run passes exit 0
    assert cli_main([str(repo), "--sync"]) == 0
    assert cli_main([str(repo)]) == 0

    # --fail-on-unused catches UNUSED_KEY
    assert cli_main([str(repo), "--fail-on-unused"]) == 1

    # --init creates config once and refuses overwrite
    empty_dir = tmp_path / "newproj"
    empty_dir.mkdir()
    assert cli_main([str(empty_dir), "--init"]) == 0
    assert (empty_dir / ".dotenv-drift.toml").is_file()
    assert cli_main([str(empty_dir), "--init"]) == 2

    # Missing directory -> exit 2
    assert cli_main([str(tmp_path / "missing-dir")]) == 2
    captured = capsys.readouterr()
    assert "directory not found" in captured.err


def test_cli_suspicious_example_secret_redacted(tmp_path: Path, capsys):
    canary = "sk-proj-999999999999999999999999999999"
    (tmp_path / ".env.example").write_text(f"OPENAI_API_KEY={canary}\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("import os\nos.environ['OPENAI_API_KEY']\n", encoding="utf-8")

    rc = cli_main([str(tmp_path), "--fail-on-suspicious"])
    assert rc == 1
    captured = capsys.readouterr()
    assert "OPENAI_API_KEY" in captured.out
    assert "redacted" in captured.out
    assert canary not in captured.out
    assert canary not in captured.err


def test_action_and_workflows_valid_yaml_and_bash():
    repo_root = Path(__file__).resolve().parent.parent
    action_path = repo_root / "action.yml"
    action = yaml.safe_load(action_path.read_text(encoding="utf-8"))
    assert action["runs"]["using"] == "composite"
    assert len(action["description"]) < 125
    for step in action["runs"]["steps"]:
        if "run" in step and step.get("shell") == "bash":
            subprocess.run(["bash", "-n"], input=step["run"], text=True, check=True)

    for wf in (repo_root / ".github" / "workflows").glob("*.yml"):
        data = yaml.safe_load(wf.read_text(encoding="utf-8"))
        assert "jobs" in data
