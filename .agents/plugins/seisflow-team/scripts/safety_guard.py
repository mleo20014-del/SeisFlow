"""Защитный PreToolUse-хук команды SeisFlow для Antigravity.

Механически блокирует доступ к личному каталогу `/docs` (`AGENTS.md` §1)
и деструктивные shell-команды (`AGENTS.md` §10, `.opencode/opencode.json`).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

FILE_TOOLS = frozenset({"read_file", "edit_file", "write_file"})

FORBIDDEN_COMMAND_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\bgit\b.*\bpush\b.*\s(--force\S*|-f\b|--mirror\b|--delete\b|-d\b|\+\S)"
        ),
        "Деструктивный git push (--force/-f/--mirror/--delete/+) запрещён.",
    ),
    (
        re.compile(r"\bgit\b.*\bpush\b.*(\s|:)main(\s|$)"),
        "Прямой git push в ветку main запрещён (AGENTS.md §8).",
    ),
    (
        re.compile(r"\bgit\s+reset\s+--hard\b"),
        "Команда git reset --hard запрещена (AGENTS.md §10).",
    ),
    (
        re.compile(r"\bgit\s+clean\b"),
        "Команда git clean запрещена (AGENTS.md §10).",
    ),
    (
        re.compile(
            r"\bgit\s+(stash\s+(drop|clear)|branch\s+-D|tag\s+-d|"
            r"update-ref\s+-d|reflog\s+expire|prune|filter-branch|filter-repo)\b"
        ),
        "Деструктивная операция над историей git запрещена.",
    ),
    (
        re.compile(r"(^|[;&|]\s*)rm\s+([^;&|]*\s)?(-[a-zA-Z]*[rR]|--recursive)"),
        "Рекурсивное удаление rm -r/-rf запрещено.",
    ),
    (
        re.compile(r"\bfind\b.*\s(-delete\b|-exec\s+rm\b)"),
        "Удаление файлов через find запрещено.",
    ),
    (
        re.compile(r"(^|[;&|]\s*)(shred|dd|mkfs|wipefs|truncate)\b"),
        "Деструктивная дисковая утилита запрещена.",
    ),
    (
        re.compile(r"\b(chmod|chown)\s+[^;&|]*-R\b"),
        "Рекурсивное изменение прав chmod/chown -R запрещено.",
    ),
    (
        re.compile(r"(^|[;&|]\s*)(sudo|su|doas|shutdown|reboot|poweroff)\b"),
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

DOCS_SHELL_PATTERN = re.compile(r"(^|[\s'\"=;|&(])(\./)?docs(/|$|[\s'\"|;&)])")


def _workspace_roots(payload: dict[str, Any]) -> list[Path]:
    """Возвращает нормализованные пути корней рабочего пространства."""
    raw = payload.get("workspacePaths") or []
    roots: list[Path] = []
    for item in raw:
        if isinstance(item, str) and item:
            roots.append(Path(item).resolve())
    cwd = payload.get("cwd")
    if not roots and isinstance(cwd, str) and cwd:
        roots.append(Path(cwd).resolve())
    return roots


def _is_forbidden_docs_path(raw_path: str, roots: list[Path]) -> bool:
    """Проверяет, указывает ли путь на личный каталог `<repo>/docs`."""
    candidate = Path(raw_path)
    for root in roots:
        resolved = (
            candidate.resolve()
            if candidate.is_absolute()
            else (root / candidate).resolve()
        )
        docs_dir = (root / "docs").resolve()
        if resolved == docs_dir or docs_dir in resolved.parents:
            return True
    return False


def _check_shell_docs(command: str, roots: list[Path]) -> str | None:
    """Проверяет обращение shell-команды к корневому `/docs`."""
    for root in roots:
        docs_abs = str((root / "docs").resolve())
        if re.search(rf"{re.escape(docs_abs)}(/|$|[\s'\"|;&)])", command):
            return "Доступ к каталогу /docs запрещён правилами AGENTS.md §1."
    cleaned = re.sub(r"develop/docs(/[^\s'\"]*)?", "", command)
    cleaned = re.sub(r"-not\s+-path\s+['\"]?\./docs(\/\*)?['\"]?", "", cleaned)
    if DOCS_SHELL_PATTERN.search(cleaned):
        return "Доступ к каталогу /docs запрещён правилами AGENTS.md §1."
    return None


def _evaluate(payload: dict[str, Any]) -> dict[str, str]:
    """Оценивает вызов инструмента и возвращает решение для PreToolUse."""
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return {"decision": "allow"}
    name = str(tool_call.get("name", ""))
    args = tool_call.get("args")
    if not isinstance(args, dict):
        return {"decision": "allow"}
    roots = _workspace_roots(payload)

    if name in FILE_TOOLS:
        raw_path = args.get("Path")
        if isinstance(raw_path, str) and _is_forbidden_docs_path(raw_path, roots):
            return {
                "decision": "deny",
                "reason": (
                    "Доступ к каталогу /docs запрещён правилами AGENTS.md §1 "
                    "(личные материалы владельца)."
                ),
            }
        return {"decision": "allow"}

    if name == "run_command":
        cmd = args.get("CommandLine")
        if not isinstance(cmd, str):
            return {"decision": "allow"}
        docs_err = _check_shell_docs(cmd, roots)
        if docs_err:
            return {"decision": "deny", "reason": docs_err}
        for pattern, reason in FORBIDDEN_COMMAND_PATTERNS:
            if pattern.search(cmd):
                return {"decision": "deny", "reason": reason}
    return {"decision": "allow"}


def main() -> int:
    """Точка входа PreToolUse-хука."""
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except Exception:
        print('{"decision": "allow"}')
        return 0
    result = _evaluate(payload if isinstance(payload, dict) else {})
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
