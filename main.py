"""main.py — точка входа приложения SeisFlow.

Порядок запуска: пути данных → логирование → SystemFacts → выбор платформы Qt →
HiDPI → QApplication → экраны → переводы → тема → главное окно.
"""

from __future__ import annotations

import argparse
import logging
import sys
import uuid
from dataclasses import replace

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from system.errors import SeisFlowError
from system.facts import SystemFacts, collect_system_facts
from system.logging import LoggingSettings, bind_context, configure_logging
from system.paths import AppPaths, ensure_dir, resolve_paths
from system.settings import load_settings
from ui.hidpi.bootstrap import HidpiProfile, HidpiSettings, bootstrap_hidpi
from ui.hidpi.screens import collect_screens, warn_mixed_dpi
from ui.i18n import install_translator
from ui.qt_platform import DisplayUnavailableError, ensure_qt_platform
from ui.shapes.main_window import MainWindow
from ui.theme.seisflow_style import SeisFlowStyle
from ui.theme.theme_manager import ThemeManager
from ui.theme.tokens import TokensSettings

logger = logging.getLogger(__name__)


def _prepare_environment(paths: AppPaths) -> tuple[SystemFacts, HidpiProfile | None]:
    """Подготавливает сведения о системе и профиль HiDPI."""
    facts = collect_system_facts()

    display = ensure_qt_platform(facts)
    if not display.available:
        raise DisplayUnavailableError(display.reason)

    profile = bootstrap_hidpi(
        facts, load_settings("ui/hidpi", HidpiSettings, paths=paths)
    )
    return facts, profile


def _create_application() -> QApplication:
    """Создаёт QApplication и задаёт базовые свойства приложения."""
    app = QApplication(sys.argv)
    app.setApplicationName("SeisFlow")
    app.setApplicationVersion("0.1")
    app.setOrganizationName("None")
    return app


def _configure_theme(app: QApplication, paths: AppPaths) -> ThemeManager:
    """Устанавливает стиль и палитру темы, возвращает менеджер темы."""
    theme = ThemeManager(load_settings("ui/tokens", TokensSettings, paths=paths))
    app.setStyle(SeisFlowStyle(theme))
    app.setPalette(theme.palette())
    return theme


def run(smoke: bool = False) -> int:
    """Запускает приложение и возвращает код завершения цикла событий.

    `smoke=True` используется установочным CI: после показа главного окна
    event loop завершается успешно, вместо выживания по таймауту.
    """
    with bind_context(correlation_id=str(uuid.uuid4())):
        try:
            paths = resolve_paths()
            ensure_dir(paths.data_root)
            configure_logging(
                load_settings("logging", LoggingSettings, paths=paths),
                part="ui",
                process="seisflow-ui",
                logs_root=paths.data_root / "logs",
            )

            facts, profile = _prepare_environment(paths)

            app = _create_application()

            facts = replace(facts, screens=collect_screens())
            warn_mixed_dpi(facts, profile.warn_mixed_dpi if profile else False)

            install_translator(app)

            theme = _configure_theme(app, paths)
            window = MainWindow(theme)
            window.show()
            if smoke:
                if not window.isVisible():
                    raise RuntimeError("Главное окно не показано")
                QTimer.singleShot(0, app.quit)
            return app.exec()
        except SeisFlowError as exc:
            logger.error("%s", exc, extra={"error_code": exc.error_code})
            # JSON-лог пишется только в файл; сообщение с кодом дублируется в
            # stderr, чтобы отказ запуска не оставался невидимым в терминале.
            print(f"{exc}", file=sys.stderr)
            return 1
        except Exception:
            logger.exception("Неожиданная ошибка запуска")
            print("Неожиданная ошибка запуска", file=sys.stderr)
            return 1


def entrypoint() -> int:
    """Разбирает аргументы запуска и вызывает приложение."""
    parser = argparse.ArgumentParser(prog="main.py", description="SeisFlow")
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="запустить приложение и выйти после показа главного окна",
    )
    args = parser.parse_args()
    return run(smoke=args.smoke)


if __name__ == "__main__":
    sys.exit(entrypoint())
