from __future__ import annotations

import argparse
import ast
import fnmatch
import hashlib
import io
import ipaddress
import json
import math
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import tokenize
from urllib.parse import urlparse
from xml.sax.saxutils import quoteattr as xml_quoteattr

try:
    import tomllib
except ImportError:
    tomllib = None

try:
    import tiktoken
except ImportError:
    tiktoken = None

try:
    import pyperclip
except ImportError:
    pyperclip = None


VERSION = "2.2"

IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
    ".vs",
    "node_modules",
    "vendor",
    ".venv",
    "venv",
    "env",
    ".uv",
    "dist",
    "build",
    "out",
    "target",
    "skills",
    "coverage",
    "htmlcov",
    "playwright-report",
    "test-results",
    ".nyc_output",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".turbo",
    ".cache",
    "*cache",
    "*.egg-info",
    ".tox",
    ".nox",
    ".hypothesis",
    "__snapshots__",
}

IGNORED_FILES = {
    ".DS_Store",
    "Thumbs.db",
    "context_builder.py",
    "*.lock",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Cargo.lock",
    "uv.lock",
    "*.log",
    "*.pyc",
    "*.pyo",
    "*.pyd",
    "*.class",
    "*.o",
    "*.so",
    "*.dll",
    "*.exe",
    "*.pdf",
    "*.zip",
    "*.tar",
    "*.tar.gz",
    "*.tgz",
    "*.gz",
    "*.7z",
    "*.min.js",
    "*.min.css",
    "*.map",
    "*.tsbuildinfo",
    "*.swp",
    "*.swo",
    "*~",
    "*.bak",
    "*.orig",
    "*.svg",
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.ico",
    "*.webp",
    "*.avif",
    "*.mp4",
    "*.mov",
    "*.avi",
    "*.mp3",
    "*.wav",
    "*.ttf",
    "*.otf",
    "*.woff",
    "*.woff2",
    "*.eot",
    "*.wasm",
    "*.sqlite3-journal",
    "*.sqlite3-wal",
    "*.sqlite3-shm",
    "*.sqlite-journal",
    "*.sqlite-wal",
    "*.sqlite-shm",
    "*.db-journal",
    "*.db-wal",
    "*.db-shm",
}

JS_EXTENSIONS = {
    ".js",
    ".mjs",
    ".cjs",
    ".jsx",
    ".ts",
    ".mts",
    ".cts",
    ".tsx",
    ".vue",
    ".svelte",
}
CSS_EXTENSIONS = {".css", ".scss", ".sass", ".less"}
TS_SOURCE_EXTENSIONS = (".ts", ".tsx", ".mts", ".cts", ".jsx")
CSS_SOURCE_EXTENSIONS = (".scss", ".sass", ".less")
INCLUDE_HIDDEN_FILES = {
    ".env.example",
    ".env.template",
    ".gitignore",
    ".dockerignore",
    ".contextignore",
}
ENV_TEMPLATE_FILES = {".env.example", ".env.template", ".env.sample"}
CONFIG_JSON_NAMES = {
    "package.json",
    "tsconfig.json",
    "jsconfig.json",
    "manifest.json",
    "site.webmanifest",
    "composer.json",
}
SQLITE_EXTENSIONS = {".db", ".sqlite", ".sqlite3"}
SQLITE_EXACT_FILENAMES = {"database"}
DATASET_EXTENSIONS = {".csv", ".tsv", ".jsonl"}
CLOUD_METADATA_HOSTS = {
    "metadata.google.internal",
    "169.254.169.254",
    "100.100.100.200",
    "fd00:ec2::254",
}
MODE_KEYWORDS = {
    "nojs",
    "nocss",
    "arch",
    "raw",
    "diffs",
    "logs",
    "copy",
    "md",
    "xml",
    "json",
    "tree",
}

EXTENSION_LANG_MAP = {
    ".py": "python",
    ".pyw": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "tsx",
    ".jsx": "jsx",
    ".html": "html",
    ".htm": "html",
    ".vue": "vue",
    ".svelte": "svelte",
    ".css": "css",
    ".scss": "scss",
    ".less": "less",
    ".json": "json",
    ".md": "markdown",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".xml": "xml",
    ".csv": "csv",
    ".tsv": "tsv",
    ".jsonl": "json",
    ".rb": "ruby",
    ".java": "java",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".go": "go",
    ".php": "php",
    ".rs": "rust",
    ".swift": "swift",
    ".dart": "dart",
    ".sql": "sql",
    ".sh": "shell",
    ".bash": "shell",
    ".zsh": "shell",
    ".ini": "ini",
    ".conf": "conf",
    ".dockerfile": "dockerfile",
    "Dockerfile": "dockerfile",
    "Makefile": "makefile",
}

SYSTEM_PROMPT = """# PROJECT CONTEXT INSTRUCTIONS

You are an Expert AI Developer and Architect analyzing the provided software project.

## File Markers
- `[ARCH]`: Intentionally compressed to class/type/function signatures (bodies omitted to save context).
- `[SAMPLED: ...]`: Large data file intentionally reduced to structural samples and item counts.
- `[TRUNCATED: ...]`: Large tabular/log file showing initial rows only.
- `[TOON]`: Structured JSON/TOML/SQLite data encoded in Token-Oriented Object Notation.
- `[MASKED]`: Sensitive keys/secrets replaced with deterministic format-preserving pseudonyms.

Do not treat `[ARCH]`, `[SAMPLED]`, or `[TRUNCATED]` files as accidentally broken, and do not hallucinate omitted implementations.
"""


def to_posix(path: str) -> str:
    return path.replace("\\", "/")


def strip_dot_slash(p: str) -> str:
    p = to_posix(p.strip())
    while p.startswith("./"):
        p = p[2:]
    return p


def copy_to_clipboard(text: str) -> str:
    if pyperclip is not None:
        try:
            pyperclip.copy(text)
            return "Copied to clipboard"
        except Exception as e:
            return f"Clipboard error: {e}"
    system = platform.system()
    cmds = (
        [["pbcopy"]]
        if system == "Darwin"
        else [["clip"]]
        if system == "Windows"
        else [
            ["wl-copy"],
            ["xclip", "-selection", "clipboard"],
            ["xsel", "--clipboard", "--input"],
        ]
    )
    for cmd in cmds:
        exe = shutil.which(cmd[0])
        if exe:
            try:
                subprocess.run(
                    [exe, *cmd[1:]],
                    input=text.encode("utf-8"),
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )
                return f"Copied to clipboard ({cmd[0]})"
            except Exception:
                continue
    return "Clipboard unavailable (install pyperclip or wl-copy/xclip/pbcopy)"


