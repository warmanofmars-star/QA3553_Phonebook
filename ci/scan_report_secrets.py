"""
Проверка сырых результатов Allure на незамаскированные секреты перед генерацией отчёта.

Зачем: в отчётах на gh-pages 2026-09…10 были пароли (параметры Allure, тела вложений,
имена тестов) и JWT (statusTrace) — маскировка в коде (_mask_sensitive в api/contact_api.py,
fill(is_secret=True) в pages/pw_base_page.py) ломалась, и никто этого не замечал (задача 9l).
gitleaks такие утечки не видит: пароль в поле JSON для него — обычная строка. Сканер —
страховка от регрессии маскировки: отчёт с находкой не генерируется и не публикуется.

Правила:
  R1  значение ключа, имя которого содержит password|passwd|pwd|token|secret, не "********"
      и не пустое. Ищется в разобранном JSON и текстом — так находится и JSON внутри
      текстового вложения, и экранированный JSON внутри строки (statusTrace, message),
      и словарь в виде Python-repr ('password': '...') из сообщений assert'ов.
  R2  параметр Allure {"name": ..., "value": ...} (теста или шага) с таким именем и значением
      не "********" (pytest кладёт значение как repr — в кавычках, они отбрасываются).
  R3  JWT: три base64url-сегмента, первый начинается с eyJ — где угодно, включая имена тестов.

Правила R4 ("Bearer <токен>" где угодно) больше нет; номера R1–R3 не меняются. Почему: бэкенд
выдаёт только JWT — на замере 9m (отчёты gh-pages периода утечек и прогон с отключённой
маскировкой) все настоящие токены поймало R3, а R4 срабатывало лишь на заведомо поддельные
Bearer-значения из параметров test_api_invalid_tokens. Вернуть R4, если появится токен не-JWT.

Значение — repr вызываемого объекта Python (параметр-фабрика make_password) — не секрет для R1
и R2: см. CALLABLE_REPR.

Найденные значения НИКОГДА не печатаются (лог CI публичен): только файл, правило, имя
ключа/параметра и место в JSON.

Запуск:
    python ci/scan_report_secrets.py allure-results-api allure-results-chrome ...
Код выхода: 0 — чисто; 1 — есть находки; 2 — ошибка входа (каталога нет, он пуст или в нём
нет ни одного текстового файла): пустой вход не должен выглядеть как «чисто».

Совместимость — Python 3.10: в GitHub Actions скрипт выполняет системный python3 раннера
ubuntu-22.04 (как и ci/merge_allure_results.py; см. per-file-target-version в pyproject.toml).
"""

import json
import re
import sys
from pathlib import Path

MASK = "********"

# Имя чувствительного ключа/параметра: подстрока, без учёта регистра (accessToken, newPassword...)
SENSITIVE_NAME = re.compile(r"password|passwd|pwd|token|secret", re.IGNORECASE)

# Ключи, которые совпадают с SENSITIVE_NAME, но доказанно не секрет. Каждое исключение —
# с комментарием ПОЧЕМУ. Пусто: замер на отчётах gh-pages (задача 9m) исключений не потребовал.
# Новое чувствительное поле маскируется "********" в коде, а не добавляется сюда.
ALLOWLIST_KEYS: frozenset[str] = frozenset()

# Двоичные вложения (скриншоты, видео, трейсы Playwright) не читаем: текста в них нет,
# а чтение мегабайтов видео лишь замедляет шаг
BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".ico",
    ".mp4", ".webm", ".avi", ".mov",
    ".zip", ".gz", ".tar", ".7z",
    ".pdf", ".woff", ".woff2", ".ttf", ".eot",
}  # fmt: skip

# Пара «ключ: значение» в тексте. Кавычка может быть экранирована любым числом обратных слешей
# (\" — JSON внутри строки JSON, \\\" — ещё уровень) или одинарной (repr словаря Python).
# Закрывающая кавычка значения — та же, что открывающая, и не экранирована сильнее.
# Значения вида null/число не ловим: секреты в этом API — строки.
TEXT_PAIR = re.compile(
    r"""(?P<kq>\\*["'])(?P<key>[\w.-]{0,64})(?P=kq)\s*:\s*(?P<vq>\\*["'])(?P<value>.*?)(?<!\\)(?P=vq)""",
    re.DOTALL,
)

# JWT: header всегда JSON-объект, в base64url он начинается с eyJ ('{"'). Минимальные длины
# сегментов отсекают случайные слова вида "eyJ.a.b"
JWT = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")

