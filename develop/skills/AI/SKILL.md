---
name: AI-control-manager
description: Равноправное управление приложением агентом SeisFlow (V2) — путь Proposal → HITL → команда, политика одобрения в kernel, агент на MLflow GenAI (tracing, Prompt Registry, AI Gateway, ResponsesAgent), feedback человека, evaluation и scorers, наборы оценки из одобрений, RAG. Загружать при написании tools, политики HITL и контроля качества агента.
---

# AI-control-manager

## Путь предложения

1. Агент вызывает `propose`-tool → kernel сохраняет Proposal `PENDING_APPROVAL` (`source = AI`, `reason`, `base_revision`).
2. UI получает событие `ProposalCreated` и показывает карточку в доке `Chat` (`dock.ai`) с diff параметров.
3. Человек одобряет или отклоняет через доверенный канал роли `human-approval-channel` (локальный UI; в V2 дополнительно Telegram-шлюз); kernel проверяет `actor.kind == human`, права и `expected_revision`. Nkey агента в роль одобрения не входит.
4. Одобрение применяет команду в той же транзакции; при конфликте ревизий Proposal переходит в `CONFLICT`, агент получает новую ревизию и формирует новое предложение.
5. Решение пишется в trace агента как feedback (см. ниже).

Агент работает только в своей фиксированной ветке `ai-<user_id>`: не создаёт ветки, читает и копирует ноды и графы из других веток в свою и правит свою ветку без одобрения. `MergeBranch` в `main`, `RunGraph` из своей ветки и ноды с внешними эффектами (`EXPORT_SGY`, `TRANSFER`, облачное размещение) требуют одобрения человека. Человек одобряет итоговый смысловой diff, а не каждый шаг агента.

Политика (автоодобрение read-only, пороги, таймауты, список запрещённых команд) — только в kernel (`/settings/core/policy.json`). Изменение политики не трогает агента и UI.

## Агент

- Реализация — `mlflow.pyfunc.ResponsesAgent` в `/ai/agent`, логируется как модель MLflow; версия агента = LoggedModel (`mlflow.set_active_model(...)` связывает traces с версией).
- LLM вызывается через MLflow AI Gateway (маршруты из `/users/<user>/mcp/config.json`); облачный и корпоративный LLM переключаются конфигурацией маршрута.
- Tracing — autolog провайдера (`mlflow.openai.autolog()` и аналоги) + `@mlflow.trace` для шагов агента; `mlflow.update_current_trace(tags={correlation_id, project_id, proposal_id})`.
- Prompts — `mlflow.genai.register_prompt(...)`, загрузка по alias `production` (`load_prompt("prompts:/<name>@production")`); alias переставляется только после evaluation.
- Async trace logging включён; `flush_trace_async_logging()` при остановке процесса.
- Секреты, сейсмические массивы и лишние персональные данные в traces не попадают.

## Feedback человека

- Решение по Proposal — `mlflow.log_feedback(trace_id=..., name="approval", value=approved, rationale=reason, source=AssessmentSource(source_type="HUMAN", source_id=<user_id>))`.
- Скорректированные человеком параметры — `mlflow.log_expectation(trace_id=..., name="expected_params", value=...)`.
- Feedback MLflow — аннотация качества; разрешением на исполнение он не является.

## Оценка качества

- Набор оценки — `mlflow.genai.datasets` из traces с feedback (одобренные, отклонённые, скорректированные).
- `mlflow.genai.evaluate(data=..., predict_fn=..., scorers=[...])` со scorers: `Guidelines` (правила обработки сейсмики из `/develop/adr`), `Correctness` по expectations, `RelevanceToQuery`, `RetrievalGroundedness` для RAG, собственные `@scorer` (валидность Proposal по схеме, отсутствие запрещённых команд).
- Судья под домен — `make_judge(...)` с инструкциями из Prompt Registry.
- Оптимизация prompts — `mlflow.genai.optimize_prompts(...)` только на версионированном наборе и с ревью человека перед сменой alias.

## RAG (V2)

Индекс документации — `sqlite-vec` (Local) / `pgvector` (Corp) в Project DB-движке; retriever-шаг трассируется со `span_type="RETRIEVER"`; документы `/docs` индексируются сборщиком, агент читает только индекс.

## Запреты

Агент не получает tools исполнения кода, прямого доступа к STORAGE на запись, к Project DB и к секретам; новые ноды от агента принимаются только как параметры существующих зарегистрированных типов.