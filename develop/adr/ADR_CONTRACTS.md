# ADR: уточнения переносимых контрактов v0.1 (язык схем, ServiceClass, ProjectNameError)

- **Статус:** accepted
- **Дата:** 2026-12-19
- **Принятие:** прямое решение владельца проекта
- **Решение:** владелец проекта
- **Зона:** переносимые контракты (`/core/contracts`, `/config/contracts`), системный слой (`/system`), каталог ошибок (`/lang/messages`)

## Контекст

После реализации Feature 1.1.1 (контракты v0.1 и `ErrorCode`) выявлены три несогласованности контрактов и нейминга:

1. **Смешение языков в JSON Schema (`/config/contracts/*.schema.json`).** Поля `Field(description=...)` писались на английском согласно `LANG-expert`, но Pydantic v2 подставлял русские docstring классов и `StrEnum` в поле `"description"` схем. В результате схемы содержали одновременно русские и английские описания.
2. **Приоритет очереди `ServiceClass` (`high` / `low`).** Значение `"low"` вводило в стилистическое и семантическое заблуждение: приоритет по умолчанию воспринимался как «низкий», хотя фактически является обычным/стандартным. Вводить три уровня (`low` / `medium` / `high`) нецелесообразно — очередь `low` простаивала бы большую часть времени; двух классов достаточно для равномерной работы очередей.
3. **Именование ошибки имени проекта.** В `system/errors.py` и реестре `ErrorCode` использовались `ProjectSlugError` и `PROJECT_SLUG_INVALID`, тогда как в домене и текстах сообщений используется понятие имени проекта.

## Решение

1. **Единый английский язык в JSON Schema контрактов.**
   - Все `title` и `description` в `/config/contracts/*.schema.json` (на уровне моделей, перечислений и полей) формируются строго на английском языке, как требует `LANG-expert`.
   - Python-docstring классов и функций в `/core/contracts/*.py` остаются на русском языке (`AGENTS.md` §9).
   - Для `ContractModel` английский `description` задаётся через нативный `model_config = ConfigDict(json_schema_extra={"description": "..."})`; для `StrEnum` — через базовый `ContractEnum` (и stdlib-совместимый `__get_pydantic_json_schema__` в `ErrorCode`).
   - Русские пользовательские подписи параметров нод размещаются отдельно в `/lang/messages/params/<node_type>.json`.

2. **Приоритет `ServiceClass`: `high` и `medium` (по умолчанию `medium`).**
   - В `core/contracts/execution.py` перечисление `ServiceClass` содержит два значения: `HIGH = "high"` и `MEDIUM = "medium"`.
   - Значение по умолчанию `ManagerConfigSnapshot.service_class` — `ServiceClass.MEDIUM`.
   - Субъекты NATS JetStream потока `WORK` и документация (`ARCHITECT.md`, `CORE-builder`, `MANAGER-builder`, `PERFORMANCE-expert`) синхронизированы на `work.dispatch.high` и `work.dispatch.medium`.

3. **Переименование `ProjectSlugError` → `ProjectNameError`.**
   - В `system/errors.py` исключение переименовано в `ProjectNameError` с `error_code = "PROJECT_NAME_INVALID"`.
   - Реестр `ErrorCode` (`core/contracts/errors.py`), каталоги `/lang/messages/{ru,en}.json`, `system/paths.py`, тесты и экспортированные схемы `/config/contracts/*.schema.json` синхронизированы.

## Следствия

- Все 21 JSON Schema в `/config/contracts/` полностью англоязычны (0 кириллических строк) при сохранении русских docstring в Python-коде.
- Очереди `WORK` и контракты `ExecutionSpec` / `ExecutionSpecDispatchRef` используют однозначные приоритеты `high` / `medium` без «низкого» дефолта.
- Контрактный код ошибки недопустимого имени проекта унифицирован как `PROJECT_NAME_INVALID`.
