"""세션 끝내기(term.exit_session) — subprocess 를 가짜로 바꿔 부르는 순서만 본다. 실제 터미널은 건드리지 않는다."""
import ctypes  # noqa: F401 — os.name 을 nt 로 바꾸기 전에 미리 불러 둔다
import json
import os
import unittest
from unittest import mock

from office import term


class TestExitSession(unittest.TestCase):
    def run_exit(self, tab, alive=False, fail=()):
        calls = []

        def fake_run(*args):
            calls.append(args[1:])
            if any(f in args for f in fail):
                raise RuntimeError("live process")
            return ""
        with mock.patch.object(term, "_run", fake_run), mock.patch.object(term, "alive", lambda pid: alive), \
             mock.patch.object(term.time, "sleep", lambda s: None), mock.patch.object(term, "CMUX", "cmux"), \
             mock.patch.object(term, "ORCA", "orca"), mock.patch.object(term, "HERDR", "herdr"):
            note = term.exit_session(tab, pid=4242, wait=0.01)
        return calls, note

    def test_cmux_paste_exit_then_close_that_surface_only(self):
        calls, note = self.run_exit(("cmux", "ws1", "sf9"))
        self.assertEqual(calls, [("paste", "--workspace", "ws1", "--surface", "sf9", "--submit", "--", "/exit"),
                                 ("close-surface", "--workspace", "ws1", "--surface", "sf9")])
        self.assertIsNone(note)
        self.assertFalse(any("close-workspace" in c for c in calls))

    def test_cmux_force_only_after_claude_gone(self):
        calls, note = self.run_exit(("cmux", "ws1", "sf9"), fail=("close-surface",))
        self.assertEqual(calls[-1], ("close-surface", "--workspace", "ws1", "--surface", "sf9", "--force"))

    def test_still_alive_keeps_tab(self):
        calls, note = self.run_exit(("cmux", "ws1", "sf9"), alive=True)
        self.assertEqual([c[0] for c in calls], ["paste"])  # 프로세스가 안 끝났으면 탭은 안 닫는다
        self.assertEqual(note, "still_running")

    def test_orca_and_herdr_close_one_pane(self):
        self.assertEqual(self.run_exit(("orca", "term_1"))[0][-1], ("terminal", "close", "--terminal", "term_1"))
        self.assertEqual(self.run_exit(("herdr", "p3"))[0][-1], ("pane", "close", "p3"))


class TestAnswer(unittest.TestCase):
    def test_cmux_text_after_double_dash(self):
        """「-v」·「-」 같은 답이 옵션이나 stdin 표시로 읽히지 않게 cmux paste 는 -- 뒤에 글을 둔다(cmux paste --help 의 [--])."""
        calls = []
        with mock.patch.object(term, "_run", lambda *a: calls.append(a[1:]) or ""), mock.patch.object(term, "CMUX", "cmux"):
            term.answer(("cmux", "ws1", "sf9"), "-v")
        self.assertEqual(calls, [("paste", "--workspace", "ws1", "--surface", "sf9", "--submit", "--", "-v")])


class TestReviveArgs(unittest.TestCase):
    def test_keeps_only_safe_options(self):
        self.assertEqual(term.claude_args("claude --dangerously-skip-permissions"), ["--dangerously-skip-permissions"])
        self.assertEqual(term.claude_args('claude --resume abc --name x --dangerously-skip-permissions "hi"'),
                         ["--dangerously-skip-permissions"])
        self.assertEqual(term.claude_args("/opt/bin/claude -c -n 이름 --model opus --permission-mode=plan 고쳐줘"),
                         ["--model", "opus", "--permission-mode=plan"])
        self.assertEqual(term.claude_args("zsh"), [])


