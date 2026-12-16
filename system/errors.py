"""Типизованные ошибки системного слоя SeisFlow.

Каждая ошибка несёт `error_code` (латиницей) и понятный текст на русском.
Коды регистрируются в каталоге `/core/contracts/errors.py` (Issue 1.1.1.1),
локализация по `error_code` — в `/lang/messages/`.
"""

from __future__ import annotations


class SeisFlowError(Exception):
    """Базовое типизованное исключение с кодом и параметрами."""

    error_code = "INTERNAL_ERROR"

    def __init__(self, message: str, **params: object) -> None:
        super().__init__(message)
        self.params: dict[str, object] = dict(params)

    def __str__(self) -> str:
        return f"[{self.error_code}] {super().__str__()}"


class DataRootError(SeisFlowError):
    """Ошибка определения или подготовки каталога данных."""

    error_code = "DATA_ROOT_INVALID"


class PathNotWritableError(SeisFlowError):
    """Каталог нельзя создать или в него нельзя записать."""

    error_code = "PATH_NOT_WRITABLE"


class ProjectSlugError(SeisFlowError):
    """Недопустимое имя проекта."""

    error_code = "PROJECT_SLUG_INVALID"


class UserIdError(SeisFlowError):
    """Не удалось определить пользователя операционной системы."""

    error_code = "USER_ID_UNAVAILABLE"


class SettingsNotFoundError(SeisFlowError):
    """Файл настроек по умолчанию не найден."""

    error_code = "SETTINGS_NOT_FOUND"


class SettingsInvalidError(SeisFlowError):
    """Настройки повреждены или не прошли валидацию."""

    error_code = "SETTINGS_INVALID"