class SecretMasker:
    LOWER = "abcdefghijklmnopqrstuvwxyz"
    UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    DIGITS = "0123456789"
    HEX_L = "0123456789abcdef"
    HEX_U = "0123456789ABCDEF"
    B64_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

    PLACEHOLDER_HINTS = (
        "example",
        "placeholder",
        "changeme",
        "your_",
        "xxxx",
        "****",
        "<",
        "${",
        "dummy",
        "sample",
        "fake",
        "mock",
        "redacted",
    )
    SAFE_ENV_VALUES = {
        "true",
        "false",
        "null",
        "none",
        "yes",
        "no",
        "on",
        "off",
        "development",
        "dev",
        "production",
        "prod",
        "staging",
        "test",
        "local",
        "localhost",
        "127.0.0.1",
        "0.0.0.0",
        "debug",
        "info",
        "warn",
        "warning",
        "error",
        "utf-8",
    }
    NON_SECRET_ENV_KEY_SUFFIXES = (
        "_PORT",
        "_TIMEOUT",
        "_TTL",
        "_EXPIRES",
        "_EXPIRE",
        "_ALGO",
        "_ALGORITHM",
        "_ENABLED",
        "_ENABLE",
        "_DEBUG",
        "_LEVEL",
        "_MODE",
        "_ENV",
        "_TZ",
        "_HOST",
        "_HOSTNAME",
        "_PATH",
        "_DIR",
        "_LOG",
        "_WORKERS",
        "_THREADS",
    )

    KNOWN_PREFIXES = (
        "github_pat_",
        "ghp_",
        "gho_",
        "ghu_",
        "ghs_",
        "ghr_",
        "sk-proj-",
        "sk-ant-api03-",
        "sk-ant-",
        "sk_live_",
        "sk_test_",
        "rk_live_",
        "rk_test_",
        "pk_live_",
        "pk_test_",
        "whsec_",
        "sk-",
        "xoxb-",
        "xoxp-",
        "xoxa-",
        "xoxr-",
        "xoxs-",
        "AKIA",
        "ASIA",
        "AIza",
        "eyJ",
    )

    RULES: list[tuple[str, re.Pattern[str]]] = [
        (
            "pem",
            re.compile(
                r"(-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----\r?\n)([\s\S]{24,}?)(\r?\n-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----)"
            ),
        ),
        (
            "prefix_tok",
            re.compile(
                r"\b(?:(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{24,}|github_pat_[A-Za-z0-9_]{24,}|sk-(?:proj-|ant-(?:api\d+-)?)[A-Za-z0-9_-]{20,}|(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}|whsec_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|xox[baprs]-[0-9A-Za-z-]{16,}|(?:AKIA|ASIA)[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35})\b"
            ),
        ),
        ("tg_bot", re.compile(r"\b(\d{8,11}):(AA[A-Za-z0-9_-]{30,})\b")),
        (
            "jwt",
            re.compile(
                r"\b(eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})\b"
            ),
        ),
        (
            "webhook",
            re.compile(
                r"(https://(?:hooks\.slack\.com/services|discord(?:app)?\.com/api/webhooks)/)([^\s\"'<>]{16,})"
            ),
        ),
        (
            "dsn",
            re.compile(
                r"\b((?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^:\s/@]*:)([^@\s]{4,})(@[^\s/]+)"
            ),
        ),
        (
            "assign",
            re.compile(
                r"""(?i)(\b(?:api_key|apikey|secret_key|access_token|refresh_token|auth_token|private_key|client_secret|bot_token|jwt_secret|encryption_key|signing_key|db_password|db_pass|password|passwd)\b\s*[:=]\s*["'])([^"'\r\n]{8,})(["'])"""
            ),
        ),
    ]

    @classmethod
    def _byte_stream(cls, seed_input: str, needed: int) -> bytes:
        base = hashlib.sha256(f"cb-mask-v1:{seed_input}".encode()).digest()
        buf = bytearray()
        counter = 0
        while len(buf) < needed:
            buf.extend(hashlib.sha256(base + counter.to_bytes(4, "big")).digest())
            counter += 1
        return bytes(buf[:needed])

    @classmethod
    def _is_placeholder(cls, val: str) -> bool:
        low = val.lower()
        return any(h in low for h in cls.PLACEHOLDER_HINTS)

    @classmethod
    def pseudonymize(cls, secret: str, preserve_prefix: str = "") -> str:
        if not secret or cls._is_placeholder(secret):
            return secret

        prefix = ""
        if preserve_prefix and secret.startswith(preserve_prefix):
            prefix = preserve_prefix
        else:
            for kp in cls.KNOWN_PREFIXES:
                if secret.startswith(kp) and len(secret) > len(kp) + 2:
                    prefix = kp
                    break

        body = secret[len(prefix) :]
        if not body:
            return secret

        stream = cls._byte_stream(secret, len(body))
        is_hex_l = len(body) >= 8 and all(c in cls.HEX_L for c in body)
        is_hex_u = len(body) >= 8 and all(c in cls.HEX_U for c in body)

        out: list[str] = []
        last_alnum = -1
        for idx, ch in enumerate(body):
            b = stream[idx]
            if is_hex_l:
                out.append(cls.HEX_L[b % 16])
                last_alnum = idx
            elif is_hex_u:
                out.append(cls.HEX_U[b % 16])
                last_alnum = idx
            elif "a" <= ch <= "z":
                out.append(cls.LOWER[b % 26])
                last_alnum = idx
            elif "A" <= ch <= "Z":
                out.append(cls.UPPER[b % 26])
                last_alnum = idx
            elif "0" <= ch <= "9":
                out.append(cls.DIGITS[b % 10])
                last_alnum = idx
            else:
                out.append(ch)

        if "".join(out) == body and last_alnum >= 0:
            ch = out[last_alnum]
            if is_hex_l:
                out[last_alnum] = cls.HEX_L[(cls.HEX_L.index(ch) + 3) % 16]
            elif is_hex_u:
                out[last_alnum] = cls.HEX_U[(cls.HEX_U.index(ch) + 3) % 16]
            elif "a" <= ch <= "z":
                out[last_alnum] = cls.LOWER[(cls.LOWER.index(ch) + 7) % 26]
            elif "A" <= ch <= "Z":
                out[last_alnum] = cls.UPPER[(cls.UPPER.index(ch) + 7) % 26]
            elif "0" <= ch <= "9":
                out[last_alnum] = cls.DIGITS[(cls.DIGITS.index(ch) + 3) % 10]

        return prefix + "".join(out)

    @classmethod
    def mask_text(cls, text: str, count_out: list[int] | None = None) -> str:
        hits = 0

        def _track(orig: str, masked: str) -> str:
            nonlocal hits
            if masked != orig:
                hits += 1
            return masked

        def _repl_pem(m: re.Match[str]) -> str:
            head, body, tail = m.group(1), m.group(2), m.group(3)
            stream = cls._byte_stream(body, len(body))
            masked = "".join(
                cls.B64_CHARS[stream[i] % 64] if ch in cls.B64_CHARS else ch
                for i, ch in enumerate(body)
            )
            return _track(m.group(0), head + masked + tail)

        def _repl_prefix(m: re.Match[str]) -> str:
            return _track(m.group(0), cls.pseudonymize(m.group(0)))

        def _repl_tg(m: re.Match[str]) -> str:
            masked = f"{cls.pseudonymize(m.group(1))}:{cls.pseudonymize(m.group(2), preserve_prefix='AA')}"
            return _track(m.group(0), masked)

        def _repl_jwt(m: re.Match[str]) -> str:
            parts = m.group(1).split(".")
            masked = ".".join(
                cls.pseudonymize(
                    p, preserve_prefix="eyJ" if p.startswith("eyJ") else ""
                )
                for p in parts
            )
            return _track(m.group(1), masked)

        def _repl_webhook(m: re.Match[str]) -> str:
            return _track(m.group(0), m.group(1) + cls.pseudonymize(m.group(2)))

        def _repl_dsn(m: re.Match[str]) -> str:
            if cls._is_placeholder(m.group(2)):
                return m.group(0)
            return _track(
                m.group(0), m.group(1) + cls.pseudonymize(m.group(2)) + m.group(3)
            )

        def _repl_assign(m: re.Match[str]) -> str:
            if cls._is_placeholder(m.group(2)):
                return m.group(0)
            return _track(
                m.group(0), m.group(1) + cls.pseudonymize(m.group(2)) + m.group(3)
            )

        handlers = {
            "pem": _repl_pem,
            "prefix_tok": _repl_prefix,
            "tg_bot": _repl_tg,
            "jwt": _repl_jwt,
            "webhook": _repl_webhook,
            "dsn": _repl_dsn,
            "assign": _repl_assign,
        }
        res = text
        for name, rx in cls.RULES:
            res = rx.sub(handlers[name], res)
        if count_out is not None:
            count_out[0] += hits
        return res

    @classmethod
    def is_env_file(cls, filename: str) -> bool:
        low = filename.lower()
        return (
            low == ".env" or low.startswith(".env.")
        ) and low not in ENV_TEMPLATE_FILES

    @classmethod
    def mask_env_file(cls, text: str, count_out: list[int] | None = None) -> str:
        out_lines: list[str] = []
        hits = 0

        for line in text.splitlines():
            stripped = line.lstrip()
            if not stripped or stripped.startswith("#") or "=" not in line:
                out_lines.append(line)
                continue

            eq_idx = line.index("=")
            lhs = line[: eq_idx + 1]
            rhs = line[eq_idx + 1 :]
            key_name = lhs[:-1].strip()
            if key_name.startswith("export "):
                key_name = key_name[7:].strip()

            rhs_stripped = rhs.lstrip()
            lead_ws = rhs[: len(rhs) - len(rhs_stripped)]
            quote = ""
            raw_val = rhs_stripped
            suffix = ""

            if rhs_stripped and rhs_stripped[0] in ('"', "'"):
                quote = rhs_stripped[0]
                i = 1
                while i < len(rhs_stripped):
                    if (
                        rhs_stripped[i] == "\\"
                        and quote == '"'
                        and i + 1 < len(rhs_stripped)
                    ):
                        i += 2
                        continue
                    if rhs_stripped[i] == quote:
                        raw_val = rhs_stripped[1:i]
                        suffix = rhs_stripped[i + 1 :]
                        break
                    i += 1
            else:
                m_cmt = re.search(r"\s+#", rhs_stripped)
                if m_cmt:
                    raw_val = rhs_stripped[: m_cmt.start()].rstrip()
                    suffix = rhs_stripped[m_cmt.start() :]
                else:
                    raw_val = rhs_stripped.rstrip()

            upper_k = key_name.upper()
            is_non_secret_key = upper_k in {
                "PORT",
                "HOST",
                "TZ",
                "NODE_ENV",
                "ENVIRONMENT",
                "LOG_LEVEL",
                "DEBUG",
            } or upper_k.endswith(cls.NON_SECRET_ENV_KEY_SUFFIXES)
            is_small_int = raw_val.isdigit() and len(raw_val) <= 5
            is_ref_or_path = bool(
                re.match(r"^\$(?:\{[A-Za-z_]|[A-Za-z_])", raw_val)
            ) or raw_val.startswith(("./", "../"))
            is_secret_key_name = any(
                w in upper_k for w in ("PASS", "SECRET", "TOKEN", "KEY", "AUTH", "SALT")
            )

            if (
                not raw_val
                or is_ref_or_path
                or is_secret_key_name
                or (is_non_secret_key and "://" not in raw_val)
                or (
                    is_small_int
                    and "ID" not in upper_k
                    and "PIN" not in upper_k
                    and "CODE" not in upper_k
                )
                or raw_val.lower() in cls.SAFE_ENV_VALUES
                or cls._is_placeholder(raw_val)
            ):
                out_lines.append(line)
                continue

            if "://" in raw_val:
                local_hits = [0]
                masked_val = cls.mask_text(raw_val, local_hits)
                masked_val = re.sub(
                    r"([?&](?:token|key|api_key|secret|auth|password)=)([^&\s]+)",
                    lambda m: m.group(1) + cls.pseudonymize(m.group(2)),
                    masked_val,
                    flags=re.IGNORECASE,
                )
                if masked_val != raw_val:
                    hits += 1
            else:
                masked_val = cls.pseudonymize(raw_val)
                if masked_val != raw_val:
                    hits += 1

            out_lines.append(f"{lhs}{lead_ws}{quote}{masked_val}{quote}{suffix}")

        if count_out is not None:
            count_out[0] += hits
        return "\n".join(out_lines)


