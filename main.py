"""
main.py — точка входа приложения.

Вся инициализация находится в ui/actions/app_bootstrap.py.

i18n (D004/D011): механизм Qt Linguist закладывается изначально
  - Язык по умолчанию: RU.
  - Переключение RU/EN НЕ осуществляется. Нужный язык скачивается при установке
  - .qm файлы находятся в lang/.
"""

import sys

from ui.actions.app_bootstrap import run

if __name__ == "__main__":
    sys.exit(run())