class TestRevive(unittest.TestCase):
    """끄기 → 줄 지우기 → 다시 열기 순서만 본다. os.kill·_run·ps 는 가짜 — 실제 프로세스·칸은 건드리지 않는다."""
    def run_revive(self, tab, die_on=None):
        import signal
        calls, dead = [], [False]

        def fake_kill(pid, sig):
            calls.append(("kill", sig))
            if sig == die_on:
                dead[0] = True
        ps = mock.Mock(stdout="claude --dangerously-skip-permissions --resume old --name 옛이름\n")
        with mock.patch.object(term, "_run", lambda *a: calls.append(a[1:]) or ""), \
             mock.patch.object(term.os, "kill", fake_kill), mock.patch.object(term, "alive", lambda pid: not dead[0]), \
             mock.patch.object(term.time, "sleep", lambda s: None), mock.patch.object(term.subprocess, "run", lambda *a, **kw: ps), \
             mock.patch.object(term, "_new_pid", lambda *a: 999), mock.patch.object(term, "_wait_gone", lambda pid, secs: dead[0]), \
             mock.patch.object(term, "HERDR", "herdr"), mock.patch.object(term, "CMUX", "cmux"):
            up = term.revive(tab, 4242, "sid-1", "전시 사령관")
        return calls, up

    def test_term_then_kill_then_clear_then_resume_then_enter(self):
        import signal
        calls, up = self.run_revive(("herdr", "w1:p7"), die_on=signal.SIGKILL)
        self.assertEqual(calls, [("kill", signal.SIGTERM), ("kill", signal.SIGKILL),
                                 ("pane", "send-text", "w1:p7", "\x15"),
                                 ("pane", "send-text", "w1:p7", "claude --dangerously-skip-permissions --resume sid-1 --name '전시 사령관'"),
                                 ("pane", "send-keys", "w1:p7", "enter")])
        self.assertTrue(up)

    def test_sigterm_enough_skips_sigkill(self):
        import signal
        calls, _ = self.run_revive(("herdr", "w1:p7"), die_on=signal.SIGTERM)
        self.assertEqual(calls[:2], [("kill", signal.SIGTERM), ("pane", "send-text", "w1:p7", "\x15")])

    def test_survivor_gets_no_keys(self):
        calls = []
        with mock.patch.object(term, "_run", lambda *a: calls.append(a)), mock.patch.object(term.os, "kill", lambda p, s: None), \
             mock.patch.object(term, "alive", lambda pid: True), mock.patch.object(term, "_wait_gone", lambda pid, secs: False), \
             mock.patch.object(term.subprocess, "run", lambda *a, **kw: mock.Mock(stdout="claude\n")):
            with self.assertRaises(RuntimeError):
                term.revive(("herdr", "w1:p7"), 4242, "sid-1")
        self.assertEqual(calls, [])  # SIGKILL 로도 안 죽으면 칸에 아무것도 안 보낸다

    def test_cmux_clears_with_raw_byte(self):
        import signal
        calls, _ = self.run_revive(("cmux", "ws1", "sf9"), die_on=signal.SIGTERM)
        self.assertEqual(calls[1], ("send", "--force", "--workspace", "ws1", "--surface", "sf9", "--", "\x15"))
        self.assertEqual(calls[2][0], "paste")


if __name__ == "__main__":
    unittest.main()


class AliveTest(unittest.TestCase):
    def test_windows_never_calls_os_kill(self):
        # 윈도우에서 os.kill(pid, 0) 은 그 프로세스를 끈다 — 살아 있나 볼 때 절대 부르지 않는다
        k = mock.Mock()
        k.OpenProcess.return_value = 7
        k.GetExitCodeProcess.side_effect = lambda h, ref: (setattr(ref._obj, "value", 259), 1)[1]
        boom = mock.Mock(side_effect=AssertionError("os.kill called"))
        with mock.patch.object(term.os, "name", "nt"), mock.patch.object(term.os, "kill", boom), \
                mock.patch("ctypes.windll", mock.Mock(kernel32=k), create=True):
            self.assertTrue(term.alive(1234))
            k.GetExitCodeProcess.side_effect = lambda h, ref: (setattr(ref._obj, "value", 0), 1)[1]
            self.assertFalse(term.alive(1234))
            k.OpenProcess.return_value = 0
            k.GetLastError.return_value = 87  # 그런 pid 없음
            self.assertFalse(term.alive(1234))
        boom.assert_not_called()

    def test_posix_checks_without_killing(self):
        self.assertTrue(term.alive(os.getpid()))
        self.assertFalse(term.alive("x"))


