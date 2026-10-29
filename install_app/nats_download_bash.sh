cd ~

VERSION="v2.15.1"

echo -e "\n=== Определение параметров системы ==="
OS=$(uname -s | tr '[:upper:]' '[:lower:]')

# 2. Определяем архитектуру процессора
ARCH=$(uname -m)
if [ "$ARCH" = "x86_64" ]; then
    ARCH="amd64"
elif [ "$ARCH" = "aarch64" ] || [ "$ARCH" = "arm64" ]; then
    ARCH="arm64"
elif [ "$ARCH" = "mips64" ]; then
    ARCH="mips64le"
elif [ "$ARCH" = "ppc64" ]; then
    ARCH="ppc64le"
elif [ "$ARCH" = "armv7l" ] || [ "$ARCH" = "armv6l" ]; then
    ARCH="arm6"
fi

echo -e "\nОС: $OS"
echo "Архитектура: $ARCH"
echo "Версия NATS для установки: $VERSION"

ARCHIVE_NAME="nats-server-${VERSION}-${OS}-${ARCH}"

echo -e "\n=== Скачивание архива с бинарником и SHA256SUMS ==="
LINK_tar="https://github.com/nats-io/nats-server/releases/download/${VERSION}/${ARCHIVE_NAME}.tar.gz"
LINK_sha="https://github.com/nats-io/nats-server/releases/download/${VERSION}/SHA256SUMS"
echo "Ссылка на архив с бинарником: $LINK_tar"
echo "Ссылка на архив с sha256: $LINK_sha"

download_sha256() {
    echo -e "\n1. Скачивание SHA256SUMS"
    curl -Lf -o SHA256SUMS "${LINK_sha}"

}

download_archive() {
    echo -e "\n2. Скачивание архива с бинарником"
    curl -Lf -o "${ARCHIVE_NAME}.tar.gz" "${LINK_tar}"
}

check_archive() {
    echo -e "\n3. Проверка архива ..."
    grep "${ARCHIVE_NAME}.tar.gz" SHA256SUMS | sha256sum -c -
}

download_sha256
download_archive
check_archive
while [ $? -ne 0 ]; do
    echo ""
    echo "❌ Проверка НЕ пройдена: архив повреждён или не скачался"
    read -r -p "Перезапустить установку? (д/н): " answer
    case "$answer" in
        д|Д|y|Y)
            rm -f "${ARCHIVE_NAME}.tar.gz"
            rm -f SHA256SUMS
            download_sha256
            download_archive
            check_archive
            ;;
        *)
            echo "Установка прервана пользователем."
            exit 1
            ;;
    esac
done

echo -e "\n✅ Целостность архива подтверждена. Идём дальше ..."

echo -e "\n=== Распаковка архива ==="
mkdir -p ./Seismic_processing/bin/nats

tar -xvzf "${ARCHIVE_NAME}.tar.gz" -C "$HOME/Seismic_processing/bin/nats" --strip-components=1 || {
    echo "❌ Распаковка не удалась."
    exit 1
}

echo -e "\nОчищаем временные файлы ...\n"
rm -f "${ARCHIVE_NAME}.tar.gz"
rm -f SHA256SUMS

echo -e "Версия NATS:"
./Seismic_processing/bin/nats/nats-server --version
echo -e "\n✅ Установка завершена успешно!"
exit 0