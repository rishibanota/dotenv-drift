"""Multi-language source scanner for environment variable references."""

from __future__ import annotations

import ast
import os
import re
from pathlib import Path

from dotenv_drift.config import DEFAULT_EXCLUDE_DIRS, Config
from dotenv_drift.models import KeyReference

_VALID_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_UPPER_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,}$")

_TEST_FILE_RE = re.compile(
    r"(^|/)(tests?|__tests__|spec|specs)/|"
    r"(^|/)(test_[^/]+\.py|[^/]+_test\.(py|go|rb)|[^/]+\.(test|spec)\.[jt]sx?)$",
    re.IGNORECASE,
)

# Extension -> language mapping
_EXT_LANG: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "typescript",
    ".astro": "typescript",
    ".svelte": "typescript",
    ".vue": "typescript",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".sh": "shell",
    ".bash": "shell",
    ".zsh": "shell",
}

_COMPOSE_RE = re.compile(r"^(docker-)?compose(\.[^.]+)?\.ya?ml$", re.IGNORECASE)
_DOCKERFILE_RE = re.compile(r"^Dockerfile(\..+)?$|^.+\.Dockerfile$", re.IGNORECASE)

# CGI/server variables in PHP $_SERVER that are NOT app .env vars
_PHP_SERVER_IGNORES: frozenset[str] = frozenset({
    "REQUEST_METHOD", "REQUEST_URI", "QUERY_STRING", "HTTP_HOST",
    "HTTP_USER_AGENT", "HTTP_ACCEPT", "HTTP_REFERER", "HTTP_AUTHORIZATION",
    "CONTENT_TYPE", "CONTENT_LENGTH", "REMOTE_ADDR", "SERVER_NAME",
    "SERVER_PORT", "SERVER_PROTOCOL", "SCRIPT_NAME", "SCRIPT_FILENAME",
    "DOCUMENT_ROOT", "PHP_SELF", "HTTPS", "argv", "argc",
})


# ---------------------------------------------------------------------------
# Comment stripping (preserves line numbers and string literals)
# ---------------------------------------------------------------------------
_JS_COMMENT_RE = re.compile(
    r"""
    (?P<str>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)
    | (?P<line>//[^\n]*)
    | (?P<block>/\*[\s\S]*?\*/)
    """,
    re.VERBOSE,
)

_HASH_COMMENT_RE = re.compile(
    r"""
    (?P<str>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')
    | (?P<comment>\#[^\n]*)
    """,
    re.VERBOSE,
)


def _strip_c_comments(text: str) -> str:
    def repl(m: re.Match[str]) -> str:
        if m.group("str") is not None:
            return m.group("str")
        seg = m.group("block") or m.group("line") or ""
        return "\n" * seg.count("\n")

    return _JS_COMMENT_RE.sub(repl, text)


def _strip_hash_comments(text: str) -> str:
    def repl(m: re.Match[str]) -> str:
        if m.group("str") is not None:
            return m.group("str")
        return ""

    return _HASH_COMMENT_RE.sub(repl, text)


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


