"""
Общие фикстуры и хуки pytest для всего проекта.

Разделы:
  1. Параметры командной строки
  2. Пользователи и API (sandbox: свой пользователь на каждый тест)
  3. Тестовые данные (контакты, созданные через API)
  4. Браузер Selenium
  5. Браузер Playwright
  6. Хуки отчётности

Как устроены зависимости фикстур (стрелка = "использует"):

    authenticated_driver ──> driver
              │
              └──────────> temp_user <── auth_api <── create_contact <── created_contact

Фикстуры по умолчанию живут в пределах одного теста. Поэтому если тест просит
и authenticated_driver, и created_contact, оба получат ОДНОГО и того же
temp_user: контакт создаётся именно у того пользователя, под которым залогинен браузер.
"""

import contextlib
import logging
import os
import platform
import re
import shutil
import time
import warnings
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

import allure
import pytest
from selenium.common.exceptions import NoAlertPresentException
from selenium.webdriver.support.events import EventFiringWebDriver

from api.contact_api import PhonebookAPI
from config import PROJECT_ROOT, settings
from data.data_generator import ContactGenerator, UserGenerator
from drivers.factory import SUPPORTED_BROWSERS, attach_session_video, create_driver
from models.contact import Contact
from models.user import User
from pages.base_page import SCREENSHOT_ATTACHED
from pages.login_page import LoginPage
from utils.listener import PhonebookListener
from utils.network_faults import NetworkFaults
from utils.preconditions import require

# ==========================================
# 1. ПАРАМЕТРЫ КОМАНДНОЙ СТРОКИ И НАСТРОЙКА ЛОГОВ
# ==========================================
LOG_DIR = PROJECT_ROOT / "logs"
LOG_ARCHIVE_DIR = LOG_DIR / "archive"
LOG_ARCHIVE_KEEP = 5  # сколько прошлых прогонов хранить в архиве
# Папка архива: время прошлого прогона, при совпадении — суффикс -2, -3...
_ARCHIVE_NAME = re.compile(r"^(\d{8}-\d{6})(?:-(\d+))?$")

# Сторонние библиотеки на уровне INFO/DEBUG пишут много служебного шума
NOISY_LOGGERS = ("urllib3", "selenium", "faker", "asyncio")


def pytest_configure(config):
    """Настраивает файл логов для текущего процесса pytest.

    Проблема: при запуске с xdist (-n 4) тесты выполняют несколько процессов-воркеров.
    Если все они пишут в ОДИН файл, они затирают друг друга. Поэтому:
      * обычный запуск             -> logs/pytest.log
      * воркер xdist (gw0, gw1...) -> logs/pytest_gw0.log, logs/pytest_gw1.log, ...
      * главный процесс xdist      -> файла нет: сам он тесты не выполняет
    Явно переданный --log-file из командной строки имеет приоритет.
    Логи прошлого прогона переносятся в logs/archive/ (хранятся LOG_ARCHIVE_KEEP последних).
    При --collect-only логи прошлого прогона не трогаются (см. ниже).
    """
    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    if config.option.collectonly:
        # Тесты только собираются — их собирают ci/coverage_matrix.py и хук pre-commit на каждом
        # коммите. Ротация на каждом коммите вытеснила бы из архива настоящие прогоны.
        # log_file тоже не задаём: pytest открывает этот файл на запись и обнуляет его,
        # даже если ничего не пишет.
        return

    worker_id = os.environ.get("PYTEST_XDIST_WORKER")  # есть только внутри воркера xdist
    is_xdist_controller = worker_id is None and config.getoption("numprocesses", default=None)

    if worker_id is None:
        # Главный процесс (или обычный запуск) стартует раньше воркеров: убираем логи прошлого
        # прогона, чтобы не путаться в старых pytest_gw*.log. Не удаляем, а переносим в архив:
        # иначе любой случайный запуск стирал бы лог прогона, который ещё нужно разобрать,
        # и это держалось бы только на дисциплине «сохрани логи до запуска».
        LOG_DIR.mkdir(exist_ok=True)
        # Ротация — удобство, а не часть проверки: из-за занятого файла прогон не должен падать.
        # Но и молча терять сбой нельзя. Не logging: файл лога этого прогона ещё не открыт,
        # запись ушла бы только в stderr в начале вывода. Предупреждение конфигурации pytest
        # попадает в итоговый «warnings summary» — его видно и локально, и в CI.
        problems = _archive_previous_logs()
        if problems:
            config.issue_config_time_warning(
                pytest.PytestWarning(
                    f"Логи прошлого прогона перенесены в {LOG_ARCHIVE_DIR} не полностью:\n" + "\n".join(problems)
                ),
                stacklevel=2,
            )
        # Очистка — всегда, даже если с файлами были ошибки: иначе каждый прогон с занятым логом
        # добавлял бы папку, и архив рос бы без предела.
        try:
            _prune_log_archive()
        except OSError as error:
            config.issue_config_time_warning(
                pytest.PytestWarning(f"Не удалось очистить архив логов {LOG_ARCHIVE_DIR}: {error}"),
                stacklevel=2,
            )

    if config.option.log_file or is_xdist_controller:
        return
    config.option.log_file = str(LOG_DIR / (f"pytest_{worker_id}.log" if worker_id else "pytest.log"))


