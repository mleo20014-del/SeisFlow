# Seismic_Processing v0.1

Современное геофизическое кроссплатформенное desktop-приложение для обработки сейсмических данных.

---

## Поддерживаемые ОС и платформы

| ОС | Рекомендуемые версии | Рекомендации по железу |
|---|---|---|
| Windows | 10/11 | с AMD или Intel, наличие видеокарты NVIDIA |
| Linux | дистрибутивы с glibc 2.34+ | с AMD или Intel, наличие видеокарты NVIDIA |
| macOS | 14+ | M-серия на Apple Silicon с GPU|

>Конкретные минимальные требования к железу зависят от выбранной **комплектации приложения**. Референс - машина разработки ПО

Машина разработки приложения с оптимизацией вычислений для local комплектации:

```txt
ASUS Vivobook M6500QC на Ubuntu 26.04.1 LTS (GNOME) с характеристиками: 
CPU=Ryzen 5 5600H (6 ядер, 12 потоков),

GPU=Nvidia GeForce RTX 3050 Mobile,
CUDA: CUDA 13.2 (2048 ядер, драйвер 595.91.07),
VRAM=4Gb GDDR6,

RAM=16Gb ОЗУ (2×8Gb DDR4-3200),
SSD=512Gb
```

## Выбор комплектации приложения

| Комплектация | Что означает | Мин. требования к железу |
|---|---|---|
| local | работа исключительно на вашем железе | >[RAM=16Gb, VRAM=4Gb, SSD=512Gb] |
| remote | расчёт/хранение удалённо, UI у вас | <[RAM=16Gb, VRAM=4Gb, SSD=512Gb] |
| full | local+вычислительный бэкэнд и хранилище для ваших данных | >=[RAM=16Gb, VRAM=4Gb]|


1. **local** - комплектация централизует визуальную оболочку приложения и высокооптимизированные вычисления/хранение на вашем железе.

Плюсы:  
+ все данные находятся только у вас и защищены `keyring`
+ отсутствие зависания пользовательского интерфейса (совсем)

Минусы: 
- ограничение вычислительных мощностей железом
- ограничения вместимости хранилища памятью
- возможна борьба UI за ресурсы с другими процессами из-за чего расчёты могут работать медленнее заявленного (нужна будет дополнительная настройка ограничений под ваш ПК в `Настройки`) 


2. **remote** - комплектация выносит вычисления и хранение на удалённый бэкэнд, поэтому ваше локальное железо перестаёт бороться за ресурсы и занимается исключительно пользовательским интерфейсом.

Плюсы:  
+ быстрые вычисления на выбранных серверах
+ безопасное современное хранилище огромной вместимости
+ многопользовательский режим с иерархией и правами доступа
+ 

Минусы: 
- нужна будет дополнительная настройка по нашей методичке (не сложно)
- вероятна задержка/дёргание при визуализации тяжёлых данных из-за сетевого I/O bound
- 

3. **full** - комплектация объединяет функционал local и remote версии. Предоставлена максимально гибкая архитектура для распределённого вычисления и хранения.

Плюсы:  
+ 
+ 
+ 
+ 

Минусы: 
- 
- 
- 




## Требования до установки

* Свободная память на компьютере не менее 10Gb

---

## Установка

**Первичную установку можно произвести 2 способами:**

<details>
   <summary>1. (Автоматическая)- "У вас нет git, python и uv"</summary>
   <p>1.1. Запустите команду для вашей ОС</p>
<details>
   <summary>Bash (Linux / macOS)</summary>

```bash
set -e
AUTH="mleo20014-del"
REPO="Seismic_processing"
BRANCH="main"
DIR="$HOME/Seismic_processing"

echo -e "\n=== Устанавливаем/проверяем менеджер-установщик uv ==="
curl -LsSf https://astral.sh/uv/install.sh | sh
uv --version

echo -e "\n=== Скачиваем и рапаковываем приложение ==="
curl -LSf -o "$DIR.zip" "https://github.com/$AUTH/$REPO/archive/refs/heads/$BRANCH.zip"
rm -rf "$DIR" && mkdir -v "$DIR"
cd "$DIR"
unzip "$DIR.zip" -d "$DIR"
cd "$DIR/$REPO-$BRANCH"

echo -e "\n=== Устанавливаем необходимые зависимости ==="
uv sync     

cd install_app
uv run install.py
echo -e "\n=== Готово. Установили приложение сюда: $(pwd)"

echo -e "\n=== Запускаем приложение ==="
cd ..
uv run main.py

# или запускаем `GDK_BACKEND=x11 uv run main.py` для нового GNOME 40+
# Принудительно включаем X11 (XWayland) вместо Wayland
```     

</details>
<details>
   <summary> PowerShell (Windows)</summary>

```powershell
$ErrorActionPreference = "Stop"
$AUTH="mleo20014-del"
$REPO="Seismic_processing"
$BRANCH="main"
$DIR=Join-Path $env:LOCALAPPDATA "Programs\Seismic_processing_v0"

Write-Host "Устанавливаем/проверяем менеджер-установщик uv ..."
irm https://astral.sh/uv/install.ps1 | iex
$env:Path="$env:USERPROFILE\.local\bin;$env:Path"
uv --version

Write-Host "Скачиваем и рапаковываем приложение ..."
iwr "https://github.com/$AUTH/$REPO/archive/refs/heads/$BRANCH.zip" -OutFile "$DIR.zip"
if (Test-Path $DIR) { Remove-Item $DIR -Recurse -Force }; New-Item $DIR -ItemType Directory -Verbose
Expand-Archive -Path "$DIR.zip" -DestinationPath $DIR
cd "$DIR\$REPO-$BRANCH"

Write-Host "Устанавливаем необходимые зависимости ..."
uv sync                 

cd "$DIR\install_app"
uv run install.py
Write-Host "Готово. Установили приложение сюда: $(Get-Location)"

Write-Host "Запускаем приложение ..."
cd ..
uv run main.py
```
</details>
</details>


## Запуск приложения через терминал

```bash
cd Seismic_processing   #переход в директорию с приложением
uv run main.py          #запуск
```


## Лицензия

Свободная лицензия