# Команда разработки SeisFlow в Antigravity

Команда работает по FDD-циклу из `AGENTS.md` §8 и `ROADMAP.md` в составе 6 стандартных ролей (без деления на `critical` и `basic`): `plan`, `build`, `review`, `github`, `doc`, `accept`.

## Порядок работы

1. **`plan` (основной чат, скилл `seisflow-plan`)** — берёт первую незавершённую Feature из `ROADMAP.md`, согласует план с владельцем и сохраняет `/develop/plans/<feature-id>.md`. После утверждения плана вызывает субагента `github` для создания GitHub Issues и записи их номеров в `ROADMAP.md`.
2. **`build` (основной чат, скилл `seisflow-build`)** — реализует Issue за Issue по `/develop/plans/<feature-id>.md` (новые тесты не пишет), запускает обязательные проверки, делает черновой коммит в `dev` и вызывает изолированного субагента `review` на diff. `review` проверяет код и пишет полезные проверочные тесты в `/tests/tests_review/` (бюджет ≤ 100 функций до V2). При необходимости `build` также может вызывать вспомогательного субагента `github`. После исправления замечаний `review` оформляет чистовой коммит Issue в `dev` (вместе с тестами `review`) и переходит к следующему Issue, затем к следующей Feature.
3. **`doc` (изолированный субагент)** — вызывается после последнего Issue Epic; пишет `/develop/docs/<epic-id>.md` по `/develop/pattern/DOC.md` и предлагает/обновляет ADR в `/develop/adr/`.
4. **`accept` (изолированный субагент)** — вызывается после `doc`; проводит независимую приёмку Epic по разделу `ПРИЁМКА` в `ROADMAP.md`, пишет долговечные архитектурные тесты в `/tests/tests_accept/` (бюджет ≤ 20 функций на MVP+V1) и отчёт `/develop/accept/<epic-id>.md`. Только `accept` имеет право выполнять `git push origin dev` (и только после вердикта `ACCEPTED`).

## Рекомендуемые модели и маппинг `invoke_subagent`

| Роль | Режим | Предпочтительная модель | Параметр `Model` при вызове `invoke_subagent` |
| --- | --- | --- | --- |
| `plan` | Основной чат | Gemini Neon (High) | выбирается владельцем в UI |
| `build` | Основной чат | Gemini Neon (Medium) | выбирается владельцем в UI |
| `review` | Субагент (ревью + тесты `/tests/tests_review/`) | Gemini Helium (High) | `pro` |
| `accept` | Субагент (приёмка + `/tests/tests_accept/` + push `dev`) | Claude Opus 5.5 (High) | `pro` (конкретная модель через `invoke_subagent` не гарантируется) |
| `doc` | Субагент (docs/adr) | Gemini Hydrogen (Medium) | `flash` |
| `github` | Субагент (GitHub MCP + `ROADMAP.md`) | Gemini Hydrogen (Medium) | `flash` |

## Ограничения

- Прямой `git push` в `main` запрещён всем агентам. `git push origin dev` разрешён только `accept` после `ACCEPTED`.
- Доступ в `/docs` (личные материалы владельца) запрещён и блокируется хуком `safety_guard.py`.
- Доменные скиллы подключены через `.agents/skills.json` (`develop/skills/`) — загружай скилл каждой затрагиваемой зоны перед работой.