def _archive_previous_logs() -> list[str]:
    """Переносит logs/*.log прошлого прогона в logs/archive/<время>/, каждый файл отдельно.

    Время папки — mtime самого свежего лога: это момент прошлого прогона, а не текущего.
    Существующая папка не перезаписывается — к имени добавляется суффикс.
    Возвращает строки для предупреждения по файлам, которые не удалось перенести;
    пустой список — всё перенесено.
    """
    old_logs = list(LOG_DIR.glob("*.log"))
    if not old_logs:
        return []
    try:
        newest = max(log.stat().st_mtime for log in old_logs)
        base_name = datetime.fromtimestamp(newest).strftime("%Y%m%d-%H%M%S")
        target = LOG_ARCHIVE_DIR / base_name
        suffix = 2
        while target.exists():
            target = LOG_ARCHIVE_DIR / f"{base_name}-{suffix}"
            suffix += 1
        target.mkdir(parents=True)
    except OSError as error:
        reason = f"папка архива не создана: {error}"
        return [f"{log.name}: не сохранён — будет перезаписан этим прогоном ({reason})" for log in old_logs]

    problems = []
    # Каждый файл отдельно: один занятый лог (например, pytest_gw0.log) не должен мешать
    # перенести остальные — иначе их молча обнулят воркеры этого прогона.
    for log in old_logs:
        try:
            os.replace(log, target / log.name)
            continue
        except OSError as error:
            move_error = error
        # Файл, открытый другим процессом, на Windows нельзя переместить, но можно прочитать —
        # и pytest затем откроет его как log_file и обнулит. Поэтому копируем сами, а не
        # полагаемся на то, что shutil.move внутри делает copy2 перед неудачным unlink.
        try:
            shutil.copy2(log, target / log.name)
            problems.append(f"{log.name}: скопирован, а не перенесён (файл занят: {move_error})")
        except OSError as copy_error:
            problems.append(f"{log.name}: не сохранён — будет перезаписан этим прогоном ({copy_error})")
    return problems


def _prune_log_archive() -> None:
    """Оставляет в logs/archive/ только LOG_ARCHIVE_KEEP самых новых папок архива."""
    if not LOG_ARCHIVE_DIR.is_dir():
        return
    # Только папки в формате архива: посторонние файлы и папки (заметки и т.п.) не наши — не трогаем
    archives = []
    for entry in LOG_ARCHIVE_DIR.iterdir():
        match = _ARCHIVE_NAME.match(entry.name)
        if entry.is_dir() and match:
            # Сортировка по имени, но суффикс числом: иначе "-10" окажется раньше "-2"
            archives.append(((match.group(1), int(match.group(2) or 1)), entry))
    archives.sort()
    for _, stale in archives[:-LOG_ARCHIVE_KEEP]:
        shutil.rmtree(stale)


def pytest_addoption(parser):
    parser.addoption(
        "--browser_name",
        action="store",
        default="chrome",
        choices=SUPPORTED_BROWSERS,  # список браузеров берём из фабрики — один источник правды
        help="Browser to run tests in: chrome, firefox, or edge",
    )


# ==========================================
# 2. ПОЛЬЗОВАТЕЛИ И API
# ==========================================
@dataclass
class TempUser:
    """Временный пользователь и API-клиент, уже авторизованный под ним.

    Раньше фикстура возвращала словарь {"user": ..., "api": ...}.
    С dataclass опечатка в имени поля даёт понятную ошибку, а IDE подсказывает поля.
    """

    user: User
    api: PhonebookAPI


def _register_temp_user(step_title: str) -> TempUser:
    """Регистрирует нового уникального пользователя через API."""
    user = UserGenerator.get_valid_user()
    api = PhonebookAPI()

    with allure.step(f"Setup: {step_title} {user.email}"):
        response = api.register(user.email, user.password)
        require(
            response.status_code == 200,
            f"Не удалось зарегистрировать временного пользователя: {response.status_code} {response.text}",
        )
    return TempUser(user=user, api=api)


