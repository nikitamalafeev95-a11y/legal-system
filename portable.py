"""Подсказчик на флешке.

Сборка (один раз, на своём компьютере): make_portable.bat
Запуск (на чужом компьютере):           start.bat в папке Hint на флешке

Состав папки Hint на флешке:
    start.bat   запуск
    app         программа
    python      копия установленного Python с библиотеками
    claude      claude.exe
    session     вход в Claude и временные файлы; стирается при закрытии
"""
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import hint

MARKER = "hint_portable.txt"       # признак, что папку создала эта программа
APP_FILES = ("hint.py", "portable.py", "config.json", "system_prompt.txt",
             "system_prompt_general.txt", "knowledge.txt")
PARTS = ("app", "python", "claude", "session")
MEDIA_KEYS = ("media_stop", "media_next", "media_prev")
F_KEYS = ("f8", "f9", "f10")
START_BAT = """@echo off
chcp 65001 >nul
title Подсказчик - не закрывайте это окно
set PYTHONNOUSERSITE=1
set PYTHONDONTWRITEBYTECODE=1
"%~dp0python\\python.exe" "%~dp0app\\portable.py" run
pause
"""


# ----------------------------------------------------------------- сборка

def removable_drives():
    kernel32 = hint.ctypes.windll.kernel32
    return ["%s:\\" % c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            if kernel32.GetDriveTypeW("%s:\\" % c) == 2]


def prepare_target(target):
    """Папка Hint на флешке. Чужую папку с таким именем не трогает."""
    if target.exists() and any(target.iterdir()) and not (target / MARKER).exists():
        raise hint.HintError("Папка %s уже есть, и создала её не эта программа. "
                             "Переименуйте её и повторите." % target)
    target.mkdir(parents=True, exist_ok=True)
    (target / MARKER).write_text("Папка подсказчика\n", encoding="utf-8")
    for part in PARTS:
        if (target / part).exists():
            shutil.rmtree(target / part)


def copy_app(source, target):
    """Программа без данных клиента: задача, скрипт и лог не копируются."""
    app = target / "app"
    app.mkdir()
    for name in APP_FILES:
        shutil.copy2(source / name, app / name)
    (app / "task.txt").write_text(hint.TASK_TEMPLATE, encoding="utf-8")
    path = app / "config.json"
    cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    cfg.update(claude_path="", script_step=1, off_script=False,
               window_x=40, window_y=40)
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    (target / "start.bat").write_bytes(
        START_BAT.replace("\n", "\r\n").encode("utf-8"))


def copy_voice_model(cfg, target):
    """Модель распознавания речи, если голосовая клавиша установлена."""
    try:
        from faster_whisper.utils import download_model
        source = download_model(str(cfg["whisper_model"]), local_files_only=True)
    except Exception:
        return False
    shutil.copytree(source, target / "app" / "models" / str(cfg["whisper_model"]))
    return True


def build():
    if not hint.IS_WIN:
        raise hint.HintError("Сборка работает только в Windows.")
    cfg = hint.load_config()
    claude = Path(os.path.realpath(hint.find_claude(cfg)))
    if claude.suffix.lower() != ".exe":
        raise hint.HintError("Нужен claude.exe, а найден %s. Установите Claude "
                             "Code командой из пособия." % claude)
    python = Path(sys.base_prefix)
    if "WindowsApps" in str(python):
        raise hint.HintError("Python из Microsoft Store скопировать нельзя. "
                             "Установите Python с python.org.")
    drives = removable_drives()
    if not drives:
        raise hint.HintError("Флешка не найдена. Вставьте её и повторите.")
    drive = drives[0]
    if len(drives) > 1:
        letter = input("Буква флешки (%s): " % ", ".join(d[0] for d in drives))
        drive = letter.strip()[:1].upper() + ":\\"
        if drive not in drives:
            raise hint.HintError("Такой флешки нет.")
    target = Path(drive) / "Hint"
    if shutil.disk_usage(drive).free < 2 * 1024 ** 3:
        raise hint.HintError("На флешке нужно не меньше 2 ГБ свободного места.")
    print("Папка на флешке: %s" % target)
    if target.exists():
        print("Она будет собрана заново. Задача и скрипт на флешке сотрутся.")
    if input("Продолжить? (д/н): ").strip().lower() not in ("д", "да", "y"):
        return
    prepare_target(target)
    print("Копирую программу...")
    copy_app(hint.BASE, target)
    print("Копирую Claude Code...")
    (target / "claude").mkdir()
    shutil.copy2(claude, target / "claude" / "claude.exe")
    print("Копирую Python, это несколько минут...")
    shutil.copytree(python, target / "python", ignore=shutil.ignore_patterns(
        "__pycache__", "Doc", "Tools", "test", "Scripts"))
    print("Копирую модель распознавания речи...")
    voice = copy_voice_model(cfg, target)
    print("Проверяю флешку...")
    env = session_env(target)
    for args in ([target / "python" / "python.exe", "-c", "import tkinter, PIL"],
                 [target / "claude" / "claude.exe", "--version"]):
        done = subprocess.run([str(a) for a in args], env=env,
                              capture_output=True, encoding="utf-8",
                              errors="replace")
        if done.returncode:
            raise hint.HintError("Не запускается с флешки: %s\n%s" % (
                args[0], hint.short(done.stderr or done.stdout, 300)))
    wipe(target)
    print("\nГотово. Голосовая клавиша: %s." % (
        "есть" if voice else "нет (не установлена на этом компьютере)"))
    print("Извлеките флешку безопасно. У коллеги откройте Hint\\start.bat.")


