"""
Реестр известных дефектов тестируемого приложения.

Приложение учебное и больше не поддерживается: найденные баги никто не исправит.
Поэтому тесты, которые на них натыкаются, помечаются как "ожидаемо падающие" (xfail).
Но помечаются НЕ как попало, а через этот реестр:

    @known_bug("DUPLICATE_CONTACT")
    def test_api_add_contact_duplicate(...):

Что это даёт:
  * Весь список дефектов проекта — в одном файле. Это и документация, и единый источник правды.
  * У каждого бага есть ссылка на требование: SRS (PDF в docs/requirements/) или Swagger (api-docs.json).
    Если ссылки нет — это не баг, а наше ожидание, и xfail ставить нельзя.
  * Опечатка в ключе даёт ошибку сразу при сборе тестов, а не тихий пропуск.
  * Все xfail строгие (strict=True): если тест вдруг ПРОЙДЁТ, прогон упадёт с XPASS.
    Это сигнал, что поведение изменилось и тест больше не проверяет то, что думаем.
  * raises=AssertionError: в xfail уходят ТОЛЬКО провалы проверок. Если тест упал
    по другой причине (таймаут Selenium, сеть, ошибка в коде теста), это обычный FAILED,
    и он не спрячется за "известным багом".

Правила для этого файла:
  1. Ключ — короткое имя в UPPER_SNAKE_CASE, описывает суть дефекта.
  2. requirement — откуда известно, что это баг (номер требования SRS или раздел Swagger).
  3. description — что приложение делает на самом деле.
  4. Каждое текстовое поле — пара: русский оригинал и английский текст с суффиксом _en
     (requirement_en, description_en). Английский идёт в таблицу README, её генерирует
     ci/coverage_matrix.py, и в причину xfail в отчёте Allure:
     "[KEY] <description_en>. Requirement: <requirement_en>" (префикс [KEY] ищет генератор матрицы).
     Поменял русский — поменяй и _en: иначе README и отчёт тихо устареют.
     Значений по умолчанию нет — запись без перевода не импортируется.
"""

from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class KnownBug:
    requirement: str  # на каком требовании основана проверка
    requirement_en: str  # то же по-английски — для таблицы README
    description: str  # фактическое (неправильное) поведение приложения
    description_en: str  # то же по-английски — для таблицы README


