"""
Матрица покрытия требований из тегов автотестов — на двух языках — и цифры в README.md и README.ru.md.

    python ci/coverage_matrix.py           # пересобрать обе матрицы и блоки обоих README
    python ci/coverage_matrix.py --check   # только проверить, что все четыре файла актуальны (для CI)

Матрица: docs/coverage.md — английская (на неё ссылается README), docs/coverage.ru.md — русская.
Обе строятся из одних данных одним проходом, отличаются только текстами: подписи генератора —
словарь LABELS, тексты справочника и реестров — русские поля или их пары *_en.

Тесты НЕ запускаются: pytest только собирает их (как --collect-only), а генератор
читает у каждого теста теги и маркеры известных багов. Поэтому матрица показывает,
ЧТО проверяет набор тестов, а не результат последнего прогона.

Откуда берутся данные:
  * docs/requirements_index.yml — справочник: пункты SRS, кейсы STD, 20 проверок API;
  * теги Allure на тестах (SRS-T41, TC-0012, API-CHECK-15) — статические
    @allure.tag(...), в том числе в pytest.param(..., marks=allure.tag(...));
  * параметры test_case ("TC-0007") и requirements (["T41"]) параметризованных тестов:
    эти тесты ставят теги через allure.dynamic.tag во время выполнения, при сборе
    таких тегов ещё нет — поэтому генератор читает те же значения из параметров;
  * маркер known_bug (data/known_bugs.py): строгий xfail с причиной "[KEY] ...";
  * маркер observation (data/observations.py) и тег OBS-<KEY>: наблюдения — плохое
    поведение без требования. Они идут отдельным разделом и в покрытие SRS не входят.

Опечатка в теге (SRS-T50, TC-0099) или тег на непроверяемом пункте — ошибка генерации:
иначе такой тест молча выпал бы из матрицы. Так же и справочник: неизвестный ключ,
флаг не bool, reason без флага false — ошибка (см. validate_index). Непроверяемый,
неприменимый и частичный пункт обязан иметь revisit — условие, при котором его надо
перепроверить; у остальных revisit запрещён. Каждое текстовое поле справочника — пара:
русский оригинал и *_en; поле без пары или пара без поля — ошибка (как в реестрах, без
значений по умолчанию: иначе английская матрица молча показала бы русский текст или пустоту).

README двуязычный: README.md — основной, английский (его открывает GitHub), README.ru.md —
русский перевод. Оба пишутся руками, но цифры и таблицы реестров в них генерируются — иначе
расходятся с набором и реестрами:
  * <!-- generated:NAME --> ... <!-- /generated:NAME --> — текст между маркерами
    переписывает генератор (руками не править): counts — число тестов по папкам,
    coverage — сводная таблица покрытия, pipeline — сколько прогонов даёт разбиение CI,
    known_bugs и observations — таблицы реестров data/known_bugs.py и data/observations.py
    в порядке реестра: в README.md — поля *_en, в README.ru.md — русские оригиналы. Подписи
    блоков — словарь LABELS, у каждого README — свой язык.
    Выражения -m и браузеры для pipeline читаются из .github/workflows/tests.yml,
    число тестов по выражению — сбором pytest с этим -m из корня, как в CI. Заодно
    проверяется, что разбиение запускает каждый тест матрицы ровно один раз (check_split).
Нет маркера, маркер повторён, не закрыт или неизвестен — ошибка: иначе блок молча перестал бы
обновляться. Прежние маркеры registry: (таблицы реестров писались руками) тоже неизвестны —
забытый такой блок не останется молча ручным.
Структура обоих README одна: одинаковая последовательность заголовков (#, ##, ###) и тех же
generated-маркеров в том же порядке — иначе перевод молча отстал бы от оригинала (раздел
добавили в одном README и забыли в другом). Расхождение — ошибка с номером заголовка или маркером.
Маркер внутри абзаца не ставится в начало строки: строка, начинающаяся с <!--, для Markdown —
HTML-блок, и разметка в ней (**жирный**) не отрисуется.
"""

import argparse
import contextlib
import difflib
import io
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
INDEX_PATH = ROOT / "docs" / "requirements_index.yml"
# Английская — под прежним именем: на docs/coverage.md ссылаются README и внешние ссылки
OUTPUT_PATHS = {"en": ROOT / "docs" / "coverage.md", "ru": ROOT / "docs" / "coverage.ru.md"}
# README.md — основной (английский, его открывает GitHub), README.ru.md — перевод
README_PATHS = {"en": ROOT / "README.md", "ru": ROOT / "README.ru.md"}
WORKFLOW_PATH = ROOT / ".github" / "workflows" / "tests.yml"
TEST_DIRS = ("api_tests", "tests")

sys.path.insert(0, str(ROOT))  # чтобы импортировать реестр багов так же, как его импортируют тесты
from data.known_bugs import KNOWN_BUGS  # noqa: E402
from data.observations import OBSERVATIONS  # noqa: E402

BUG_REASON = re.compile(r"^\[([A-Z0-9_]+)\]")
OBSERVATION_REASON = re.compile(r"^\[OBS-([A-Z0-9_]+)\]")

ICON_COVERED = "✅"
ICON_BUG = "🐞"
ICON_MISSING = "⬜"
ICON_UNTESTABLE = "⚪"
ICON_PARTIAL = "🟡"
ICON_OBSERVED = "👁"


class CoverageError(Exception):
    """Данные не согласованы: неизвестный тег, тег на непроверяемом пункте и т.п."""


# ==========================================
# Сбор тестов
# ==========================================
@dataclass
class CollectedTest:
    path: str  # файл теста относительно корня проекта
    function: str  # имя функции без параметров
    param_id: str | None  # id параметризации или None
    nodeid: str = ""  # node id pytest: путь от корня (прямые слэши)::имя[параметры]
    tags: set[str] = field(default_factory=set)
    bugs: set[str] = field(default_factory=set)
    observations: set[str] = field(default_factory=set)  # ключи из маркера observation


class _Collector:
    """Плагин pytest: забирает собранные тесты, ничего не запуская."""

    def __init__(self) -> None:
        self.tests: list[CollectedTest] = []

    def pytest_collection_finish(self, session) -> None:
        for item in session.items:
            self.tests.append(_describe(item))


def _describe(item) -> CollectedTest:
    callspec = getattr(item, "callspec", None)
    test = CollectedTest(
        path=Path(item.path).relative_to(ROOT).as_posix(),
        function=getattr(item, "originalname", item.name),
        param_id=callspec.id if callspec else None,
        nodeid=item.nodeid,
    )

    for mark in item.iter_markers("allure_label"):
        if mark.kwargs.get("label_type") == "tag":
            test.tags.update(str(tag) for tag in mark.args)

    if callspec:
        test_case = callspec.params.get("test_case")
        if isinstance(test_case, str):
            test.tags.add(test_case)
        requirements = callspec.params.get("requirements")
        if isinstance(requirements, (list, tuple)):
            test.tags.update(f"SRS-{r}" for r in requirements)

    for mark in item.iter_markers("xfail"):
        reason = mark.kwargs.get("reason", "")
        if match := BUG_REASON.match(reason):
            test.bugs.add(match.group(1))
        elif match := OBSERVATION_REASON.match(reason):
            test.observations.add(match.group(1))
    return test


