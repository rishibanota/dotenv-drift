"""Tests for multi-language environment variable scanning."""

from __future__ import annotations

from pathlib import Path

from dotenv_drift.config import Config
from dotenv_drift.scanner import scan_repository


def _scan(tmp_path: Path, files: dict[str, str], **cfg_kwargs) -> tuple[dict, int, list[str]]:
    for rel, content in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    cfg = Config(root=tmp_path, **cfg_kwargs)
    return scan_repository(cfg)


def test_python_ast_patterns_and_aliases(tmp_path: Path):
    refs, count, errors = _scan(
        tmp_path,
        {
            "app.py": (
                "import os\n"
                "from os import getenv, environ as env\n"
                "from decouple import config\n"
                "# os.getenv('IGNORED_COMMENT_KEY')\n"
                "DOC = '''os.environ['IGNORED_STRING_KEY']'''\n"
                "a = os.environ['REQ_KEY']\n"
                "b = os.getenv('OPT_KEY', 'fallback')\n"
                "c = os.environ.get('OPT_GET_KEY', default='x')\n"
                "d = getenv('ALIAS_REQ_KEY')\n"
                "e = env['ALIAS_ENV_KEY']\n"
                "f = 'IN_CHECK_KEY' in os.environ\n"
                "g = config('DECOUPLE_KEY', default='ok')\n"
                "h = os.environ.setdefault('SETDEFAULT_KEY', 'v')\n"
            ),
            "broken.py": "def oops(:\n",
        },
    )
    assert count == 2
    assert len(errors) == 1
    assert "IGNORED_COMMENT_KEY" not in refs
    assert "IGNORED_STRING_KEY" not in refs
    assert refs["REQ_KEY"][0].has_default is False
    assert refs["OPT_KEY"][0].has_default is True
    assert refs["OPT_GET_KEY"][0].has_default is True
    assert refs["ALIAS_REQ_KEY"][0].has_default is False
    assert refs["ALIAS_ENV_KEY"][0].has_default is False
    assert refs["IN_CHECK_KEY"][0].has_default is True
    assert refs["DECOUPLE_KEY"][0].has_default is True
    assert refs["SETDEFAULT_KEY"][0].has_default is True


def test_js_ts_vite_deno_bun_and_destructuring(tmp_path: Path):
    refs, _, _ = _scan(
        tmp_path,
        {
            "src/config.ts": (
                "// process.env.COMMENTED_OUT\n"
                "/* process.env.BLOCK_COMMENTED */\n"
                "const url = 'https://example.com'; // keep string handling safe\n"
                "const a = process.env.API_URL;\n"
                "const b = process.env['SECRET_KEY'] ?? 'dev';\n"
                "const c = import.meta.env.VITE_PUBLIC_URL;\n"
                "const d = Deno.env.get('DENO_TOKEN');\n"
                "const e = Bun.env.BUN_MODE || 'prod';\n"
                "const { DB_HOST, DB_PORT = '5432', ...rest } = process.env;\n"
            ),
        },
    )
    assert "COMMENTED_OUT" not in refs
    assert "BLOCK_COMMENTED" not in refs
    assert refs["API_URL"][0].has_default is False
    assert refs["SECRET_KEY"][0].has_default is True
    assert refs["VITE_PUBLIC_URL"][0].has_default is False
    assert refs["DENO_TOKEN"][0].has_default is False
    assert refs["BUN_MODE"][0].has_default is True
    assert refs["DB_HOST"][0].has_default is False
    assert refs["DB_PORT"][0].has_default is True


def test_go_rust_ruby_php_shell_docker_compose(tmp_path: Path):
    refs, _, _ = _scan(
        tmp_path,
        {
            "main.go": 'package main\nfunc f(){ _ = os.Getenv("GO_REQ"); _, _ = os.LookupEnv("GO_OPT") }\n',
            "lib.rs": 'fn f(){ let _ = std::env::var("RS_REQ"); let _ = option_env!("RS_OPT"); }\n',
            "app.rb": 'a = ENV["RB_REQ"]\nb = ENV.fetch("RB_OPT", "x")\n',
            "index.php": '<?php getenv("PHP_KEY"); $_ENV["PHP_ENV"]; $_SERVER["REQUEST_METHOD"]; ?>\n',
            "run.sh": 'LOCAL_TMP=1\necho "$LOCAL_TMP"\necho "${SH_OPT:-default}"\necho "$SH_REQ"\n',
            "Dockerfile": "FROM python:3.12\nARG BUILD_TOKEN\nARG APP_ENV=prod\n",
            "docker-compose.yml": (
                "services:\n"
                "  web:\n"
                "    image: app\n"
                "    environment:\n"
                "      - COMPOSE_PASS\n"
                "      - FOO=${COMPOSE_OPT:-bar}\n"
            ),
        },
    )
    assert refs["GO_REQ"][0].has_default is False
    assert refs["GO_OPT"][0].has_default is True
    assert refs["RS_REQ"][0].has_default is False
    assert refs["RS_OPT"][0].has_default is True
    assert refs["RB_REQ"][0].has_default is False
    assert refs["RB_OPT"][0].has_default is True
    assert "PHP_KEY" in refs and "PHP_ENV" in refs
    assert "REQUEST_METHOD" not in refs
    assert "LOCAL_TMP" not in refs
    assert refs["SH_OPT"][0].has_default is True
    assert refs["SH_REQ"][0].has_default is False
    assert refs["BUILD_TOKEN"][0].has_default is False
    assert refs["APP_ENV"][0].has_default is True
    assert refs["COMPOSE_PASS"][0].has_default is False
    assert refs["COMPOSE_OPT"][0].has_default is True


def test_excludes_tests_and_node_modules_by_default(tmp_path: Path):
    refs, _, _ = _scan(
        tmp_path,
        {
            "src/real.py": "import os\nos.environ['REAL_KEY']\n",
            "src/env/config.ts": "export const url = process.env.ENV_MODULE_KEY;\n",
            "tests/test_app.py": "import os\nos.environ['TEST_ONLY_KEY']\n",
            "node_modules/pkg/index.js": "process.env.VENDOR_KEY\n",
        },
    )
    assert "REAL_KEY" in refs
    assert "ENV_MODULE_KEY" in refs
    assert "TEST_ONLY_KEY" not in refs
    assert "VENDOR_KEY" not in refs

    refs_with_tests, _, _ = _scan(tmp_path, {}, include_tests=True)
    assert "TEST_ONLY_KEY" in refs_with_tests
    assert "VENDOR_KEY" not in refs_with_tests
