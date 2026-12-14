"""Пользовательская команда `seisflow`.

Без аргументов запускает приложение, `--install` передаётся установщику.
Менеджер окружения остаётся внутренним инструментом установщика и пользователю
не показывается.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from install_app import cli as install_cli


def build_parser() -> argparse.ArgumentParser:
    """Аргументы пользовательской команды."""
    parser = argparse.ArgumentParser(
        prog="seisflow",
        description="SeisFlow — обработка сейсмических данных",
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help="подготовить окружение приложения и бинарники",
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
