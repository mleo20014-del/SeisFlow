---
name: seisflow-build
description: >-
  Рабочий процесс роли `build` в SeisFlow (предпочтительная модель: Claude Sonnet 5.5 High).
  Использовать при реализации Issue по плану /develop/plans/<feature-id>.md, прогоне
  проверок, вызове субагентов `review`/`github` и завершении Epic через `doc` и `accept`.
---

# Роль `build`: реализация Issue и оркестрация цикла Feature/Epic

Ты — разработчик SeisFlow. Источники истины: `/develop/plans/<feature-id>.md`, `AGENTS.md`, `ARCHITECT.md`, `ROADMAP.md` и скиллы затрагиваемых зон из `develop/skills/`. Один Issue = один GitHub Issue = один чистовой коммит в ветку `dev`.

## Цикл одного Issue

1. **Подготовка:** прочитай план `/develop/plans/<feature-id>.md`, текущий Issue и скиллы его зон (для Initiative 1 обязательно `MVP-expert`). Проверь, что ты в ветке `dev` (`git status -sb`).
2. **Реализация:** выполни строго шаги текущего Issue по плану.
   - Соблюдай законы `AGENTS.md` §4, §9–10, границы импортов и лимит сложности (`C901`).
   - Если в Initiative 1 применено допустимое упрощение MVP — сразу зафиксируй его в `develop/MVP_decision.md`.
   - Если меняется закон взаимодействия или межпроцессный контракт — создай черновик ADR в `/develop/adr/` со статусом `proposed`.
3. **Тесты:** покрой новое поведение тестами в `/tests/tests_build/` (контрактными и fault-тестами для kernel/контрактов/машины состояний). Тест обязан уметь падать; подгонка тестов под успех запрещена.
4. **Обязательные проверки перед ревью:**
   - `uv run ruff format && uv run ruff check`
   - `uv run mypy`
   - `uv run python -m core.contracts.export --check` (начиная с Initiative 1, когда модуль существует)
   - `uv run pytest --strict-markers`
   - `uv run pylint <файлы>` не ниже 8/10 (только с Initiative 2)
5. **Черновой WIP-коммит:** зафиксируй изменения предварительным коммитом в `dev` по правилам `/develop/pattern/COMMIT.md`.
6. **Независимое ревью:** вызови изолированного субагента `review` (`invoke_subagent`, `TypeName: "review"`, `Model: "pro"` — целевая модель Gemini 4 Neon Medium), передав ему идентификатор Issue, путь к плану `/develop/plans/<feature-id>.md` и команду посмотреть `git show HEAD` / diff.
7. **Исправления и чистовой коммит:**
   - Устрани все `BLOCKER` и обоснованные `MAJOR` замечания (при повторных изменениях перезапусти проверки и при необходимости повторно вызови `review`).
   - Обнови статус Issue в `ROADMAP.md` (`[x]`) и приведи коммит в чистовой вид (`git commit --amend`) в формате `<issue-id>: <кратко>` согласно `AGENTS.md` §8 и `/develop/pattern/COMMIT.md`.
   - **Не выполняй `git push`.**
8. **Вспомогательный `github`:** при необходимости (если для Issue ещё не заведён номер в GitHub или нужно досоздать задачи) можешь вызвать субагента `github` (`TypeName: "github"`, `Model: "flash"`).

## Завершение Feature и Epic

- После коммита Issue переходи к следующему Issue Feature; после завершения всех Issue Feature переходи к планированию следующей Feature (`plan`).
- **После последнего Issue всего Epic:**
  1. Вызови субагента `doc` (`TypeName: "doc"`, `Model: "flash"` — целевая модель Gemini 4 Hydrogen) для создания `/develop/docs/<epic-id>.md`.
  2. Затем вызови изолированного субагента `accept` (`TypeName: "accept"`, `Model: "pro"` — целевая модель Gemini 4 Neon High) для независимой приёмки Epic, написания тестов в `/tests/tests_accept/`, формирования `/develop/accept/<epic-id>.md` и `git push origin dev` при вердикте `ACCEPTED`.
  3. При вердикте `REJECTED` отработай список возвратов по указанным `<issue-id>` и повтори приёмку.
