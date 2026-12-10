"""
Реестр наблюдений: плохое поведение приложения, о котором в требованиях НИЧЕГО не сказано.

Чем наблюдение отличается от известного бага (data/known_bugs.py):
  * known_bug — нарушение конкретного требования (SRS, Swagger). Это дефект.
  * observation — требования нет (в SRS нефункциональные требования — "Nil"),
    но ожидание обосновано общепринятыми принципами: UX, семантикой HTTP и т.п.
    Это НЕ нарушение требования, а обоснованное ожидание. Решение — за аналитиком:
    подтвердить ожидание как требование или принять текущее поведение.

    @observation("DOUBLE_SUBMIT")
    def test_double_click_sends_one_post(...):

Механика та же, что у known_bug:
  * строгий xfail (strict=True): если поведение исправят, тест упадёт с XPASS —
    и наблюдение надо убрать из реестра, а тест оставить обычной проверкой;
  * raises=AssertionError: в xfail уходят только провалы проверок, а сбой окружения
    (таймаут, сеть, ошибка в коде теста) остаётся обычным FAILED;
  * причина xfail начинается с "[OBS-KEY]" — по ней наблюдение находит генератор
    матрицы покрытия (ci/coverage_matrix.py). Тег теста — OBS-<KEY>.

Правила для этого файла:
  1. Ключ — UPPER_SNAKE_CASE, описывает суть поведения.
  2. source — откуда ожидание (НЕ SRS: "общие принципы UX", "семантика HTTP 401"...).
  3. description — что приложение делает на самом деле.
  4. rationale — почему ожидание разумно, в одну-две фразы.
  5. fixed_when — проверяемое условие исправления: что именно должен увидеть assert теста
     с тегом OBS-<KEY>, чтобы тест прошёл (XPASS). Формулируется по проверке теста, а не
     по ожиданию «в общем»: «интерфейс сообщает об ошибке» — не условие, «за 5 с появился
     диалог или текст со словом ошибки» — условие. Поле обязательное, без значения по
     умолчанию: наблюдение без него не импортируется. Поменялась проверка — поменяй и его.
  6. Порядок — по важности: первым идёт то, что портит данные пользователя.
  7. Каждое текстовое поле — пара: русский оригинал и английский текст с суффиксом _en
     (source_en, description_en, rationale_en, fixed_when_en). Английский идёт в таблицу
     README, её генерирует ci/coverage_matrix.py. Поменял русский — поменяй и _en: иначе
     README тихо устареет. fixed_when_en так же проверяем, как оригинал. Значений по
     умолчанию нет — запись без перевода не импортируется. Причина xfail в отчёте Allure
     тоже английская: "[OBS-KEY] <description_en>. Not a requirement violation, but an
     expectation: <source_en>".
"""

from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class Observation:
    source: str  # откуда ожидание (не требование)
    source_en: str
    description: str  # фактическое поведение приложения
    description_en: str
    rationale: str  # почему ожидание обосновано
    rationale_en: str
    fixed_when: str  # что должен увидеть assert теста, чтобы наблюдение считалось исправленным
    fixed_when_en: str  # поля *_en — те же тексты по-английски, для таблицы README


