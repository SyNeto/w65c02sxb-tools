import os
import pty
import shutil
import time
import unittest
from pathlib import Path

from w65c02sxb import open_port
from w65c02sxb.cli import assemble
from w65c02sxb.terminal import run_terminal

EXAMPLES = Path(__file__).parent.parent / "examples"


class TerminalTests(unittest.TestCase):
    def test_relays_both_ways_until_exit_key(self):
        board, device = pty.openpty()
        keyboard, typing = os.pipe()
        reading, screen = os.pipe()
        self.addCleanup(lambda: [os.close(fd) for fd in (board, device, keyboard, typing, reading, screen)])
        with open_port(os.ttyname(device)) as port:
            os.write(board, b"OK!")
            while port.in_waiting < 3:
                time.sleep(0.01)
            os.write(typing, b"hi\r\x03\x1dnot sent")
            port.reset_output_buffer = lambda: None  # a pty would drop the keys
            run_terminal(port, keyboard, screen)
        self.assertEqual(os.read(reading, 99), b"OK!")
        self.assertEqual(os.read(board, 99), b"hi\r\x03")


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
