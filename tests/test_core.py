"""Проверка логики, не зависящей от Windows: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hint  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def screen(text="", cursor=False):
    im = Image.new("RGB", (1300, 800), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 1300, 40), fill=(255, 221, 85))
    if text:
        d.rectangle((400, 300, 900, 420), outline="red", width=3)
        d.text((420, 340), text, fill="black")
    if cursor:
        d.rectangle((200, 200, 201, 216), fill="black")
    return im


class CoreTest(unittest.TestCase):
    def test_parse_answer_splits_service_line(self):
        advice, scr = hint.parse_answer(
            "Причина: период закрыт.\n\nНажмите OK.\nЭКРАН: ошибка проведения")
        self.assertEqual(advice, "Причина: период закрыт.\nНажмите OK.")
        self.assertEqual(scr, "ошибка проведения")

    def test_parse_answer_keeps_code_indent(self):
        text = "def f():\n    return 1\n\nГотово.\n\nЭКРАН: код"
        self.assertEqual(hint.parse_answer(text, True),
                         ("def f():\n    return 1\n\nГотово.", "код"))

    def test_parse_answer_without_service_line(self):
        self.assertEqual(hint.parse_answer("Нажмите OK."), ("Нажмите OK.", ""))

    def test_prompt_has_task_history_question_and_one_shot(self):
        p = hint.build_prompt("Клиент: Ромашка", [("список", "Откройте Банк")],
                              "где выписки?")
        self.assertIn("Клиент: Ромашка", p)
        self.assertIn("1. Экран: список. Совет: Откройте Банк", p)
        self.assertIn("где выписки?", p)
        self.assertNotIn(hint.SHOT_NAME, p)
        self.assertIn("приложенном снимке", p)
        self.assertEqual(hint.build_prompt("т", [], "", direct=False)
                         .count(hint.SHOT_NAME), 1)

    def test_short_is_one_line(self):
        s = hint.short("а\nб   в " * 100, 50)
        self.assertLessEqual(len(s), 50)
        self.assertNotIn("\n", s)

    def test_same_shot(self):
        base = hint.signature(screen())
        self.assertTrue(hint.same_shot(base, hint.signature(screen()), 0.05))
        self.assertTrue(hint.same_shot(  # мигающий курсор - тот же экран
            base, hint.signature(screen(cursor=True)), 0.05))
        self.assertFalse(hint.same_shot(  # появилось окно ошибки - другой экран
            base, hint.signature(screen("Oshibka: period zakryt")), 0.05))
        self.assertFalse(hint.same_shot(None, base, 0.05))

    def test_shrink(self):
        self.assertEqual(hint.shrink(Image.new("RGB", (2600, 1000)), 1300).size,
                         (1300, 500))
        self.assertEqual(hint.shrink(Image.new("RGB", (800, 600)), 1300).size,
                         (800, 600))

    def test_keys(self):
        self.assertEqual(hint.parse_key("media_stop"), 0xB2)
        self.assertEqual(hint.parse_key("MEDIA_NEXT"), 0xB0)
        self.assertEqual(hint.parse_key("0x7B"), 0x7B)
        self.assertEqual(hint.parse_key("f9"), 0x78)
        with self.assertRaises(hint.HintError):
            hint.parse_key("нет такой")

    def test_direct_command_has_no_tools(self):
        cmd = hint.build_command(dict(hint.DEFAULTS), "claude", "/tmp/hint_x",
                                 "/tmp/sys.txt")
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertEqual(cmd[cmd.index("--input-format") + 1], "stream-json")
        self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "dontAsk")
        self.assertEqual(cmd[cmd.index("--model") + 1], "haiku")
        self.assertNotIn("--bare", cmd)
        self.assertNotIn("--allowedTools", cmd)

    def test_file_command_allows_only_reading_the_shot(self):
        cmd = hint.build_command(dict(hint.DEFAULTS), "claude", "/tmp/hint_x",
                                 "/tmp/sys.txt", "file")
        self.assertEqual(cmd[cmd.index("--tools") + 1], "Read")
        i = cmd.index("--allowedTools")
        self.assertEqual(cmd[i + 1:i + 3],
                         ["Read(./shot.png)", "Read(//tmp/hint_x/shot.png)"])
        self.assertEqual(cmd[i + 3], "--max-turns")

    def test_search_command_and_prompt(self):
        cmd = hint.build_command(dict(hint.DEFAULTS), "claude", "/tmp/hint_x",
                                 "/tmp/sys.txt", "direct", search=True)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "WebSearch")
        self.assertEqual(cmd[cmd.index("--allowedTools") + 1], "WebSearch")
        cmd = hint.build_command(dict(hint.DEFAULTS), "claude", "/tmp/hint_x",
                                 "/tmp/sys.txt", "file", search=True)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "Read,WebSearch")
        self.assertIn("WebSearch", hint.build_prompt("т", [], "вопрос", search=True))
        self.assertNotIn("WebSearch", hint.build_prompt("т", [], "вопрос"))

    def test_direct_message(self):
        import json
        msg = json.loads(hint.direct_message("привет", b"\x89PNG"))
        content = msg["message"]["content"]
        self.assertEqual(content[0], {"type": "text", "text": "привет"})
        self.assertEqual(content[1]["source"]["media_type"], "image/png")
        self.assertEqual(len(json.loads(hint.direct_message("x", None))
                             ["message"]["content"]), 1)

    def test_system_part_shot_rule(self):
        old = "Инструкция\n- Снимок экрана лежит в файле shot.png, читай Read."
        direct = hint.build_system(old, "", "", "direct")
        self.assertIn("приложен к сообщению", direct)
        self.assertNotIn("shot.png", direct)
        self.assertIn("shot.png", hint.build_system("Инструкция", "", "", "file"))

    def test_windows_rules_cover_only_the_shot(self):
        from pathlib import PureWindowsPath
        rules = hint.shot_rules(PureWindowsPath(r"C:\Users\Иван\Temp\hint_x"))
        self.assertEqual(rules, ["Read(./shot.png)",
                                 "Read(//C:/Users/Иван/Temp/hint_x/shot.png)",
                                 "Read(//c/Users/Иван/Temp/hint_x/shot.png)"])

    def test_system_part_carries_script(self):
        self.assertNotIn("Скрипт встречи", hint.build_system("Инструкция\n", ""))
        text = hint.build_system("Инструкция", "1. Проверить банк")
        self.assertTrue(text.startswith("Инструкция\n"))
        self.assertIn("Скрипт встречи", text)
        self.assertIn("1. Проверить банк", text)

    def test_model_cycle(self):
        cfg = {"model": "haiku", "models": ["haiku", "sonnet", "opus"]}
        seen = []
        for _ in range(3):
            cfg["model"] = hint.next_model(cfg)
            seen.append(cfg["model"])
        self.assertEqual(seen, ["sonnet", "opus", "haiku"])
        self.assertEqual(hint.next_model({"model": "x", "models": ["a"]}), "a")
        self.assertEqual(hint.next_model({"model": "x", "models": []}), "x")

    def test_parse_steps(self):
        steps = hint.parse_steps(
            "Клиент: Ромашка\n1. Проверить банк\n  продолжение пункта\n"
            "2) Настроить права\n2.1. Роль бухгалтера\nбез номера")
        self.assertEqual(steps, [("1", "Проверить банк продолжение пункта"),
                                 ("2", "Настроить права"),
                                 ("2.1", "Роль бухгалтера без номера")])
        self.assertEqual(hint.parse_steps("просто текст\nбез пунктов"), [])

    def test_prompt_step_and_off_script(self):
        p = hint.build_prompt("т", [], "", step=("4", "Настроить обмен"))
        self.assertIn("Текущий пункт скрипта: 4. Настроить обмен", p)
        p = hint.build_prompt("т", [], "", step=("4", "Настроить обмен"),
                              off_script=True)
        self.assertIn("отклонился от скрипта", p)
        self.assertNotIn("Текущий пункт скрипта", p)

    def test_prompt_without_shot(self):
        p = hint.build_prompt("т", [("экран", "совет")], "а что дальше?",
                              with_shot=False)
        self.assertIn("снимка нет", p)
        self.assertIn("а что дальше?", p)
        self.assertNotIn("Прочитай его и ответь", p)

    def test_prompt_with_speech(self):
        p = hint.build_prompt("т", [], "", speech="не проводится документ")
        self.assertIn("Расшифровка записи звука", p)
        self.assertIn("не проводится документ", p)
        self.assertIn("приложенном снимке", p)

    def test_speech_text(self):
        self.assertEqual(hint.speech_text({"client": " привет ", "me": ""}), "привет")
        self.assertEqual(hint.speech_text({"client": "а", "me": "б"}),
                         "Клиент: а\nВнедренец: б")
        self.assertEqual(hint.speech_text({"me": "б"}), "Внедренец: б")
        self.assertEqual(hint.speech_text({"client": "", "me": ""}), "")

    def test_to_mono16k(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy не установлен")
        stereo = np.full((48000, 2), 8192, dtype=np.int16).tobytes()
        mono = hint.to_mono16k(stereo, 2, 48000)
        self.assertEqual(len(mono), 16000)
        self.assertAlmostEqual(float(mono.mean()), 0.25, places=3)
        self.assertEqual(len(hint.to_mono16k(b"", 2, 48000)), 0)

    def test_system_part_order(self):
        text = hint.build_system("Инструкция", "1. Пункт", "СПРАВОЧНИК")
        self.assertLess(text.index("Инструкция"), text.index("СПРАВОЧНИК"))
        self.assertLess(text.index("СПРАВОЧНИК"), text.index("1. Пункт"))

    def test_shipped_config_matches_defaults(self):
        """Каждая настройка из config.json известна программе и наоборот:
        потерянный ключ в DEFAULTS молча выбрасывается при загрузке."""
        import json
        shipped = json.loads((Path(hint.__file__).parent / "config.json")
                             .read_text(encoding="utf-8"))
        self.assertEqual(set(shipped), set(hint.DEFAULTS))
        for key in ("shot_width", "model", "history_pairs", "key_capture",
                    "key_ask", "key_voice", "timeout_sec"):
            self.assertIn(key, hint.DEFAULTS)

    def test_general_profile(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "s.txt"
            hint.write_system(path, "direct", general=True)
            text = path.read_text(encoding="utf-8")
            self.assertIn("личный помощник", text)
            self.assertNotIn("СПРАВОЧНИК ВНЕДРЕНЦА", text)
            hint.write_system(path, "direct")
            self.assertIn("СПРАВОЧНИК ВНЕДРЕНЦА", path.read_text(encoding="utf-8"))
        p = hint.build_prompt("", [], "как?", general=True)
        self.assertNotIn("Задача клиента", p)
        self.assertIn("Вопрос пользователя к снимку: как?", p)
        self.assertIn("учу SQL", hint.build_prompt("учу SQL", [], "", general=True))

    def test_portable_build_parts(self):
        import json
        import tempfile
        import portable
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "Hint"
            target.mkdir()
            (target / "чужое.txt").write_text("x", encoding="utf-8")
            with self.assertRaises(hint.HintError):       # чужая папка цела
                portable.prepare_target(target)
            self.assertTrue((target / "чужое.txt").exists())
            (target / "чужое.txt").unlink()
            for _ in range(2):                            # и повторная сборка
                portable.prepare_target(target)
                portable.copy_app(hint.BASE, target)
            names = {f.name for f in (target / "app").iterdir()}
            self.assertEqual(names, set(portable.APP_FILES) | {"task.txt"})
            self.assertEqual((target / "app" / "task.txt")
                             .read_text(encoding="utf-8"), hint.TASK_TEMPLATE)
            cfg = json.loads((target / "app" / "config.json")
                             .read_text(encoding="utf-8"))
            self.assertEqual(cfg["claude_path"], "")
            self.assertIn(b"portable.py\" run\r\n",
                          (target / "start.bat").read_bytes())

    def test_portable_session(self):
        import os
        import tempfile
        from unittest import mock
        import portable
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(
                os.environ, {"ANTHROPIC_API_KEY": "x", "CLAUDE_CODE_OAUTH_TOKEN": "y"}):
            root = Path(d)
            env = portable.session_env(root)
            self.assertNotIn("ANTHROPIC_API_KEY", env)
            self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", env)
            self.assertTrue(env["CLAUDE_CONFIG_DIR"].startswith(d))
            self.assertTrue(env["PATH"].startswith(str(root / "claude")))
            self.assertTrue(portable.wipe(root))
            self.assertFalse((root / "session").exists())

    def test_partial_view(self):
        self.assertEqual(hint.partial_view("Нажмите ОК\n\nЭКР"), "Нажмите ОК")
        self.assertEqual(hint.partial_view("Нажмите ОК\nЭКРАН: окно"), "Нажмите ОК")
        self.assertEqual(hint.partial_view("Экр"), "")
        self.assertEqual(hint.partial_view("def f():\n    x", True), "def f():\n    x")

    def test_run_claude(self):
        import subprocess
        fake = r"""