def collect_tests(marker: str | None = None, paths: tuple[str, ...] = TEST_DIRS) -> list[CollectedTest]:
    """Собрать тесты; с marker — только отобранные выражением -m (как в job'е CI).

    paths=() — сбор из корня без путей, как это делает CI (в pytest.ini нет testpaths).
    """
    collector = _Collector()
    output = io.StringIO()
    os.chdir(ROOT)  # pytest.ini и conftest.py ищутся от текущей папки
    args = [*paths, "--collect-only", "-q", "-p", "no:cacheprovider"]
    if marker is not None:
        args += ["-m", marker]
    # PYTEST_ADDOPTS из окружения (например, -m "smoke" из прошлой команды) молча
    # сузил бы сбор, и в матрицу и README попали бы неверные цифры
    saved_addopts = os.environ.pop("PYTEST_ADDOPTS", None)
    try:
        with contextlib.redirect_stdout(output):
            exit_code = pytest.main(args, plugins=[collector])
    finally:
        if saved_addopts is not None:
            os.environ["PYTEST_ADDOPTS"] = saved_addopts
    if marker is not None and exit_code == pytest.ExitCode.NO_TESTS_COLLECTED:
        # В CI пустой отбор роняет job — значит, и цифрам по такому выражению верить нельзя
        raise CoverageError(f"Выражение -m {marker!r} не отобрало ни одного теста")
    if exit_code != pytest.ExitCode.OK:
        print(output.getvalue(), file=sys.stderr)
        where = f" с -m {marker!r}" if marker is not None else ""
        raise CoverageError(f"pytest не смог собрать тесты{where} (код {exit_code}), вывод выше")
    return collector.tests


# ==========================================
# Сопоставление тестов и требований
# ==========================================
@dataclass
class Item:
    """Пункт справочника (требование SRS, кейс STD или проверка API) и тесты на него."""

    tag: str  # как пункт выглядит в теге теста
    label: str  # как пункт показывается в таблице
    title: str
    group: str | None = None
    note: str | None = None
    untestable: str | None = None  # причина, если проверить нельзя
    untestable_kind: str = "untestable"  # ключ подписи в LABELS; для проверок API — "not_applicable"
    partial: str | None = None  # что из пункта проверить нельзя
    revisit: str | None = None  # когда пересмотреть непроверяемый или частичный пункт
    tests: list[CollectedTest] = field(default_factory=list)

    @property
    def bugs(self) -> list[str]:
        return sorted({bug for test in self.tests for bug in test.bugs})

    @property
    def status(self) -> str:
        if self.untestable:
            return "untestable"
        if not self.tests:
            return "missing"
        return "bug" if self.bugs else "covered"


# ==========================================
# Проверка справочника
# ==========================================
# Справочник проверяется «закрыто»: допустимо только перечисленное здесь. Генератор читает
# ключи через get(), и опечатка (testabel), флаг строкой ("false") или partial не на том
# уровне иначе молча игнорировались бы — а это меняет статус пункта в матрице. После
# перегенерации автор закоммитил бы неверную матрицу, так и не узнав причины.
# Новый ключ в справочнике — сначала сюда, потом в код, который его читает.
# Текстовые поля — пары «русский оригинал + *_en»: *_TEXT перечисляет оригиналы, *_KEYS — всё вместе.
SRS_TEXT = ("document",)
SECTION_TEXT = ("title",)
GAP_TEXT = ("note",)
REQUIREMENT_TEXT = ("summary", "note", "reason", "revisit")
STD_TEXT = ("document",)
CASE_TEXT = ("title", "note", "reason", "revisit")
API_CHECK_TEXT = ("title", "note", "partial", "reason", "revisit")


def _with_en(*keys: str, text: tuple[str, ...]) -> frozenset[str]:
    return frozenset({*keys, *text, *(f"{key}_en" for key in text)})


ROOT_KEYS = frozenset({"srs", "std", "api_checks"})
SRS_KEYS = _with_en("sections", "numbering_gaps", "requirements", text=SRS_TEXT)
SECTION_KEYS = _with_en("id", text=SECTION_TEXT)
GAP_KEYS = _with_en("ids", text=GAP_TEXT)
REQUIREMENT_KEYS = _with_en("id", "section", "testable", text=REQUIREMENT_TEXT)
STD_KEYS = _with_en("numbering_gaps", "cases", text=STD_TEXT)
CASE_KEYS = _with_en("id", "testable", text=CASE_TEXT)
API_CHECK_KEYS = _with_en("id", "applicable", text=API_CHECK_TEXT)


def _check_keys(entry: object, allowed: frozenset[str], place: str, problems: list[str]) -> bool:
    """Неизвестные ключи — в problems. False, если entry вообще не словарь."""
    if not isinstance(entry, dict):
        problems.append(f"{place}: ожидался словарь, а не {type(entry).__name__}")
        return False
    problems.extend(f"{place}: неизвестный ключ {key!r}" for key in sorted(set(entry) - allowed, key=str))
    return True


def _check_pairs(entry: dict, text: tuple[str, ...], place: str, problems: list[str]) -> None:
    """Есть поле — есть его *_en (непустая строка), и наоборот.

    Без пары английская матрица показала бы русский текст или пропуск, и никто бы не заметил:
    автор правит русский оригинал и смотрит русскую версию.
    """
    for key in text:
        translated = f"{key}_en"
        if key in entry and translated not in entry:
            problems.append(f"{place}: есть {key}, но нет {translated}")
        elif translated in entry and key not in entry:
            problems.append(f"{place}: есть {translated}, но нет {key} (перевод без оригинала)")
        elif translated in entry and not (isinstance(entry[translated], str) and entry[translated].strip()):
            problems.append(f"{place}: {translated} должен быть непустой строкой, а не {entry[translated]!r}")


def _check_flag(entry: dict, flag: str, place: str, problems: list[str]) -> None:
    """Флаг (testable / applicable) — строго bool; reason — только при флаге false и обязателен при нём."""
    value = entry.get(flag)
    if flag in entry and not isinstance(value, bool):
        # "false" строкой — истинное значение: пункт молча стал бы проверяемым
        problems.append(f"{place}: {flag} должен быть true или false, а не {value!r}")
        return
    if value is False and not entry.get("reason"):
        problems.append(f"{place}: {flag}: false без reason")
    if value is not False and "reason" in entry:
        problems.append(f"{place}: reason без {flag}: false (причина ни на что не влияет)")


def _check_revisit(entry: dict, flag: str, place: str, problems: list[str]) -> None:
    """revisit — обязателен у непроверяемого, неприменимого и частичного пункта, запрещён у остальных.

    Без условия пересмотра «непроверяемо» остаётся навсегда: причина (нет учётной записи
    менеджера, нет связанных сущностей) может исчезнуть, а пункт так и не перепроверят.
    У обычного пункта revisit ни на что не влияет — скорее всего, он остался от снятого флага.
    """
    needs = entry.get(flag) is False or "partial" in entry
    value = entry.get("revisit")
    if needs and not (isinstance(value, str) and value.strip()):
        problems.append(f"{place}: нет revisit (непустой строки) — когда пересмотреть пункт")
    if not needs and "revisit" in entry:
        # partial бывает только у проверок API — для SRS и STD о нём не упоминаем
        allowed = f"{flag}: false" + (" или partial" if flag == "applicable" else "")
        problems.append(f"{place}: revisit у проверяемого пункта (допустим только при {allowed})")


def _entries(container: dict, key: str, place: str, problems: list[str]) -> list:
    value = container.get(key, [])
    if not isinstance(value, list):
        problems.append(f"{place}: ожидался список, а не {type(value).__name__}")
        return []
    return value