def _delete_user_contacts(temp_user: TempUser, test_name: str) -> None:
    """Удаляет после теста все контакты временного пользователя — и созданные через API, и через UI.

    Зачем: бэкенд общий учебный, не наш, и каждый прогон оставлял на нём сотни контактов.
    Удаляем по одному через DELETE /v1/contacts/{id}, а не через DELETE /v1/contacts/clear:
    обычному пользователю clear доступен только из-за известного бага CUSTOMER_CAN_CLEAR_ALL,
    и после его исправления уборка тихо перестала бы работать.
    Уборка не валит тест: её сбой ничего не говорит о проверяемом поведении, а ошибка teardown
    превратила бы честный PASSED в ERROR. Но и молча терять сбой нельзя — поэтому одно
    PytestWarning на тест с перечнем, что не удалилось и почему (видно в «warnings summary»).
    """
    api = temp_user.api
    problems = []
    with allure.step(f"Teardown: удаление контактов пользователя {temp_user.user.email}"):
        try:
            response = api.get_contacts()
            if response.status_code == 200:
                contacts = response.json().get("contacts", [])
            else:
                contacts = []
                problems.append(f"список контактов не получен: {response.status_code} {response.text[:200]}")
        except Exception as error:  # любой сбой уборки — предупреждение, а не ERROR теста
            contacts = []
            problems.append(f"список контактов не получен: {error!r}")

        for contact in contacts:
            contact_id = contact.get("id")
            try:
                response = api.delete_contact(contact_id)
                if response.status_code != 200:
                    problems.append(f"контакт {contact_id}: {response.status_code} {response.text[:200]}")
            except Exception as error:
                problems.append(f"контакт {contact_id}: {error!r}")

    if problems:
        warnings.warn(
            pytest.PytestWarning(
                f"{test_name}: контакты пользователя {temp_user.user.email} удалены не полностью:\n"
                + "\n".join(problems)
            ),
            stacklevel=2,
        )


@pytest.fixture
def temp_user(request) -> Iterator[TempUser]:
    """Свой пользователь на каждый тест — полная изоляция данных (sandbox).

    Тесты не мешают друг другу даже при параллельном запуске через xdist.
    После теста все контакты пользователя удаляются (см. _delete_user_contacts). Сам пользователь
    остаётся на бэкенде: в API нет удаления пользователя (Swagger /v3/api-docs — только
    регистрация и логин).
    """
    user = _register_temp_user("регистрация временного пользователя")
    yield user
    _delete_user_contacts(user, request.node.nodeid)


@pytest.fixture
def second_user(request) -> Iterator[TempUser]:
    """Второй независимый пользователь — для тестов доступа к чужим данным (BOLA).

    Убирается так же, как temp_user: контакты удаляются, пользователь остаётся.
    """
    user = _register_temp_user("регистрация второго временного пользователя")
    yield user
    _delete_user_contacts(user, request.node.nodeid)


@pytest.fixture
def auth_api(temp_user: TempUser) -> PhonebookAPI:
    """API-клиент, авторизованный под temp_user. Короткий путь для API-тестов."""
    return temp_user.api


# ==========================================
# 3. ТЕСТОВЫЕ ДАННЫЕ
# ==========================================
@pytest.fixture
def create_contact(auth_api: PhonebookAPI):
    """Фабрика: создаёт контакт через API и возвращает его вместе с id.

    Фикстура возвращает ФУНКЦИЮ, поэтому один тест может создать сколько угодно
    контактов, в том числе с нужными данными:

        def test_something(create_contact):
            first = create_contact()
            second = create_contact(name="Ivan")   # переопределение полей генератора
            first.id, first.phone                  # всё известно сразу
    """

    def _create(**overrides) -> Contact:
        contact = ContactGenerator.get_random_contact(**overrides)
        with allure.step(f"Setup: создание контакта через API (телефон {contact.phone})"):
            response = auth_api.add_contact(contact.to_api_payload())
            require(
                response.status_code == 200,
                f"Предусловие: контакт не создан: {response.status_code} {response.text}",
            )
            # replace() создаёт копию dataclass с изменённым полем
            return replace(contact, id=auth_api.find_contact_id(contact.phone))

    return _create


@pytest.fixture
def created_contact(create_contact) -> Contact:
    """Один готовый контакт с известным id — самый частый случай."""
    return create_contact()


# ==========================================
# 4. БРАУЗЕР SELENIUM
# ==========================================
@pytest.fixture
def driver(request):
    """Браузер для UI-теста. Как именно он создаётся — решает drivers/factory.py."""
    browser = request.config.getoption("--browser_name")
    raw_driver = create_driver(browser)
    session_id = raw_driver.session_id  # нужен, чтобы найти видео сессии после теста

    # Обёртка с listener'ом логирует действия (клики, переходы) — см. utils/listener.py
    decorated_driver = EventFiringWebDriver(raw_driver, PhonebookListener())

    yield decorated_driver

    if settings.use_grid:
        time.sleep(1.5)  # даём видеозаписи захватить последние кадры перед закрытием
    decorated_driver.quit()

    if settings.use_grid:
        attach_session_video(session_id, browser)


