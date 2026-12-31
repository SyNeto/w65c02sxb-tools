import os
import pty
import shutil
import time
import unittest
from pathlib import Path

from w65c02sxb import open_port
from w65c02sxb.build import assemble
from w65c02sxb.terminal import run_terminal

EXAMPLES = Path(__file__).parent.parent / "examples"


class TerminalTests(unittest.TestCase):
    def test_closes_when_the_program_ends(self):
        self.assertEqual(self.session(b"bye\x04", b""), (b"bye", b""))

    def test_relays_both_ways_until_exit_key(self):
        self.assertEqual(
            self.session(b"OK!", b"hi\r\x03\x1dnot sent"), (b"OK!", b"hi\r\x03")
        )

    def session(self, output, keys):
        """Return what reached the screen and what reached the board."""
        board, device = pty.openpty()
        keyboard, typing = os.pipe()
        reading, screen = os.pipe()
        for fd in (board, device, keyboard, typing, reading, screen):
            self.addCleanup(os.close, fd)
        os.set_blocking(board, False)
        with open_port(os.ttyname(device)) as port:
            os.write(board, output)
            while port.in_waiting < len(output):
                time.sleep(0.01)
            os.write(typing, keys)
            port.reset_output_buffer = lambda: None  # a pty would drop the keys
            run_terminal(port, keyboard, screen)
        try:
            sent = os.read(board, 99)
        except BlockingIOError:
            sent = b""
        return os.read(reading, 99), sent


@unittest.skipUnless(shutil.which("ca65"), "needs cc65")
class AssembleTests(unittest.TestCase):
    def test_examples_build(self):
        for source in EXAMPLES.glob("*.s"):
            with self.subTest(source=source.name):
                self.assertTrue(assemble(source))

    def test_reports_failure(self):
        with self.assertRaisesRegex(RuntimeError, "ca65"):
            assemble(EXAMPLES / "missing.s")


if __name__ == "__main__":
    unittest.main()
