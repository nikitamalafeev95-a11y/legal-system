"""Обновление программы с GitHub. Запуск: update.bat

Не трогает задачу, скрипт, контекст и config.json. Справочник и инструкции
обновляет, только если вы их не правили; иначе ваш файл остаётся, а новая
версия кладётся рядом (например, knowledge.new.txt).
Прошлые версии заменённых файлов лежат в папке backup.

Файл намеренно не использует hint.py: обновиться можно, даже если программа
сломана.
"""
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
URL = ("https://github.com/nikitamalafeev95-a11y/legal-system/archive/refs/heads/"
       "claude/keen-cerf-ptw6se.zip")
STATE = "update_state.json"
KEEP = ("task.txt", "script.txt", "task_general.txt", "config.json", "hint.log")
EDITABLE = ("knowledge.txt", "system_prompt.txt", "system_prompt_general.txt")
REQUIRED = ("hint.py", "config.json", "run.bat", *EDITABLE)


class UpdateError(Exception):
    pass


def digest(data):
    """Отпечаток текста. Переводы строк не важны: Блокнот их может менять."""
    data = data.replace(b"\r\n", b"\n").removeprefix(b"\xef\xbb\xbf")
    return hashlib.sha256(data).hexdigest()


def read_archive(data):
    """Архив GitHub -> (версия, {путь: содержимое}). Проверяет до записи."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            files = {}
            for name in z.namelist():
                path = name.partition("/")[2]          # без папки верхнего уровня
                if path and not path.endswith("/"):
                    files[path] = z.read(name)
            version = z.comment.decode("ascii", "replace")
    except zipfile.BadZipFile:
        raise UpdateError("Архив скачался с ошибкой. Повторите.")
    for path in files:
        if ".." in path.split("/") or path.startswith("/") or ":" in path or "\\" in path:
            raise UpdateError("В архиве неожиданный путь: %s" % path)
    missing = [name for name in REQUIRED if name not in files]
    if missing:
        raise UpdateError("В архиве нет файлов: %s" % ", ".join(missing))
    try:
        for path, body in files.items():
            if path.endswith(".py"):
                compile(body, path, "exec")
    except (SyntaxError, ValueError):
        raise UpdateError("Новая версия содержит ошибку в %s. Сообщите "
                          "разработчику." % path)
    return version, files


def put(base, path, body):
    """Запись через временный файл: при сбое старый файл остаётся целым."""
    target = base / path
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    try:
        temp.write_bytes(body)
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def apply(base, version, files):
    """Раскладывает файлы. Возвращает (обновлены, оставлены ваши, не удалось)."""
    try:
        state = json.loads((base / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    shipped = state.get("files", {})
    changed, kept, failed = [], [], []
    for path, body in files.items():
        target = base / path
        try:
            if target.exists():
                old = target.read_bytes()
                if path in KEEP or old == body:
                    continue
                if path in EDITABLE and digest(old) != shipped.get(path):
                    # Правил пользователь (или неизвестно): его файл главнее.
                    if digest(body) not in (digest(old), shipped.get(path)):
                        new = Path(path).stem + ".new.txt"
                        put(base, new, body)
                        kept.append((path, new))
                    continue
                saved = base / "backup" / path
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, saved)
            put(base, path, body)
            changed.append(path)
        except OSError:
            failed.append(path)
    if not failed:
        put(base, STATE, json.dumps({
            "version": version,
            "files": {name: digest(files[name]) for name in EDITABLE},
        }, indent=2).encode("utf-8"))
    return changed, kept, failed


def install_libraries(changed):
    """Библиотеки ставятся, только если изменился их список."""
    names = [n for n in ("requirements.txt", "requirements-voice.txt") if n in changed]
    if not importlib.util.find_spec("faster_whisper"):
        names = [n for n in names if n != "requirements-voice.txt"]
    for name in names:
        print("Обновляю библиотеки (%s)..." % name)
        if subprocess.run([sys.executable, "-m", "pip", "install", "-r",
                           str(BASE / name)]).returncode:
            print("[ !! ] Библиотеки не установились. Пришлите этот вывод "
                  "разработчику.")


def main():
    if (BASE / ".git").exists():
        print("Это папка разработки (git). Обновляйте её через git pull.")
        return 1
    try:
        print("Скачиваю новую версию...")
        try:
            with urllib.request.urlopen(URL, timeout=60) as r:
                data = r.read()
        except OSError as e:
            raise UpdateError("Не удалось скачать: %s"
                              % str(getattr(e, "reason", e))[:200])
        changed, kept, failed = apply(BASE, *read_archive(data))
    except (UpdateError, OSError) as e:
        print("\n[ !! ] %s\nПрограмма не изменена." % e if isinstance(e, UpdateError)
              else "\n[ !! ] Сбой записи: %s" % e)
        return 1
    if changed:
        print("\nОбновлены файлы: %s" % ", ".join(changed))
        print("Прошлые версии - в папке backup.")
    elif not failed and not kept:
        print("\nУ вас последняя версия.")
    for path, new in kept:
        print("[ i  ] %s отличается от новой версии, ваш файл не тронут. "
              "Новая версия рядом: %s" % (path, new))
    install_libraries(changed)
    if failed:
        print("\n[ !! ] Не удалось заменить: %s\nЗакройте эти файлы (например, "
              "пособие в Word) и запустите update.bat ещё раз." % ", ".join(failed))
        return 1
    if changed:
        print("\nГотово. Если программа открыта, закройте её и запустите run.bat.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