# ---------------------------------------------------------------------------
# Python AST scanner
# ---------------------------------------------------------------------------
def _scan_python(text: str, rel_path: str) -> tuple[list[KeyReference], str | None]:
    refs: list[KeyReference] = []
    try:
        tree = ast.parse(text, filename=rel_path)
    except SyntaxError as exc:
        return refs, f"{rel_path}:{exc.lineno}: {exc.msg}"

    # Track aliases imported from os / env libraries
    os_aliases: set[str] = set()
    environ_aliases: set[str] = set()
    getenv_aliases: set[str] = set()
    helper_aliases: set[str] = set()  # python-decouple config(), environs, etc.

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "os":
                    os_aliases.add(alias.asname or "os")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                bound = alias.asname or alias.name
                if mod == "os":
                    if alias.name == "environ":
                        environ_aliases.add(bound)
                    elif alias.name == "getenv":
                        getenv_aliases.add(bound)
                elif mod == "decouple" and alias.name == "config":
                    helper_aliases.add(bound)
                elif mod in ("environ", "starlette.config") and alias.name in ("Env", "Config"):
                    helper_aliases.add(bound)

    def is_environ_expr(expr: ast.AST) -> bool:
        if isinstance(expr, ast.Name) and expr.id in environ_aliases:
            return True
        if (
            isinstance(expr, ast.Attribute)
            and expr.attr == "environ"
            and isinstance(expr.value, ast.Name)
            and expr.value.id in os_aliases
        ):
            return True
        return False

    def is_getenv_call(func: ast.AST) -> bool:
        if isinstance(func, ast.Name) and func.id in getenv_aliases:
            return True
        if (
            isinstance(func, ast.Attribute)
            and func.attr == "getenv"
            and isinstance(func.value, ast.Name)
            and func.value.id in os_aliases
        ):
            return True
        return False

    def const_str(node: ast.AST | None) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            val = node.value.strip()
            if _VALID_KEY_RE.match(val):
                return val
        return None

    def add(key: str, lineno: int, has_default: bool) -> None:
        refs.append(KeyReference(
            key=key,
            path=rel_path,
            line=lineno,
            language="python",
            has_default=has_default,
        ))

    for node in ast.walk(tree):
        # os.environ["KEY"]
        if isinstance(node, ast.Subscript) and is_environ_expr(node.value):
            key = const_str(node.slice)
            if key:
                add(key, node.lineno, has_default=False)

        # "KEY" in os.environ / "KEY" not in os.environ
        elif isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
            if isinstance(node.ops[0], (ast.In, ast.NotIn)) and is_environ_expr(node.comparators[0]):
                key = const_str(node.left)
                if key:
                    add(key, node.lineno, has_default=True)

        elif isinstance(node, ast.Call):
            func = node.func
            # os.getenv("KEY", default=...)
            if is_getenv_call(func) and node.args:
                key = const_str(node.args[0])
                if key:
                    has_default = len(node.args) >= 2 or any(
                        kw.arg == "default" for kw in node.keywords
                    )
                    add(key, node.lineno, has_default=has_default)

            # os.environ.get("KEY", default) / setdefault / pop
            elif (
                isinstance(func, ast.Attribute)
                and func.attr in ("get", "setdefault", "pop")
                and is_environ_expr(func.value)
                and node.args
            ):
                key = const_str(node.args[0])
                if key:
                    has_default = len(node.args) >= 2 or any(
                        kw.arg == "default" for kw in node.keywords
                    )
                    add(key, node.lineno, has_default=has_default)

            # decouple.config("KEY", default=...)
            elif isinstance(func, ast.Name) and func.id in helper_aliases and node.args:
                key = const_str(node.args[0])
                if key:
                    has_default = len(node.args) >= 2 or any(
                        kw.arg == "default" for kw in node.keywords
                    )
                    add(key, node.lineno, has_default=has_default)

    return refs, None


# ---------------------------------------------------------------------------
# JS / TS / Vite / Astro / Deno / Bun scanner
# ---------------------------------------------------------------------------
_JS_DOT_RE = re.compile(
    r"\b(?:process\.env|import\.meta\.env|Bun\.env)\??\.([A-Za-z_][A-Za-z0-9_]*)"
)
_JS_BRACKET_RE = re.compile(
    r"""\b(?:process\.env|import\.meta\.env|Bun\.env)\s*\[\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*\]"""
)
_DENO_GET_RE = re.compile(
    r"""\bDeno\.env\.get\(\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*\)"""
)
_JS_DESTRUCT_RE = re.compile(
    r"""\{([^{};]+)\}\s*=\s*(?:process\.env|import\.meta\.env|Bun\.env)\b"""
)
_JS_DEFAULT_TAIL_RE = re.compile(r"^\s*(?:\?\?|\|\|)")


def _scan_js_ts(text: str, rel_path: str, lang: str) -> list[KeyReference]:
    cleaned = _strip_c_comments(text)
    refs: list[KeyReference] = []

    for pat in (_JS_DOT_RE, _JS_BRACKET_RE):
        for m in pat.finditer(cleaned):
            key = m.group(1)
            if not _VALID_KEY_RE.match(key):
                continue
            tail = cleaned[m.end():m.end() + 12]
            has_default = bool(_JS_DEFAULT_TAIL_RE.match(tail))
            refs.append(KeyReference(
                key=key, path=rel_path, line=_line_of(cleaned, m.start()),
                language=lang, has_default=has_default,
            ))

    for m in _DENO_GET_RE.finditer(cleaned):
        key = m.group(1)
        tail = cleaned[m.end():m.end() + 12]
        refs.append(KeyReference(
            key=key, path=rel_path, line=_line_of(cleaned, m.start()),
            language=lang, has_default=bool(_JS_DEFAULT_TAIL_RE.match(tail)),
        ))

    for m in _JS_DESTRUCT_RE.finditer(cleaned):
        body = m.group(1)
        base_offset = m.start(1)
        cursor = 0
        for part in body.split(","):
            seg = part.strip()
            part_pos = body.find(part, cursor)
            cursor = part_pos + len(part) if part_pos >= 0 else cursor
            if not seg or seg.startswith("..."):
                continue
            has_default = "=" in seg
            lhs = seg.split("=", 1)[0].split(":", 1)[0].strip()
            if _VALID_KEY_RE.match(lhs):
                refs.append(KeyReference(
                    key=lhs, path=rel_path,
                    line=_line_of(cleaned, base_offset + max(0, part_pos)),
                    language=lang, has_default=has_default,
                ))

    return refs


