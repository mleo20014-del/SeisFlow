"""Типизованные ошибки установщика SeisFlow.

Каждая ошибка несёт `error_code` (латиницей) и понятный текст на русском.
На границе CLI ошибка превращается в сообщение и ненулевой код возврата.
"""

from __future__ import annotations

from system.errors import SeisFlowError


class ManifestError(SeisFlowError):
    """Манифест бинарников повреждён или не прошёл валидацию."""

    error_code = "INSTALL_MANIFEST_INVALID"


class UnsupportedPlatformError(SeisFlowError):
    """Платформа не входит в поддерживаемую матрицу установщика."""

    error_code = "INSTALL_PLATFORM_UNSUPPORTED"


class SyncError(SeisFlowError):
    """Не удалось воспроизвести окружение установки."""

    error_code = "INSTALL_SYNC_FAILED"


class DownloadError(SeisFlowError):
    """Не удалось скачать архив бинарника."""

    error_code = "INSTALL_DOWNLOAD_FAILED"


class ChecksumMismatchError(SeisFlowError):
    """SHA-256 скачанного архива не совпал с манифестом."""

    error_code = "INSTALL_CHECKSUM_MISMATCH"


class ArchiveError(SeisFlowError):
    """Архив повреждён или не содержит ожидаемый бинарник."""

    error_code = "INSTALL_ARCHIVE_INVALID"


class BinaryInvalidError(SeisFlowError):
    """Извлечённый бинарник не отвечает на проверку версии."""

    error_code = "INSTALL_BINARY_INVALID"