# repr вызываемого объекта: pytest-параметр — функция-фабрика (make_password), Allure хранит его
# repr. Это описание объекта (имя и адрес в памяти), а не данные: пароль так не выглядит.
# Строго: целиком от "<function " / "<bound method " / "<built-in function " до ">"
CALLABLE_REPR = re.compile(r"<(?:function |bound method |built-in function ).*>", re.DOTALL)


def is_sensitive_name(name: str) -> bool:
    return bool(SENSITIVE_NAME.search(name)) and name.lower() not in ALLOWLIST_KEYS


def is_masked(value: str) -> bool:
    """Пустое значение, маска и repr вызываемого объекта — не утечка.

    Кавычки repr (Allure хранит параметры pytest как repr: "'********'") отбрасываются."""
    stripped = value.strip().strip("'\"")
    return stripped in ("", MASK) or CALLABLE_REPR.fullmatch(stripped) is not None


class Scanner:
    def __init__(self) -> None:
        # (правило, файл, ключ/параметр) — без значений
        self.findings: list[tuple[str, str, str]] = []
        self._seen: set[tuple[str, str, str]] = set()

    def add(self, rule: str, file: str, where: str) -> None:
        item = (rule, file, where)
        # Одно и то же место с тем же правилом печатаем один раз (JWT в trace повторяется)
        if item not in self._seen:
            self._seen.add(item)
            self.findings.append(item)

    def scan_text(self, text: str, file: str, where: str) -> None:
        """Текстовые правила R1 и R3 для строки (вложение целиком или строка из JSON)."""
        for match in TEXT_PAIR.finditer(text):
            key = match.group("key")
            if is_sensitive_name(key) and not is_masked(match.group("value")):
                self.add("R1", file, f"{key} (в {where})")
        if JWT.search(text):
            self.add("R3", file, where)

    def walk_json(self, node, file: str, path: str) -> None:
        """Обход разобранного JSON: R1 по ключам, R2 по параметрам, текстовые правила по строкам."""
        if isinstance(node, dict):
            for key, value in node.items():
                child = f"{path}.{key}" if path else key
                # Имя ключа тоже текст: в имени теста может оказаться значение параметра
                self.scan_text(key, file, f"{child} (имя ключа)")
                if is_sensitive_name(key) and isinstance(value, str) and not is_masked(value):
                    self.add("R1", file, child)
                if key == "parameters" and isinstance(value, list):
                    self.check_parameters(value, file, child)
                self.walk_json(value, file, child)
        elif isinstance(node, list):
            for index, item in enumerate(node):
                self.walk_json(item, file, f"{path}[{index}]")
        elif isinstance(node, str):
            self.scan_text(node, file, path or "<корень>")

    def check_parameters(self, parameters: list, file: str, path: str) -> None:
        for param in parameters:
            if not isinstance(param, dict):
                continue
            name, value = param.get("name"), param.get("value")
            if isinstance(name, str) and is_sensitive_name(name) and value is not None and not is_masked(str(value)):
                self.add("R2", file, f"{name} (в {path})")

    def scan_file(self, path: Path) -> bool:
        """Проверяет файл. Возвращает False, если файл двоичный и пропущен."""
        if path.suffix.lower() in BINARY_SUFFIXES:
            return False
        raw = path.read_bytes()
        # Двоичный файл с «текстовым» расширением (или без расширения) — нулевые байты
        if b"\x00" in raw[:8192]:
            return False
        text = raw.decode("utf-8", errors="replace")
        file = str(path)
        try:
            data = json.loads(text)
        except ValueError:
            self.scan_text(text, file, "<текст>")
        else:
            self.walk_json(data, file, "")
        return True


def main(argv: list[str]) -> int:
    # Сообщения по-русски: на Windows при выводе в канал кодировка по умолчанию — cp1251/cp866
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    if not argv:
        print("Использование: scan_report_secrets.py КАТАЛОГ [КАТАЛОГ ...]", file=sys.stderr)
        return 2

    scanner = Scanner()
    scanned = 0
    for arg in argv:
        folder = Path(arg)
        if not folder.is_dir():
            print(f"ОШИБКА: каталог не найден: {arg}", file=sys.stderr)
            return 2
        files = sorted(p for p in folder.rglob("*") if p.is_file())
        if not files:
            print(f"ОШИБКА: каталог пуст: {arg}", file=sys.stderr)
            return 2
        scanned += sum(scanner.scan_file(p) for p in files)

    if scanned == 0:
        print("ОШИБКА: во входных каталогах нет ни одного текстового файла", file=sys.stderr)
        return 2

    for rule, file, where in scanner.findings:
        print(f"{rule} {file} {where}")
    files_with_findings = len({file for _, file, _ in scanner.findings})
    print(f"Проверено текстовых файлов: {scanned}; найдено {len(scanner.findings)} в {files_with_findings} файлах")
    return 1 if scanner.findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