# ---------------------------------------------------------------------------
# Go, Rust, Ruby, PHP, Shell, Docker Compose scanners
# ---------------------------------------------------------------------------
_GO_RE = re.compile(r'\bos\.(Getenv|LookupEnv)\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*\)')
_RUST_RE = re.compile(
    r'\b(?:std::)?env::(?:var|var_os)\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*\)'
    r'|\b(option_env|env)!\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*\)'
)
_RUBY_RE = re.compile(
    r"""\bENV(?:\.fetch\(\s*|\[\s*)['"]([A-Za-z_][A-Za-z0-9_]*)['"]"""
)
_PHP_GETENV_RE = re.compile(r"""\bgetenv\(\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*\)""")
_PHP_SUPER_RE = re.compile(r"""\$_(ENV|SERVER)\[\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*\]""")
_SHELL_BRACED_RE = re.compile(r"\$\{([A-Z][A-Z0-9_]{1,})(?:(:?[-+?])[^}]*)?\}")
_SHELL_PLAIN_RE = re.compile(r"(?<!\\)\$([A-Z][A-Z0-9_]{2,})\b")
_COMPOSE_VAR_RE = re.compile(r"\$\{([A-Z][A-Z0-9_]{1,})(?:(:?[-+?])[^}]*)?\}")
_COMPOSE_ENV_BLOCK_KEY_RE = re.compile(r"^\s*-\s*([A-Z][A-Z0-9_]{1,})\s*$")


def _scan_go(text: str, rel_path: str) -> list[KeyReference]:
    cleaned = _strip_c_comments(text)
    return [
        KeyReference(
            key=m.group(2), path=rel_path, line=_line_of(cleaned, m.start()),
            language="go", has_default=(m.group(1) == "LookupEnv"),
        )
        for m in _GO_RE.finditer(cleaned)
    ]


def _scan_rust(text: str, rel_path: str) -> list[KeyReference]:
    cleaned = _strip_c_comments(text)
    refs: list[KeyReference] = []
    for m in _RUST_RE.finditer(cleaned):
        if m.group(1):
            refs.append(KeyReference(
                key=m.group(1), path=rel_path, line=_line_of(cleaned, m.start()),
                language="rust", has_default=False,
            ))
        elif m.group(3):
            refs.append(KeyReference(
                key=m.group(3), path=rel_path, line=_line_of(cleaned, m.start()),
                language="rust", has_default=(m.group(2) == "option_env"),
            ))
    return refs


def _scan_ruby(text: str, rel_path: str) -> list[KeyReference]:
    cleaned = _strip_hash_comments(text)
    refs: list[KeyReference] = []
    for m in _RUBY_RE.finditer(cleaned):
        tail = cleaned[m.end():m.end() + 4]
        refs.append(KeyReference(
            key=m.group(1), path=rel_path, line=_line_of(cleaned, m.start()),
            language="ruby", has_default=tail.lstrip().startswith(","),
        ))
    return refs


def _scan_php(text: str, rel_path: str) -> list[KeyReference]:
    cleaned = _strip_c_comments(text)
    refs: list[KeyReference] = []
    for m in _PHP_GETENV_RE.finditer(cleaned):
        refs.append(KeyReference(
            key=m.group(1), path=rel_path, line=_line_of(cleaned, m.start()),
            language="php", has_default=False,
        ))
    for m in _PHP_SUPER_RE.finditer(cleaned):
        if m.group(1) == "SERVER" and m.group(2) in _PHP_SERVER_IGNORES:
            continue
        refs.append(KeyReference(
            key=m.group(2), path=rel_path, line=_line_of(cleaned, m.start()),
            language="php", has_default=False,
        ))
    return refs


