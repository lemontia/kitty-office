"""포트가 이미 쓰이고 있을 때 — 죽지 않고 기다렸다 다시 잡는다(상시 켜 둔 맥에서 launchd 가 4만 번 다시 띄운 일, 2026-11-19)."""
import io
import socket
import errno
import unittest
from contextlib import redirect_stdout
from unittest import mock

from office import config, server


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class TestBindWait(unittest.TestCase):
    def test_waits_while_port_busy_then_binds(self):
        port = free_port()
        blocker = socket.socket()
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        blocker.bind(("127.0.0.1", port))
        blocker.listen()
        sleeps = []

        def fake_sleep(sec):
            sleeps.append(sec)
            if len(sleeps) == 3:  # 세 번 기다린 뒤 포트가 빈다
                blocker.close()

        out = io.StringIO()
        with redirect_stdout(out):
            srv = server.bind_or_wait({**config.DEFAULT}, port, sleep=fake_sleep)
        try:
            self.assertEqual(srv.server_address[1], port)
            self.assertEqual(len(sleeps), 3)
            self.assertTrue(all(s >= 10 for s in sleeps))           # 몇 초마다 두드리지 않는다
            self.assertEqual(out.getvalue().count("\n"), 1)        # 기다리는 동안 안내는 한 줄만
            self.assertIn(str(port), out.getvalue())
            self.assertNotIn("Traceback", out.getvalue())
        finally:
            srv.server_close()

    def test_free_port_binds_without_waiting_or_message(self):
        port = free_port()
        out = io.StringIO()
        with redirect_stdout(out):
            srv = server.bind_or_wait({**config.DEFAULT}, port, sleep=lambda s: self.fail("기다리면 안 된다"))
        srv.server_close()
        self.assertEqual(out.getvalue(), "")

    def test_other_os_errors_are_not_swallowed(self):
        boom = OSError(errno.EACCES, "권한 없음")
        with mock.patch.object(server, "make_server", side_effect=boom), self.assertRaises(OSError) as cm:
            server.bind_or_wait({**config.DEFAULT}, free_port(), sleep=lambda s: self.fail("기다리면 안 된다"))
        self.assertIs(cm.exception, boom)  # 포트 사용 중이 아닌 실패는 기다리지 않고 그대로 올린다


if __name__ == "__main__":
    unittest.main()
