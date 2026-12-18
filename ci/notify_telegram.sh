#!/bin/sh
# Уведомление о прогоне в Telegram — общее для GitHub Actions и Jenkins.
#
# Вход — только через окружение:
#   TG_BOT_TOKEN  токен бота
#   TG_CHAT_ID    id чата
#   TG_TEXT       текст сообщения
#   TG_REASON     необязательно: причина неуспеха. Непустая добавляется к тексту
#                 строкой «Причина: …»; не задана или пустая — текст уходит как есть
#                 (так вызывает GitHub Actions: его вызов этой переменной не знает)
#
# Почему отдельный скрипт, а не curl в каждом пайплайне: раньше отправка была
# `curl -sS ... > /dev/null || true`. Без проверки ответа curl считает HTTP 401/400
# успехом, и протухший токен или неверный chat_id проходили молча — без следа в логах.
# Здесь отказ Telegram печатается как предупреждение с кодом и причиной.
#
# Скрипт строго POSIX sh: шаги `sh` в Jenkins исполняет /bin/sh (dash), а в контейнере
# Jenkins нет ни bash, ни python, ни jq — только sh, sed, grep и curl.
#
# Выход всегда 0: уведомление не должно менять исход сборки — но и не должно молчать.
# Токен в вывод не попадает никогда: нет set -x, URL не печатается, а из ошибок curl
# путь /bot<токен>/ вырезается.

if [ -z "${TG_BOT_TOKEN:-}" ] || [ -z "${TG_CHAT_ID:-}" ]; then
    echo "Telegram: уведомление пропущено: не задан TG_BOT_TOKEN или TG_CHAT_ID"
    exit 0
fi

# Предупреждение. В GitHub Actions — workflow command ::warning: она становится
# аннотацией на странице запуска, и отказ видно без чтения лога шага.
warn() {
    if [ "${GITHUB_ACTIONS:-}" = "true" ]; then
        # % в тексте команды — служебный символ, его нужно экранировать как %25
        printf '::warning title=Telegram::%s\n' "$(printf '%s' "$1" | sed 's/%/%25/g')"
    else
        printf 'ВНИМАНИЕ: Telegram: %s\n' "$1"
    fi
}

body=$(mktemp) || { warn "уведомление не отправлено: не удалось создать временный файл"; exit 0; }
errlog=$(mktemp) || { rm -f "$body"; warn "уведомление не отправлено: не удалось создать временный файл"; exit 0; }
# Временные файлы удаляются при любом исходе, в том числе при прерывании сборки
trap 'rm -f "$body" "$errlog"' EXIT
trap 'exit 0' HUP INT TERM

text="${TG_TEXT:-}"
if [ -n "${TG_REASON:-}" ]; then
    text="${text}
Причина: ${TG_REASON}"
fi

# --max-time: недоступный api.telegram.org не должен вешать пост-шаг сборки.
# --data-urlencode: переводы строк, эмодзи и спецсимволы текста не ломают запрос.
# Без --fail: тело ответа нужно и при ошибке — в нём причина (description).
http_code=$(curl -sS --max-time 20 -o "$body" -w '%{http_code}' -X POST \
    "https://api.telegram.org/bot${TG_BOT_TOKEN}/sendMessage" \
    --data-urlencode "chat_id=${TG_CHAT_ID}" \
    --data-urlencode "text=${text}" 2>"$errlog")
curl_rc=$?

# Успех — только HTTP 200 и "ok":true в ответе: одного кода выхода curl мало
if [ "$http_code" = "200" ] && grep -q '"ok":true' "$body"; then
    echo "Telegram: уведомление отправлено"
    exit 0
fi

if [ "$http_code" = "000" ] || [ -z "$http_code" ]; then
    # Ответа не было: DNS, соединение, таймаут. Текст ошибки curl — без пути с токеном
    reason=$(sed 's#/bot[^/]*/#/bot***/#g' "$errlog" | tr '\n' ' ')
    warn "уведомление не отправлено: HTTP 000 (сетевая ошибка, код выхода curl ${curl_rc}) ${reason}"
else
    # description — человекочитаемая причина отказа из JSON-ответа Telegram
    description=$(sed -n 's/.*"description":"\([^"]*\)".*/\1/p' "$body")
    warn "уведомление не отправлено: HTTP ${http_code}: ${description:-ответ без description}"
fi
exit 0