class ToonEncoder:
    UNQUOTED_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")
    NUMERIC_STR_RE = re.compile(r"^[+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?$")
    SPECIAL_VAL_CHARS = set(':"\\[]{},')

    @classmethod
    def _is_primitive(cls, val: object) -> bool:
        return val is None or isinstance(val, (bool, int, float, str))

    @classmethod
    def _fmt_num(cls, val: float) -> str:
        if isinstance(val, float):
            if math.isnan(val) or math.isinf(val):
                return "null"
            if val == 0.0:
                return "0"
            if val.is_integer() and abs(val) < 1e15:
                return str(int(val))
            return repr(val)
        return str(val)

    @classmethod
    def _fmt_key(cls, key: str) -> str:
        if cls.UNQUOTED_KEY_RE.fullmatch(key):
            return key
        return json.dumps(key, ensure_ascii=False)

    @classmethod
    def _fmt_str(cls, s: str) -> str:
        if (
            s == ""
            or s[0] in (" ", "\t")
            or s[-1] in (" ", "\t")
            or s in ("true", "false", "null")
            or s.startswith(("-", "#"))
            or cls.NUMERIC_STR_RE.fullmatch(s)
            or any(c in cls.SPECIAL_VAL_CHARS or ord(c) < 32 for c in s)
        ):
            return json.dumps(s, ensure_ascii=False)
        return s

    @classmethod
    def _fmt_primitive(cls, val: object) -> str:
        if val is None:
            return "null"
        if isinstance(val, bool):
            return "true" if val else "false"
        if isinstance(val, (int, float)):
            return cls._fmt_num(val)
        return cls._fmt_str(str(val))

    @classmethod
    def _extract_shape(cls, obj: object) -> tuple | None:
        if not isinstance(obj, dict) or not obj:
            return None
        fields: list[tuple[str, tuple | None]] = []
        for k, v in obj.items():
            if cls._is_primitive(v):
                fields.append((k, None))
            elif isinstance(v, dict) and v:
                sub = cls._extract_shape(v)
                if sub is None:
                    return None
                fields.append((k, sub))
            else:
                return None
        return tuple(fields)

    @classmethod
    def _matches_shape(cls, obj: object, shape: tuple) -> bool:
        if not isinstance(obj, dict) or len(obj) != len(shape):
            return False
        for k, sub in shape:
            if k not in obj:
                return False
            v = obj[k]
            if sub is None:
                if not cls._is_primitive(v):
                    return False
            else:
                if not cls._matches_shape(v, sub):
                    return False
        return True

    @classmethod
    def _format_shape_fields(cls, shape: tuple) -> str:
        parts: list[str] = []
        for k, sub in shape:
            fk = cls._fmt_key(k)
            if sub is None:
                parts.append(fk)
            else:
                parts.append(f"{fk}{{{cls._format_shape_fields(sub)}}}")
        return ",".join(parts)

    @classmethod
    def _extract_row_cells(cls, obj: dict, shape: tuple) -> list[str]:
        cells: list[str] = []
        for k, sub in shape:
            v = obj[k]
            if sub is None:
                cells.append(cls._fmt_primitive(v))
            else:
                cells.extend(cls._extract_row_cells(v, sub))
        return cells

    @classmethod
    def _uniform_array_shape(cls, items: list) -> tuple | None:
        if not items or not isinstance(items[0], dict):
            return None
        base_shape = cls._extract_shape(items[0])
        if base_shape is None:
            return None
        if all(cls._matches_shape(it, base_shape) for it in items[1:]):
            return base_shape
        return None

    @classmethod
    def _uniform_dict_shape(cls, mapping: dict) -> tuple | None:
        if len(mapping) < 2:
            return None
        shape = cls._uniform_array_shape(list(mapping.values()))
        if shape is None or len(shape) < 2:
            return None
        return shape

    @classmethod
    def encode(cls, data: object) -> str:
        lines: list[str] = []
        cls._encode_root(data, lines)
        return "\n".join(lines)

    @classmethod
    def _encode_root(cls, data: object, lines: list[str]):
        if cls._is_primitive(data):
            lines.append(cls._fmt_primitive(data))
            return
        if isinstance(data, list):
            cls._encode_array("", data, 0, lines)
            return
        if isinstance(data, dict):
            keyed_shape = cls._uniform_dict_shape(data)
            if keyed_shape is not None:
                fields = cls._format_shape_fields(keyed_shape)
                lines.append(f"[{len(data)}:]{fields_wrap(fields)}:")
                for k, v in data.items():
                    lines.append(
                        f"  {cls._fmt_key(k)}: {','.join(cls._extract_row_cells(v, keyed_shape))}"
                    )
                return
            for k, v in data.items():
                cls._encode_kv(k, v, 0, lines)

    @classmethod
    def _encode_kv(cls, key: str, val: object, depth: int, lines: list[str]):
        ind = "  " * depth
        fk = cls._fmt_key(key)
        if cls._is_primitive(val):
            lines.append(f"{ind}{fk}: {cls._fmt_primitive(val)}")
        elif isinstance(val, list):
            cls._encode_array(fk, val, depth, lines)
        elif isinstance(val, dict):
            if not val:
                lines.append(f"{ind}{fk}:")
                return
            keyed_shape = cls._uniform_dict_shape(val)
            if keyed_shape is not None:
                fields = cls._format_shape_fields(keyed_shape)
                lines.append(f"{ind}{fk}[{len(val)}:]{fields_wrap(fields)}:")
                sub_ind = "  " * (depth + 1)
                for sk, sv in val.items():
                    lines.append(
                        f"{sub_ind}{cls._fmt_key(sk)}: {','.join(cls._extract_row_cells(sv, keyed_shape))}"
                    )
                return
            lines.append(f"{ind}{fk}:")
            for sk, sv in val.items():
                cls._encode_kv(sk, sv, depth + 1, lines)

    @classmethod
    def _encode_array(cls, key_prefix: str, items: list, depth: int, lines: list[str]):
        ind = "  " * depth
        n = len(items)
        if n == 0:
            lines.append(f"{ind}{key_prefix}[0]:")
            return
        if all(cls._is_primitive(it) for it in items):
            lines.append(
                f"{ind}{key_prefix}[{n}]: {','.join(cls._fmt_primitive(it) for it in items)}"
            )
            return
        tab_shape = cls._uniform_array_shape(items)
        if tab_shape is not None:
            fields = cls._format_shape_fields(tab_shape)
            lines.append(f"{ind}{key_prefix}[{n}]{fields_wrap(fields)}:")
            sub_ind = "  " * (depth + 1)
            for it in items:
                lines.append(
                    f"{sub_ind}{','.join(cls._extract_row_cells(it, tab_shape))}"
                )
            return
        lines.append(f"{ind}{key_prefix}[{n}]:")
        sub_ind = "  " * (depth + 1)
        for it in items:
            if cls._is_primitive(it):
                lines.append(f"{sub_ind}- {cls._fmt_primitive(it)}")
            elif isinstance(it, list):
                cls._encode_array("- ", it, depth + 1, lines)
            elif isinstance(it, dict):
                if not it:
                    lines.append(f"{sub_ind}-")
                    continue
                dict_items = list(it.items())
                k0, v0 = dict_items[0]
                fk0 = cls._fmt_key(k0)
                if cls._is_primitive(v0):
                    lines.append(f"{sub_ind}- {fk0}: {cls._fmt_primitive(v0)}")
                else:
                    lines.append(f"{sub_ind}-")
                    cls._encode_kv(k0, v0, depth + 2, lines)
                for rk, rv in dict_items[1:]:
                    cls._encode_kv(rk, rv, depth + 2, lines)


def fields_wrap(fields: str) -> str:
    return f"{{{fields}}}"


def _sample_json_node(val: object, depth: int = 0) -> object:
    if val is None or isinstance(val, (bool, int, float)):
        return val
    if isinstance(val, str):
        if len(val) > 300:
            return val[:200] + f"... [+{len(val) - 200} chars]"
        return val
    if isinstance(val, list):
        if not val:
            return val
        if all(x is None or isinstance(x, (bool, int, float, str)) for x in val):
            if len(val) <= 6:
                return val
            return [*val[:4], f"... (+{len(val) - 4} more items, total {len(val)})"]
        limit = 2
        if len(val) <= limit:
            return [_sample_json_node(x, depth + 1) for x in val]
        sampled = [_sample_json_node(x, depth + 1) for x in val[:limit]]
        sampled.append(f"... (+{len(val) - limit} more items, total {len(val)})")
        return sampled
    if isinstance(val, dict):
        limit = 12 if depth == 0 else 8
        out: dict = {}
        items = list(val.items())
        for k, v in items[:limit]:
            out[k] = _sample_json_node(v, depth + 1)
        if len(items) > limit:
            out["__omitted_keys__"] = (
                f"+{len(items) - limit} more keys (total {len(items)})"
            )
        return out
    return val


def optimize_structured_data(
    content: str,
    ext: str,
    filename: str,
    token_counter: TokenCounter,
    max_dataset_rows: int = 15,
    sample_threshold_tokens: int = 1200,
) -> tuple[str, str, list[str]]:
    ext = ext.lower()
    notes: list[str] = []

    if ext == ".json":
        try:
            parsed = json.loads(content)
        except Exception:
            return content, "json", notes

        orig_tokens = token_counter.count(content)
        if (
            filename.lower() not in CONFIG_JSON_NAMES
            and orig_tokens > sample_threshold_tokens
        ):
            sampled_obj = _sample_json_node(parsed, 0)
            sampled_json = json.dumps(sampled_obj, indent=2, ensure_ascii=False)
            sampled_toon = ToonEncoder.encode(sampled_obj)
            t_json = token_counter.count(sampled_json)
            t_toon = token_counter.count(sampled_toon)
            if t_toon < t_json and t_toon < orig_tokens * 0.75:
                notes.append(f"SAMPLED: {orig_tokens:,}->{t_toon:,} tok")
                notes.append("TOON")
                return sampled_toon, "toon", notes
            if t_json < orig_tokens * 0.75:
                notes.append(f"SAMPLED: {orig_tokens:,}->{t_json:,} tok")
                return sampled_json, "json", notes

        minified_json = json.dumps(parsed, separators=(",", ":"), ensure_ascii=False)
        toon = ToonEncoder.encode(parsed)
        t_min = token_counter.count(minified_json)
        t_toon = token_counter.count(toon)
        if t_toon < min(orig_tokens, t_min):
            notes.append("TOON")
            return toon, "toon", notes
        if t_min < orig_tokens:
            return minified_json, "json", notes
        return content, "json", notes

    if ext == ".jsonl":
        records: list[object] = []
        total_lines = 0
        for line in content.splitlines():
            s = line.strip()
            if not s:
                continue
            total_lines += 1
            if len(records) < max_dataset_rows:
                try:
                    records.append(json.loads(s))
                except Exception:
                    return content, "json", notes
        if not records:
            return "", "toon", notes
        toon = ToonEncoder.encode(records)
        if total_lines > max_dataset_rows:
            notes.append(f"TRUNCATED: {max_dataset_rows}/{total_lines} records")
            toon += f"\n\n... [TRUNCATED: Showing {max_dataset_rows} of {total_lines} records] ..."
        notes.append("TOON")
        return toon, "toon", notes

    if ext == ".toml" and tomllib is not None:
        try:
            parsed = tomllib.loads(content)
            toon = ToonEncoder.encode(parsed)
            if token_counter.count(toon) < token_counter.count(content):
                notes.append("TOON")
                return toon, "toon", notes
        except Exception:
            pass
        return content, "toml", notes

    if ext in {".csv", ".tsv"}:
        lines = [ln for ln in content.splitlines() if ln.strip()]
        if len(lines) > max_dataset_rows:
            notes.append(f"TRUNCATED: {max_dataset_rows}/{len(lines)} lines")
            out = (
                "\n".join(lines[:max_dataset_rows])
                + f"\n... [TRUNCATED: Showing {max_dataset_rows} of {len(lines)} lines] ..."
            )
            return out, EXTENSION_LANG_MAP.get(ext, "csv"), notes
        return "\n".join(lines), EXTENSION_LANG_MAP.get(ext, "csv"), notes

    return content, EXTENSION_LANG_MAP.get(ext, ""), notes


def _strip_python_comments(content: str) -> str:
    lines = content.splitlines(keepends=True)
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(content).readline))
    except (tokenize.TokenError, IndentationError):
        return content
    spans = [(*t.start, *t.end) for t in tokens if t.type == tokenize.COMMENT]
    for srow, scol, erow, ecol in reversed(spans):
        if srow == erow and 1 <= srow <= len(lines):
            line = lines[srow - 1]
            nl = "\n" if line.endswith("\n") else ""
            raw = line.rstrip("\r\n")
            combined = raw[:scol] + raw[ecol:]
            lines[srow - 1] = "" if not combined.strip() else combined.rstrip() + nl
    return "".join(lines)