# ----------------------------------------------------------------- запуск

def session_env(root):
    """Вход в Claude и временные файлы - только в папке session на флешке."""
    session = root / "session"
    (session / "tmp").mkdir(parents=True, exist_ok=True)
    # Настройки Claude, заданные на чужом компьютере, не использовать.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("ANTHROPIC_", "CLAUDE"))}
    env.update(CLAUDE_CONFIG_DIR=str(session / "claude"),
               TEMP=str(session / "tmp"), TMP=str(session / "tmp"),
               DISABLE_UPDATES="1", PYTHONNOUSERSITE="1",
               PYTHONDONTWRITEBYTECODE="1", HF_HUB_OFFLINE="1",
               PATH=str(root / "claude") + os.pathsep + os.environ.get("PATH", ""))
    return env


def wipe(root):
    """Стирает вход и временные файлы. True - папки больше нет."""
    session = root / "session"
    shutil.rmtree(session, ignore_errors=True)
    return not session.exists()


def network_problem(url="https://api.anthropic.com/v1/models"):
    """Пусто, если Claude отвечает из этой сети. Запрос без ключа: ответ 401
    означает, что сервер доступен, 403 - что из этой сети он не обслуживает."""
    try:
        urllib.request.urlopen(url, timeout=15).close()
    except urllib.error.HTTPError as e:
        if e.code == 403:
            return "сервер отвечает, но не обслуживает эту сеть (403)"
    except Exception as e:
        return "нет связи с сервером (%s)" % hint.short(getattr(e, "reason", e), 150)
    return ""


def logged_in(claude, env):
    done = subprocess.run([str(claude), "auth", "status"], env=env,
                          capture_output=True, encoding="utf-8", errors="replace")
    try:
        return bool(json.loads(done.stdout).get("loggedIn"))
    except (ValueError, AttributeError):
        return False


def choose_keys(answer):
    """Клавиши: медиа или F8-F10, если медиа-клавиш на клавиатуре нет."""
    cfg = hint.load_config()
    keys = F_KEYS if answer.strip() == "2" else MEDIA_KEYS
    cfg["key_capture"], cfg["key_ask"], cfg["key_voice"] = keys
    hint.save_config(cfg)
    return keys


def run(root):
    exe = ".exe" if hint.IS_WIN else ""
    claude = root / "claude" / ("claude" + exe)
    if not wipe(root):                  # остаток прошлого запуска
        raise hint.HintError("Не удалось стереть прошлый вход. Закройте "
                             "программу, если она уже открыта, и повторите.")
    try:
        print("Проверяю доступ к Claude...")
        problem = network_problem()
        if problem:
            raise hint.HintError("Claude недоступен: %s." % problem)
        env = session_env(root)
        print("\nСейчас откроется страница входа в Claude.\n"
              "Чтобы ваш аккаунт не остался в браузере этого компьютера,\n"
              "скопируйте ссылку из этого окна в окно инкогнито и войдите там.\n")
        subprocess.run([str(claude), "auth", "login", "--claudeai"], env=env)
        if not logged_in(claude, env):
            raise hint.HintError("Вход не выполнен. Запустите start.bat ещё раз.")
        print("\nКлавиши (снимок, вопрос, голос):\n"
              "  1 - медиа-клавиши Stop, Next, Previous\n"
              "  2 - F8, F9, F10 (в других программах они работать перестанут)")
        choose_keys(input("Выберите 1 или 2 и нажмите Enter: "))
        python = root / "python" / ("pythonw" + exe)
        print("\nПрограмма запускается. Это окно можно свернуть, но не закрывать.")
        subprocess.run([str(python), str(root / "app" / "hint.py")], env=env)
    finally:
        if wipe(root):
            print("\nВход и временные файлы стёрты. Флешку можно вынимать.")
        else:
            print("\nНЕ УДАЛОСЬ стереть вход. Удалите вручную папку %s"
                  % (root / "session"))
        print("Если входили в обычном окне браузера, выйдите там из аккаунта.")


def main():
    try:
        if sys.argv[1:] == ["build"]:
            build()
        elif sys.argv[1:] == ["run"]:
            run(Path(__file__).resolve().parent.parent)
        else:
            print(__doc__)
    except (hint.HintError, OSError, shutil.Error) as e:
        print("\n[ !! ] %s" % hint.short(e, 500))
        return 1
    except KeyboardInterrupt:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
