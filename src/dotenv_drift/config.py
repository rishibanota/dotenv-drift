"""Configuration loader and sensible defaults for dotenv-drift."""

from __future__ import annotations

import fnmatch
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_EXCLUDE_DIRS: frozenset[str] = frozenset({
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".venv",
    "venv",
    ".virtualenv",
    "virtualenv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".astro",
    ".svelte-kit",
    ".output",
    ".wrangler",
    "target",
    "vendor",
    "coverage",
    ".idea",
    ".vscode",
    "htmlcov",
    "egg-info",
})

DEFAULT_EXCLUDE_GLOBS: tuple[str, ...] = (
    "*.min.js",
    "*.min.css",
    "*.bundle.js",
    "*.map",
    "*.lock",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "bun.lock",
    "bun.lockb",
    "poetry.lock",
    "Cargo.lock",
    "composer.lock",
    "Gemfile.lock",
)

# Runtime/OS/CI globals that almost never belong in .env.example
DEFAULT_IGNORE_KEYS: frozenset[str] = frozenset({
    "PATH",
    "HOME",
    "PWD",
    "OLDPWD",
    "USER",
    "LOGNAME",
    "SHELL",
    "TERM",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TMPDIR",
    "TEMP",
    "TMP",
    "HOSTNAME",
    "SHLVL",
    "IFS",
    "OPTIND",
    "OPTARG",
    "CI",
    "GITHUB_ACTIONS",
    "GITHUB_SHA",
    "GITHUB_REF",
    "GITHUB_REF_NAME",
    "GITHUB_REPOSITORY",
    "GITHUB_WORKSPACE",
    "GITHUB_EVENT_NAME",
    "GITHUB_EVENT_PATH",
    "GITHUB_RUN_ID",
    "GITHUB_RUN_NUMBER",
    "GITHUB_OUTPUT",
    "GITHUB_STEP_SUMMARY",
    "GITHUB_ENV",
    "RUNNER_TEMP",
    "RUNNER_OS",
    "VIRTUAL_ENV",
    "PYTHONPATH",
    "PYTHONDONTWRITEBYTECODE",
    "PYTHONUNBUFFERED",
    "NODE_ENV",
    "NO_COLOR",
    "FORCE_COLOR",
    "TZ",
})

DEFAULT_EXAMPLE_CANDIDATES: tuple[str, ...] = (
    ".env.example",
    ".env.sample",
    ".env.template",
    "env.example",
)


@dataclass
class Config:
    root: Path = Path(".")
    example_file: str = ".env.example"
    env_file: str | None = None
    exclude: list[str] = field(default_factory=list)
    ignore: set[str] = field(default_factory=set)
    use_default_ignores: bool = True
    include_tests: bool = False
    fail_on_missing: bool = True
    fail_on_optional: bool = False
    fail_on_unused: bool = False
    fail_on_duplicates: bool = False
    fail_on_env_drift: bool = True
    fail_on_suspicious: bool = False
    check_example_secrets: bool = True
    max_file_bytes: int = 1_048_576  # 1 MiB

    @property
    def effective_ignore(self) -> frozenset[str]:
        if self.use_default_ignores:
            return DEFAULT_IGNORE_KEYS | self.ignore
        return frozenset(self.ignore)

    def is_ignored_key(self, key: str) -> bool:
        for pat in self.effective_ignore:
            if any(ch in pat for ch in "*?["):
                if fnmatch.fnmatch(key, pat):
                    return True
            elif key == pat:
                return True
        return False

    def is_excluded_path(self, rel_posix: str) -> bool:
        parts = rel_posix.split("/")
        if any(p in DEFAULT_EXCLUDE_DIRS or p.endswith(".egg-info") for p in parts[:-1]):
            return True
        name = parts[-1]
        for glob in DEFAULT_EXCLUDE_GLOBS:
            if fnmatch.fnmatch(name, glob):
                return True
        for glob in self.exclude:
            g = glob.replace("\\", "/").lstrip("./")
            if g.endswith("/"):
                if rel_posix.startswith(g) or f"/{g}" in f"/{rel_posix}":
                    return True
            elif fnmatch.fnmatch(rel_posix, g) or fnmatch.fnmatch(name, g):
                return True
        return False


