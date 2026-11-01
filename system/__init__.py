"""Пакет system: единый источник сведений о системе.

Основные функции:
    os_name, session_type, profile_key, screens,
    threads, gpu_available, gpu_backend,
    full_profile, detect_platform, probe_screens, has_mixed_dpi

Контракт:
    write_system_contract, load_system_contract, CONTRACT_PATH

Приоритет:
    read_config
"""

from .contract import CONTRACT_PATH, load_system_contract, write_system_contract
from .platform import (
    PlatformInfo,
    ScreenInfo,
    detect_platform,
    full_profile,
    gpu_available,
    gpu_backend,
    has_mixed_dpi,
    os_name,
    probe_screens,
    profile_key,
    screens,
    session_type,
    threads,
)
from .priority import read_config

__all__ = [
    "CONTRACT_PATH",
    "PlatformInfo",
    "ScreenInfo",
    "detect_platform",
    "full_profile",
    "gpu_available",
    "gpu_backend",
    "has_mixed_dpi",
    "load_system_contract",
    "os_name",
    "probe_screens",
    "profile_key",
    "read_config",
    "screens",
    "session_type",
    "threads",
    "write_system_contract",
]