def validate_index(index: object) -> None:
    """Все нарушения схемы справочника — одной ошибкой, чтобы чинить за один проход."""
    problems: list[str] = []
    if not _check_keys(index, ROOT_KEYS, INDEX_PATH.name, problems):
        raise CoverageError("Справочник требований некорректен:\n  " + "\n  ".join(problems))

    for part, part_keys, part_text, items_key, item_keys, item_text in (
        ("srs", SRS_KEYS, SRS_TEXT, "requirements", REQUIREMENT_KEYS, REQUIREMENT_TEXT),
        ("std", STD_KEYS, STD_TEXT, "cases", CASE_KEYS, CASE_TEXT),
    ):
        block = index.get(part, {})
        if not _check_keys(block, part_keys, part, problems):
            continue
        _check_pairs(block, part_text, part, problems)
        if part == "srs":
            for section in _entries(block, "sections", "srs.sections", problems):
                place = f"srs.sections, раздел {section.get('id') if isinstance(section, dict) else section}"
                if _check_keys(section, SECTION_KEYS, place, problems):
                    _check_pairs(section, SECTION_TEXT, place, problems)
        for gap in _entries(block, "numbering_gaps", f"{part}.numbering_gaps", problems):
            place = f"{part}.numbering_gaps, пропуск {gap.get('ids') if isinstance(gap, dict) else gap}"
            if _check_keys(gap, GAP_KEYS, place, problems):
                _check_pairs(gap, GAP_TEXT, place, problems)
        for entry in _entries(block, items_key, f"{part}.{items_key}", problems):
            place = f"{part}.{items_key}, {entry.get('id') if isinstance(entry, dict) else entry}"
            if _check_keys(entry, item_keys, place, problems):
                _check_pairs(entry, item_text, place, problems)
                _check_flag(entry, "testable", place, problems)
                _check_revisit(entry, "testable", place, problems)

    for entry in _entries(index, "api_checks", "api_checks", problems):
        place = f"api_checks, проверка {entry.get('id') if isinstance(entry, dict) else entry}"
        if not _check_keys(entry, API_CHECK_KEYS, place, problems):
            continue
        _check_pairs(entry, API_CHECK_TEXT, place, problems)
        _check_flag(entry, "applicable", place, problems)
        _check_revisit(entry, "applicable", place, problems)
        if entry.get("applicable") is False and "partial" in entry:
            # Неприменимая проверка не может быть покрыта частично: одно из двух — ошибка
            problems.append(f"{place}: partial вместе с applicable: false — противоречие")

    if problems:
        raise CoverageError("Справочник требований некорректен:\n  " + "\n  ".join(problems))


LANGUAGES = ("en", "ru")


def text(entry: dict, key: str, lang: str) -> str | None:
    """Текстовое поле справочника на языке матрицы: русский оригинал или его пара *_en.

    Пары проверены validate_index, поэтому отсутствие одного из двух здесь невозможно.
    """
    return entry.get(key if lang == "ru" else f"{key}_en")


def load_index() -> dict:
    index = yaml.safe_load(INDEX_PATH.read_text(encoding="utf-8"))
    validate_index(index)
    return index


def load_items(index: dict, lang: str) -> dict[str, list[Item]]:
    """Пункты справочника с текстами на языке lang (у каждого языка — свои объекты Item)."""

    def reason(entry: dict, flag: str) -> str | None:
        # Схема уже проверена validate_index: флаг — bool, при false есть reason
        return text(entry, "reason", lang) if entry.get(flag) is False else None

    srs = [
        Item(
            tag=f"SRS-{r['id']}",
            label=r["id"],
            title=text(r, "summary", lang),
            group=r["section"],
            note=text(r, "note", lang),
            untestable=reason(r, "testable"),
            revisit=text(r, "revisit", lang),
        )
        for r in index["srs"]["requirements"]
    ]
    std = [
        Item(
            tag=c["id"],
            label=c["id"],
            title=text(c, "title", lang),
            note=text(c, "note", lang),
            untestable=reason(c, "testable"),
            revisit=text(c, "revisit", lang),
        )
        for c in index["std"]["cases"]
    ]
    api = [
        Item(
            tag=f"API-CHECK-{c['id']}",
            label=str(c["id"]),
            title=text(c, "title", lang),
            note=text(c, "note", lang),
            untestable=reason(c, "applicable"),
            untestable_kind="not_applicable",
            partial=text(c, "partial", lang),
            revisit=text(c, "revisit", lang),
        )
        for c in index["api_checks"]
    ]

    sections = {s["id"] for s in index["srs"]["sections"]}
    unknown_sections = {i.group for i in srs} - sections
    if unknown_sections:
        raise CoverageError(f"Разделы требований не описаны в srs.sections: {sorted(unknown_sections)}")
    return {"srs": srs, "std": std, "api": api}


def link_observations(tests: list[CollectedTest]) -> dict[str, list[CollectedTest]]:
    """Тесты каждого наблюдения — по тегу OBS-<KEY>; маркер и тег должны совпадать."""
    linked: dict[str, list[CollectedTest]] = {key: [] for key in OBSERVATIONS}
    problems = []
    for test in tests:
        tagged = {tag.removeprefix("OBS-") for tag in test.tags if tag.startswith("OBS-")}
        for key in sorted(tagged | test.observations):
            if key not in OBSERVATIONS:
                problems.append(f"{_full_name(test)}: наблюдение {key} не найдено в data/observations.py")
            elif key not in tagged:
                problems.append(f"{_full_name(test)}: маркер observation({key!r}) без тега OBS-{key}")
            else:
                linked[key].append(test)
    if problems:
        raise CoverageError("Наблюдения не согласуются с реестром:\n  " + "\n  ".join(problems))
    return linked


def link_tests(items: dict[str, list[Item]], tests: list[CollectedTest]) -> None:
    by_tag = {item.tag: item for group in items.values() for item in group}
    if len(by_tag) != sum(len(group) for group in items.values()):
        raise CoverageError("В справочнике повторяются идентификаторы")

    problems = []
    for test in tests:
        for bug in sorted(test.bugs):
            if bug not in KNOWN_BUGS:
                problems.append(f"{test.path}::{test.function}: баг {bug} не найден в data/known_bugs.py")
        for tag in sorted(test.tags):
            if not tag.startswith(("SRS-", "TC-", "API-CHECK-")):
                continue  # посторонние теги матрицу не касаются
            item = by_tag.get(tag)
            if item is None:
                problems.append(f"{_full_name(test)}: тег {tag} не найден в {INDEX_PATH.name}")
            elif item.untestable:
                problems.append(f"{_full_name(test)}: тег {tag} стоит на непроверяемом пункте")
            else:
                item.tests.append(test)
    if problems:
        raise CoverageError("Теги тестов не согласуются со справочником:\n  " + "\n  ".join(problems))


def _full_name(test: CollectedTest) -> str:
    suffix = f"[{test.param_id}]" if test.param_id else ""
    return f"{test.path}::{test.function}{suffix}"


