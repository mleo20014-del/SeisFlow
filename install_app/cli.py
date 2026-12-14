"""CLI установки SeisFlow: `seisflow --install`.

Установщик воспроизводит окружение приложения, скачивает бинарники по
манифесту с проверкой SHA-256 и атомарно устанавливает их в `<install>/bin`.
Менеджер окружения вызывается внутри и не показывается пользователю. Логи
процесса идут в `logs/install/seisflow-install.log` через общий
`system.logging`; дублирующий консольный обработчик показывает прогресс.
"""

from __future__ import annotations

import argparse
import logging
import sys
import uuid
from collections.abc import Sequence
from pathlib import Path

from install_app.install import VersionRunner, install_binary, sync_dependencies
from install_app.manifest import (
    MANIFEST_PATH,
    BinariesManifest,
    PlatformKey,
    current_platform,
    load_manifest,
)
from install_app.settings import InstallSettings
from system.errors import SeisFlowError
from system.logging import (
    ContextFilter,
    LoggingSettings,
    SecretMaskingFilter,
    bind_context,
    configure_logging,
    shutdown_logging,
)
from system.paths import ensure_dir, install_root, resolve_paths
from system.settings import load_settings

logger = logging.getLogger(__name__)

NATS_SERVER = "nats-server"


def run_install(
    settings: InstallSettings,
    *,
    manifest_path: Path = MANIFEST_PATH,
    project_root: Path | None = None,
    bin_dir: Path | None = None,
    platform: PlatformKey | None = None,
    version_runner: VersionRunner | None = None,
) -> Path:
    """Выполняет установку и возвращает путь установленного NATS-бинарника."""
    manifest: BinariesManifest = load_manifest(manifest_path)
    platform_key = platform if platform is not None else current_platform()

    sync_dependencies(settings, project_root)
    target_dir = bin_dir if bin_dir is not None else install_root() / "bin"
    target = install_binary(
        manifest,
        NATS_SERVER,
        platform_key,
        settings,
        target_dir,
        version_runner=version_runner,
    )
    logger.info("Установка завершена: %s", target)
    return target


def build_parser() -> argparse.ArgumentParser:
    """Аргументы CLI установки."""
    parser = argparse.ArgumentParser(
        prog="seisflow",
        description="Установщик SeisFlow",
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help="подготовить окружение приложения и бинарники из манифеста",
    )
    return parser


def _setup_logging() -> logging.StreamHandler:
    """Настраивает общий JSON-лог и возвращает дублирующий консольный обработчик."""
    paths = resolve_paths()
    ensure_dir(paths.data_root)
    configure_logging(
        load_settings("logging", LoggingSettings, paths=paths),
        part="install",
        process="seisflow-install",
        logs_root=paths.data_root / "logs",
    )

    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    console.addFilter(ContextFilter())
    console.addFilter(SecretMaskingFilter())
    logging.getLogger().addHandler(console)
    return console


def _teardown_logging(console: logging.StreamHandler | None) -> None:
    """Останавливает общий лог и снимает консольный обработчик."""
    shutdown_logging()
    if console is not None:
        root = logging.getLogger()
        root.removeHandler(console)
        console.close()


def main(argv: Sequence[str] | None = None) -> int:
    """Точка входа CLI; возвращает код завершения процесса."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.install:
        parser.print_help()
        return 0

    console: logging.StreamHandler | None = None
    try:
        with bind_context(correlation_id=str(uuid.uuid4())):
            # JSON-лог может быть ещё не настроен: сбой его настройки
            # обрабатывается отдельно, и сообщение с кодом уходит пользователю
            # в stderr напрямую (известное ограничение, ADR_MVP, решение 5).
            try:
                console = _setup_logging()
            except SeisFlowError as exc:
                print(f"{exc}", file=sys.stderr)
                return 1
            try:
                settings = load_settings("install", InstallSettings)
                run_install(settings)
                return 0
            except SeisFlowError as exc:
                logger.error("%s", exc, extra={"error_code": exc.error_code})
                return 1
            except Exception:
                logger.exception("Неожиданная ошибка установки")
                return 1
    finally:
        _teardown_logging(console)


if __name__ == "__main__":
    sys.exit(main())
