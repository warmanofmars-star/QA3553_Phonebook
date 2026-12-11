# Phonebook — фреймворк автотестов

[English version](README.md)

[![Tests](https://github.com/warmanofmars-star/QA3553_Phonebook/actions/workflows/tests.yml/badge.svg)](https://github.com/warmanofmars-star/QA3553_Phonebook/actions/workflows/tests.yml)
**Свежий отчёт Allure:** [warmanofmars-star.github.io/QA3553_Phonebook](https://warmanofmars-star.github.io/QA3553_Phonebook/)

Автотесты UI и API для учебного веб-приложения [Phonebook](https://telranedu.pages.dev). Число тестов: <!-- generated:counts -->**189** (API — 130, UI — 59)<!-- /generated:counts -->.
Python + pytest; запуск локально, в Docker с Selenium Grid 4 (Chrome, Firefox, Edge),
в GitHub Actions и в собственном Jenkins.

Это учебный проект, сделанный на курсе автоматизации тестирования. Позже его пошагово
переработали после код-ревью по меркам промышленной разработки; почему приняты основные
решения — описано ниже и в комментариях в коде.

---

## Что тестируется

Тестируемое приложение — книга контактов: регистрация, вход и CRUD контактов,
фронтенд на React и REST-бэкенд.

| Область | Примеры |
|---|---|
| **API** | CRUD контактов, проверка по JSON Schema, негативные данные запросов, токены авторизации |
| **Безопасность API** | BOLA (доступ к контактам другого пользователя), mass assignment, BFLA, утечки в текстах ошибок |
| **UI** | регистрация и вход, добавление / редактирование / удаление контактов, валидация форм |
| **Гибридные** | предусловия через API, действие через UI, результат проверяется через API |
| **Playwright** | вход, перехват сети (подмена ответов бэкенда) |

Ожидаемое поведение берётся из документации проекта, а не из текущего поведения приложения:
**SRS** (требования T1–T86, F1–F16), контракт **Swagger** и ручной тест-дизайн (**STD**,
тест-кейсы TC-0001…TC-0036). В отчёте Allure тесты помечены тегами пунктов SRS (`SRS-T41`),
тест-кейсов STD (`TC-0012`) и проверок API (`API-CHECK-15`), которые они проверяют.

## Покрытие

Матрица покрытия требований — **[docs/coverage.ru.md](docs/coverage.ru.md)** (английская версия:
[docs/coverage.md](docs/coverage.md)) — генерируется из тегов тестов
скриптом [`ci/coverage_matrix.py`](ci/coverage_matrix.py) (тесты собираются, но не запускаются); пересказы требований —
в [`docs/requirements_index.yml`](docs/requirements_index.yml). CI падает, если устарела любая из двух матриц или сгенерированные цифры в любом из двух README.

<!-- generated:coverage -->

| Источник | Проверяемых | Покрыто | из них упираются в известный баг | Не покрыто |
|---|---:|---:|---:|---:|
| SRS (T1–T48, T54–T86, F1–F16) | 95 из 97 | 95 (100%) | 21 | 0 |
| Тест-кейсы STD | 33 из 34 | 33 (100%) | 12 | 0 |
| Проверки API (статья «20 проверок») | 19 из 20 | 19 (100%), проверка 14 — частично | 8 | 0 |

Непроверяемо: F15, F16, TC-0032; неприменимо: проверка API 18; частично: проверка API 14. Причины и условия пересмотра — в [docs/coverage.ru.md](docs/coverage.ru.md).

<!-- /generated:coverage -->

## Известные баги

Приложение больше не поддерживается, поэтому найденные дефекты никогда не исправят. Тесты, которые
в них упираются, помечены как ожидаемо падающие — но только через единый реестр
[`data/known_bugs.py`](data/known_bugs.py), где каждый дефект связан с нарушенным требованием:

<!-- generated:known_bugs -->

| Ключ | Требование | Фактическое поведение |
|---|---|---|
| `DUPLICATE_CONTACT` | SRS T32, T45, T70, T83; Swagger: POST /v1/contacts -> 409 Duplicate contact fields | Бэкенд сохраняет контакт с уже существующими email/телефоном |
| `EMAIL_NOT_REQUIRED` | SRS T26–T27, T64–T65 (Swagger поле email обязательным не считает) | Контакт с пустым, null или отсутствующим email сохраняется (и при создании, и при редактировании) |
| `PHONE_NOT_REQUIRED` | SRS T38–T39, T76–T77 (Swagger поле phone обязательным не считает) | Контакт без телефона (поле отсутствует или null) сохраняется — при создании и при редактировании |
| `EMAIL_NON_LATIN_ALLOWED` | SRS T6, T31, T69 | Нелатинские буквы в email принимаются: при регистрации, а в контактах — и при создании, и при редактировании |
| `EDIT_DESCRIPTION_BROKEN` | SRS раздел 2 (Update contact with valid data); STD TC-0026, TC-0027 | При изменении описания через форму редактирования сохраняется строка '[object Undefined]'. Она появляется уже в поле формы сразу после ввода — баг фронтенда, а не бэкенда |
| `TYPE_COERCION` | Swagger: ContactDto.name имеет type: string | Boolean в поле name молча приводится к строке, ответ 200 |
| `PASSWORD_NO_MAX_LENGTH` | SRS T15 | Пароль длиннее 15 символов принимается; верхнего предела нет (20, 30, 64 символа тоже регистрируются) |
| `PASSWORD_NON_LATIN_ALLOWED` | SRS T10 | Нелатинские буквы в пароле принимаются |
| `NO_AUTH_403` | Swagger: GET /v1/contacts -> 401 Unauthorized | Без заголовка Authorization сервер отвечает 403 с пустым телом |
| `NOT_FOUND_400` | Swagger: DELETE /v1/contacts/{id} -> 404 Contact not found | Для несуществующего или чужого контакта сервер отвечает 400 вместо 404 |
| `WRONG_CONTENT_TYPE_500` | HTTP: ошибка клиента обрабатывается кодом 4xx, а не 5xx | На Content-Type text/plain сервер падает с 500 Internal Server Error |
| `CUSTOMER_CAN_CLEAR_ALL` | SRS раздел 2, модуль 'Delete all contact': Customer — Can't | Обычный пользователь удаляет все свои контакты через DELETE /v1/contacts/clear (BFLA) |
| `NO_ERROR_ON_EMPTY_FIELD` | SRS F5, F6, F9 | При пустом обязательном поле форма не показывает сообщение об ошибке |
| `USER_EXISTS_WORDING` | SRS F3: 'User already exists' | Приложение показывает 'User already exist' (без окончания -s) |
| `EMAIL_ERROR_WORDING` | SRS F7: 'Email not valid: must have format email!' | Приложение показывает другой текст: 'must be a well-formed email address' |

<!-- /generated:known_bugs -->

Все известные баги воспроизводятся одинаково в Chrome, Firefox и Edge, то есть это дефекты приложения,
а не конкретного браузера.

Как реестр защищает результаты тестов:

- **Строгий xfail.** Если тест с «известным багом» вдруг проходит, прогон падает с `XPASS`: поведение
  изменилось, и тест надо пересмотреть.
- **Ожидается только падение проверки.** `raises=AssertionError`: таймаут, сетевая ошибка или ошибка
  в коде теста показываются как обычное падение, а не прячутся за известным багом.
- **Предусловия — не проверки.** Подготовка выполняется через `require()` ([`utils/preconditions.py`](utils/preconditions.py)),
  поэтому сломанное окружение никогда не выдаётся за ожидаемый дефект.
- **Проверки безопасности отдельно от проверок контракта.** Например, тест BOLA проверяет, что данные
  другого пользователя не изменились, и xfail у него нет; точный код ответа проверяет отдельный тест контракта.

## Наблюдения: плохое поведение без требования

О сбоях бэкенда SRS ничего не говорит (нефункциональные требования: *Nil*). Тесты Playwright в
[`tests/test_playwright_resilience.py`](tests/test_playwright_resilience.py) перехватывают сеть
([`utils/network_faults.py`](utils/network_faults.py): код ошибки, задержанный запрос, оборванное соединение)
и делятся на три категории:

| Категория | Реестр | Смысл | В прогоне |
|---|---|---|---|
| Известный баг | [`data/known_bugs.py`](data/known_bugs.py) | Нарушает требование (SRS, Swagger) | строгий xfail |
| Наблюдение | [`data/observations.py`](data/observations.py) | Требования нет; ожидание основано на общих принципах UX или семантике HTTP. **Не нарушение требования** — решение за аналитиком | строгий xfail, тег `OBS-<KEY>` |
| Хорошее поведение | — | Приложение уже ведёт себя правильно; тест следит, чтобы так и осталось | проходит |

Наблюдения по важности:

<!-- generated:observations -->

| № | Ключ | Что происходит | Источник ожидания |
|---:|---|---|---|
| 1 | `DOUBLE_SUBMIT` | Кнопка Save не блокируется на время запроса: двойной клик отправляет два POST /v1/contacts и создаёт два одинаковых контакта (сам дубль — известный баг DUPLICATE_CONTACT, SRS T45) | Общие принципы UX: защита формы от повторной отправки |
| 2 | `SILENT_FAILURE` | При 500 или обрыве сети на добавление, редактирование и удаление интерфейс ничего не сообщает | Общие принципы UX: видимость состояния системы, сообщение об ошибке |
| 3 | `EDIT_FORM_CLOSES_ON_FAILURE` | Форма редактирования закрывается сразу при нажатии Save, ещё до ответа сервера, поэтому при сбое PUT /v1/contacts введённые значения пропадают | Общие принципы UX: не терять введённые пользователем данные |
| 4 | `ENDLESS_LOADING` | При 500 на GET /v1/contacts список навсегда остаётся в состоянии 'Loading...' | Общие принципы UX: у загрузки есть конец — данные, пустое состояние или ошибка |
| 5 | `EXPIRED_SESSION_NO_REDIRECT` | При 401 на GET /v1/contacts интерфейс остаётся на /contacts с 'Loading...' и кнопкой Sign Out | Семантика HTTP 401 (RFC 9110): запрос требует аутентификации |
| 6 | `UNHANDLED_NETWORK_ERROR` | При обрыве сети на POST /v1/contacts на странице необработанное исключение 'Failed to fetch' | Общие практики фронтенда: сетевые ошибки fetch перехватываются |

<!-- /generated:observations -->

Защищённое хорошее поведение: при сбое `PUT` в карточке и на бэкенде остаётся старое значение; при сбое
`DELETE` остаются карточка и контакт; при сбое `POST` ничего не создаётся, а данные в форме сохраняются;
пустой список показывает *No Contacts here!*; медленный список сначала показывает `Loading...`, затем контакты.

Тестами не покрыто: при неудачном входе (500) ошибка сообщается дважды и по-разному — на странице
*Login Failed with code 500*, в alert — *Undefined Error 500*.

В матрице покрытия наблюдения идут отдельным разделом; в покрытие SRS они не входят.

## Ключевые решения

- **Каждому тесту — свой новый пользователь.** Фикстура `temp_user` регистрирует нового пользователя через API,
  поэтому тесты изолированы друг от друга и от любых реальных данных и безопасно идут параллельно (`pytest-xdist`).
  Постоянная учётная запись для запуска набора не нужна. Бэкенд — общий учебный стенд, поэтому после
  каждого теста контакты его пользователя удаляются через API по одному. Сам пользователь остаётся:
  в API нет удаления пользователей.
- **API — для предусловий и проверки, UI — для действия.** Фикстуры `create_contact` / `created_contact`
  готовят данные через API; затем UI-тесты проверяют сохранённое состояние через API, а не верят тому, что
  показывает страница. Так тесты ловят баг `EDIT_DESCRIPTION_BROKEN`: бэкенд хранит
  `[object Undefined]` вместо введённого описания.
- **Негативные асинхронные проверки ждут, пока плохое случится.** `eventually()` ([`utils/waits.py`](utils/waits.py))
  несколько секунд опрашивает бэкенд: проверка сразу после клика прошла бы, хотя баг на месте.
- **Читаемые отчёты.** Действия Page Object — шаги Allure с понятными названиями (`@step`);
  вызовы API прикладывают запрос и ответ, пароли и токены маскируются.
- **Одно место для конфигурации.** Переменные окружения читаются только в [`config.py`](config.py);
  остальной код импортирует `settings`.

Почему приняты эти решения, чего они стоят и какие дефекты фреймворка исправили: [docs/review.ru.md](docs/review.ru.md) (английская версия: [docs/review.md](docs/review.md)).

## Структура проекта

```text
api/            API-клиент: единая точка request(), таймауты, вложения Allure с маскированием
api_tests/      тесты API, контракта и безопасности
tests/          UI-тесты на Selenium и тесты Playwright
pages/          Page Objects (публичные действия пользователя; ожидания и локаторы приватные)
drivers/        фабрика WebDriver: локальные браузеры или Selenium Grid
data/           генераторы тестовых данных, негативные данные в CSV, реестры известных багов и наблюдений
models/         dataclass'ы Contact и User
schemas/        JSON Schema для ответов API
utils/          логирование, шаги Allure, ожидания, валидаторы, предусловия, сбои сети для Playwright
ci/             скрипт, объединяющий результаты Allure по браузерам в GitHub Actions
```

## Запуск тестов

### Локально

Нужен **Python 3.14** (сам код совместим с 3.12+).

```bash
git clone https://github.com/warmanofmars-star/QA3553_Phonebook.git
cd QA3553_Phonebook
py -3.14 -m venv .venv             # Windows; на Linux / macOS: python3.14 -m venv .venv
.venv\Scripts\activate             # Windows; на Linux / macOS: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
playwright install chromium
cp .env.example .env               # Windows: copy .env.example .env
```

Создавайте venv с явной версией Python: на Windows с несколькими установленными Python простой
`python -m venv` может взять другую версию (например, 3.15), а lock-файлы собраны под 3.14. Проверьте
`python --version` после активации. Коммитьте тоже из активированного `.venv`: хуки pre-commit для ruff
берут ruff, установленный там.

`requirements.txt` и `requirements-dev.txt` — lock-файлы (всё дерево зависимостей, их генерирует
pip-compile из `requirements.in` / `requirements-dev.in`; dev-файл — слой поверх основного).
Правятся только файлы `*.in`, а lock-файлы пересобираются `ci/lock_requirements.sh` в базовом образе
из Dockerfile (см. `commands.md`); CI падает, если пины разошлись с исходниками.

Укажите `USE_GRID=false` в `.env`, чтобы браузеры запускались локально, затем:

```bash
pytest -n 4 --alluredir=allure-results       # весь набор в 4 параллельных воркерах
pytest -m api                                # только API-тесты
pytest -m "smoke and ui" --browser_name=firefox
allure serve allure-results                  # открыть отчёт
```

Маркеры: `smoke`, `regression`, `api`, `ui`, `hybrid`, `security`, `playwright`.
Все настройки описаны в [`.env.example`](.env.example) и [`config.py`](config.py).

### В Docker (Selenium Grid 4)

Браузер задаётся двумя переменными с одинаковым значением — `chrome`, `firefox` или `edge`:
`COMPOSE_PROFILES` запускает узлы браузера, `BROWSER` сообщает тестам, какой браузер использовать.

```bash
COMPOSE_PROFILES=chrome BROWSER=chrome docker compose up --build --exit-code-from qa-framework
COMPOSE_PROFILES=edge BROWSER=edge PYTEST_ADDOPTS='-m "smoke"' docker compose up --build --exit-code-from qa-framework
```

Тесты Selenium идут на узлах Selenium Grid (хаб и два узла выбранного браузера). Каждый узел пишет
видео своих сессий, и видео прикладывается к отчёту Allure. Образы Grid compose скачивает сам.
Пока стек запущен, интерфейс Grid доступен по адресу `http://localhost:4444/ui/` (слэш в конце обязателен).
Порт на хосте задаёт `GRID_HOST_PORT` (по умолчанию `4444`); сборки Jenkins используют `4445`, чтобы локальный
стек и сборка Jenkins на одной машине не занимали порт друг друга. Тесты обращаются к хабу внутри сети
compose как `selenium-hub:4444`, поэтому порт на хосте на них не влияет.
Раньше стек работал на Selenoid; его заменили, потому что проект Selenoid больше не развивается.
Другие команды: [`commands.md`](commands.md).

## CI

**GitHub Actions** ([`.github/workflows/tests.yml`](.github/workflows/tests.yml)) запускается на каждый push в `main`
и на каждый pull request:

- job линтера: `ruff check` и `ruff format --check`; актуальность матрицы трассировки на обоих языках
  ([`docs/coverage.ru.md`](docs/coverage.ru.md), английская — [`docs/coverage.md`](docs/coverage.md)) и сгенерированных
  цифр в обоих README (`README.md` и `README.ru.md`)
  (`ci/coverage_matrix.py --check`, который заодно сверяет ключи таблиц багов и наблюдений с реестрами); все образы
  `selenium/*` в `docker-compose*.yml` на одном теге Selenium Grid 4 (`ci/check_selenium_images.py`); lock-файлы
  соответствуют `requirements*.in` (`ci/lock_requirements.sh --check`, сравнивает закреплённые версии);
  `.github/dependabot.yml` и workflow проходят проверку по своим JSON-схемам (check-jsonschema);
- job поиска секретов (gitleaks), который сканирует только новые коммиты push или pull request;
- тесты API и Playwright (`-m "api or playwright"`) — один раз, в Docker без Selenium Grid:
  браузер из матрицы им не нужен (Playwright всегда запускает свой Chromium);
- остальные UI-тесты (`-m "not api and not playwright"`) — в Chrome, Firefox и Edge параллельно (матрица),
  каждый в Docker Compose с Selenium Grid;
- один отчёт Allure на все job'ы с историей трендов, публикуется на GitHub Pages из `main`
  (для pull request он доступен как артефакт сборки); тесты API и Playwright подписаны `[API]`,
  UI-тесты — браузером (`[CHROME]`, `[FIREFOX]`, `[EDGE]`); перед генерацией отчёта сырые результаты
  проверяются на незамаскированные пароли и токены (`ci/scan_report_secrets.py`), и отчёт с находками
  не публикуется;
- уведомление в Telegram с результатом каждой части и числом тестов.

Два выражения дополняют друг друга, поэтому каждый тест идёт ровно в одном job'е: <!-- generated:pipeline -->тестов один раз — 147, UI-тестов в каждом из 3 браузеров — 42; всего прогонов тестов за конвейер: 147 + 42 × 3 = 273 (без разбиения: 189 × 3 = 567)<!-- /generated:pipeline -->.
Это проверяется, а не предполагается: `ci/coverage_matrix.py` падает, если тест отобран обоими job'ами, ни одним
или запускается в CI вне матрицы покрытия (`api_tests/` и `tests/`).
Ручной запуск (`workflow_dispatch`) принимает `test_marker`; он объединяется с выражением каждого job'а
как `(marker) and (expression)`. Job, которому маркер не оставил тестов, завершается успешно, ничего не запустив;
в остальных запусках (push, pull request, ручной запуск без маркера) пустой отбор роняет job,
поэтому сломанное выражение разбиения не может сделать конвейер зелёным, ничего не протестировав.

Упавшие тесты роняют конвейер; отчёт при этом всё равно генерируется.

**Jenkins** ([`Jenkinsfile`](Jenkinsfile)) работает в локальном Docker-контейнере
([`docker-compose.jenkins.yml`](docker-compose.jenkins.yml)) и запускается webhook'ом GitHub через
туннель ngrok. Параметры: браузер и маркеры pytest. Упавшие тесты помечают сборку `UNSTABLE`,
ошибки инфраструктуры — `FAILURE`; историю трендов хранит плагин Allure. Обе CI-системы отправляют уведомление
в Telegram одним скриптом, [`ci/notify_telegram.sh`](ci/notify_telegram.sh), который сообщает об отказе доставки,
а не игнорирует его. Как поднять этот Jenkins с нуля: [`docs/jenkins.md`](docs/jenkins.md).

## Качество кода

- **ruff** — линтер и форматтер, настроен в [`pyproject.toml`](pyproject.toml); проверяется и в CI.
- **pre-commit** ([`.pre-commit-config.yaml`](.pre-commit-config.yaml)) — запускается перед каждым коммитом: базовые
  проверки файлов (пробелы, конец файла, синтаксис YAML/TOML, маркеры конфликтов слияния, большие файлы, приватные ключи), ruff,
  проверки `.github/dependabot.yml` и workflow по JSON-схемам, проверка тегов образов Selenium и
  **gitleaks**. ruff и check-jsonschema берутся из `.venv` проекта (версии — в `requirements-dev.in`),
  поэтому коммитьте из активированного `.venv`. Кроме встроенных правил gitleaks, собственное правило в
  [`.gitleaks.toml`](.gitleaks.toml) ловит пароли в стиле `.env`, которые встроенные правила не находят.
  Та же версия и конфигурация gitleaks работают в CI на новых коммитах, где проверку нельзя пропустить.

```bash
pre-commit install            # один раз после клонирования
pre-commit run --all-files    # проверить весь проект вручную
```

- **Dependabot** ([`.github/dependabot.yml`](.github/dependabot.yml)) — один сгруппированный pull request в месяц на все
  экосистемы (pip, pre-commit, GitHub Actions, Docker, Docker Compose), с выдержкой 14 дней для новых релизов.
  Pull request'ы бота ревьюит и сливает владелец репозитория; как именно — в [`commands.md`](commands.md).

## Известные ограничения

- **Jenkins настроен только для локального обучения.** Самому тестовому стеку сокет Docker больше
  не нужен, но Jenkins по-прежнему запускает `docker compose` через сокет Docker хоста: его контейнер работает
  от root с доступом к сокету (по сути это root на хосте), сборки идут прямо на контроллере,
  а Jenkins открыт наружу через ngrok. В промышленной схеме сборки шли бы на одноразовых агентах,
  Grid был бы общим постоянно работающим сервисом, а Jenkins не был бы доступен публично.
- **В приложении нет атрибутов `data-testid`.** Локаторы опираются на стабильные префиксы имён классов CSS Modules,
  например `[class^='contact-item_card__']`; пересборка фронтенда с другими префиксами классов их сломает.
- **Тесты зависят от внешнего учебного окружения.** Фронтенд и бэкенд (на Heroku) не входят
  в этот репозиторий; если они недоступны, тесты падают.
- **Покрытие Playwright минимальное:** два теста, демонстрирующие подход, включая подмену ответов сети.
  Основной UI-набор работает на Selenium.
- **Видео есть только в Docker.** Узлы Grid пишут их в том Docker, к которому локальный запуск
  доступа не имеет.
- **Косметическая проблема в Allure:** у каждой фикстуры есть лишний шаг teardown `<fixture>::<lambda>`
  со статусом *Unknown*. Это несовместимость pytest 9 (он регистрирует внутренний финализатор
  для каждой фикстуры) и allure-pytest 2.16; на результаты тестов не влияет.

## Лицензия

[Apache License 2.0](LICENSE)