class TestWindows(unittest.TestCase):
    """윈도우 — ps eww 대신 세션 파일의 sessionId 를 herdr pane list 와 맞춘다. herdr 는 가짜로."""
    def setUp(self):
        term._herdr_cache[:] = [0.0, {}]

    def test_tab_from_herdr_pane_list(self):
        import json, tempfile
        from pathlib import Path
        home = Path(tempfile.mkdtemp())
        (home / ".claude/sessions").mkdir(parents=True)
        (home / ".claude/sessions/4242.json").write_text(json.dumps({"pid": 4242, "sessionId": "abc"}), encoding="utf-8")
        listing = {"result": {"panes": [{"pane_id": "w1:p2", "agent_session": {"value": "abc"}},
                                        {"pane_id": "w1:p3", "agent_session": None}]}}
        done = mock.Mock(stdout=json.dumps(listing))
        with mock.patch.object(term, "HERDR", "herdr"), mock.patch.object(term.Path, "home", lambda: home), \
             mock.patch.object(term.subprocess, "run", lambda *a, **kw: done):
            self.assertEqual(term._tab_of_nt(4242), ("herdr", "w1:p2"))
            self.assertIsNone(term._tab_of_nt(9999))  # 세션 파일 없음

    def test_no_herdr_no_tab(self):
        with mock.patch.object(term, "HERDR", None):
            self.assertIsNone(term._tab_of_nt(4242))



class TestRunsAny(unittest.TestCase):
    PROCS = {10: (1, "claude"), 11: (10, "bash -c ..."), 12: (11, "bash rotate.sh 1"), 20: (1, "claude"), 21: (20, "yadam-studio.exe")}

    def test_finds_grandchild(self):
        with mock.patch.object(term, "_procs", lambda: self.PROCS):
            self.assertTrue(term.runs_any(10, ["rotate.sh"]))
            self.assertFalse(term.runs_any(20, ["rotate.sh"]))  # 서버만 도는 세션
            self.assertFalse(term.runs_any(10, []))


class TestClipboardPaths(unittest.TestCase):
    def ps(self, out):
        return mock.patch.object(term.subprocess, "run", lambda *a, **kw: mock.Mock(stdout=out))

    def test_reads_file_drop_list_on_windows(self):
        paths = [r"C:.png", r"C:older"]
        with mock.patch.object(term.os, "name", "nt"):
            with self.ps(json.dumps(paths)):
                self.assertEqual(term.clipboard_paths(), paths)
            with self.ps(json.dumps(paths[0])):  # 하나여도 목록으로
                self.assertEqual(term.clipboard_paths(), paths[:1])
            with self.ps(""):  # 파일 복사가 아님(캡처 이미지·글자)
                self.assertEqual(term.clipboard_paths(), [])


class TestDialog(unittest.TestCase):
    # 2026-10-28 herdr 화면 실측 — 선택 질문(목록이 길어 3번은 화면 밖, 앞에 ↓)
    ASK = ["", " ☐ 띄울 범위", "", "어떤 것까지", "띄울까요?", "",
           "❯ 1. 둘 다 (추천)", "     선택 질문 + 승인 창", "     모두 팝업에서",
           "↓ 2. 선택 질문만", "     승인 창은 탭에서",
           "──────────", "  4. Chat about this", "", "Enter to select · ↑/↓ to navigate · Esc to cancel"]
    INPUT = ["● 다 했어요.", "", "─────", "❯ ", "─────", "  ⏵⏵ auto mode on"]

    def test_reads_question_options_cursor(self):
        d = term.parse_dialog(self.ASK)
        self.assertEqual(d["question"], "어떤 것까지\n띄울까요?")
        self.assertEqual([(o["n"], o["label"]) for o in d["options"]], [(1, "둘 다 (추천)"), (2, "선택 질문만"), (4, "Chat about this")])
        self.assertEqual(d["options"][0]["desc"], "선택 질문 + 승인 창 모두 팝업에서")
        self.assertEqual(d["cursor"], 1)

    def test_plain_input_box_is_not_a_dialog(self):
        self.assertIsNone(term.parse_dialog(self.INPUT))

    def test_pick_moves_checks_then_enters(self):
        moved = [l.replace("❯ 1.", "  1.").replace("↓ 2.", "❯ 2.") for l in self.ASK]
        sent = []
        with mock.patch.object(term, "_screen", side_effect=[self.ASK, moved]), \
                mock.patch.object(term, "_run", lambda *a: sent.append(a[4:])):
            term.pick(("herdr", "w1:p1"), 2, "선택 질문만")
        self.assertEqual(sent, [("down",), ("enter",)])

    def test_pick_refuses_when_screen_changed(self):
        sent = []
        with mock.patch.object(term, "_screen", return_value=self.ASK), \
                mock.patch.object(term, "_run", lambda *a: sent.append(a)):
            with self.assertRaises(RuntimeError):
                term.pick(("herdr", "w1:p1"), 2, "다른 질문의 선택지")
        self.assertEqual(sent, [])  # 아무 키도 안 눌렀다