import json, sys, time
say = lambda o: print(json.dumps(o, separators=(",", ":")), flush=True)
part = lambda t: say({"type": "stream_event", "event": {
    "type": "content_block_delta", "delta": {"type": "text_delta", "text": t}}})
sys.stderr.write("e" * 300000)
size = len(sys.stdin.read())
part("search"); time.sleep(.2)
say({"type": "stream_event", "event": {"type": "message_start"}})
part("one "); time.sleep(.2); part("two")
if sys.argv[1] == "hang": time.sleep(30)
say({"type": "result", "result": "size %d" % size})
"""
        seen = []
        code, out, err = hint.run_claude([sys.executable, "-c", fake, "ok"],
                                         "x" * 3000000, ".", 20, seen.append)
        self.assertEqual((code, len(err)), (0, 300000))
        self.assertIn("size 3000000", out)
        self.assertNotIn("stream_event", out)
        self.assertEqual(seen, ["search", "one ", "one two"])
        with self.assertRaises(subprocess.TimeoutExpired):
            hint.run_claude([sys.executable, "-c", fake, "hang"], "", ".", 1.5)

    def test_update(self):
        import io
        import tempfile
        import zipfile
        import update

        def archive(version, **over):
            files = {"hint.py": "a=1", "config.json": "{}", "run.bat": "r",
                     "task.txt": "шаблон", "knowledge.txt": "k1",
                     "system_prompt.txt": "p1", "system_prompt_general.txt": "g1"}
            files.update({k.replace("__", "."): v for k, v in over.items()})
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                for name, body in files.items():
                    z.writestr("top/" + name, body)
                z.comment = version.encode()
            return update.read_archive(buf.getvalue())

        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            read = lambda n: (base / n).read_text(encoding="utf-8")
            update.apply(base, *archive("v1"))
            self.assertEqual(update.apply(base, *archive("v1")), ([], [], []))
            (base / "task.txt").write_text("мой клиент", encoding="utf-8")
            (base / "config.json").write_text('{"model":"opus"}', encoding="utf-8")
            (base / "knowledge.txt").write_text("k1 + моё", encoding="utf-8")
            (base / "system_prompt.txt").write_bytes(b"p1")
            changed, kept, failed = update.apply(base, *archive(
                "v2", hint__py="a=2", knowledge__txt="k2", system_prompt__txt="p2",
                task__txt="другой шаблон", config__json='{"x":1}'))
            self.assertEqual(sorted(changed), ["hint.py", "system_prompt.txt"])
            self.assertEqual(kept, [("knowledge.txt", "knowledge.new.txt")])
            self.assertEqual(failed, [])
            self.assertEqual(read("task.txt"), "мой клиент")
            self.assertEqual(read("config.json"), '{"model":"opus"}')
            self.assertEqual(read("knowledge.txt"), "k1 + моё")
            self.assertEqual(read("knowledge.new.txt"), "k2")
            self.assertEqual(read("backup/hint.py"), "a=1")
            with self.assertRaises(update.UpdateError):
                archive("v3", hint__py="def (")
        with self.assertRaises(update.UpdateError):
            update.read_archive(b"not a zip")

    def test_child_env_has_no_api_key(self):
        import os
        os.environ["ANTHROPIC_API_KEY"] = "x"
        try:
            self.assertNotIn("ANTHROPIC_API_KEY", hint.child_env())
        finally:
            del os.environ["ANTHROPIC_API_KEY"]


if __name__ == "__main__":
    unittest.main()