def _strip_c_comments(
    content: str,
    allow_line: bool = True,
    css_mode: bool = False,
    keep_jsdoc: bool = True,
) -> str:
    out: list[str] = []
    i, n = 0, len(content)
    quote: str | None = None
    in_url = False
    while i < n:
        ch = content[i]
        if quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(content[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ('"', "'", "`"):
            quote = ch
            out.append(ch)
            i += 1
            continue
        if css_mode:
            if content[i : i + 4].lower() == "url(":
                in_url = True
            elif ch == ")" and in_url:
                in_url = False
        if ch == "/" and i + 1 < n and content[i + 1] == "*":
            is_jsdoc = (
                keep_jsdoc
                and not css_mode
                and i + 2 < n
                and content[i + 2] == "*"
                and (i + 3 >= n or content[i + 3] != "/")
            )
            if is_jsdoc:
                start = i
                i += 3
                while i + 1 < n and not (content[i] == "*" and content[i + 1] == "/"):
                    i += 1
                i += 2
                out.append(content[start:i])
                continue
            i += 2
            while i + 1 < n and not (content[i] == "*" and content[i + 1] == "/"):
                if content[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
            continue
        if (
            allow_line
            and not in_url
            and ch == "/"
            and i + 1 < n
            and content[i + 1] == "/"
        ):
            if i == 0 or content[i - 1] != ":":
                while i < n and content[i] != "\n":
                    i += 1
                continue
        out.append(ch)
        i += 1
    orig = content.splitlines()
    new = "".join(out).splitlines()
    cleaned: list[str] = []
    for idx, nl in enumerate(new):
        ol = orig[idx] if idx < len(orig) else ""
        if not nl.strip() and ol.strip():
            continue
        cleaned.append(nl.rstrip() if len(nl) < len(ol) else nl)
    return "\n".join(cleaned)


def _strip_hash_comments(content: str) -> str:
    res: list[str] = []
    for line in content.splitlines():
        quote: str | None = None
        cut: int | None = None
        i, n = 0, len(line)
        while i < n:
            ch = line[i]
            if quote:
                if ch == "\\" and quote == '"' and i + 1 < n:
                    i += 2
                    continue
                if ch == quote:
                    quote = None
            elif ch in ("'", '"'):
                quote = ch
            elif ch == "#" and (i == 0 or line[i - 1] in (" ", "\t")):
                cut = i
                break
            i += 1
        if cut is None:
            res.append(line)
        elif line[:cut].strip():
            res.append(line[:cut].rstrip())
    return "\n".join(res)


def _strip_sql_comments(content: str) -> str:
    out: list[str] = []
    i, n = 0, len(content)
    quote: str | None = None
    while i < n:
        ch = content[i]
        if quote:
            out.append(ch)
            if ch == quote:
                if i + 1 < n and content[i + 1] == quote:
                    out.append(content[i + 1])
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "-" and i + 1 < n and content[i + 1] == "-":
            while i < n and content[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and content[i + 1] == "*":
            i += 2
            while i + 1 < n and not (content[i] == "*" and content[i + 1] == "/"):
                if content[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def remove_comments(content: str, ext: str, filename: str) -> str:
    ext = ext.lower()
    if ext in {".py", ".pyw"}:
        return _strip_python_comments(content)
    if ext == ".css":
        return _strip_c_comments(
            content, allow_line=False, css_mode=True, keep_jsdoc=False
        )
    if ext in {".scss", ".less"}:
        return _strip_c_comments(
            content, allow_line=True, css_mode=True, keep_jsdoc=False
        )
    if ext in {
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".mjs",
        ".cjs",
        ".mts",
        ".cts",
        ".java",
        ".go",
        ".rs",
        ".c",
        ".h",
        ".cpp",
        ".hpp",
        ".cs",
        ".php",
        ".swift",
        ".kt",
        ".dart",
    }:
        return _strip_c_comments(
            content, allow_line=True, css_mode=False, keep_jsdoc=True
        )
    if ext in {
        ".sh",
        ".bash",
        ".zsh",
        ".yml",
        ".yaml",
        ".toml",
        ".rb",
        ".ini",
        ".conf",
    } or filename in {"Dockerfile", "Makefile"}:
        return _strip_hash_comments(content)
    if ext in {".html", ".htm", ".xml", ".vue", ".svelte"}:
        return re.sub(r"<!--[\s\S]*?-->", "", content)
    if ext == ".sql":
        return _strip_sql_comments(content)
    return content


def _minify_html(content: str) -> str:
    preserved: list[str] = []

    def _save(m: re.Match[str]) -> str:
        preserved.append(m.group(0))
        return f"__CB_HTML_BLK_{len(preserved) - 1}__"

    masked = re.sub(
        r"<(pre|textarea|script|style)\b[^>]*>[\s\S]*?</\1>",
        _save,
        content,
        flags=re.IGNORECASE,
    )
    compact = "\n".join(ln.strip() for ln in masked.splitlines() if ln.strip())
    for idx, blk in enumerate(preserved):
        compact = compact.replace(f"__CB_HTML_BLK_{idx}__", blk)
    return compact


def safe_minify(content: str, ext: str) -> str:
    ext = ext.lower()
    if ext == ".css":
        s = re.sub(
            r"\s+",
            " ",
            _strip_c_comments(
                content, allow_line=False, css_mode=True, keep_jsdoc=False
            ),
        ).strip()
        s = re.sub(r"\s*([{};])\s*", r"\1", s)
        s = re.sub(r",\s+", ",", s)
        s = re.sub(r":\s+", ":", s)
        return s
    if ext in {".html", ".htm"}:
        return _minify_html(content)
    if ext in {".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}:
        return "\n".join(line.rstrip() for line in content.splitlines() if line.strip())
    if ext == ".json":
        try:
            return json.dumps(
                json.loads(content), separators=(",", ":"), ensure_ascii=False
            )
        except Exception:
            return content
    lines = [ln.rstrip() for ln in content.splitlines()]
    out: list[str] = []
    blank_run = 0
    for ln in lines:
        if not ln:
            blank_run += 1
            if blank_run <= 1:
                out.append("")
        else:
            blank_run = 0
            out.append(ln)
    return "\n".join(out).strip()


def _is_docstring(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


def _compress_py_stmts(stmts: list[ast.stmt], lines: list[str]) -> list[str]:
    out: list[str] = []
    for stmt in stmts:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start_ln = min([d.lineno for d in stmt.decorator_list] + [stmt.lineno])
            if stmt.body and stmt.body[0].lineno == stmt.lineno:
                if start_ln < stmt.lineno:
                    out.extend(lines[start_ln - 1 : stmt.lineno - 1])
                prefix = (
                    lines[stmt.lineno - 1]
                    .encode("utf-8")[: stmt.body[0].col_offset]
                    .decode("utf-8", errors="ignore")
                    .rstrip()
                )
                out.append(f"{prefix} ...")
            else:
                first_ln = stmt.body[0].lineno if stmt.body else stmt.end_lineno + 1
                out.extend(lines[start_ln - 1 : first_ln - 1])
                idx = 0
                if stmt.body and _is_docstring(stmt.body[0]):
                    doc = stmt.body[0]
                    out.extend(lines[doc.lineno - 1 : doc.end_lineno])
                    idx = 1
                if idx < len(stmt.body):
                    out.append(" " * (stmt.col_offset + 4) + "...")
        elif isinstance(stmt, ast.ClassDef):
            start_ln = min([d.lineno for d in stmt.decorator_list] + [stmt.lineno])
            if stmt.body and stmt.body[0].lineno == stmt.lineno:
                out.extend(lines[start_ln - 1 : stmt.end_lineno])
            else:
                first_ln = stmt.body[0].lineno if stmt.body else stmt.end_lineno + 1
                out.extend(lines[start_ln - 1 : first_ln - 1])
                rest = list(stmt.body)
                if rest and _is_docstring(rest[0]):
                    doc = rest.pop(0)
                    out.extend(lines[doc.lineno - 1 : doc.end_lineno])
                if rest:
                    out.extend(_compress_py_stmts(rest, lines))
        elif isinstance(stmt, ast.If):
            first_ln = stmt.body[0].lineno if stmt.body else stmt.end_lineno + 1
            out.extend(lines[stmt.lineno - 1 : first_ln - 1])
            test_src = ast.get_source_segment("\n".join(lines), stmt.test) or ""
            if "TYPE_CHECKING" in test_src:
                out.extend(_compress_py_stmts(stmt.body, lines))
            else:
                out.append(" " * (stmt.col_offset + 4) + "...")
        else:
            out.extend(lines[stmt.lineno - 1 : stmt.end_lineno])
    return out


CONTAINER_HDR_RE = re.compile(
    r"\b(class|interface|struct|enum|trait|impl|namespace|module|protocol|extension|type)\b|@(?:media|supports|layer)"
)
BODY_HDR_RE = re.compile(
    r"=>|\b(function|fn|func|if|else|for|while|switch|catch|finally|try|do|match|loop|constructor)\b|\)\s*(?::[\w<>\[\]|&?.,\s\*]+|[\w<>\[\]\*]+)?\s*(?:const|override|throws|where[^{]*)?$"
)


def compress_architecture(content: str, ext: str) -> tuple[str, bool]:
    ext = ext.lower()
    if ext in {".py", ".pyw"}:
        try:
            tree = ast.parse(content)
            lines = content.splitlines()
            if not lines:
                return content, False
            comp = "\n".join(_compress_py_stmts(tree.body, lines))
            return comp, len(comp) < len(content)
        except SyntaxError:
            return content, False

    if ext not in {
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".mjs",
        ".cjs",
        ".mts",
        ".cts",
        ".java",
        ".go",
        ".rs",
        ".c",
        ".h",
        ".cpp",
        ".hpp",
        ".cs",
        ".php",
        ".swift",
        ".kt",
        ".dart",
        ".css",
        ".scss",
        ".less",
    }:
        return content, False

    is_css = ext in {".css", ".scss", ".less"}
    out: list[str] = []
    hdr_buf: list[str] = []
    stack: list[str] = []
    i, n = 0, len(content)
    quote: str | None = None

    while i < n:
        ch = content[i]
        inside_body = "body" in stack
        if quote:
            if not inside_body:
                out.append(ch)
            if ch == "\\" and i + 1 < n:
                if not inside_body:
                    out.append(content[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ('"', "'", "`"):
            quote = ch
            if not inside_body:
                out.append(ch)
                hdr_buf.append(" ")
            i += 1
            continue
        if ch == "/" and i + 1 < n and content[i + 1] == "/":
            start = i
            while i < n and content[i] != "\n":
                i += 1
            if not inside_body:
                out.append(content[start:i])
            continue
        if ch == "/" and i + 1 < n and content[i + 1] == "*":
            start = i
            i += 2
            while i + 1 < n and not (content[i] == "*" and content[i + 1] == "/"):
                i += 1
            i += 2
            if not inside_body:
                out.append(content[start:i])
            continue
        if ch == "{":
            if inside_body:
                stack.append("body")
            else:
                hdr = "".join(hdr_buf).strip()
                hdr_buf.clear()
                if is_css:
                    kind = (
                        "container"
                        if re.search(r"@(?:media|supports|layer|keyframes)\b", hdr)
                        else "body"
                    )
                elif BODY_HDR_RE.search(hdr) and not CONTAINER_HDR_RE.search(hdr):
                    kind = "body"
                elif CONTAINER_HDR_RE.search(hdr):
                    kind = "container"
                elif re.search(r"\)\s*[^{=]*$", hdr) and "=" not in hdr.split(")")[-1]:
                    kind = "body"
                else:
                    kind = "container"
                stack.append(kind)
                out.append("{")
                if kind == "body":
                    out.append(" /* ... */ ")
            i += 1
            continue
        if ch == "}":
            if stack:
                stack.pop()
            if "body" not in stack:
                out.append("}")
                hdr_buf.clear()
            i += 1
            continue
        if not inside_body:
            out.append(ch)
            if ch == ";":
                hdr_buf.clear()
            else:
                hdr_buf.append(ch)
        i += 1

    comp = re.sub(r"\n{3,}", "\n\n", "".join(out))
    return comp, len(comp) < len(content)


def _seg_to_regex(seg: str) -> str:
    i, n = 0, len(seg)
    parts: list[str] = []
    while i < n:
        ch = seg[i]
        if ch == "\\" and i + 1 < n:
            parts.append(re.escape(seg[i + 1]))
            i += 2
        elif ch == "*":
            if i + 1 < n and seg[i + 1] == "*":
                parts.append(".*")
                i += 2
            else:
                parts.append("[^/]*")
                i += 1
        elif ch == "?":
            parts.append("[^/]")
            i += 1
        elif ch == "[":
            j = i + 1 + (1 if i + 1 < n and seg[i + 1] in ("!", "^") else 0)
            if j < n and seg[j] == "]":
                j += 1
            while j < n and seg[j] != "]":
                j += 1
            if j >= n:
                parts.append(re.escape("["))
                i += 1
            else:
                body = seg[i + 1 : j]
                if body.startswith("!"):
                    body = "^" + body[1:]
                parts.append(f"[{body}]")
                i = j + 1
        else:
            parts.append(re.escape(ch))
            i += 1
    return "".join(parts)


def _segments_to_regex(segs: list[str]) -> str:
    if not segs:
        return ".*"
    parts: list[str] = []
    n = len(segs)
    for idx, seg in enumerate(segs):
        if seg == "**":
            if n == 1:
                parts.append(".*")
            elif idx == 0:
                parts.append("(?:.+/)?")
            elif idx == n - 1:
                parts.append("/.+")
            else:
                parts.append("/(?:.+/)?")
        else:
            if idx > 0 and segs[idx - 1] != "**":
                parts.append("/")
            parts.append(_seg_to_regex(seg))
    return "".join(parts)


class IgnoreRule:
    __slots__ = ("dir_only", "negated", "regex")

    def __init__(self, regex: re.Pattern[str], negated: bool, dir_only: bool):
        self.regex = regex
        self.negated = negated
        self.dir_only = dir_only


class GitIgnoreMatcher:
    def __init__(self, root_dir: str):
        self.root_dir = os.path.abspath(root_dir)
        self.dir_cache: dict[str, list[IgnoreRule]] = {}
        self.extra_rules: list[IgnoreRule] = []
        self.has_negations = False

        exclude_f = os.path.join(self.root_dir, ".git", "info", "exclude")
        if os.path.isfile(exclude_f):
            self.extra_rules.extend(self._parse_file(exclude_f, ""))

    def _compile(self, raw: str, base_rel: str) -> IgnoreRule | None:
        line = raw.rstrip("\r\n")
        while line.endswith(" ") and not line.endswith("\\ "):
            line = line[:-1]
        if not line or line.startswith("#"):
            return None
        neg = False
        if line.startswith("!"):
            neg = True
            line = line[1:]
        elif line.startswith(r"\#") or line.startswith(r"\!"):
            line = line[1:]
        dir_only = line.endswith("/")
        line = line.rstrip("/")
        if not line:
            return None
        anchored = "/" in line
        if line.startswith("/"):
            line = line.lstrip("/")
            anchored = True
        body = _segments_to_regex([s for s in line.split("/") if s])
        prefix = f"{re.escape(base_rel)}/" if base_rel else ""
        rx_str = f"^{prefix}{body}$" if anchored else f"^{prefix}(?:.+/)?{body}$"
        try:
            return IgnoreRule(re.compile(rx_str), neg, dir_only)
        except re.error:
            return None

    def _parse_file(self, path: str, base_rel: str) -> list[IgnoreRule]:
        rules: list[IgnoreRule] = []
        try:
            with open(path, encoding="utf-8-sig", errors="ignore") as f:
                for line in f:
                    r = self._compile(line, base_rel)
                    if r:
                        if r.negated:
                            self.has_negations = True
                        rules.append(r)
        except OSError:
            pass
        return rules

    def _rules_in_dir(self, rel_dir: str) -> list[IgnoreRule]:
        if rel_dir in self.dir_cache:
            return self.dir_cache[rel_dir]
        abs_dir = os.path.join(self.root_dir, rel_dir) if rel_dir else self.root_dir
        rules: list[IgnoreRule] = []
        for fname in (".gitignore", ".ignore", ".contextignore"):
            fpath = os.path.join(abs_dir, fname)
            if os.path.isfile(fpath):
                rules.extend(self._parse_file(fpath, rel_dir))
        self.dir_cache[rel_dir] = rules
        return rules

    def is_default_ignored(self, name: str, is_dir: bool) -> bool:
        if is_dir:
            return any(fnmatch.fnmatch(name, p) for p in IGNORED_DIRS) or (
                name.startswith(".") and name not in {".github", ".claude"}
            )
        if name == ".env" or name.startswith(".env."):
            return False
        if any(fnmatch.fnmatch(name, p) for p in IGNORED_FILES):
            return True
        return name.startswith(".") and name not in INCLUDE_HIDDEN_FILES

    def is_ignored(self, rel_path: str, is_dir: bool) -> bool:
        rel_path = strip_dot_slash(rel_path).strip("/")
        if not rel_path or rel_path == ".":
            return False
        parts = rel_path.split("/")
        for i in range(len(parts)):
            sub = "/".join(parts[: i + 1])
            sub_dir = True if i < len(parts) - 1 else is_dir
            name = parts[i]
            if self.is_default_ignored(name, sub_dir):
                return True
            is_env = not sub_dir and SecretMasker.is_env_file(name)
            chain = list(self._rules_in_dir(""))
            curr = ""
            for p in parts[:i]:
                curr = f"{curr}/{p}" if curr else p
                chain.extend(self._rules_in_dir(curr))
            chain.extend(self.extra_rules)
            ignored = False
            for rule in chain:
                if rule.dir_only and not sub_dir:
                    continue
                if rule.regex.match(sub):
                    ignored = not rule.negated
            if ignored and not is_env:
                return True
        return False


class TokenCounter:
    CHUNK_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,12}|\d+|[^\s\w]|\s+")

    def __init__(self, encoding_name: str = "o200k_base"):
        self.encoding_name = encoding_name
        self.encoder = None
        self.is_exact = False
        if tiktoken is not None:
            try:
                self.encoder = tiktoken.get_encoding(encoding_name)
                self.is_exact = True
            except Exception:
                pass
        self.cache_path = os.path.join(
            tempfile.gettempdir(), "context_builder_token_cache.json"
        )
        self.cache: dict[str, int] = {}
        try:
            if os.path.exists(self.cache_path):
                with open(self.cache_path, encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self.cache = data
        except Exception:
            self.cache = {}
        self._dirty = False

    def count(self, text: str) -> int:
        if not text:
            return 0
        key = f"{self.encoding_name if self.is_exact else 'est'}:{hashlib.sha256(text.encode('utf-8', 'ignore')).hexdigest()[:20]}"
        if key in self.cache:
            return self.cache[key]
        if self.encoder is not None:
            n = len(self.encoder.encode(text, disallowed_special=()))
        else:
            n = max(
                1,
                int(
                    sum(1 for c in self.CHUNK_RE.findall(text) if not c.isspace())
                    * 1.12
                ),
            )
        self.cache[key] = n
        self._dirty = True
        return n

    def save(self):
        if not self._dirty:
            return
        try:
            if len(self.cache) > 5000:
                keys = list(self.cache.keys())[-3000:]
                self.cache = {k: self.cache[k] for k in keys}
            with open(self.cache_path, "w", encoding="utf-8") as f:
                json.dump(self.cache, f)
            self._dirty = False
        except Exception:
            pass


def run_git(repo_dir: str, args: list[str]) -> tuple[int, str, str]:
    git_exe = shutil.which("git")
    if not git_exe:
        return 1, "", "git not found"
    try:
        res = subprocess.run(
            [
                git_exe,
                "-c",
                "diff.external=",
                "-c",
                "core.fsmonitor=false",
                "-c",
                "core.quotepath=false",
                "-c",
                "protocol.ext.allow=never",
                *args,
            ],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        return res.returncode, res.stdout, res.stderr
    except Exception as e:
        return 1, "", str(e)


def is_git_repo(directory: str) -> bool:
    code, out, _ = run_git(directory, ["rev-parse", "--is-inside-work-tree"])
    return code == 0 and out.strip() == "true"


def parse_remote_source(source_input: str) -> tuple[bool, str, str | None, str | None]:
    s = source_input.strip()
    is_url = s.startswith(("http://", "https://", "ssh://", "git@"))
    is_short = (
        not is_url
        and not os.path.exists(s)
        and not s.startswith((".", "/", "~"))
        and ":" not in s
        and bool(re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", s))
    )
    if not is_url and not is_short:
        return False, s, None, None
    if is_short:
        owner_repo = s.removesuffix(".git")
        return (
            True,
            f"https://github.com/{owner_repo}.git",
            None,
            owner_repo.split("/")[-1],
        )
    parsed = urlparse(s)
    parts = [p for p in parsed.path.split("/") if p]
    branch = None
    clone_url = s
    proj = parts[-1].removesuffix(".git") if parts else "remote_repo"
    if (
        "github.com" in (parsed.hostname or "").lower()
        and len(parts) >= 4
        and parts[2] in ("tree", "blob", "commit")
    ):
        branch = parts[3]
        clone_url = f"{parsed.scheme}://{parsed.netloc}/{parts[0]}/{parts[1]}.git"
        proj = parts[1]
    elif len(parts) >= 2:
        proj = parts[1].removesuffix(".git")
    return True, clone_url, branch, proj


def validate_remote_host(url: str) -> tuple[bool, str]:
    host = (urlparse(url).hostname or "").lower().strip("[]")
    if not host:
        return False, "Invalid URL: missing hostname."
    if host in CLOUD_METADATA_HOSTS:
        return False, f"Refusing cloud metadata host '{host}'."
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or str(ip) in CLOUD_METADATA_HOSTS:
            return False, f"Refusing link-local IP '{ip}'."
    except ValueError:
        pass
    return True, ""


def resolve_focus_targets(
    source_dir: str,
    raw_targets: list[str],
    ignore_matcher: GitIgnoreMatcher,
) -> tuple[list[str], list[str], list[str]]:
    if not raw_targets:
        return [], [], []

    all_dirs: list[str] = []
    all_files: list[str] = []
    for root, dirs, files in os.walk(source_dir, topdown=True):
        rel_root = to_posix(os.path.relpath(root, source_dir))
        rel_root = "" if rel_root == "." else rel_root
        kept_dirs: list[str] = []
        for d in sorted(dirs):
            rel_d = f"{rel_root}/{d}" if rel_root else d
            if ignore_matcher.is_ignored(rel_d, True):
                if (
                    not ignore_matcher.has_negations
                    or ignore_matcher.is_default_ignored(d, True)
                ):
                    continue
            kept_dirs.append(d)
            all_dirs.append(rel_d)
        dirs[:] = kept_dirs
        for f in sorted(files):
            rel_f = f"{rel_root}/{f}" if rel_root else f
            if not ignore_matcher.is_ignored(rel_f, False):
                all_files.append(rel_f)

    matched_dirs: list[str] = []
    matched_files: list[str] = []
    warnings: list[str] = []

    for raw in raw_targets:
        q = strip_dot_slash(raw).strip("/")
        if not q or q == ".":
            continue
        exact_d = [d for d in all_dirs if d == q]
        suffix_d = [d for d in all_dirs if d == q or d.endswith(f"/{q}")]
        if exact_d:
            matched_dirs.extend(exact_d)
            continue
        if len(suffix_d) == 1:
            matched_dirs.extend(suffix_d)
            continue
        if len(suffix_d) > 1:
            warnings.append(
                f"[WARN] Ambiguous folder '{q}' matches multiple paths: {', '.join(suffix_d)}. "
                f"Including all (hint: qualify like 'parent/{q}')."
            )
            matched_dirs.extend(suffix_d)
            continue

        exact_f = [f for f in all_files if f == q]
        suffix_f = [f for f in all_files if f == q or f.endswith(f"/{q}")]
        if exact_f:
            matched_files.extend(exact_f)
        elif len(suffix_f) == 1:
            matched_files.extend(suffix_f)
        elif len(suffix_f) > 1:
            warnings.append(
                f"[WARN] Ambiguous file '{q}' matches multiple paths: {', '.join(suffix_f)}. Including all."
            )
            matched_files.extend(suffix_f)
        else:
            warnings.append(
                f"[WARN] Focus target '{raw}' did not match any folder or file in project."
            )

    dedup_dirs: list[str] = []
    for d in sorted(set(matched_dirs), key=lambda x: (x.count("/"), x)):
        if not any(d == k or d.startswith(f"{k}/") for k in dedup_dirs):
            dedup_dirs.append(d)

    dedup_files: list[str] = []
    for f in sorted(set(matched_files)):
        if not any(f.startswith(f"{k}/") for k in dedup_dirs):
            dedup_files.append(f)

    return dedup_dirs, dedup_files, warnings


class ProjectScanner:
    def __init__(
        self,
        source_dir: str,
        project_name: str | None = None,
        nojs: bool = False,
        nocss: bool = False,
        arch: bool = False,
        raw: bool = False,
        line_numbers: bool = False,
        mask_secrets: bool = True,
        sort_by_changes: bool = True,
        extra_ignored: set[str] | None = None,
        focus_targets: list[str] | None = None,
    ):
        self.source_dir = os.path.abspath(source_dir)
        self.project_name = (
            project_name or os.path.basename(self.source_dir) or "project"
        )
        self.nojs = nojs
        self.nocss = nocss
        self.arch = arch
        self.raw = raw
        self.line_numbers = line_numbers
        self.mask_secrets = mask_secrets
        self.sort_by_changes = sort_by_changes
        self.extra_ignored = {strip_dot_slash(p) for p in (extra_ignored or set())}

        self.ignore_matcher = GitIgnoreMatcher(self.source_dir)
        self.token_counter = TokenCounter()
        self.focus_dirs, self.focus_files, self.focus_warnings = resolve_focus_targets(
            self.source_dir, focus_targets or [], self.ignore_matcher
        )
        self.has_focus = bool(self.focus_dirs or self.focus_files)

        self.files_included = 0
        self.files_skipped = 0
        self.compiled_skipped = 0
        self.toon_converted = 0
        self.sampled_count = 0
        self.arch_compressed_count = 0
        self.secrets_masked = 0

    def is_focused_path(self, rel_path: str) -> bool:
        if not self.has_focus:
            return True
        if rel_path in self.focus_files:
            return True
        return any(rel_path.startswith(f"{d}/") for d in self.focus_dirs)

    def is_binary(self, path: str) -> bool:
        try:
            with open(path, "rb") as f:
                return b"\x00" in f.read(1024)
        except OSError:
            return True

    def is_compiled_twin(self, filename: str, dir_files: set[str]) -> bool:
        stem, ext = os.path.splitext(filename)
        ext = ext.lower()
        if f"{filename}.map" in dir_files:
            return True
        if ext in {".js", ".mjs", ".cjs"}:
            return any(
                f"{stem}{ts_ext}" in dir_files for ts_ext in TS_SOURCE_EXTENSIONS
            )
        if ext == ".css":
            return any(
                f"{stem}{css_ext}" in dir_files for css_ext in CSS_SOURCE_EXTENSIONS
            )
        return False

    def is_minified_or_generated_bundle(self, content: str, ext: str) -> bool:
        if ext not in {".js", ".mjs", ".cjs", ".css"} or len(content) < 500:
            return False
        if "sourceMappingURL=" in content[-300:] or content.startswith(
            "// Generated by "
        ):
            return True
        lines = [ln for ln in content.splitlines() if ln.strip()]
        if not lines:
            return False
        max_len = max(len(ln) for ln in lines)
        avg_len = len(content) / len(lines)
        return (
            max_len > 1500 or (len(lines) <= 5 and len(content) > 1500) or avg_len > 300
        )

    def get_sqlite_schema(self, db_path: str) -> tuple[str, str, list[str]]:
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
            tables_out: dict[str, dict] = {}
            for (tbl,) in cur.fetchall():
                if tbl.startswith("sqlite_"):
                    continue
                safe = tbl.replace("'", "''")
                cols = [
                    {
                        "name": col[1],
                        "type": col[2] or "ANY",
                        "not_null": bool(col[3]),
                        "pk": bool(col[5]),
                        "default": col[4],
                    }
                    for col in cur.execute(f"PRAGMA table_info('{safe}')").fetchall()
                ]
                fks = [
                    {"column": fk[3], "ref": f"{fk[2]}({fk[4]})"}
                    for fk in cur.execute(
                        f"PRAGMA foreign_key_list('{safe}')"
                    ).fetchall()
                ]
                entry: dict = {"columns": cols}
                if fks:
                    entry["foreign_keys"] = fks
                tables_out[tbl] = entry
            conn.close()
            if not tables_out:
                return "Database is empty.", "markdown", []
            return (
                ToonEncoder.encode(
                    {"sqlite": os.path.basename(db_path), "tables": tables_out}
                ),
                "toon",
                ["TOON", "SCHEMA-ONLY"],
            )
        except Exception as e:
            return f"SQLite Error: {e}", "markdown", []

    def parse_jupyter(self, file_path: str) -> str:
        try:
            with open(file_path, encoding="utf-8-sig") as f:
                data = json.load(f)
            return "\n\n".join(
                f"```{c['cell_type']}\n{''.join(c.get('source', []))}\n```"
                for c in data.get("cells", [])
                if c.get("cell_type") in ("code", "markdown")
            )
        except Exception as e:
            return f"Error parsing Jupyter: {e}"

    def process_directory(self) -> list[dict]:
        files_data: list[dict] = []
        for root, dirs, files in os.walk(self.source_dir, topdown=True):
            rel_root = to_posix(os.path.relpath(root, self.source_dir))
            rel_root = "" if rel_root == "." else rel_root

            kept_dirs: list[str] = []
            for d in sorted(dirs):
                rel_d = f"{rel_root}/{d}" if rel_root else d
                if self.ignore_matcher.is_ignored(rel_d, True):
                    if (
                        not self.ignore_matcher.has_negations
                        or self.ignore_matcher.is_default_ignored(d, True)
                    ):
                        continue
                kept_dirs.append(d)
            dirs[:] = kept_dirs

            dir_files = set(files)
            for file in sorted(files):
                rel_f = f"{rel_root}/{file}" if rel_root else file
                if rel_f in self.extra_ignored or file in self.extra_ignored:
                    continue
                if self.ignore_matcher.is_ignored(rel_f, False):
                    self.files_skipped += 1
                    continue

                ext = os.path.splitext(file)[1].lower()
                if self.nojs and ext in JS_EXTENSIONS:
                    self.files_skipped += 1
                    continue
                if self.nocss and ext in CSS_EXTENSIONS:
                    self.files_skipped += 1
                    continue

                if self.is_compiled_twin(file, dir_files):
                    self.files_skipped += 1
                    self.compiled_skipped += 1
                    continue

                fpath = os.path.join(root, file)
                is_sqlite = (ext in SQLITE_EXTENSIONS) or (
                    file in SQLITE_EXACT_FILENAMES
                )
                if not is_sqlite and self.is_binary(fpath):
                    self.files_skipped += 1
                    continue

                notes: list[str] = []
                try:
                    if is_sqlite:
                        content, lang, notes = self.get_sqlite_schema(fpath)
                    elif ext == ".ipynb":
                        content, lang = self.parse_jupyter(fpath), "markdown"
                    else:
                        with open(fpath, encoding="utf-8-sig", errors="ignore") as f:
                            content = f.read()

                        if self.is_minified_or_generated_bundle(content, ext):
                            self.files_skipped += 1
                            self.compiled_skipped += 1
                            continue

                        lang = EXTENSION_LANG_MAP.get(
                            ext, EXTENSION_LANG_MAP.get(file, "")
                        )

                        if self.mask_secrets:
                            cnt = [0]
                            if SecretMasker.is_env_file(file):
                                content = SecretMasker.mask_env_file(content, cnt)
                            else:
                                content = SecretMasker.mask_text(content, cnt)
                            if cnt[0] > 0:
                                self.secrets_masked += cnt[0]
                                notes.append("MASKED")

                        structured_done = False
                        if not self.raw and ext in {
                            ".json",
                            ".jsonl",
                            ".toml",
                            ".csv",
                            ".tsv",
                        }:
                            content, lang, opt_notes = optimize_structured_data(
                                content, ext, file, self.token_counter
                            )
                            notes.extend(opt_notes)
                            if "TOON" in opt_notes:
                                self.toon_converted += 1
                            if any(
                                n.startswith(("SAMPLED", "TRUNCATED"))
                                for n in opt_notes
                            ):
                                self.sampled_count += 1
                            structured_done = True

                        if not structured_done:
                            if ext in DATASET_EXTENSIONS:
                                lines = content.splitlines()
                                if len(lines) > 15:
                                    content = (
                                        "\n".join(lines[:15])
                                        + f"\n... [TRUNCATED: Showing 15 of {len(lines)} lines] ..."
                                    )
                                    notes.append(f"TRUNCATED: 15/{len(lines)} lines")
                                    self.sampled_count += 1
                            else:
                                if not self.raw:
                                    content = remove_comments(content, ext, file)
                                should_arch = self.arch or (
                                    self.has_focus and not self.is_focused_path(rel_f)
                                )
                                if should_arch:
                                    content, did_comp = compress_architecture(
                                        content, ext
                                    )
                                    if did_comp:
                                        notes.append("ARCH")
                                        self.arch_compressed_count += 1
                                if not self.raw:
                                    content = safe_minify(content, ext)

                        if self.line_numbers:
                            lines = content.splitlines()
                            w = len(str(len(lines)))
                            content = "\n".join(
                                f"{str(idx).rjust(w)}: {ln}"
                                for idx, ln in enumerate(lines, 1)
                            )

                    files_data.append(
                        {
                            "path": rel_f,
                            "language": lang,
                            "content": content,
                            "notes": notes,
                            "chars": len(content),
                            "tokens": self.token_counter.count(content),
                        }
                    )
                    self.files_included += 1
                except Exception as e:
                    print(f"Error reading {fpath}: {e}", file=sys.stderr)
                    self.files_skipped += 1

        if self.sort_by_changes and is_git_repo(self.source_dir):
            code, out, _ = run_git(
                self.source_dir, ["log", "-n", "100", "--name-only", "--pretty=format:"]
            )
            if code == 0:
                counts: dict[str, int] = {}
                for line in out.splitlines():
                    p = to_posix(line.strip())
                    if p:
                        counts[p] = counts.get(p, 0) + 1
                files_data.sort(
                    key=lambda item: (counts.get(item["path"], 0), item["path"])
                )

        self.token_counter.save()
        return files_data

    def generate_tree_structure(
        self, files_data: list[dict], with_tokens: bool = False
    ) -> str:
        tree: dict = {}
        for f in files_data:
            curr = tree
            parts = f["path"].split("/")
            for part in parts[:-1]:
                curr = curr.setdefault(part, {})
            curr[parts[-1]] = (f["tokens"], f["notes"])

        def _sum(node: dict | tuple) -> int:
            return (
                node[0]
                if isinstance(node, tuple)
                else sum(_sum(v) for v in node.values())
            )

        lines = [
            f"{self.project_name}/ ({_sum(tree):,} tokens)"
            if with_tokens
            else f"{self.project_name}/"
        ]

        def _walk(node: dict, indent: int):
            pad = "  " * indent
            for d in sorted(k for k, v in node.items() if isinstance(v, dict)):
                sub = node[d]
                lines.append(
                    f"{pad}{d}/ ({_sum(sub):,} tokens)" if with_tokens else f"{pad}{d}/"
                )
                _walk(sub, indent + 1)
            for fname in sorted(k for k, v in node.items() if isinstance(v, tuple)):
                toks, notes = node[fname]
                short_tags = [
                    n.split(":")[0].lower() for n in notes if not n.startswith("TOON")
                ]
                tag_str = f" [{'/'.join(short_tags)}]" if short_tags else ""
                if with_tokens:
                    lines.append(f"{pad}{fname}{tag_str} ({toks:,} tokens)")
                else:
                    lines.append(f"{pad}{fname}{tag_str}")

        _walk(tree, 1)
        return "\n".join(lines)


class SkillManager:
    def __init__(self, skills_dir: str = "skills"):
        self.skills_dir = skills_dir
        self.available_skills: list[str] = []
        self.selected_skills: set[str] = set()
        if os.path.exists(self.skills_dir):
            self.available_skills = sorted(
                [f for f in os.listdir(self.skills_dir) if f.endswith(".md")]
            )

    def toggle_skill(self, index: int) -> str:
        if 0 <= index < len(self.available_skills):
            skill = self.available_skills[index]
            if skill in self.selected_skills:
                self.selected_skills.remove(skill)
                return f"Removed: {skill}"
            self.selected_skills.add(skill)
            return f"Added: {skill}"
        return "Invalid selection"

    def get_compiled_skills(self) -> str:
        if not self.selected_skills:
            return ""
        output = ["# ACTIVE AGENT SKILLS & PERSONAS\n"]
        for s in sorted(self.selected_skills):
            try:
                with open(os.path.join(self.skills_dir, s), encoding="utf-8-sig") as f:
                    output.append(f"## Skill Module: {s}\n{f.read()}\n---\n")
            except Exception as e:
                output.append(f"Error loading {s}: {e}")
        return "\n".join(output)


def md_fence(content: str) -> str:
    max_bt = max((len(m.group(0)) for m in re.finditer(r"`+", content)), default=0)
    return "`" * max(3, max_bt + 1)


def clean_xml(s: str) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)


def format_output(
    tree: str,
    files_data: list[dict],
    fmt: str,
    skills_content: str = "",
    git_diffs: str = "",
    git_logs: str = "",
) -> str:
    total_tokens = sum(f["tokens"] for f in files_data)
    if fmt == "json":
        payload = {
            "system_prompt": SYSTEM_PROMPT,
            "skills": skills_content,
            "stats": {"files": len(files_data), "tokens": total_tokens},
            "project_tree": tree,
            "files": [
                {
                    "path": f["path"],
                    "language": f["language"],
                    "tokens": f["tokens"],
                    **({"transform": ", ".join(f["notes"])} if f["notes"] else {}),
                    "content": f["content"],
                }
                for f in files_data
            ],
        }
        if git_diffs:
            payload["git_diffs"] = git_diffs
        if git_logs:
            payload["git_logs"] = git_logs
        return json.dumps(payload, indent=2, ensure_ascii=False)

    if fmt == "xml":

        def cdata(x: str) -> str:
            return "<![CDATA[" + clean_xml(x).replace("]]>", "]]]]><![CDATA[>") + "]]>"

        xml = ["<context>", f"<system_prompt>{cdata(SYSTEM_PROMPT)}</system_prompt>"]
        if skills_content:
            xml.append(f"<skills>{cdata(skills_content)}</skills>")
        xml.append(f"<project_tree>{cdata(tree)}</project_tree>")
        xml.append("<files>")
        for f in files_data:
            tr_attr = (
                f" transform={xml_quoteattr(', '.join(f['notes']))}"
                if f["notes"]
                else ""
            )
            xml.append(
                f'  <file path={xml_quoteattr(clean_xml(f["path"]))} language={xml_quoteattr(f["language"])} tokens="{f["tokens"]}"{tr_attr}>{cdata(f["content"])}</file>'
            )
        xml.append("</files>")
        if git_diffs:
            xml.append(f"<git_diffs>{cdata(git_diffs)}</git_diffs>")
        if git_logs:
            xml.append(f"<git_logs>{cdata(git_logs)}</git_logs>")
        xml.append("</context>")
        return "\n".join(xml)

    tf = md_fence(tree)
    md = [
        SYSTEM_PROMPT,
        skills_content,
        "# PROJECT CONTEXT START",
        f"## Project Structure\n{tf}\n{tree}\n{tf}",
        "# FILE CONTENTS",
    ]
    for f in files_data:
        fn = md_fence(f["content"])
        badge = " " + " ".join(f"[{n}]" for n in f["notes"]) if f["notes"] else ""
        md.append(
            f"\n---\n**File:** `{f['path']}`{badge}\n{fn}{f['language']}\n{f['content']}\n{fn}"
        )
    if git_diffs:
        fn = md_fence(git_diffs)
        md.append(f"\n# GIT DIFFS\n{fn}diff\n{git_diffs}\n{fn}")
    if git_logs:
        fn = md_fence(git_logs)
        md.append(f"\n# GIT LOGS\n{fn}\n{git_logs}\n{fn}")
    return "\n".join([p for p in md if p])


def run_generation(
    source_input: str,
    output_file: str,
    fmt: str = "md",
    nojs: bool = False,
    nocss: bool = False,
    arch: bool = False,
    raw: bool = False,
    line_numbers: bool = False,
    mask_secrets: bool = True,
    diffs: bool = False,
    logs: bool = False,
    branch: str | None = None,
    copy_clip: bool = False,
    token_tree: bool = False,
    focus_targets: list[str] | None = None,
    skill_manager: SkillManager | None = None,
) -> str:
    is_remote, clone_url, parsed_branch, proj_name = parse_remote_source(source_input)
    branch = branch or parsed_branch
    temp_dir: tempfile.TemporaryDirectory | None = None
    source_dir = source_input

    try:
        if is_remote:
            ok_host, host_err = validate_remote_host(clone_url)
            if not ok_host:
                return f"ERROR: {host_err}"
            if not shutil.which("git"):
                return "ERROR: Git not found in PATH."
            if branch and branch.startswith("-"):
                return f"ERROR: Invalid branch/ref '{branch}'."

            safe_url = re.sub(r"://[^/@]+@", "://***@", clone_url)
            print(f"Cloning {safe_url}...")
            temp_dir = tempfile.TemporaryDirectory()
            is_sha = bool(branch and re.fullmatch(r"[0-9a-fA-F]{7,40}", branch))
            cmd = [
                "git",
                "-c",
                "protocol.ext.allow=never",
                "-c",
                "core.fsmonitor=false",
                "clone",
            ]
            if not is_sha:
                cmd.extend(["--depth", "50" if logs else "1"])
                if branch:
                    cmd.extend(["--branch", branch])
            cmd.extend(["--", clone_url, temp_dir.name])
            res = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
            )
            if res.returncode != 0:
                return f"ERROR: Git clone failed: {re.sub(r'://[^/@]+@', '://***@', res.stderr.strip())}"
            if is_sha and branch:
                code, _, err = run_git(temp_dir.name, ["checkout", branch, "--"])
                if code != 0:
                    return f"ERROR: Git checkout failed: {err.strip()}"
            source_dir = temp_dir.name

        if not os.path.exists(source_dir):
            return f"ERROR: Path '{source_dir}' not found."

        extra_ignored = {os.path.basename(output_file)}
        try:
            src_abs = os.path.abspath(source_dir)
            out_abs = os.path.abspath(output_file)
            if os.path.commonpath([src_abs, out_abs]) == src_abs:
                extra_ignored.add(to_posix(os.path.relpath(out_abs, src_abs)))
        except ValueError:
            pass

        scanner = ProjectScanner(
            source_dir=source_dir,
            project_name=proj_name,
            nojs=nojs,
            nocss=nocss,
            arch=arch,
            raw=raw,
            line_numbers=line_numbers,
            mask_secrets=mask_secrets,
            extra_ignored=extra_ignored,
            focus_targets=focus_targets,
        )
        for w in scanner.focus_warnings:
            print(w, file=sys.stderr)

        files_data = scanner.process_directory()
        if not files_data:
            return "WARNING: No files found."

        git_diffs = ""
        if diffs and is_git_repo(source_dir):
            _, u, _ = run_git(source_dir, ["diff", "--no-color"])
            _, s, _ = run_git(source_dir, ["diff", "--cached", "--no-color"])
            parts = ([f"### Unstaged\n{u.strip()}"] if u.strip() else []) + (
                [f"### Staged\n{s.strip()}"] if s.strip() else []
            )
            git_diffs = "\n\n".join(parts)

        git_logs = ""
        if logs and is_git_repo(source_dir):
            code, out, _ = run_git(
                source_dir,
                [
                    "log",
                    "-n",
                    "30",
                    "--date=short",
                    "--name-only",
                    "--pretty=format:--- %h | %ad | %an | %s ---",
                ],
            )
            if code == 0:
                git_logs = out.strip()

        tree = scanner.generate_tree_structure(files_data)
        final_text = format_output(
            tree=tree,
            files_data=files_data,
            fmt=fmt,
            skills_content=skill_manager.get_compiled_skills() if skill_manager else "",
            git_diffs=git_diffs,
            git_logs=git_logs,
        )

        out_dir = os.path.dirname(output_file)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(final_text)

        total_tokens = sum(f["tokens"] for f in files_data)
        enc = (
            scanner.token_counter.encoding_name
            if scanner.token_counter.is_exact
            else "heuristic"
        )
        top_files = sorted(files_data, key=lambda x: x["tokens"], reverse=True)[:5]
        top_block = "\nTop 5 Files:\n" + "\n".join(
            f"  {i}. {f['path']} ({f['tokens']:,} tok)"
            + (f" [{', '.join(f['notes'])}]" if f["notes"] else "")
            for i, f in enumerate(top_files, 1)
        )

        focus_desc = ", ".join(scanner.focus_dirs + scanner.focus_files)
        focus_line = (
            f"\nFocus (full code): {focus_desc} | Rest: {scanner.arch_compressed_count} file(s) [ARCH]"
            if scanner.has_focus
            else ""
        )
        clip_line = f"\nClipboard: {copy_to_clipboard(final_text)}" if copy_clip else ""
        mask_line = (
            f"\nSecrets Masked: {scanner.secrets_masked} value(s) pseudonymized"
            if scanner.secrets_masked
            else ""
        )
        toon_line = (
            f"\nTOON Converted: {scanner.toon_converted} structured file(s)"
            if scanner.toon_converted
            else ""
        )
        samp_line = (
            f"\nSampled/Truncated: {scanner.sampled_count} large data file(s)"
            if scanner.sampled_count
            else ""
        )
        comp_line = (
            f" (incl. {scanner.compiled_skipped} compiled/minified)"
            if scanner.compiled_skipped
            else ""
        )
        tree_block = (
            f"\n\nToken Tree:\n{scanner.generate_tree_structure(files_data, with_tokens=True)}"
            if token_tree
            else ""
        )

        modes_active = (
            ", ".join(
                [
                    m
                    for m, on in [
                        ("NO-JS", nojs),
                        ("NO-CSS", nocss),
                        ("ARCH", arch),
                        ("FOCUS", scanner.has_focus),
                        ("RAW", raw),
                        ("DIFFS", diffs),
                        ("LOGS", logs),
                    ]
                    if on
                ]
            )
            or "DEFAULT (minify + no-comments + TOON + sampler)"
        )

        return (
            f"SUCCESS! Saved to '{output_file}' [{modes_active}]\n"
            f"Stats: {os.path.getsize(output_file) / 1024:.2f} KB | {total_tokens:,} tokens [{enc}]\n"
            f"Files: {scanner.files_included} included | {scanner.files_skipped} skipped{comp_line}"
            f"{focus_line}{toon_line}{samp_line}{mask_line}{clip_line}{top_block}{tree_block}"
        )
    except Exception as e:
        return f"ERROR: {e}"
    finally:
        if temp_dir:
            try:
                temp_dir.cleanup()
            except Exception:
                pass


def clear_screen():
    os.system("cls" if os.name == "nt" else "clear")


def get_input_with_cancel(prompt: str) -> str | None:
    try:
        val = input(f"{prompt} (Enter/'b' to cancel): ").strip()
        return None if not val or val.lower() == "b" else val
    except KeyboardInterrupt:
        return None


def interactive_mode(default_source_dir: str, default_output_file: str):
    sm = SkillManager()
    src, out, fmt = default_source_dir, default_output_file, "md"
    nojs, nocss, arch, raw, diffs, copy_clip, mask_sec = (
        False,
        False,
        False,
        False,
        False,
        False,
        True,
    )
    focus_targets: list[str] = []
    msg = "Ready"

    while True:
        clear_screen()
        print(
            "=================================================\n"
            f"   AI CONTEXT BUILDER v{VERSION}\n"
            "=================================================\n"
            f"Source: {src}\n"
            f"Output: {out} | Format: {fmt.upper()}\n"
            f"Focus: {','.join(focus_targets) or 'ALL'} | No-JS: {'ON' if nojs else 'OFF'} | No-CSS: {'ON' if nocss else 'OFF'}\n"
            f"Arch: {'ON' if arch else 'OFF'} | Raw: {'ON' if raw else 'OFF'} | Mask: {'ON' if mask_sec else 'OFF'} | Diffs: {'ON' if diffs else 'OFF'} | Copy: {'ON' if copy_clip else 'OFF'}\n"
            "-------------------------------------------------\n"
            f"STATUS: {msg}\n"
            "-------------------------------------------------\n"
            "Available Skills:"
        )
        for i, s in enumerate(sm.available_skills):
            print(f"  {i + 1}. {'[x]' if s in sm.selected_skills else '[ ]'} {s}")
        print(
            "-------------------------------------------------\n"
            "Actions: [S]ource [O]utput [F]ormat [T]argets(Focus)\n"
            "         [J]No-JS [K]No-CSS [A]rch  [R]aw   [M]ask\n"
            "         [D]iffs  [C]opy    [G]enerate      [Q]uit\n"
            "================================================="
        )
        c = input("Select: ").strip().lower()
        if c == "q":
            break
        elif c == "s":
            new = get_input_with_cancel("Path or Git URL / user/repo")
            if new:
                src, msg = new, "Source updated"
        elif c == "o":
            new = get_input_with_cancel("Filename")
            if new:
                out, msg = new, "Output updated"
        elif c == "t":
            new = get_input_with_cancel(
                "Focus folders/files (comma-separated, 'clear' to reset)"
            )
            if new == "clear":
                focus_targets, msg = [], "Focus cleared"
            elif new:
                focus_targets = [x.strip() for x in new.split(",") if x.strip()]
                msg = f"Focus: {','.join(focus_targets)}"
        elif c == "f":
            fmts = ["md", "xml", "json"]
            fmt = fmts[(fmts.index(fmt) + 1) % 3]
            if out.startswith("project_context."):
                out = f"project_context.{fmt}"
            msg = f"Format: {fmt.upper()}"
        elif c == "j":
            nojs = not nojs
            msg = f"No-JS: {'ON' if nojs else 'OFF'}"
        elif c == "k":
            nocss = not nocss
            msg = f"No-CSS: {'ON' if nocss else 'OFF'}"
        elif c == "a":
            arch = not arch
            msg = f"Arch (signatures only): {'ON' if arch else 'OFF'}"
        elif c == "r":
            raw = not raw
            msg = f"Raw (keep original): {'ON' if raw else 'OFF'}"
        elif c == "m":
            mask_sec = not mask_sec
            msg = f"Mask Secrets/.env: {'ON' if mask_sec else 'OFF'}"
        elif c == "d":
            diffs = not diffs
            msg = f"Git Diffs: {'ON' if diffs else 'OFF'}"
        elif c == "c":
            copy_clip = not copy_clip
            msg = f"Copy to Clipboard: {'ON' if copy_clip else 'OFF'}"
        elif c == "g":
            print("Generating...")
            msg = run_generation(
                src,
                out,
                fmt=fmt,
                nojs=nojs,
                nocss=nocss,
                arch=arch,
                raw=raw,
                mask_secrets=mask_sec,
                diffs=diffs,
                copy_clip=copy_clip,
                focus_targets=focus_targets,
                skill_manager=sm,
            )
        elif c.isdigit():
            msg = sm.toggle_skill(int(c) - 1)
        else:
            msg = "Invalid option"


def main():
    parser = argparse.ArgumentParser(
        description="AI Context Builder. Shortcuts & focus folders can be comma-separated (e.g. 'nocss,nojs' or 'godhatesusall,templates,js/admin')."
    )
    parser.add_argument(
        "pos_args",
        nargs="*",
        help="Source path/repo + optional modes/folders (nojs, nocss, arch, raw, diffs, logs, copy, tree, xml, or folder names)",
    )
    parser.add_argument("--dir", "-d", help="Source directory or Git repo")
    parser.add_argument("--out", "-o", help="Output file path")
    parser.add_argument(
        "--format", "-f", choices=["md", "xml", "json"], help="Output format"
    )
    parser.add_argument(
        "--nojs", action="store_true", help="Exclude JS/TS/frontend scripts"
    )
    parser.add_argument(
        "--nocss", action="store_true", help="Exclude CSS/SCSS/LESS styles"
    )
    parser.add_argument(
        "--arch",
        action="store_true",
        help="Architecture mode: keep signatures/classes, strip function bodies",
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        help="Keep original comments, formatting, and JSON/TOML/CSV as-is",
    )
    parser.add_argument(
        "--line-numbers",
        "-l",
        action="store_true",
        help="Prefix lines with line numbers",
    )
    parser.add_argument(
        "--no-mask", action="store_true", help="Disable secret/.env pseudonymization"
    )
    parser.add_argument("--diffs", action="store_true", help="Include git diffs")
    parser.add_argument("--logs", action="store_true", help="Include recent git logs")
    parser.add_argument("--branch", "-b", help="Remote git branch/tag/commit")
    parser.add_argument(
        "--copy", "-c", action="store_true", help="Copy result to clipboard"
    )
    parser.add_argument(
        "--token-tree",
        action="store_true",
        help="Print directory tree with token counts",
    )
    parser.add_argument(
        "--interactive", "-i", action="store_true", help="Interactive menu"
    )
    args = parser.parse_args()

    src = args.dir
    out = args.out
    fmt = args.format
    modes: set[str] = set()
    focus_targets: list[str] = []

    raw_pos = list(args.pos_args)
    if src is None and raw_pos:
        first = raw_pos[0]
        first_parts = [p.strip().lower() for p in first.split(",") if p.strip()]
        if (
            first_parts
            and all(p in MODE_KEYWORDS for p in first_parts)
            and not os.path.exists(first)
        ):
            src = os.getcwd()
        else:
            src = raw_pos.pop(0)

    if args.interactive or (not src and not raw_pos):
        interactive_mode(src or os.getcwd(), out or f"project_context.{fmt or 'md'}")
        return

    src = src or os.getcwd()
    is_remote, _, _, _ = parse_remote_source(src)

    for arg in raw_pos:
        for token in [t.strip() for t in arg.split(",") if t.strip()]:
            low = token.lower()
            if low in MODE_KEYWORDS:
                modes.add(low)
            elif (
                out is None
                and not is_remote
                and token.lower().endswith((".md", ".xml", ".json"))
                and not os.path.exists(os.path.join(src, token))
            ):
                out = token
            else:
                focus_targets.append(token)

    if fmt is None:
        for m in ("xml", "json", "md"):
            if m in modes:
                fmt = m
                break
        if fmt is None and out:
            ext = os.path.splitext(out)[1].lower().lstrip(".")
            if ext in ("md", "xml", "json"):
                fmt = ext
        fmt = fmt or "md"

    out = out or f"project_context.{fmt}"

    print(
        run_generation(
            source_input=src,
            output_file=out,
            fmt=fmt,
            nojs=args.nojs or ("nojs" in modes),
            nocss=args.nocss or ("nocss" in modes),
            arch=args.arch or ("arch" in modes),
            raw=args.raw or ("raw" in modes),
            line_numbers=args.line_numbers,
            mask_secrets=not args.no_mask,
            diffs=args.diffs or ("diffs" in modes),
            logs=args.logs or ("logs" in modes),
            branch=args.branch,
            copy_clip=args.copy or ("copy" in modes),
            token_tree=args.token_tree or ("tree" in modes),
            focus_targets=focus_targets,
        )
    )


if __name__ == "__main__":
    main()