OBSERVATIONS: dict[str, Observation] = {
    "DOUBLE_SUBMIT": Observation(
        source="Общие принципы UX: защита формы от повторной отправки",
        description=(
            "Кнопка Save не блокируется на время запроса: двойной клик отправляет два POST /v1/contacts "
            "и создаёт два одинаковых контакта (сам дубль — известный баг DUPLICATE_CONTACT, SRS T45)"
        ),
        rationale="Пользователь создаёт два одинаковых контакта, не желая этого; бэкенд дубль не отклоняет",
        fixed_when="Двойной клик по Save, пока первый POST /v1/contacts ждёт ответа, отправляет ровно один POST",
        source_en="UX: protect forms from double submission",
        description_en=(
            "Save is not disabled while the request is pending: a double click sends two `POST /v1/contacts` "
            "and creates two identical contacts (the duplicate itself is the known bug `DUPLICATE_CONTACT`, SRS T45)"
        ),
        rationale_en=(
            "The user creates two identical contacts without meaning to; the backend does not reject the duplicate"
        ),
        fixed_when_en=(
            "A double click on Save while the first `POST /v1/contacts` is awaiting its response sends exactly one POST"
        ),
    ),
    "SILENT_FAILURE": Observation(
        source="Общие принципы UX: видимость состояния системы, сообщение об ошибке",
        description="При 500 или обрыве сети на добавление, редактирование и удаление интерфейс ничего не сообщает",
        rationale="Пользователь не узнаёт, что действие не выполнено, и считает данные сохранёнными или удалёнными",
        fixed_when=(
            "При 500 на POST, PUT, DELETE и обрыве сети на POST за 5 с после действия появляется диалог "
            "или новый видимый текст со словом ошибки (error, fail, wrong, try again, ошибка...)"
        ),
        source_en="UX: visibility of system status",
        description_en="A 500 or a dropped connection on add, edit or delete shows no message at all",
        rationale_en="The user does not learn that the action failed and believes the data was saved or deleted",
        fixed_when_en=(
            "On a 500 for POST, PUT, DELETE and on a dropped connection for POST, within 5 s of the action "
            "a dialog or new visible text with an error word (error, fail, wrong, try again, ошибка...) appears"
        ),
    ),
    "EDIT_FORM_CLOSES_ON_FAILURE": Observation(
        source="Общие принципы UX: не терять введённые пользователем данные",
        description=(
            "Форма редактирования закрывается сразу при нажатии Save, ещё до ответа сервера, "
            "поэтому при сбое PUT /v1/contacts введённые значения пропадают"
        ),
        rationale="Закрытие формы выглядит как успешное сохранение, а исправить и повторить уже нечего",
        fixed_when="После 500 на PUT /v1/contacts форма редактирования открыта и в поле имени — введённое значение",
        source_en="UX: do not lose user input",
        description_en=(
            "The edit form closes as soon as Save is clicked, before the server responds, "
            "so on a failed `PUT /v1/contacts` the entered values are lost"
        ),
        rationale_en="Closing the form looks like a successful save, and there is nothing left to correct and retry",
        fixed_when_en=(
            "After a 500 on `PUT /v1/contacts` the edit form is open and the name field holds the entered value"
        ),
    ),
    "ENDLESS_LOADING": Observation(
        source="Общие принципы UX: у загрузки есть конец — данные, пустое состояние или ошибка",
        description="При 500 на GET /v1/contacts список навсегда остаётся в состоянии 'Loading...'",
        rationale="Пользователь ждёт бесконечно и не может отличить медленную сеть от сбоя",
        fixed_when="После 500 на GET /v1/contacts индикатор 'Loading...' исчезает не позже чем через 10 с",
        source_en="UX: loading ends with data, an empty state or an error",
        description_en="A 500 on the contact list leaves `Loading...` forever",
        rationale_en="The user waits forever and cannot tell a slow network from a failure",
        fixed_when_en="After a 500 on `GET /v1/contacts` the `Loading...` indicator disappears within 10 s",
    ),
    "EXPIRED_SESSION_NO_REDIRECT": Observation(
        source="Семантика HTTP 401 (RFC 9110): запрос требует аутентификации",
        description="При 401 на GET /v1/contacts интерфейс остаётся на /contacts с 'Loading...' и кнопкой Sign Out",
        rationale="Сессия недействительна, и единственное полезное действие — войти заново",
        fixed_when="После 401 на GET /v1/contacts не позже чем через 10 с адрес страницы содержит /login",
        source_en="HTTP 401 semantics (RFC 9110)",
        description_en="A 401 on the contact list keeps the user on `/contacts` with `Loading...` and *Sign Out*",
        rationale_en="The session is invalid, and the only useful action is to sign in again",
        fixed_when_en="After a 401 on `GET /v1/contacts` the page URL contains `/login` within 10 s",
    ),
    "UNHANDLED_NETWORK_ERROR": Observation(
        source="Общие практики фронтенда: сетевые ошибки fetch перехватываются",
        description="При обрыве сети на POST /v1/contacts на странице необработанное исключение 'Failed to fetch'",
        rationale="Необработанное исключение — признак того, что ошибочный путь в коде не предусмотрен",
        fixed_when="После обрыва сети на POST /v1/contacts на странице нет ни одного необработанного исключения",
        source_en="Frontend practice: fetch errors are handled",
        description_en="A dropped connection on `POST` raises an unhandled `Failed to fetch` in the page",
        rationale_en="An unhandled exception is a sign that the error path in the code was not anticipated",
        fixed_when_en="After a dropped connection on `POST /v1/contacts` the page has no unhandled exceptions",
    ),
}


def observation(key: str) -> pytest.MarkDecorator:
    """Маркер xfail для наблюдения из реестра.

    Работает и как декоратор теста, и внутри pytest.param(..., marks=observation("...")).
    Тег OBS-<KEY> ставится на тест отдельно (@allure.tag) — его сверяет генератор матрицы.
    """
    if key not in OBSERVATIONS:
        raise KeyError(f"Неизвестное наблюдение {key!r}. Добавь его в data/observations.py с источником ожидания.")
    item = OBSERVATIONS[key]
    return pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason=f"[OBS-{key}] {item.description_en}. Not a requirement violation, but an expectation: {item.source_en}",
    )
