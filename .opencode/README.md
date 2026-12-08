# Команда агентов OpenCode (human-in-loop)

Конфигурация: `opencode.json` (провайдеры, общие права) + `.opencode/agents/*.md` (роли). Общий контекст всех агентов — `AGENTS.md` и `ROADMAP.md`.

Структура работ — FDD: `Initiative → Epic → Feature → Issue`, идентификатор вида `2.1.3.2`. Один Issue = один GitHub Issue = один коммит в `dev`. Слияние `dev` в `main` выполняется по Epic после вердикта `ACCEPTED`.

## Роли и модели

| Агент | Режим | Модель | Почему |
|---|---|---|---|
| `plan` | primary | `opencode-go/glm-5.3` | Сильное рассуждение и архитектура; планирует одну Feature |
| `github` | subagent | `mage_ai/qwen3.8-flash-next:ud-q6_k_xl-vision` | Создаёт GitHub Issues (Issue ROADMAP = GitHub Issue) |
| `build` | primary | `opencode-go/minimax-m3` | Лучшее цена/качество для агентного кодинга; основной потребитель лимита |
| `review` | subagent | `mage_ai/qwen3.8-flash-next:ud-q6_k_xl-vision` | Другое семейство моделей, чем у `build`, — взгляд без самоподтверждения |
| `doc` | subagent | `mage_ai/qwen3.8-flash-next:ud-q6_k_xl-vision` | Хороший русский язык для документации. Шаблон и правила: `/develop/pattern/DOC.md` |
| `accept` | primary | `opencode-go/glm-5.3` | Самая строгая и сильная модель-критик. Непредвзятое решение |

## Цикл разработки

1. `plan` берёт одну Feature из `ROADMAP.md` → `/develop/plans/<feature-id>.md` (шаги каждого Issue, файлы, контракты, тесты, связь с ПРИЁМКОЙ). Критические противоречия — вопросом владельцу в чате.
2. `@github` → GitHub Issue на каждый Issue Feature; номера записываются в `ROADMAP.md`.
3. `build` → Issue по плану → `@review` на diff → коммит в `dev` формата `<issue-id>: <кратко>`. Следующий Issue — после коммита предыдущего.
4. `@doc` после последнего Issue Epic → `/develop/docs/<epic-id>.md`, при необходимости ADR.
5. **Независимая приёмка:** `accept` в новой сессии без контекста → `/develop/acceptance/<epic-id>.md` → вердикт `ACCEPTED` / `REJECTED` → решение человека.
6. Владелец запускает CI и `git push origin dev`; после проверки — слияние в `main`.

## Права (human-in-loop)

- `push` в `main` запрещён всем агентам; `push` в `dev` — только владелец.
- Коммит у `build` — с подтверждением; `review` не правит файлы, `doc` не запускает команды, кроме чтения git.
- `sudo`, `rm -rf`, `git reset --hard`, `git clean` запрещены.