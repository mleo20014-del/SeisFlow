# Уведомления о сторонних компонентах

SeisFlow распространяется по условиям GNU General Public License v3 (текст — в
[LICENSE](LICENSE)). Этот файл перечисляет сторонние компоненты, используемые
в репозитории и установке по умолчанию. Точные версии всех пакетов фиксирует
`uv.lock`; полные тексты лицензий лежат в каждом установленном дистрибутиве
(`site-packages/<pkg>-*.dist-info/`).

## Встроенный код (vendored)

| Компонент | Версия | Лицензия | Источник |
| --- | --- | --- | --- |
| NodeGraphQt (форк, каталог `ui/NodeGraphQt`) | 0.6.44 | MIT, © 2017 Johnny Chan | <https://github.com/jchanvfx/NodeGraphQt> |

Текст лицензии форка: [ui/NodeGraphQt/LICENSE](ui/NodeGraphQt/LICENSE).
Правки форка выполняются в дереве репозитория и подчиняются GPLv3 проекта.

## Прямые зависимости (default-установка)

| Пакет | Лицензия |
| --- | --- |
| PySide6-Essentials | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| PySide6-QtAds | GNU LGPL v2.1 |
| pyqtgraph | MIT |
| vtk | BSD |
| matplotlib | Matplotlib License (PSF-based) |
| dask, distributed | BSD-3-Clause |
| numpy | BSD-3-Clause (компоненты: 0BSD, MIT, Zlib, CC0-1.0) |
| scipy | BSD |
| numba | BSD-2-Clause |
| torch | BSD-3-Clause и др. (Apache-2.0 WITH LLVM-exception, MIT, BSL-1.0) |
| pylops | LGPLv3 |
| multidimio | Apache-2.0 |
| icechunk | Apache-2.0 |
| pydantic | MIT |
| mlflow | Apache-2.0 |
| nats-py | Apache-2.0 |
| SQLAlchemy | MIT |
| alembic | MIT |
| platformdirs | MIT |
| keyring | MIT |

## Extras

| Extra | Пакет | Лицензия |
| --- | --- | --- |
| `[cloud]` | boto3 | Apache-2.0 |
| `[cloud]` | fsspec | BSD-3-Clause |
| `[cloud]` | aiohttp | Apache-2.0 AND MIT |
| `[cloud]` | prometheus-client | Apache-2.0 |
| `[corp]` | psycopg | LGPL-3.0 |
| `[corp]` | PyJWT | MIT |
| `[corp]` | cryptography | Apache-2.0 OR BSD-3-Clause |
| `[corp]` | prometheus-client | Apache-2.0 |

## Dev-группа

| Пакет | Лицензия |
| --- | --- |
| pytest | MIT |
| ruff | MIT |
| mypy | MIT |
| pylint | GPL-2.0-or-later |

## Бинарники

| Компонент | Версия | Лицензия | Источник |
| --- | --- | --- | --- |
| nats-server | 2.15.1 | Apache-2.0 (текст — `bin/nats/LICENSE`) | <https://github.com/nats-io/nats-server> |

Скачивается установщиком `install_app` с проверкой SHA-256.
