"""Пользовательская команда `seisflow`.

Без аргументов запускает приложение, `--install` передаётся установщику.
Менеджер окружения остаётся внутренним инструментом установщика и пользователю
не показывается.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from install_app import cli as install_cli
from lang.messages import format_message


def build_parser(language: str | None = None) -> argparse.ArgumentParser:
    """Аргументы пользовательской команды (флаги EN, справка по локали ОС)."""
    parser = argparse.ArgumentParser(
        prog="seisflow",
        description=format_message("cli.launcher.description", language=language),
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help=format_message("cli.launcher.help_install", language=language),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Точка входа команды `seisflow`; возвращает код завершения процесса."""
    args = build_parser().parse_args(argv)
    if args.install:
        return install_cli.main(["--install"])

    from main import run

    return run()


if __name__ == "__main__":
    raise SystemExit(main())