KNOWN_BUGS: dict[str, KnownBug] = {
    # ---------- Контакты: валидация и дубликаты ----------
    "DUPLICATE_CONTACT": KnownBug(
        requirement="SRS T32, T45, T70, T83; Swagger: POST /v1/contacts -> 409 Duplicate contact fields",
        description="Бэкенд сохраняет контакт с уже существующими email/телефоном",
        requirement_en="SRS T32, T45, T70, T83; Swagger 409",
        description_en="Duplicate email / phone is saved",
    ),
    "EMAIL_NOT_REQUIRED": KnownBug(
        requirement="SRS T26–T27, T64–T65 (Swagger поле email обязательным не считает)",
        description="Контакт с пустым, null или отсутствующим email сохраняется (и при создании, и при редактировании)",
        requirement_en="SRS T26–T27, T64–T65",
        description_en="Contact with an empty, null or missing email is saved (create and update)",
    ),
    "PHONE_NOT_REQUIRED": KnownBug(
        requirement="SRS T38–T39, T76–T77 (Swagger поле phone обязательным не считает)",
        description="Контакт без телефона (поле отсутствует или null) сохраняется — при создании и при редактировании",
        requirement_en="SRS T38–T39, T76–T77",
        description_en="Contact without a phone is saved (create and update)",
    ),
    # RFC 6531 допускает нелатинские адреса, поэтому требование SRS стоит подтвердить
    # у аналитика. Пока тесты следуют SRS
    "EMAIL_NON_LATIN_ALLOWED": KnownBug(
        requirement="SRS T6, T31, T69",
        description=(
            "Нелатинские буквы в email принимаются: при регистрации, "
            "а в контактах — и при создании, и при редактировании"
        ),
        requirement_en="SRS T6, T31, T69",
        description_en="Non-Latin letters in the email are accepted (registration and contacts)",
    ),
    "EDIT_DESCRIPTION_BROKEN": KnownBug(
        requirement="SRS раздел 2 (Update contact with valid data); STD TC-0026, TC-0027",
        description=(
            "При изменении описания через форму редактирования сохраняется строка '[object Undefined]'. "
            "Она появляется уже в поле формы сразу после ввода — баг фронтенда, а не бэкенда"
        ),
        requirement_en="SRS section 2 (update with valid data); STD TC-0026, TC-0027",
        description_en=(
            "Editing the description in UI saves `[object Undefined]`; "
            "it appears in the form field right after typing — a frontend bug"
        ),
    ),
    "TYPE_COERCION": KnownBug(
        requirement="Swagger: ContactDto.name имеет type: string",
        description="Boolean в поле name молча приводится к строке, ответ 200",
        requirement_en="Swagger: `ContactDto.name` is `type: string`",
        description_en="Boolean in `name` is silently converted to a string, response 200",
    ),
    # ---------- Регистрация: правила пароля ----------
    "PASSWORD_NO_MAX_LENGTH": KnownBug(
        requirement="SRS T15",
        description=(
            "Пароль длиннее 15 символов принимается; верхнего предела нет (20, 30, 64 символа тоже регистрируются)"
        ),
        requirement_en="SRS T15",
        description_en="Password longer than 15 characters is accepted; there is no upper limit",
    ),
    "PASSWORD_NON_LATIN_ALLOWED": KnownBug(
        requirement="SRS T10",
        description="Нелатинские буквы в пароле принимаются",
        requirement_en="SRS T10",
        description_en="Non-Latin letters in the password are accepted",
    ),
    # ---------- API: контракт ответов ----------
    "NO_AUTH_403": KnownBug(
        requirement="Swagger: GET /v1/contacts -> 401 Unauthorized",
        description="Без заголовка Authorization сервер отвечает 403 с пустым телом",
        requirement_en="Swagger 401",
        description_en="Missing `Authorization` header returns 403 with an empty body",
    ),
    "NOT_FOUND_400": KnownBug(
        requirement="Swagger: DELETE /v1/contacts/{id} -> 404 Contact not found",
        description="Для несуществующего или чужого контакта сервер отвечает 400 вместо 404",
        requirement_en="Swagger 404",
        description_en="Missing or foreign contact returns 400",
    ),
    "WRONG_CONTENT_TYPE_500": KnownBug(
        requirement="HTTP: ошибка клиента обрабатывается кодом 4xx, а не 5xx",
        description="На Content-Type text/plain сервер падает с 500 Internal Server Error",
        requirement_en="HTTP semantics",
        description_en="`text/plain` body crashes the server with 500",
    ),
    # ---------- API: права доступа ----------
    "CUSTOMER_CAN_CLEAR_ALL": KnownBug(
        requirement="SRS раздел 2, модуль 'Delete all contact': Customer — Can't",
        description="Обычный пользователь удаляет все свои контакты через DELETE /v1/contacts/clear (BFLA)",
        requirement_en="SRS section 2 (Delete all contacts: Customer — Can't)",
        description_en=(
            "A regular user deletes all of their own contacts via `DELETE /v1/contacts/clear`, "
            "which the SRS forbids for a Customer (BFLA)"
        ),
    ),
    # ---------- UI: сообщения об ошибках ----------
    "NO_ERROR_ON_EMPTY_FIELD": KnownBug(
        requirement="SRS F5, F6, F9",
        description="При пустом обязательном поле форма не показывает сообщение об ошибке",
        requirement_en="SRS F5, F6, F9",
        description_en="Empty required field shows no error message",
    ),
    "USER_EXISTS_WORDING": KnownBug(
        requirement="SRS F3: 'User already exists'",
        description="Приложение показывает 'User already exist' (без окончания -s)",
        requirement_en="SRS F3",
        description_en="Error text differs from the requirement",
    ),
    "EMAIL_ERROR_WORDING": KnownBug(
        requirement="SRS F7: 'Email not valid: must have format email!'",
        description="Приложение показывает другой текст: 'must be a well-formed email address'",
        requirement_en="SRS F7",
        description_en="Error text differs from the requirement",
    ),
}


def known_bug(key: str) -> pytest.MarkDecorator:
    """Маркер xfail для известного дефекта из реестра.

    Работает и как декоратор теста, и внутри pytest.param(..., marks=known_bug("...")).
    """
    if key not in KNOWN_BUGS:
        raise KeyError(f"Неизвестный баг {key!r}. Добавь его в data/known_bugs.py с ссылкой на требование.")
    bug = KNOWN_BUGS[key]
    return pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason=f"[{key}] {bug.description_en}. Requirement: {bug.requirement_en}",
    )