@pytest.fixture
def authenticated_driver(driver, temp_user: TempUser):
    """Браузер, уже залогиненный через UI под temp_user."""
    with allure.step("Setup: UI-авторизация временного пользователя"):
        login_page = LoginPage(driver)
        login_page.open()
        login_page.login(temp_user.user.email, temp_user.user.password)
        require(login_page.is_signed_in(), "Setup: кнопка Sign Out не появилась после авторизации")
    return driver


# ==========================================
# 5. БРАУЗЕР PLAYWRIGHT
# ==========================================
@pytest.fixture
def page(context):
    """Переопределяем базовую фикстуру Playwright для авто-сохранения видео в Allure."""
    page = context.new_page()
    yield page

    video_path = page.video.path() if page.video else None

    page.close()
    context.close()

    if video_path and os.path.exists(video_path):
        allure.attach.file(
            video_path,
            name="Видео Playwright",
            attachment_type=allure.attachment_type.MP4,
        )


@pytest.fixture
def network_faults(page):
    """Сбои бэкенда для теста (utils/network_faults.py); после теста — проверка, что каждый сработал.

    Сбой, не перехвативший ни одного запроса, выглядит как устойчивость: приложение "пережило"
    ошибку, которой не было. Поэтому проверка не держится на дисциплине автора теста, а идёт
    на teardown для всех сбоев сразу. Почему именно teardown: у строгого xfail
    (raises=AssertionError) провал проверки при неприменённом сбое ушёл бы в ожидаемый xfail,
    а ошибка teardown (ERROR) за xfail не прячется.
    """
    faults = NetworkFaults(page)
    yield faults
    faults.verify_all_applied()


# ==========================================
# 6. ХУКИ ОТЧЁТНОСТИ
# ==========================================
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """При падении UI-теста прикладывает к отчёту скриншот браузера.

    Если тест упал через BasePage._fail, скриншот момента ошибки уже приложен — второй,
    снятый чуть позже, ничего не добавляет, а только дублирует вложение.
    """
    outcome = yield
    report = outcome.get_result()

    if report.when != "call" or not report.failed:
        return
    if call.excinfo is not None and getattr(call.excinfo.value, SCREENSHOT_ATTACHED, False):
        return

    driver = item.funcargs.get("driver") or item.funcargs.get("authenticated_driver")
    if not driver:
        return  # API-тест: браузера нет, скриншот не нужен

    # Открытый alert блокирует скриншот — закрываем его, если он есть.
    # Ловим только "алерта нет", а не любое исключение: иначе спрятали бы настоящий сбой драйвера
    with contextlib.suppress(NoAlertPresentException):
        driver.switch_to.alert.accept()

    test_name = item.name.replace("/", "_").replace("::", "_")
    allure.attach(
        driver.get_screenshot_as_png(),
        name=f"Скриншот ошибки: {test_name}",
        attachment_type=allure.attachment_type.PNG,
    )


def pytest_make_parametrize_id(val):
    """
    Запрещает экранировать кириллицу и скрывает динамические адреса памяти (0x...)
    у lambda-функций, чтобы воркеры pytest-xdist собирали одинаковые ID тестов.
    """
    if callable(val):
        return "lambda_mutation"
    return str(val)


def pytest_sessionfinish(session):
    """Пишет блок Environment для Allure: где и как запускались тесты.

    Раньше он заполнялся только в GitHub Actions — вручную через echo.
    Теперь его пишет сам фреймворк, и информация есть в любом отчёте:
    локальном, Docker, Jenkins, CI.
    """
    if os.environ.get("PYTEST_XDIST_WORKER"):
        return  # пишет только главный процесс, иначе воркеры перезапишут файл друг за другом

    results_dir = session.config.getoption("allure_report_dir", default=None)
    if not results_dir:
        return  # запуск без --alluredir: отчёта не будет, писать некуда

    if settings.use_grid:
        run_mode = "Selenium Grid"
    elif settings.headless or settings.is_ci:
        run_mode = "Local (headless)"
    else:
        run_mode = "Local"

    environment = {
        "Browser": session.config.getoption("--browser_name"),  # для Selenium; Playwright всегда chromium
        "RunMode": run_mode,
        "BaseUrl": settings.base_url,
        "ApiUrl": settings.api_url,
        "Python": platform.python_version(),
        "OS": f"{platform.system()} {platform.release()}",
    }
    Path(results_dir, "environment.properties").write_text(
        "\n".join(f"{key}={value}" for key, value in environment.items()) + "\n",
        encoding="utf-8",
    )