def _load_toml(path: Path) -> dict[str, Any]:
    """Load TOML using stdlib tomllib (3.11+) or a minimal subset parser (3.9-3.10)."""
    text = path.read_text(encoding="utf-8")
    if sys.version_info >= (3, 11):
        import tomllib

        return tomllib.loads(text)

    # Minimal TOML fallback supporting sections, strings, bools, ints, and string lists.
    root: dict[str, Any] = {}
    current = root
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            target = root
            for part in section.split("."):
                target = target.setdefault(part.strip(), {})
            current = target
            continue
        if "=" not in line:
            continue
        k, v = (p.strip() for p in line.split("=", 1))
        if v.lower() in ("true", "false"):
            current[k] = v.lower() == "true"
        elif v.startswith("[") and v.endswith("]"):
            inner = v[1:-1].strip()
            items = []
            if inner:
                for item in inner.split(","):
                    it = item.strip().strip('"').strip("'")
                    if it:
                        items.append(it)
            current[k] = items
        elif (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
            current[k] = v[1:-1]
        elif v.isdigit():
            current[k] = int(v)
    return root


def detect_example_file(root: Path, explicit: str | None = None) -> str:
    if explicit:
        return explicit
    for candidate in DEFAULT_EXAMPLE_CANDIDATES:
        if (root / candidate).is_file():
            return candidate
    return ".env.example"


def load_config(
    root: Path,
    *,
    config_path: Path | None = None,
    overrides: dict[str, Any] | None = None,
) -> Config:
    root = root.resolve()
    raw: dict[str, Any] = {}

    if config_path is not None:
        if config_path.is_file():
            data = _load_toml(config_path)
            raw = data.get("dotenv-drift") or data.get("tool", {}).get("dotenv-drift") or data
    else:
        for name in (".dotenv-drift.toml", "dotenv-drift.toml"):
            candidate = root / name
            if candidate.is_file():
                data = _load_toml(candidate)
                raw = data.get("dotenv-drift") or data
                break
        else:
            pyproject = root / "pyproject.toml"
            if pyproject.is_file():
                data = _load_toml(pyproject)
                raw = data.get("tool", {}).get("dotenv-drift", {}) or {}

    if not isinstance(raw, dict):
        raw = {}

    cfg = Config(
        root=root,
        example_file=detect_example_file(root, raw.get("example") or raw.get("example_file")),
        env_file=raw.get("env_file"),
        exclude=list(raw.get("exclude") or []),
        ignore=set(raw.get("ignore") or []),
        use_default_ignores=bool(raw.get("use_default_ignores", True)),
        include_tests=bool(raw.get("include_tests", False)),
        fail_on_missing=bool(raw.get("fail_on_missing", True)),
        fail_on_optional=bool(raw.get("fail_on_optional", False)),
        fail_on_unused=bool(raw.get("fail_on_unused", False)),
        fail_on_duplicates=bool(raw.get("fail_on_duplicates", False)),
        fail_on_env_drift=bool(raw.get("fail_on_env_drift", True)),
        fail_on_suspicious=bool(raw.get("fail_on_suspicious", False)),
        check_example_secrets=bool(raw.get("check_example_secrets", True)),
        max_file_bytes=int(raw.get("max_file_bytes", 1_048_576)),
    )

    if overrides:
        for k, v in overrides.items():
            if v is None:
                continue
            if k == "exclude":
                cfg.exclude.extend(v)
            elif k == "ignore":
                cfg.ignore.update(v)
            elif hasattr(cfg, k):
                setattr(cfg, k, v)

    return cfg
