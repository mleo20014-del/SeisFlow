# ADR: отказ от `seisflow_ru.ts` и упрощённая модель i18n

- **Статус:** accepted
- **Дата:** 2026-12-19
- **Принятие:** прямое решение владельца проекта
- **Решение:** владелец проекта
- **Зона:** интернационализация и локализация (`/lang`, `/ui/i18n.py`, `LANG-expert`)

## Контекст

Исходный язык разработки SeisFlow — русский (`AGENTS.md` §2). Ранее конвейер Qt Linguist генерировал две пары файлов: `lang/seisflow_ru.{ts,qm}` и `lang/seisflow_en.{ts,qm}`. При этом `seisflow_ru.ts` состоял из бесполезных дублей вида `<source>Мониторинг</source><translation>Мониторинг</translation>`, нарушая DRY и усложняя поддержку переводов. Кроме того, в `ui/i18n.py` и `lang/messages.py` различалась политика обработки третьих локалей ОС и использовался cross-language fallback.

## Решение

1. **Только английский `.ts`/`.qm` для Qt-процессов.**
   - Файлы `lang/seisflow_ru.ts` и `lang/seisflow_ru.qm` удалены.
   - `lupdate` и `lrelease` (`lang/update_translations.py`) собирают и проверяют только `lang/seisflow_en.ts` → `lang/seisflow_en.qm`.
   - Русский текст берётся напрямую из исходного кода (`self.tr(...)`, `QCoreApplication.translate(...)`) без установки `QTranslator`.
2. **Единая политика выбора языка без fallback (вариант B).**
   - Явные локали `en*` загружают английский перевод (`seisflow_en.qm` в UI/VIEWER и `en.json` в не-Qt/CLI).
   - Локали `ru*` и любые прочие/неподдерживаемые локали (`de_DE`, `C`, `POSIX`) остаются на исходном русском языке (в Qt `QTranslator` не устанавливается; в `lang/messages.py` выбирается `ru`).
   - Cross-language fallback полностью удалён: перевод атомарен — либо он есть в выбранном языке, либо в Qt показывается исходная русская строка, а в `lang/messages.py` возвращается машинный `error_code`.
3. **Каталог ошибок не-Qt процессов сохраняется двуязычным.**
   - `/lang/messages/ru.json` и `/lang/messages/en.json` сохраняются, поскольку через границы не-Qt процессов (CORE, MANAGER, WORK, CLI) передаётся только непереводимый `error_code` латиницей + `params`, а не русский текст из кода.
4. **Плюрализация и стандартные диалоги Qt.**
   - Строки со счётчиками в исходном коде пишутся цельно с `%n` в нейтральной русской формулировке (например, `"Обработано трасс: %n"`), а английские формы множественного числа задаются в `seisflow_en.ts`.
   - В начале V1 (Initiative 2) для стандартных кнопок и диалогов Qt на русском подключается штатный `qtbase_ru.qm`, уже входящий в поставку `PySide6-Essentials` (`QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)`).

## Следствия

- Исчезает дублирование русских строк в `seisflow_ru.ts`.
- Правила определения локали в UI (`ui/i18n.py`) и CLI/не-Qt (`lang/messages.py`) полностью согласованы.
- CI (`lang/update_translations.py --check`) проверяет отсутствие `seisflow_ru.{ts,qm}`, актуальность `seisflow_en.{ts,qm}` и паритет ключей/плейсхолдеров в `/lang/messages/{ru,en}.json`.
