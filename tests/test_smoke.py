import logging
logger = logging.getLogger("smoke_test.log")


# ───────────────────────── Смоук-тест ─────────────────────────


def smoke_compute() -> None:
    """Прогнать смоук-тест вычислительного бэкенда и вывести версии."""
    try:
        from scripts.os_backend import get_compute_engine
    except Exception:
        logger.exception("Не удалось импортировать scripts.os_backend")
        return

    try:
        engine = get_compute_engine()
        available, reason = engine.is_available()
        logger.info("Вычислительный бэкенд: %s", engine.name)
        logger.info("Готовность: %s (%s)", available, reason)
    except Exception:
        logger.exception("Смоук-тест вычислительного бэкенда не пройден")


def smoke_qt() -> None:
    """Проверяем, что PySide6 открывает QML-окно в offscreen-режиме."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlApplicationEngine
    except Exception:
        logger.exception("PySide6 не импортируется")
        return

    app = QGuiApplication([])
    engine = QQmlApplicationEngine()
    qml_root = Path(__file__).parent / "ui" / "qml"
    main_qml = qml_root / "main.qml"
    if not main_qml.is_file():
        logger.error("Главный QML-файл не найден: %s", main_qml)
        return
    engine.load(main_qml)
    if engine.rootObjects():
        logger.info("PySide6 %s: QML-окно загружено в offscreen-режиме")
    else:
        logger.error("PySide6 %s: не удалось загрузить %s", main_qml)
    del app
