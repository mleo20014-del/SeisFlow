# Установка рабочей директории в профиль пользователя
Set-Location $HOME[cite: 2]

$VERSION = "v2.15.1"[cite: 1]
$OS = "windows"[cite: 2]

# 2. Определяем архитектуру процессора
$RAW_ARCH =$env:PROCESSOR_ARCHITECTURE[cite: 2]
if ($RAW_ARCH -eq "AMD64") {
    $ARCH = "amd64"[cite: 2]
} elseif ($RAW_ARCH -eq "ARM64") {
    $ARCH = "arm64"[cite: 2]
} else {
    $ARCH = "amd64"[cite: 2]
}

Write-Host "`nОС: $OS"[cite: 1, 2]
Write-Host "Архитектура: $ARCH"[cite: 1, 2]
Write-Host "Версия NATS для установки: $VERSION"[cite: 1]

$ARCHIVE_NAME = "nats-server-${VERSION}-${OS}-${ARCH}"[cite: 1, 2]

Write-Host "`n=== Скачивание архива с бинарником и SHA256SUMS ==="[cite: 1]
$LINK_zip = "https://github.com/nats-io/nats-server/releases/download/${VERSION}/${ARCHIVE_NAME}.zip"[cite: 1, 2]
$LINK_sha = "https://github.com/nats-io/nats-server/releases/download/${VERSION}/SHA256SUMS"[cite: 1]
Write-Host "Ссылка на архив с бинарником: $LINK_zip"[cite: 1]
Write-Host "Ссылка на архив с sha256: $LINK_sha"[cite: 1]

function Download-Sha256 {
    Write-Host "`n1. Скачивание SHA256SUMS"[cite: 1]
    Invoke-WebRequest -Uri $LINK_sha -OutFile "SHA256SUMS" -UseBasicParsing
}

function Download-Archive {
    Write-Host "`n2. Скачивание архива с бинарником"[cite: 1]
    Invoke-WebRequest -Uri $LINK_zip -OutFile "${ARCHIVE_NAME}.zip" -UseBasicParsing
}

function Check-Archive {
    Write-Host "`n3. Проверка архива ..."[cite: 1]
    if (!(Test-Path "SHA256SUMS") -or !(Test-Path "${ARCHIVE_NAME}.zip")) {
        return $false
    }
    
    $shaContent = Get-Content "SHA256SUMS" -Raw
    $expectedHash = $null
    foreach ($line in ($shaContent -split "`r?`n")) {
        if ($line -like "*${ARCHIVE_NAME}.zip*") {
            $expectedHash = ($line -split "\s+")[0].Trim()
            break
        }
    }
    
    if (-not $expectedHash) {
        return $false
    }
    
    $actualHash = (Get-FileHash -Path "${ARCHIVE_NAME}.zip" -Algorithm SHA256).Hash.ToLower()
    return ($actualHash -eq $expectedHash.ToLower())
}

Download-Sha256
Download-Archive
$isChecked = Check-Archive

while (-not $isChecked) {
    Write-Host ""
    Write-Host "❌ Проверка НЕ пройдена: архив повреждён или не скачался"[cite: 1]
    $answer = Read-Host "Перезапустить установку? (д/н)"[cite: 1]
    if ($answer -match "^[дdyY]") {
        Remove-Item -Path "${ARCHIVE_NAME}.zip" -Force -ErrorAction SilentlyContinue
        Remove-Item -Path "SHA256SUMS" -Force -ErrorAction SilentlyContinue
        Download-Sha256
        Download-Archive
        $isChecked = Check-Archive
    } else {
        Write-Host "Установка прервана пользователем."[cite: 1]
        exit 1
    }
}

Write-Host "`n✅ Целостность архива подтверждена. Идём дальше ..."[cite: 1]

Write-Host "`n=== Распаковка архива ==="[cite: 1, 2]
$BIN_PATH = "$env:LOCALAPPDATA\Programs\Seismic_processing\bin\nats"
if (!(Test-Path $BIN_PATH)) {
    New-Item -ItemType Directory -Force -Path $BIN_PATH | Out-Null
}

$TMP_PATH = "$env:LOCALAPPDATA\Programs\nats_tmp"
if (Test-Path $TMP_PATH) {
    Remove-Item -Path $TMP_PATH -Recurse -Force -ErrorAction SilentlyContinue
}
New-Item -ItemType Directory -Force -Path $TMP_PATH | Out-Null

Expand-Archive -Path "${ARCHIVE_NAME}.zip" -DestinationPath $TMP_PATH -Force

if (Test-Path "$TMP_PATH\$ARCHIVE_NAME\nats-server.exe") {
    Move-Item -Path "$TMP_PATH\$ARCHIVE_NAME\nats-server.exe" -Destination $BIN_PATH -Force
} else {
    Write-Host "❌ Распаковка не удалась."[cite: 1, 2]
    exit 1
}

Write-Host "`nОчищаем временные файлы ...`n"[cite: 1]
Remove-Item -Path "${ARCHIVE_NAME}.zip" -Force -ErrorAction SilentlyContinue
Remove-Item -Path "SHA256SUMS" -Force -ErrorAction SilentlyContinue
Remove-Item -Path $TMP_PATH -Recurse -Force -ErrorAction SilentlyContinue

Write-Host "Версия NATS:"[cite: 1]
& "$BIN_PATH\nats-server.exe" --version
Write-Host "`n✅ Установка завершена успешно!"[cite: 1, 2]
exit 0