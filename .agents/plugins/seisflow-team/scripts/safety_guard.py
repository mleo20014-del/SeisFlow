"""Защитный PreToolUse-хук команды SeisFlow для Antigravity.

Механически блокирует доступ к личному каталогу `/docs` (`AGENTS.md` §1)
и деструктивные shell-команды (`AGENTS.md` §10, `.opencode/opencode.json`).
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import Any

ALLOW: dict[str, str] = {"decision": "allow"}
DOCS_DENY_REASON = (
    "Доступ к каталогу /docs запрещён правилами AGENTS.md §1 "
    "(личные материалы владельца)."
)
REPO_FALLBACK_ROOT = Path(__file__).resolve().parents[4]

FILE_TOOLS = frozenset(
    {
        "read_file",
        "edit_file",
        "write_file",
        "list_dir",
        "find_by_name",
        "grep_search",
    }
)
PATH_ARG_KEYS = (
    "Path",
    "TargetFile",
    "DirectoryPath",
    "SearchPath",
    "SearchDirectory",
    "file_path",
    "path",
)

FORBIDDEN_COMMAND_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\bgit\b[^;&|]*\bpush\b[^;&|]*\s"
            r"(--force\S*|-f\b|--mirror\b|--delete\b|-d\b|\+\S)"
        ),
        "Деструктивный git push (--force/-f/--mirror/--delete/+) запрещён.",
    ),
    (
        re.compile(r"\bgit\b[^;&|]*\bpush\b[^;&|]*(\s|:|/)main(\b|$|[;&|)'\"\s])"),
        "Прямой git push в ветку main запрещён (AGENTS.md §8).",
    ),
    (
        re.compile(r"\bgit\b[^;&|]*\breset\s+--hard\b"),
        "Команда git reset --hard запрещена (AGENTS.md §10).",
    ),
    (
        re.compile(r"\bgit\b[^;&|]*\bclean\b"),
        "Команда git clean запрещена (AGENTS.md §10).",
    ),
    (
        re.compile(
            r"\bgit\b[^;&|]*\b(stash\s+(drop|clear)|branch\s+-D|tag\s+-d|"
            r"update-ref\s+-d|reflog\s+expire|prune|filter-branch|filter-repo)\b"
        ),
        "Деструктивная операция над историей git запрещена.",
    ),
    (
        re.compile(r"\brm\s+([^;&|]*\s)?(-[a-zA-Z]*[rR]|--recursive)"),
        "Рекурсивное удаление rm -r/-rf запрещено.",
    ),
    (
        re.compile(r"\bfind\b[^;&|]*\s(-delete\b|-exec\s+rm\b)"),
        "Удаление файлов через find запрещено.",
    ),
    (
        re.compile(r"(?:^\s*|[;&|(`]\s*|\benv\s+)(shred|dd|mkfs|wipefs|truncate)\b"),
        "Деструктивная дисковая утилита запрещена.",
    ),
    (
        re.compile(r"\b(chmod|chown)\s+[^;&|]*\s-[a-zA-Z]*R\b"),
        "Рекурсивное изменение прав chmod/chown -R запрещено.",
    ),
    (
        re.compile(
            r"(?:^\s*|[;&|(`]\s*|\benv\s+)(sudo|su|doas|shutdown|reboot|poweroff)\b"
        ),
        "Привилегированные и системные команды (sudo/su/reboot) запрещены.",
    ),
    (
        re.compile(r"\bdocker\s+(rm|rmi|system\s+prune|volume|image\s+prune)\b"),
        "Удаление Docker-ресурсов запрещено.",
    ),
    (
        re.compile(
            r"\bgh\s+(repo\s+(delete|archive)|release\s+delete|issue\s+delete)\b"
        ),
        "Удаление сущностей GitHub запрещено.",
    ),
    (
        re.compile(r"\b(curl|wget)\b[^|]*\|\s*[^;&|]*\bsh\b"),
        "Выполнение удалённого скрипта через pipe в sh запрещено.",
    ),
)

SHELL_SPLIT_RE = re.compile(r"[;&|()<>`]+")


def _deny(reason: str) -> dict[str, str]:
    """Формирует ответ блокировки PreToolUse."""
    return {"decision": "deny", "reason": reason}


def _workspace_roots(payload: dict[str, Any]) -> list[Path]:
    """Возвращает нормализованные пути корней рабочего пространства."""
    raw = payload.get("workspacePaths") or []
    roots = [Path(item).resolve() for item in raw if isinstance(item, str) and item]
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd:
        cwd_path = Path(cwd).resolve()
        if cwd_path not in roots:
            roots.append(cwd_path)
    if not roots:
        roots.append(REPO_FALLBACK_ROOT)
    return roots


def _is_forbidden_docs_path(raw_path: str, roots: list[Path]) -> bool:
    """Проверяет, указывает ли путь на личный каталог `<repo>/docs`."""
    candidate = Path(raw_path.strip())
    for root in roots:
        resolved = (
            candidate.resolve()
            if candidate.is_absolute()
            else (root / candidate).resolve()
        )
        if resolved.is_relative_to((root / "docs").resolve()):
            return True
    return False


def _shell_tokens(command: str) -> list[str]:
    """Извлекает токены shell-команды, пропуская значения текстовых флагов."""
    cleaned = re.sub(
        r"-not\s+-path\s+['\"]?(?:\./)?docs(?:/\*)?['\"]?",
        "",
        command,
    )
    try:
        raw_tokens = shlex.split(cleaned, posix=os.name != "nt")
    except ValueError:
        raw_tokens = cleaned.split()
    tokens: list[str] = []
    skip_next = False
    for raw in raw_tokens:
        if skip_next:
            skip_next = False
            continue
        if raw in NON_PATH_FLAGS:
            skip_next = True
            continue
        for piece in SHELL_SPLIT_RE.split(raw):
            if piece:
                tokens.append(piece)
    return tokens


NON_PATH_FLAGS = frozenset(
    {
        "--grep",
        "--message",
        "-m",
        "--format",
        "--pretty",
        "-k",
        "--author",
    }
)


def _candidate_paths_from_token(token: str) -> list[str]:
    """Извлекает возможные пути из токена команды (включая `--flag=path`)."""
    if "docs" not in token.lower():
        return []
    if "=" in token:
        flag, value = token.split("=", 1)
        if flag in NON_PATH_FLAGS:
            return []
        candidates = [token, value]
    else:
        candidates = [token]
    return [c.strip("\"'") for c in candidates if c.strip("\"'")]


def _check_shell_docs(command: str, roots: list[Path]) -> str | None:
    """Проверяет обращение shell-команды к корневому `/docs` с учётом `..`."""
    if "docs" not in command.lower():
        return None
    for token in _shell_tokens(command):
        for candidate in _candidate_paths_from_token(token):
            if _is_forbidden_docs_path(candidate, roots):
                return DOCS_DENY_REASON
    return None


def _check_file_tool(args: dict[str, Any], roots: list[Path]) -> dict[str, str]:
    """Проверяет аргументы файловых инструментов на обращение к `/docs`."""
    for key in PATH_ARG_KEYS:
        raw_path = args.get(key)
        if isinstance(raw_path, str) and raw_path:
            if _is_forbidden_docs_path(raw_path, roots):
                return _deny(DOCS_DENY_REASON)
    return ALLOW


def _check_run_command(args: dict[str, Any], roots: list[Path]) -> dict[str, str]:
    """Проверяет shell-команду на обращение к `/docs` и запрещённые операции."""
    cmd = args.get("CommandLine")
    if not isinstance(cmd, str):
        return ALLOW
    docs_err = _check_shell_docs(cmd, roots)
    if docs_err:
        return _deny(docs_err)
    for pattern, reason in FORBIDDEN_COMMAND_PATTERNS:
        if pattern.search(cmd):
            return _deny(reason)
    return ALLOW


def _evaluate(payload: dict[str, Any]) -> dict[str, str]:
    """Оценивает вызов инструмента и возвращает решение для PreToolUse."""
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return ALLOW
    args = tool_call.get("args")
    if not isinstance(args, dict):
        return ALLOW
    name = str(tool_call.get("name", ""))
    roots = _workspace_roots(payload)
    if name in FILE_TOOLS:
        return _check_file_tool(args, roots)
    if name == "run_command":
        return _check_run_command(args, roots)
    return ALLOW


def main() -> int:
    """Точка входа PreToolUse-хука (fail-closed при повреждённом входе)."""
    try:
        # stdin читается как байты: кодировка консоли ОС не участвует.
        raw = sys.stdin.buffer.read().decode("utf-8")
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            raise ValueError("Ожидался JSON-объект на stdin.")
    except Exception as exc:
        # Вывод только ASCII (json.dumps экранирует кириллицу): не зависит от
        # кодировки stdout.
        print(f"safety_guard: input error: {exc!r}", file=sys.stderr)
        print(json.dumps(_deny("Ошибка разбора входа safety_guard.py (fail-closed).")))
        return 0
    print(json.dumps(_evaluate(payload)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
