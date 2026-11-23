---
name: MCP-builder
description: MCP-сервер SeisFlow (V2) — процесс seisflow-ai, генерация tools из реестра контрактов, отображение tool → Proposal/запрос kernel, транспорт, конфигурация подключений в стиле «всё есть конфигурация» в /users/<user>/mcp. Загружать при настройке подключения LLM-агента к «ручкам» приложения.
---

# MCP-builder

## Процесс

- `seisflow-ai` — отдельный процесс; MCP-сервер на официальном Python SDK `mcp` (`FastMCP`).
- Транспорт для локального агента — `stdio`; для подключения внешнего клиента — Streamable HTTP только на `127.0.0.1` с токеном из `keyring`.
- MCP-сервер — клиент kernel (NATS request/reply), прав больше, чем у оператора, не имеет; actor = `{kind: agent, id: <agent_id>}`, `source = AI`.

## Генерация tools

- Источник — `core.contracts.registry`: для каждой команды и каждого типа ноды генерируется tool с JSON Schema входа из pydantic-модели и описанием из docstring/`description` полей (RU/EN по локали).
- Генерация выполняется при старте и по событию `RegistryChanged`; ручное описание tools запрещено.
- Классы tools:
  - `read` — запросы проекций, поиск по проекту, чтение логов и метрик (`core.query.*`, MLflow read-only);
  - `propose` — мутации; результат всегда `pending_approval{proposal_id}` или `rejected`;
  - `explain` — расчёт `node_hash`, валидация графа без фиксации.
- Каждый `propose`-tool требует поле `reason` и `expected_revision`.

## Ресурсы и prompts MCP

- Resources: схемы контрактов (`/config/contracts`), документация нод, текущая проекция открытого проекта (read-only).
- Prompts MCP — из MLflow Prompt Registry (`mlflow.genai.load_prompt("prompts:/<name>@production")`), а не из строк в коде.

## Конфигурация «всё есть конфигурация»

`/users/<user>/mcp/config.json` (схема в `/config/contracts/mcp_config.schema.json`):

```text
providers      LLM-эндпоинты через MLflow AI Gateway (имя маршрута, не ключ)
agents         имя, модель-маршрут, prompt alias, разрешённые классы tools
tools          allowlist/denylist по имени и классу
servers        внешние MCP-серверы (V2), каждый с явным allowlist
policy         ссылка на профиль автоодобрения в /settings/core/policy.json
```

Ключи провайдеров хранятся в MLflow AI Gateway / `keyring` и в конфиге не появляются.

## Трассировка

Каждый вызов tool — span (`@mlflow.trace(span_type="TOOL")`) с `correlation_id`, `proposal_id`, именем tool и результатом kernel. Аргументы, содержащие секреты, маскируются до записи.

## Тесты

Сгенерированная схема каждого tool совпадает с JSON Schema контракта; `propose`-tool никогда не приводит к применённой мутации без команды одобрения от `actor.kind == human`.