def _scan_shell(text: str, rel_path: str) -> list[KeyReference]:
    cleaned = _strip_hash_comments(text)
    # Track shell-local assignments (FOO=bar) so we don't flag internal loop/temp vars
    local_vars = set(re.findall(r"(?m)^\s*(?:local\s+)?([A-Z][A-Z0-9_]{1,})=", cleaned))
    refs: list[KeyReference] = []
    seen_positions: set[tuple[str, int]] = set()

    for m in _SHELL_BRACED_RE.finditer(cleaned):
        key = m.group(1)
        if key in local_vars or not _UPPER_KEY_RE.match(key):
            continue
        op = m.group(2) or ""
        has_default = op in (":-", "-")
        lineno = _line_of(cleaned, m.start())
        if (key, lineno) not in seen_positions:
            seen_positions.add((key, lineno))
            refs.append(KeyReference(
                key=key, path=rel_path, line=lineno,
                language="shell", has_default=has_default,
            ))

    for m in _SHELL_PLAIN_RE.finditer(cleaned):
        key = m.group(1)
        if key in local_vars:
            continue
        lineno = _line_of(cleaned, m.start())
        if (key, lineno) not in seen_positions:
            seen_positions.add((key, lineno))
            refs.append(KeyReference(
                key=key, path=rel_path, line=lineno,
                language="shell", has_default=False,
            ))
    return refs


def _scan_compose(text: str, rel_path: str) -> list[KeyReference]:
    refs: list[KeyReference] = []
    in_env_block = False
    env_indent = 0
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.split("#", 1)[0]
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        stripped = line.strip()
        if stripped == "environment:":
            in_env_block = True
            env_indent = indent
            continue
        if in_env_block and indent <= env_indent:
            in_env_block = False

        if in_env_block:
            pm = _COMPOSE_ENV_BLOCK_KEY_RE.match(line)
            if pm:
                refs.append(KeyReference(
                    key=pm.group(1), path=rel_path, line=lineno,
                    language="compose", has_default=False,
                ))
                continue

        for m in _COMPOSE_VAR_RE.finditer(line):
            op = m.group(2) or ""
            refs.append(KeyReference(
                key=m.group(1), path=rel_path, line=lineno,
                language="compose", has_default=(op in (":-", "-")),
            ))
    return refs


def _scan_dockerfile(text: str, rel_path: str) -> list[KeyReference]:
    refs: list[KeyReference] = []
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        # Only track ARG without default (explicitly required build var)
        m = re.match(r"^ARG\s+([A-Z][A-Z0-9_]{1,})(\s*=.*)?$", stripped)
        if m:
            refs.append(KeyReference(
                key=m.group(1), path=rel_path, line=lineno,
                language="dockerfile", has_default=bool(m.group(2)),
            ))
    return refs


# ---------------------------------------------------------------------------
# Repository traversal
# ---------------------------------------------------------------------------
def is_test_path(rel_posix: str) -> bool:
    return bool(_TEST_FILE_RE.search(rel_posix))


def scan_repository(cfg: Config) -> tuple[dict[str, list[KeyReference]], int, list[str]]:
    """Walk `cfg.root` and collect all environment variable references."""
    refs_by_key: dict[str, list[KeyReference]] = {}
    parse_errors: list[str] = []
    files_scanned = 0

    for dirpath, dirnames, filenames in os.walk(cfg.root):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in DEFAULT_EXCLUDE_DIRS and not d.endswith(".egg-info")
        )
        for fname in sorted(filenames):
            abs_path = Path(dirpath) / fname
            try:
                rel_posix = abs_path.relative_to(cfg.root).as_posix()
            except ValueError:
                continue

            if cfg.is_excluded_path(rel_posix):
                continue
            if not cfg.include_tests and is_test_path(rel_posix):
                continue

            ext = abs_path.suffix.lower()
            is_compose = bool(_COMPOSE_RE.match(fname))
            is_docker = bool(_DOCKERFILE_RE.match(fname))
            lang = _EXT_LANG.get(ext)
            if not lang and not is_compose and not is_docker:
                continue

            try:
                if abs_path.stat().st_size > cfg.max_file_bytes:
                    continue
                text = abs_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            files_scanned += 1
            if is_compose:
                found = _scan_compose(text, rel_posix)
            elif is_docker:
                found = _scan_dockerfile(text, rel_posix)
            elif lang == "python":
                found, err = _scan_python(text, rel_posix)
                if err:
                    parse_errors.append(err)
            elif lang in ("javascript", "typescript"):
                found = _scan_js_ts(text, rel_posix, lang)
            elif lang == "go":
                found = _scan_go(text, rel_posix)
            elif lang == "rust":
                found = _scan_rust(text, rel_posix)
            elif lang == "ruby":
                found = _scan_ruby(text, rel_posix)
            elif lang == "php":
                found = _scan_php(text, rel_posix)
            elif lang == "shell":
                found = _scan_shell(text, rel_posix)
            else:
                found = []

            for ref in found:
                refs_by_key.setdefault(ref.key, []).append(ref)

    for key in refs_by_key:
        refs_by_key[key].sort(key=lambda r: (r.path, r.line))

    return refs_by_key, files_scanned, parse_errors
