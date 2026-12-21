"""Data models for dotenv-drift. Secret values are intentionally NEVER stored."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class KeyReference:
    """A single reference to an environment variable in source code."""

    key: str
    path: str
    line: int
    language: str
    has_default: bool = False
    snippet: str = ""


@dataclass(frozen=True)
class EnvKeyEntry:
    """A key declared in a dotenv file (no value is ever kept)."""

    key: str
    line: int
    source: str
    has_value: bool = False
    suspicious_pattern: str | None = None


@dataclass
class EnvFileReport:
    """Parsed metadata from a dotenv file (keys only, zero secret values)."""

    path: str
    exists: bool
    keys: set[str] = field(default_factory=set)
    entries: list[EnvKeyEntry] = field(default_factory=list)
    duplicates: dict[str, list[int]] = field(default_factory=dict)
    suspicious: list[EnvKeyEntry] = field(default_factory=list)


@dataclass
class MissingKey:
    key: str
    required: bool
    references: list[KeyReference] = field(default_factory=list)


@dataclass
class DriftReport:
    """Complete comparison result. Guaranteed free of secret values."""

    root: str
    example_file: str
    example_exists: bool
    files_scanned: int
    env_file: str | None = None
    env_file_exists: bool = False
    missing_in_example: list[MissingKey] = field(default_factory=list)
    unused_in_code: list[EnvKeyEntry] = field(default_factory=list)
    missing_in_env: list[str] = field(default_factory=list)
    extra_in_env: list[str] = field(default_factory=list)
    duplicate_keys: dict[str, list[int]] = field(default_factory=dict)
    suspicious_example_keys: list[EnvKeyEntry] = field(default_factory=list)
    referenced_keys: dict[str, list[KeyReference]] = field(default_factory=dict)
    ignored_keys: list[str] = field(default_factory=list)
    parse_errors: list[str] = field(default_factory=list)
    version: str = "0.1.0"

    @property
    def missing_required(self) -> list[MissingKey]:
        return [m for m in self.missing_in_example if m.required]

    @property
    def missing_optional(self) -> list[MissingKey]:
        return [m for m in self.missing_in_example if not m.required]

    def has_failure(
        self,
        *,
        fail_on_missing: bool = True,
        fail_on_optional: bool = False,
        fail_on_unused: bool = False,
        fail_on_duplicates: bool = False,
        fail_on_env_drift: bool = True,
        fail_on_suspicious: bool = False,
    ) -> bool:
        if fail_on_missing:
            if fail_on_optional and self.missing_in_example:
                return True
            if not fail_on_optional and self.missing_required:
                return True
        if fail_on_unused and self.unused_in_code:
            return True
        if fail_on_duplicates and self.duplicate_keys:
            return True
        if fail_on_env_drift and self.env_file_exists and (
            self.missing_in_env or self.extra_in_env
        ):
            return True
        if fail_on_suspicious and self.suspicious_example_keys:
            return True
        return False

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "root": self.root,
            "example_file": self.example_file,
            "example_exists": self.example_exists,
            "env_file": self.env_file,
            "env_file_exists": self.env_file_exists,
            "files_scanned": self.files_scanned,
            "summary": {
                "referenced_keys": len(self.referenced_keys),
                "missing_required": len(self.missing_required),
                "missing_optional": len(self.missing_optional),
                "unused_in_code": len(self.unused_in_code),
                "missing_in_env": len(self.missing_in_env),
                "extra_in_env": len(self.extra_in_env),
                "duplicate_keys": len(self.duplicate_keys),
                "suspicious_example_keys": len(self.suspicious_example_keys),
            },
            "missing_in_example": [
                {
                    "key": m.key,
                    "required": m.required,
                    "references": [
                        {
                            "path": r.path,
                            "line": r.line,
                            "language": r.language,
                            "has_default": r.has_default,
                        }
                        for r in m.references
                    ],
                }
                for m in self.missing_in_example
            ],
            "unused_in_code": [
                {"key": e.key, "line": e.line, "source": e.source}
                for e in self.unused_in_code
            ],
            "missing_in_env": list(self.missing_in_env),
            "extra_in_env": list(self.extra_in_env),
            "duplicate_keys": {k: list(v) for k, v in self.duplicate_keys.items()},
            "suspicious_example_keys": [
                {
                    "key": e.key,
                    "line": e.line,
                    "source": e.source,
                    "pattern": e.suspicious_pattern,
                }
                for e in self.suspicious_example_keys
            ],
            "ignored_keys": list(self.ignored_keys),
            "parse_errors": list(self.parse_errors),
        }
