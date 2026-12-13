"""install.py — установка всех зависимостей не входящих в python-пакеты

Скрипт:
  1. Устанавливает nats-server через скрипты .sh или ps1;

Скрипт не вызывает sudo (работает не от лица администратора), ничего не удаляет
и не запускает приложение. Весь вывод — логирование в консоль. Блокирующих вызовов нет.
"""

from __future__ import annotations

import logging
import platform
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

#: Версия nats-server для установки
NATS_INSTALL = "2.15.1"


# ─────────────────────────── Установка nats-server ─────────────────────────


def install_nats() -> str | None:
    """Выполнить скрипт первичной установки nats-server и вернуть его stdout.

    Запускает скрипт для установки nats-server, который лежит в `/install_app`
    (`nats_download_ps1.ps1` на Windows, `nats_download_bash.sh` — на Linux/macOS).

    Returns:
        stdout скрипта либо `None` при ошибке запуска или ненулевом коде возврата.
    """

    script_name = (
        "nats_download_ps1.ps1" if sys.platform == "win32" else "nats_download_bash.sh"
    )
    script = Path(__file__).resolve().parent / script_name
    if not script.is_file():
        logger.error("Скрипт установки nats-server не найден: %s", script)
        return None

    if sys.platform == "win32":
        cmd = [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
        ]
    else:
        cmd = ["bash", str(script)]

    logger.info("$ %s", " ".join(cmd))
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
    except Exception:
        logger.exception(
            "Не удалось запустить скрипт установки nats-server: %s", script_name
        )
        return None

    if proc.returncode != 0:
        logger.error(
            "Скрипт установки nats-server завершился с кодом %d: %s",
            proc.returncode,
            proc.stderr.strip() or proc.stdout.strip(),
        )
        return None
    return proc.stdout.strip()


def describe_platform() -> str:
    """Краткое текстовое описание ОС."""

    return (
        f"{platform.system()} {platform.machine()} "
        f"(CPython {platform.python_version()})"
    )


def main() -> int:
    """Выполнить установку зависимостей

    Returns:
        `0` при успехе.
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    logger.info("Платформа: %s", describe_platform())
    logger.info("Устанавливаем nats-server. Подожди ...")
    out = install_nats()
    if out is None:
        logger.error("Не удалось установить nats-server %s", NATS_INSTALL)
        return 1

    logger.info(out)
    logger.info("Установка nats-server завершена. Запуск приложения: python main.py")

    return 0


if __name__ == "__main__":
    sys.exit(main())