# ==========================================
# Markdown
# ==========================================
# Подписи генератора на обоих языках. Ключи у языков одинаковые — это проверяет assert ниже:
# подпись, забытая в одном языке, иначе всплыла бы KeyError только при рендере.
LABELS: dict[str, dict[str, str]] = {
    "ru": {
        "title": "Матрица покрытия требований",
        "generated": "Файл сгенерирован `ci/coverage_matrix.py`, руками не править.",
        "index": "Справочник требований — [`requirements_index.yml`](requirements_index.yml),",
        "sources": "покрытие — теги автотестов (`SRS-T41`, `TC-0012`, `API-CHECK-15`) и маркеры `known_bug`.",
        "update": "Обновить: `python ci/coverage_matrix.py`. CI проверяет актуальность: `--check`.",
        "other": "Английская версия — [coverage.md](coverage.md).",
        "legend": "Статусы: {covered} покрыто · {bug} покрыто, но тест упирается в известный баг "
        "(строгий xfail) · {partial} покрыто частично · {missing} не покрыто · "
        "{untestable} непроверяемо или неприменимо (причина и условие пересмотра — в строке).",
        "summary": "Сводка",
        "summary_head": "| | Всего | Проверяемых | Покрыто | из них 🐞 с известным багом | ⬜ Не покрыто "
        "| ⚪ Непроверяемо / неприменимо |",
        "row_srs": "Требования SRS",
        "row_std": "Тест-кейсы STD",
        "row_api": "Проверки API из статьи",
        "covered_means": "Покрыто — на пункт есть хотя бы один автотест (✅ и 🐞). Всего автотестов: {total}.",
        "bugs_line": "- **Известные баги:** {registry} в реестре `data/known_bugs.py`, "
        "на тестах из матрицы — {on_tests}; затрагивают пункты SRS — {srs}: {keys}.",
        "observations_line": "- **Наблюдения без требований:** {registry} в реестре `data/observations.py`, "
        "с тестами — {with_tests} (в покрытие SRS не входят, см. раздел в конце).",
        "missing_srs": "- **Не покрыты пункты SRS ({count}):** {ids}.",
        "missing_std": "- **Не покрыты кейсы STD ({count}):** {ids}.",
        "missing_api": "- **Не покрыты проверки API ({count}):** {ids}",
        "partial_api": "; частично — {ids}.",
        "none": "нет",
        "srs": "Требования SRS",
        "srs_head": "Пункт | Пересказ",
        "std": "Тест-кейсы STD",
        "std_head": "Кейс | Название",
        "api": "20 проверок API",
        "api_source": "По статье «Как тестировать API: 20 проверок» (Хабр, Нетология).",
        "api_head": "№ | Проверка",
        "tests": "Автотесты",
        "status": "Статус",
        "covered": "покрыто",
        "covered_bug": "покрыто, известный баг {bugs}",
        "missing": "не покрыто",
        "partial": "частично — {partial}",
        "partial_bug": "; известный баг {bugs}",
        "revisit": ". Пересмотреть, если: {revisit}",
        "untestable": "непроверяемо",
        "not_applicable": "неприменимо",
        "obs": "Наблюдения без требований",
        "obs_intro": "Плохое поведение, о котором в требованиях ничего не сказано: это не нарушение требования,\n"
        "а обоснованное ожидание (источник — в таблице). Реестр — `data/observations.py`, тег теста — `OBS-<KEY>`.",
        "obs_legend": "Статусы: {observed} наблюдается (строгий xfail) · {covered} поведение соответствует "
        "ожиданию · {missing} нет тестов.",
        "obs_head": "| Ключ | Источник ожидания | Автотесты | Статус | Исправлено, когда |",
        "obs_none": "нет тестов",
        "obs_observed": "наблюдается — {description}",
        "obs_fixed": "поведение соответствует ожиданию",
        # Блоки README.ru.md. Числа стоят после двоеточия или тире ("тестов: 189"), а не перед
        # существительным: иначе понадобились бы формы "тест / теста / тестов" под каждое число
        "readme_counts": "**{total}** (API — {api}, UI — {ui})",
        "readme_coverage_head": "| Источник | Проверяемых | Покрыто | из них упираются в известный баг | Не покрыто |",
        "readme_row_srs": "SRS ({ids})",
        "readme_row_std": "Тест-кейсы STD",
        "readme_row_api": "Проверки API (статья «20 проверок»)",
        "readme_testable": "{testable} из {total}",
        "readme_partial_one": ", проверка {ids} — частично",
        "readme_partial_many": ", проверки {ids} — частично",
        "readme_untestable": "непроверяемо",
        "readme_not_applicable": "неприменимо",
        "readme_partially": "частично",
        "readme_api_one": "проверка API ",
        "readme_api_many": "проверки API ",
        "readme_reasons": ". Причины и условия пересмотра — в [docs/coverage.ru.md](docs/coverage.ru.md).",
        "readme_pipeline": "тестов один раз — {once}, UI-тестов в каждом из {browsers} браузеров — {per_browser}; "
        "всего прогонов тестов за конвейер: {once} + {per_browser} × {browsers} = {runs} "
        "(без разбиения: {total} × {browsers} = {all})",
        "readme_bugs_head": "| Ключ | Требование | Фактическое поведение |",
        "readme_obs_head": "| № | Ключ | Что происходит | Источник ожидания |",
    },
    "en": {
        "title": "Requirements coverage matrix",
        "generated": "Generated by `ci/coverage_matrix.py`, do not edit by hand.",
        "index": "Requirements index — [`requirements_index.yml`](requirements_index.yml),",
        "sources": "coverage — test tags (`SRS-T41`, `TC-0012`, `API-CHECK-15`) and `known_bug` markers.",
        "update": "Update: `python ci/coverage_matrix.py`. CI checks that it is up to date: `--check`.",
        "other": "Russian version: [coverage.ru.md](coverage.ru.md).",
        "legend": "Statuses: {covered} covered · {bug} covered, blocked by a known bug "
        "(strict xfail) · {partial} partially covered · {missing} not covered · "
        "{untestable} not testable or not applicable (the reason and the revisit condition are in the row).",
        "summary": "Summary",
        "summary_head": "| | Total | Testable | Covered | of them 🐞 with a known bug | ⬜ Not covered "
        "| ⚪ Not testable / not applicable |",
        "row_srs": "SRS items",
        "row_std": "STD test cases",
        "row_api": "API checks from the article",
        "covered_means": "Covered — the item has at least one automated test (✅ and 🐞). "
        "Automated tests in total: {total}.",
        "bugs_line": "- **Known bugs:** {registry} in the `data/known_bugs.py` registry, "
        "{on_tests} on tests in the matrix; {srs} affect SRS items: {keys}.",
        "observations_line": "- **Observations without requirements:** {registry} in the `data/observations.py` "
        "registry, {with_tests} with tests (not counted in SRS coverage, see the last section).",
        "missing_srs": "- **SRS items not covered ({count}):** {ids}.",
        "missing_std": "- **STD test cases not covered ({count}):** {ids}.",
        "missing_api": "- **API checks not covered ({count}):** {ids}",
        "partial_api": "; partially covered — {ids}.",
        "none": "none",
        "srs": "SRS items",
        "srs_head": "Item | Summary",
        "std": "STD test cases",
        "std_head": "Case | Title",
        "api": "20 API checks",
        "api_source": 'Based on the Netology article on Habr "How to test an API: 20 checks" (in Russian).',
        "api_head": "# | Check",
        "tests": "Automated tests",
        "status": "Status",
        "covered": "covered",
        "covered_bug": "covered, known bug {bugs}",
        "missing": "not covered",
        "partial": "partially covered — {partial}",
        "partial_bug": "; known bug {bugs}",
        "revisit": ". Revisit when: {revisit}",
        "untestable": "not testable",
        "not_applicable": "not applicable",
        "obs": "Observations without requirements",
        "obs_intro": "Bad behaviour the requirements say nothing about: it does not violate a requirement,\n"
        "but breaks a reasonable expectation (its source is in the table). "
        "Registry — `data/observations.py`, test tag — `OBS-<KEY>`.",
        "obs_legend": "Statuses: {observed} observed (strict xfail) · {covered} behaviour matches "
        "the expectation · {missing} no tests.",
        "obs_head": "| Key | Source of the expectation | Automated tests | Status | Fixed when |",
        "obs_none": "no tests",
        "obs_observed": "observed — {description}",
        "obs_fixed": "behaviour matches the expectation",
        # Блоки README.md
        "readme_counts": "**{total} tests** ({api} API, {ui} UI)",
        "readme_coverage_head": "| Source | Testable | Covered | of them hit a known bug | Not covered |",
        "readme_row_srs": "SRS ({ids})",
        "readme_row_std": "STD test cases",
        "readme_row_api": 'API checks ("20 checks" article)',
        "readme_testable": "{testable} of {total}",
        "readme_partial_one": ", check {ids} partially",
        "readme_partial_many": ", checks {ids} partially",
        "readme_untestable": "not testable",
        "readme_not_applicable": "not applicable",
        "readme_partially": "partially",
        "readme_api_one": "API check ",
        "readme_api_many": "API checks ",
        "readme_reasons": " — reasons and revisit conditions in [docs/coverage.md](docs/coverage.md).",
        "readme_pipeline": "{once} tests once plus {per_browser} UI tests × {browsers} browsers "
        "= {runs} test runs per pipeline (without the split: {total} × {browsers} = {all})",
        "readme_bugs_head": "| Key | Requirement | Actual behaviour |",
        "readme_obs_head": "| # | Key | What happens | Source of the expectation |",
    },
}
assert LABELS["ru"].keys() == LABELS["en"].keys(), "у языков LABELS разные ключи"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _compress_ids(labels: list[str]) -> str:
    """T1, T2, T3, T7 -> T1–T3, T7 (только для идущих подряд номеров с одним префиксом)."""
    parsed = []
    for label in labels:
        match = re.fullmatch(r"([A-Z]+-?)(\d+)", label)
        parsed.append((match.group(1), int(match.group(2))) if match else (label, None))

    parts, i = [], 0
    while i < len(parsed):
        prefix, number = parsed[i]
        j = i
        while number is not None and j + 1 < len(parsed) and parsed[j + 1] == (prefix, parsed[j][1] + 1):
            j += 1
        # Диапазон — от трёх подряд: "T1, T2" короче и понятнее, чем "T1–T2"
        parts.append(f"{labels[i]}–{labels[j]}" if j - i >= 2 else ", ".join(labels[i : j + 1]))
        i = j + 1
    return ", ".join(parts)