class TestFullOptions(unittest.TestCase):
    # 2026-12-31 홈테일 세션 실측 — 칸이 좁아 2번까지만 보이고 「+2 more options」
    NARROW = ["  │ 어떻게 나눌까요?", "  ❯ 1. 셋째 줄을 둘로 (추천)", "       위 / 아래", "  ↓ 2. 첫 줄을 혼자",
              "       혼자 위에", " ↑ 5 more lines · +2 more options", "  ↑/↓ to navigate · enter to select · esc to cancel"]
    QS = [{"question": "세 줄을 어떻게 나눌까요?", "multiSelect": False, "options": [
        {"label": "셋째 줄을 둘로 (추천)", "description": "위 / 아래"}, {"label": "첫 줄을 혼자", "description": "혼자 위에"},
        {"label": "그대로 두기", "description": "안 바꿈"}]}]

    def test_fills_hidden_options_from_transcript(self):
        d = term.fill_options(term.parse_dialog(self.NARROW), self.QS)
        self.assertEqual([(o["n"], o["label"]) for o in d["options"]], [(1, "셋째 줄을 둘로 (추천)"), (2, "첫 줄을 혼자"), (3, "그대로 두기")])
        self.assertEqual(d["options"][2]["desc"], "안 바꿈")

    def test_leaves_other_prompt_alone(self):
        d = term.parse_dialog(TestDialog.ASK)
        self.assertEqual(term.fill_options(d, self.QS), d)  # 화면의 칸이 기록과 안 맞음 — 다른 창
        self.assertEqual(term.fill_options(d, None), d)

    def test_pick_hidden_option_checks_it_on_screen(self):
        moved = ["  ❯ 3. 그대로 두기", "       안 바꿈", "  4. Type something."]
        sent = []
        with mock.patch.object(term, "_screen", side_effect=[self.NARROW, moved]), \
                mock.patch.object(term, "_run", lambda *a: sent.append(a[4:])):
            term.pick(("herdr", "w1:p1"), 3, "그대로 두기", self.QS)
        self.assertEqual(sent, [("down", "down"), ("enter",)])  # herdr 는 키 여럿을 한 번에

    def test_cancel_and_answer_waits_for_close(self):
        sent = []
        with mock.patch.object(term, "_screen", side_effect=[self.NARROW, self.NARROW, TestDialog.INPUT]), \
                mock.patch.object(term, "_run", lambda *a: sent.append(a[2:])), mock.patch.object(term.time, "sleep"):
            term.cancel_and_answer(("herdr", "w1:p1"), "둘 다 아니고 네 줄로")
        self.assertEqual(sent, [("send-keys", "w1:p1", "esc"), ("send-text", "w1:p1", "둘 다 아니고 네 줄로"), ("send-keys", "w1:p1", "enter")])

    def test_cancel_and_answer_sends_nothing_if_stuck(self):
        sent = []
        with mock.patch.object(term, "_screen", return_value=self.NARROW), \
                mock.patch.object(term, "_run", lambda *a: sent.append(a[2:])), mock.patch.object(term.time, "sleep"):
            with self.assertRaises(RuntimeError):
                term.cancel_and_answer(("herdr", "w1:p1"), "글")
        self.assertEqual(sent, [("send-keys", "w1:p1", "esc")])  # Esc 만, 글은 안 보냄