class Renderer:
    def __init__(
        self,
        index: dict,
        items: dict[str, list[Item]],
        tests: list[CollectedTest],
        observations: dict[str, list[CollectedTest]],
        lang: str = "en",
    ) -> None:
        self.lang = lang
        self.labels = LABELS[lang]
        self.index = index
        self.items = items
        self.tests = tests
        self.observations = observations
        self.params_total: dict[tuple[str, str], int] = {}
        for test in tests:
            key = (test.path, test.function)
            self.params_total[key] = self.params_total.get(key, 0) + 1
        # Имя функции без файла — если оно уникально в проекте (так короче)
        names: dict[str, set[str]] = {}
        for path, function in self.params_total:
            names.setdefault(function, set()).add(path)
        self.ambiguous = {name for name, paths in names.items() if len(paths) > 1}

    # ---------- ячейки ----------
    def tests_cell(self, item: Item) -> str:
        return self.tests_list(item.tests)

    def tests_list(self, tests: list[CollectedTest]) -> str:
        if not tests:
            return "—"
        groups: dict[tuple[str, str], list[CollectedTest]] = {}
        for test in tests:
            groups.setdefault((test.path, test.function), []).append(test)

        lines = []
        for (path, function), group in groups.items():
            name = f"{Path(path).stem}::{function}" if function in self.ambiguous else function
            line = f"`{name}`"
            if group[0].param_id is not None and len(group) < self.params_total[(path, function)]:
                line += " [" + ", ".join(_cell(t.param_id) for t in group) + "]"
            lines.append(line)
        return "<br>".join(lines)

    def status_cell(self, item: Item) -> str:
        label = self.labels
        bugs = ", ".join(f"`{b}`" for b in item.bugs)
        # Схема гарантирует revisit у непроверяемых и частичных пунктов (validate_index)
        revisit = label["revisit"].format(revisit=item.revisit) if item.revisit else ""
        if item.status == "untestable":
            return _cell(f"{ICON_UNTESTABLE} {label[item.untestable_kind]} — {item.untestable}{revisit}")
        if item.status == "missing":
            return f"{ICON_MISSING} {label['missing']}"
        if item.partial:
            text = f"{ICON_PARTIAL} " + label["partial"].format(partial=item.partial)
            return _cell(text + (label["partial_bug"].format(bugs=bugs) if bugs else "") + revisit)
        if item.status == "bug":
            return f"{ICON_BUG} " + label["covered_bug"].format(bugs=bugs)
        return f"{ICON_COVERED} {label['covered']}"

    @staticmethod
    def title_cell(item: Item) -> str:
        return _cell(item.title + (f" *({item.note})*" if item.note else ""))

    # ---------- сводка ----------
    @staticmethod
    def counts(items: list[Item]) -> dict[str, int]:
        result = {"total": len(items), "covered": 0, "bug": 0, "missing": 0, "untestable": 0, "partial": 0}
        for item in items:
            result[item.status] += 1
            if item.partial and item.status != "untestable" and item.tests:
                result["partial"] += 1
        result["testable"] = result["total"] - result["untestable"]
        result["with_tests"] = result["covered"] + result["bug"]
        return result

    @staticmethod
    def percent(counts: dict[str, int]) -> int:
        return round(100 * counts["with_tests"] / counts["testable"]) if counts["testable"] else 0

    def summary(self) -> list[str]:
        label = self.labels
        rows = [
            (label["row_srs"], self.items["srs"]),
            (label["row_std"], self.items["std"]),
            (label["row_api"], self.items["api"]),
        ]
        lines = [
            f"## {label['summary']}",
            "",
            label["summary_head"],
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for title, items in rows:
            c = self.counts(items)
            percent = self.percent(c)
            lines.append(
                f"| {title} | {c['total']} | {c['testable']} | {c['with_tests']} ({percent}%) "
                f"| {c['bug']} | {c['missing']} | {c['untestable']} |"
            )

        srs_bugs = sorted({bug for item in self.items["srs"] for bug in item.bugs})
        all_bugs = sorted({bug for test in self.tests for bug in test.bugs})
        missing_srs = [i.label for i in self.items["srs"] if i.status == "missing"]
        missing_std = [i.label for i in self.items["std"] if i.status == "missing"]
        missing_api = [i.label for i in self.items["api"] if i.status == "missing"]
        partial_api = [i.label for i in self.items["api"] if i.partial and i.tests]
        none = label["none"]
        lines += [
            "",
            label["covered_means"].format(total=len(self.tests)),
            "",
            label["bugs_line"].format(
                registry=len(KNOWN_BUGS),
                on_tests=len(all_bugs),
                srs=len(srs_bugs),
                keys=", ".join(f"`{b}`" for b in srs_bugs),
            ),
            label["observations_line"].format(
                registry=len(OBSERVATIONS),
                with_tests=sum(1 for tests in self.observations.values() if tests),
            ),
            label["missing_srs"].format(count=len(missing_srs), ids=_compress_ids(missing_srs) or none),
            label["missing_std"].format(count=len(missing_std), ids=_compress_ids(missing_std) or none),
            label["missing_api"].format(count=len(missing_api), ids=", ".join(missing_api) or none)
            + (label["partial_api"].format(ids=", ".join(partial_api)) if partial_api else "."),
        ]
        return lines

    # ---------- таблицы ----------
    def table(self, header: str, items: list[Item]) -> list[str]:
        lines = [f"| {header} | {self.labels['tests']} | {self.labels['status']} |", "|---|---|---|---|"]
        lines += [f"| {i.label} | {self.title_cell(i)} | {self.tests_cell(i)} | {self.status_cell(i)} |" for i in items]
        return lines

    def observations_section(self) -> list[str]:
        label = self.labels
        lines = [
            f"## {label['obs']}",
            "",
            label["obs_intro"],
            "",
            label["obs_legend"].format(observed=ICON_OBSERVED, covered=ICON_COVERED, missing=ICON_MISSING),
            "",
            label["obs_head"],
            "|---|---|---|---|---|",
        ]
        # Поля реестра на языке матрицы: русский оригинал или его пара *_en (обе обязательны в реестре)
        suffix = "" if self.lang == "ru" else "_en"
        for key, item in OBSERVATIONS.items():
            tests = self.observations[key]
            source = getattr(item, f"source{suffix}")
            description = getattr(item, f"description{suffix}")
            fixed_when = getattr(item, f"fixed_when{suffix}")
            if not tests:
                status = f"{ICON_MISSING} {label['obs_none']}"
            elif any(key in test.observations for test in tests):
                status = f"{ICON_OBSERVED} " + label["obs_observed"].format(description=_cell(description))
            else:
                status = f"{ICON_COVERED} {label['obs_fixed']}"
            lines.append(f"| `{key}` | {_cell(source)} | {self.tests_list(tests)} | {status} | {_cell(fixed_when)} |")
        return lines

    # ---------- блоки README (язык — рендерера: README.md — en, README.ru.md — ru) ----------
    def readme_counts(self) -> str:
        by_dir = {d: sum(1 for t in self.tests if t.path.startswith(f"{d}/")) for d in TEST_DIRS}
        # Подписи — по папкам: api_tests/ — API, tests/ — UI (Selenium и Playwright)
        return self.labels["readme_counts"].format(total=len(self.tests), api=by_dir["api_tests"], ui=by_dir["tests"])

    def readme_coverage(self) -> str:
        label = self.labels
        srs_ids = _compress_ids([i.label for i in self.items["srs"]])
        rows = [
            (label["readme_row_srs"].format(ids=srs_ids), self.items["srs"]),
            (label["readme_row_std"], self.items["std"]),
            (label["readme_row_api"], self.items["api"]),
        ]
        lines = [label["readme_coverage_head"], "|---|---:|---:|---:|---:|"]
        for title, items in rows:
            c = self.counts(items)
            covered = f"{c['with_tests']} ({self.percent(c)}%)"
            partial = [i.label for i in items if i.partial and i.tests]
            if partial:
                covered += label["readme_partial_many" if len(partial) > 1 else "readme_partial_one"].format(
                    ids=", ".join(partial)
                )
            testable = label["readme_testable"].format(testable=c["testable"], total=c["total"])
            lines.append(f"| {title} | {testable} | {covered} | {c['bug']} | {c['missing']} |")

        def api_prefix(items: list[Item]) -> str:
            return label["readme_api_many" if len(items) > 1 else "readme_api_one"]

        untestable = [i for group in ("srs", "std") for i in self.items[group] if i.status == "untestable"]
        not_applicable = [i for i in self.items["api"] if i.status == "untestable"]
        partially = [i for i in self.items["api"] if i.partial and i.tests]
        clauses = [
            f"{label[word]}: {prefix}{_compress_ids([i.label for i in items])}"
            for word, items, prefix in (
                ("readme_untestable", untestable, ""),
                ("readme_not_applicable", not_applicable, api_prefix(not_applicable)),
                ("readme_partially", partially, api_prefix(partially)),
            )
            if items
        ]
        if clauses:
            clauses[0] = clauses[0][0].upper() + clauses[0][1:]
            lines += ["", "; ".join(clauses) + label["readme_reasons"]]
        return "\n".join(lines)

    def readme_pipeline(self, pipeline: "Pipeline") -> str:
        browsers = len(pipeline.browsers)
        total = len(self.tests)
        return self.labels["readme_pipeline"].format(
            once=pipeline.once,
            per_browser=pipeline.per_browser,
            browsers=browsers,
            runs=pipeline.once + pipeline.per_browser * browsers,
            total=total,
            all=total * browsers,
        )

    def _registry_field(self, entry: object, name: str) -> str:
        # Русский текст реестра — оригинал (поле без суффикса), английский — пара *_en
        return getattr(entry, name if self.lang == "ru" else f"{name}_en")

    def readme_known_bugs(self) -> str:
        lines = [self.labels["readme_bugs_head"], "|---|---|---|"]
        lines += [
            f"| `{key}` | {_cell(self._registry_field(bug, 'requirement'))} "
            f"| {_cell(self._registry_field(bug, 'description'))} |"
            for key, bug in KNOWN_BUGS.items()
        ]
        return "\n".join(lines)

    def readme_observations(self) -> str:
        lines = [self.labels["readme_obs_head"], "|---:|---|---|---|"]
        lines += [
            f"| {number} | `{key}` | {_cell(self._registry_field(item, 'description'))} "
            f"| {_cell(self._registry_field(item, 'source'))} |"
            for number, (key, item) in enumerate(OBSERVATIONS.items(), start=1)
        ]
        return "\n".join(lines)

    def gaps(self, section: str) -> list[str]:
        return [
            f"- **{g['ids']}** — {text(g, 'note', self.lang)}" for g in self.index[section].get("numbering_gaps", [])
        ]

    def render(self) -> str:
        label = self.labels
        lines = [
            f"# {label['title']}",
            "",
            f"> **{label['generated']}**",
            f"> {label['index']}",
            f"> {label['sources']}",
            f"> {label['update']}",
            f"> {label['other']}",
            "",
            label["legend"].format(
                covered=ICON_COVERED,
                bug=ICON_BUG,
                partial=ICON_PARTIAL,
                missing=ICON_MISSING,
                untestable=ICON_UNTESTABLE,
            ),
            "",
            *self.summary(),
            "",
            f"## {label['srs']}",
            "",
            *self.gaps("srs"),
        ]
        for section in self.index["srs"]["sections"]:
            items = [i for i in self.items["srs"] if i.group == section["id"]]
            title = text(section, "title", self.lang)
            lines += ["", f"### {section['id']} — {title}", "", *self.table(label["srs_head"], items)]

        lines += ["", f"## {label['std']}", "", *self.gaps("std"), ""]
        lines += self.table(label["std_head"], self.items["std"])
        lines += ["", f"## {label['api']}", "", label["api_source"], ""]
        lines += self.table(label["api_head"], self.items["api"])
        lines += ["", *self.observations_section()]
        return "\n".join(lines) + "\n"


# ==========================================
# Разбиение CI (.github/workflows/tests.yml)
# ==========================================
# Значение PYTEST_ADDOPTS — выражение GitHub: при ручном запуске с маркером одно, иначе —
# выражение по умолчанию после ||. В README описан обычный прогон, поэтому берётся оно
DEFAULT_MARKER = re.compile(r"""\|\|\s*'-m\s+"([^"]+)"'\s*}}\s*$""")


@dataclass
class Pipeline:
    once_marker: str  # выражение job'а, который идёт один раз (API и Playwright)
    browser_marker: str  # выражение job'а с матрицей браузеров
    browsers: list[str]
    once: int = 0  # число тестов по once_marker
    per_browser: int = 0  # число тестов по browser_marker (на каждый браузер)


def _job_marker(name: str, job: dict) -> str | None:
    """Выражение -m по умолчанию из PYTEST_ADDOPTS job'а; None, если job тестов не запускает."""
    values = [
        env["PYTEST_ADDOPTS"]
        for env in (job.get("env"), *(s.get("env") for s in job.get("steps", [])))
        if isinstance(env, dict) and "PYTEST_ADDOPTS" in env
    ]
    if not values:
        return None
    if len(values) > 1:
        raise CoverageError(f"{WORKFLOW_PATH.name}: в job {name} PYTEST_ADDOPTS задан {len(values)} раза")
    matches = DEFAULT_MARKER.findall(str(values[0]))
    if len(matches) != 1:
        raise CoverageError(
            f"{WORKFLOW_PATH.name}: в job {name} не найдено однозначно выражение по умолчанию "
            f"после || в PYTEST_ADDOPTS: {values[0]!r}"
        )
    return matches[0]


def read_pipeline() -> Pipeline:
    """Выражения -m двух тестовых job'ов и браузеры матрицы — без догадок: неоднозначно — ошибка."""
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    jobs = workflow.get("jobs") if isinstance(workflow, dict) else None
    if not isinstance(jobs, dict):
        raise CoverageError(f"{WORKFLOW_PATH.name}: нет раздела jobs")

    once, matrix = [], []
    for name, job in jobs.items():
        marker = _job_marker(name, job) if isinstance(job, dict) else None
        if marker is None:
            continue
        browsers = ((job.get("strategy") or {}).get("matrix") or {}).get("browser")
        (matrix if browsers is not None else once).append((name, marker, browsers))
    if len(once) != 1 or len(matrix) != 1:
        raise CoverageError(
            f"{WORKFLOW_PATH.name}: ожидался один тестовый job без матрицы браузеров и один с матрицей, "
            f"найдено: без матрицы — {[j[0] for j in once]}, с матрицей — {[j[0] for j in matrix]}"
        )
    name, browser_marker, browsers = matrix[0]
    if not (isinstance(browsers, list) and browsers and all(isinstance(b, str) and b for b in browsers)):
        raise CoverageError(f"{WORKFLOW_PATH.name}: в job {name} matrix.browser — не список имён: {browsers!r}")
    if len(set(browsers)) != len(browsers):
        raise CoverageError(f"{WORKFLOW_PATH.name}: в job {name} браузеры повторяются: {browsers}")
    return Pipeline(once_marker=once[0][1], browser_marker=browser_marker, browsers=browsers)


# ==========================================
# README.md и README.ru.md
# ==========================================
README_MARKER = re.compile(r"<!-- (/?)(generated|registry):([a-z_]+) -->")
GENERATED_BLOCKS = ("counts", "coverage", "pipeline", "known_bugs", "observations")


def _readme_blocks(text: str, name: str) -> dict[tuple[str, str], tuple[int, int]]:
    """(вид, имя) -> границы текста между открывающим и закрывающим маркером.

    Маркеры не вкладываются: за открывающим сразу идёт свой закрывающий. Отсутствующий,
    повторённый, незакрытый или неизвестный маркер — ошибка.
    """
    expected = {("generated", n) for n in GENERATED_BLOCKS}
    blocks: dict[tuple[str, str], tuple[int, int]] = {}
    problems = []
    opened = None  # (вид, имя, конец открывающего маркера)
    for match in README_MARKER.finditer(text):
        closing, kind, name = match.group(1) == "/", match.group(2), match.group(3)
        if (kind, name) not in expected:
            problems.append(f"неизвестный маркер {match.group(0)}")
        elif not closing:
            if opened:
                problems.append(f"{match.group(0)} внутри незакрытого блока {opened[0]}:{opened[1]}")
            elif (kind, name) in blocks:
                problems.append(f"маркер {match.group(0)} повторён")
            opened = (kind, name, match.end())
        elif not opened or opened[:2] != (kind, name):
            problems.append(f"{match.group(0)} без своего открывающего маркера")
            opened = None
        else:
            blocks[(kind, name)] = (opened[2], match.start())
            opened = None
    if opened:
        problems.append(f"блок {opened[0]}:{opened[1]} не закрыт")
    problems += [f"нет блока <!-- {k}:{n} --> ... <!-- /{k}:{n} -->" for k, n in sorted(expected - set(blocks))]
    if problems:
        raise CoverageError(f"Маркеры в {name} некорректны:\n  " + "\n  ".join(problems))
    return blocks


HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")


def _readme_structure(text: str) -> list[tuple[str, str]]:
    """Заголовки и открывающие generated-маркеры по порядку: ("#"/"##"/..., текст) или ("marker", имя).

    Маркеры в той же последовательности, что и заголовки, служат опорами: удалённый ## среди
    соседних ## без них нельзя было бы указать точно — уровни вокруг одинаковые.
    Строки внутри блоков кода (```) не заголовки: там "#" — комментарий shell.
    """
    structure = []
    in_code = False
    for line in text.splitlines():
        if FENCE.match(line):
            in_code = not in_code
            continue
        if in_code:
            continue
        heading = HEADING.match(line)
        if heading:
            structure.append((heading.group(1), heading.group(2)))
        structure += [("marker", m.group(3)) for m in README_MARKER.finditer(line) if m.group(1) != "/"]
    return structure


def _describe_token(token: tuple[str, str], number: int | None) -> str:
    kind, value = token
    if kind == "marker":
        return f"маркер <!-- generated:{value} -->"
    return f"заголовок №{number} {kind} {value!r}"


def check_readme_structure(texts: dict[str, str]) -> None:
    """Оба README устроены одинаково: те же уровни заголовков и generated-маркеры в том же порядке.

    Текст заголовков не сравнивается (он переведён) — только уровни. Расхождение — ошибка с
    номером заголовка (считая с 1, по порядку в файле) или именем маркера.
    """
    (main_name, main_text), (other_name, other_text) = texts.items()
    main, other = _readme_structure(main_text), _readme_structure(other_text)

    main_markers = [v for k, v in main if k == "marker"]
    other_markers = [v for k, v in other if k == "marker"]
    if main_markers != other_markers:
        raise CoverageError(
            f"generated-маркеры в {other_name} стоят не так, как в {main_name}:\n"
            f"  {main_name}: {', '.join(main_markers)}\n  {other_name}: {', '.join(other_markers)}"
        )

    def numbered(structure: list[tuple[str, str]]) -> list[int | None]:
        # Номер заголовка по порядку в файле; у маркеров номера нет
        numbers, count = [], 0
        for kind, _ in structure:
            count += kind != "marker"
            numbers.append(count if kind != "marker" else None)
        return numbers

    main_numbers, other_numbers = numbered(main), numbered(other)
    # Сравниваются уровни и маркеры, а не тексты заголовков
    main_shape = [k if k != "marker" else f"marker:{v}" for k, v in main]
    other_shape = [k if k != "marker" else f"marker:{v}" for k, v in other]

    def describe(
        tokens: list[tuple[str, str]], shape: list[str], numbers: list[int | None], start: int, end: int
    ) -> str:
        """Токены [start, end); если рядом стоят такие же (тот же уровень), точное место не определить —
        называется весь ряд одинаковых соседей, а не случайный из них."""
        lo, hi = start, end
        if len(set(shape[start:end])) == 1:
            while lo > 0 and shape[lo - 1] == shape[start]:
                lo -= 1
            while hi < len(shape) and shape[hi] == shape[start]:
                hi += 1
        named = "; ".join(_describe_token(tokens[i], numbers[i]) for i in range(lo, hi))
        if (lo, hi) == (start, end):
            return named
        return f"{end - start} из ряда одинаковых по уровню ({named}) — какой именно, по уровням не определить"

    problems = []
    matcher = difflib.SequenceMatcher(a=main_shape, b=other_shape, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if i2 > i1:
            missing = describe(main, main_shape, main_numbers, i1, i2)
            problems.append(f"в {other_name} нет соответствия для: {missing} (номера по {main_name})")
        if j2 > j1:
            extra = describe(other, other_shape, other_numbers, j1, j2)
            problems.append(f"в {other_name} лишнее: {extra}")
    if problems:
        raise CoverageError(
            f"Структура {other_name} не совпадает с {main_name} (уровни заголовков и маркеры по порядку):\n  "
            + "\n  ".join(problems)
        )


def render_readme(current: str, name: str, renderer: Renderer, pipeline: Pipeline) -> str:
    blocks = _readme_blocks(current, name)
    # Маркеры вокруг таблицы стоят на своих строках; пустые строки отделяют их от таблицы
    generated = {
        "counts": renderer.readme_counts(),
        "coverage": "\n\n" + renderer.readme_coverage() + "\n\n",
        "pipeline": renderer.readme_pipeline(pipeline),
        "known_bugs": "\n\n" + renderer.readme_known_bugs() + "\n\n",
        "observations": "\n\n" + renderer.readme_observations() + "\n\n",
    }
    result, position = [], 0
    for (_, name), (start, end) in sorted(blocks.items(), key=lambda item: item[1]):
        result += [current[position:start], generated[name]]
        position = end
    result.append(current[position:])
    return "".join(result)


# ==========================================
# Запуск
# ==========================================
def _read(path: Path) -> str:
    # Git на Windows может отдать файл с CRLF: сравниваем содержимое, а не переводы строк
    return path.read_text(encoding="utf-8").replace("\r\n", "\n") if path.exists() else ""


SAMPLE_SIZE = 10  # сколько node id показывать в ошибке разбиения


def _sample(nodeids: set[str]) -> str:
    shown = sorted(nodeids)[:SAMPLE_SIZE]
    more = f"\n      … и ещё {len(nodeids) - len(shown)}" if len(nodeids) > len(shown) else ""
    return "".join(f"\n      {nodeid}" for nodeid in shown) + more


def check_split(
    pipeline: "Pipeline", matrix: list[CollectedTest], once: list[CollectedTest], per_browser: list[CollectedTest]
) -> None:
    """Разбиение CI запускает каждый тест матрицы ровно один раз — и только их.

    Защита в самом CI ловит только пустой отбор: если выражение job'а потеряет часть тестов
    (например, -m "api" вместо -m "api or playwright"), конвейер останется зелёным, а эти
    тесты просто перестанут запускаться. Пересечение выражений — тот же тест дважды в разных
    job'ах. Тест вне api_tests/ и tests/ CI запустит (сбор из корня), а матрица его не увидит.
    Выборки job'ов собираются как в CI — из корня, без путей; node id у pytest всегда
    относительно корня (rootdir) с прямыми слэшами, поэтому множества сравнимы напрямую.
    """
    once_ids = {t.nodeid for t in once}
    browser_ids = {t.nodeid for t in per_browser}
    matrix_ids = {t.nodeid for t in matrix}
    problems = []
    both = once_ids & browser_ids
    if both:
        problems.append(f"запускаются в двух job'ах, выражения пересекаются (тестов: {len(both)}):{_sample(both)}")
    nowhere = matrix_ids - once_ids - browser_ids
    if nowhere:
        problems.append(f"не запускаются ни в одном job'е (тестов: {len(nowhere)}):{_sample(nowhere)}")
    outside = (once_ids | browser_ids) - matrix_ids
    if outside:
        problems.append(
            f"запускаются в CI, но не попадают в матрицу, вне {' и '.join(f'{d}/' for d in TEST_DIRS)} "
            f"(тестов: {len(outside)}):{_sample(outside)}"
        )
    if problems:
        raise CoverageError(
            f"Разбиение CI в {WORKFLOW_PATH.name} (-m {pipeline.once_marker!r} один раз, "
            f"-m {pipeline.browser_marker!r} в браузерах) запускает тесты не ровно по одному разу:\n  "
            + "\n  ".join(problems)
        )


def build() -> dict[Path, str]:
    """Содержимое каждого генерируемого файла."""
    index = load_index()
    pipeline = read_pipeline()
    tests = collect_tests()
    # Тесты собираются один раз; у каждого языка свои пункты, и привязка — к обоим
    renderers = {}
    observations = link_observations(tests)
    for lang in LANGUAGES:
        items = load_items(index, lang)
        link_tests(items, tests)
        renderers[lang] = Renderer(index, items, tests, observations, lang)
    once = collect_tests(pipeline.once_marker, paths=())
    per_browser = collect_tests(pipeline.browser_marker, paths=())
    check_split(pipeline, tests, once, per_browser)
    pipeline.once = len(once)
    pipeline.per_browser = len(per_browser)
    # Структура — до рендера: блоки встают по маркерам, и перевод без раздела иначе прошёл бы молча
    readmes = {lang: _read(path) for lang, path in README_PATHS.items()}
    check_readme_structure({README_PATHS[lang].name: readmes[lang] for lang in ("en", "ru")})
    return {
        **{OUTPUT_PATHS[lang]: renderer.render() for lang, renderer in renderers.items()},
        # Блоки каждого README строит рендерер его языка
        **{
            path: render_readme(readmes[lang], path.name, renderers[lang], pipeline)
            for lang, path in README_PATHS.items()
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--check", action="store_true", help="не писать файлы, а проверить, что они актуальны")
    args = parser.parse_args()
    # Консоль Windows (cp1251) не умеет эмодзи из diff: заменяем такие символы, а не падаем
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")

    try:
        outputs = build()
    except CoverageError as error:
        print(f"ОШИБКА: {error}", file=sys.stderr)
        return 2

    stale = []
    for path, content in outputs.items():
        relative = path.relative_to(ROOT).as_posix()
        if not args.check:
            if _read(path) != content:
                path.write_text(content, encoding="utf-8", newline="\n")
                print(f"{relative} обновлён", flush=True)
            else:
                print(f"{relative} актуален", flush=True)
            continue

        current = _read(path)
        if current == content:
            print(f"{relative} актуален", flush=True)
            continue
        stale.append(relative)
        diff = list(
            difflib.unified_diff(
                current.splitlines(),
                content.splitlines(),
                f"{relative} (в репозитории)",
                f"{relative} (по тестам)",
                lineterm="",
            )
        )
        print(
            f"ОШИБКА: {relative} не совпадает с тем, что генерируется из тестов, справочника и CI.\n"
            f"Расхождения (первые 40 строк):",
            file=sys.stderr,
        )
        print("\n".join(diff[:40]), file=sys.stderr)
    if stale:
        print(
            f"Запусти `python ci/coverage_matrix.py` и закоммить обновлённые файлы: {', '.join(stale)}.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
