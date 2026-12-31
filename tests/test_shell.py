import contextlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from w65c02sxb.build import assemble
from w65c02sxb.client import validate_write_range
from w65c02sxb.disasm import OPCODES, disassemble
from w65c02sxb.shell import Shell, caller_stub, find_editor


class FakeClient:
    def __init__(self):
        self.memory, self.serial = bytearray(0x10000), None
        self.executed, self.connections = [], 0

    def connect(self, on_wait):
        self.connections += 1

    def read_memory(self, address, size):
        return bytes(self.memory[address : address + size])

    def load_and_verify(self, address, data, *, execute=False):
        validate_write_range(address, len(data))
        self.memory[address : address + len(data)] = data
        if execute:
            self.executed.append(address)


class ShellTests(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.shell = Shell(self.client, lambda: None)

    def do(self, line):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.shell.execute(line)
        return output.getvalue()

    def test_writes_and_shows_memory(self):
        self.do("2000: a9 42 60")
        self.assertEqual(self.do("$2000.2002"), f"2000  {'A9 42 60':<47}  .B`\n")
        self.assertIn("2000  A9 42     LDA #$42\n2002  60        RTS\n", self.do("d 2000"))

    def test_writes_two_bytes(self):
        self.do("40: 11 22")
        self.assertEqual(self.client.memory[0x40:0x42].hex(), "1122")

    def test_fill_includes_both_ends(self):
        self.do("fill 3001.3003 ff")
        self.assertEqual(self.client.memory[0x3000:0x3005].hex(), "00ffffff00")

    def test_rejects_bad_input_without_touching_memory(self):
        for line in (
            "2000: a9 4", "2000:", "fill 3000 00", "3003.3000", "fill 3003.3000 0",
            "0100: 00", "7fe0: 00", "8000: 00", "8004R", "load", "xyz", "move 3000.3001 00",
        ):
            with self.subTest(line=line), self.assertRaises(ValueError):
                self.do(line)
        self.assertFalse(any(self.client.memory))

    def test_run_reports_registers(self):
        self.client.memory[0x7DFC:0x7E00] = bytes([0x42, 1, 2, 0x81])
        with mock.patch("w65c02sxb.shell.open_terminal", return_value=True):
            self.assertEqual(self.do("2010R"), "A=42 X=01 Y=02 P=N......C\n")
        self.assertEqual(self.client.executed, [0x7DE4])
        self.assertEqual(self.client.memory[0x7DE4:0x7DE7].hex(), "201020")

    def test_reconnects_after_leaving_a_running_program(self):
        with mock.patch("w65c02sxb.shell.open_terminal", return_value=False):
            self.do("r")
        self.assertEqual(self.client.connections, 0)
        self.do("2000")
        self.do("2000")
        self.assertEqual(self.client.connections, 1)

    def test_stub_leaves_room_for_the_registers(self):
        self.assertEqual(0x7DE4 + len(caller_stub(0x2000)) + 4, 0x7E00)

    def test_missing_editor_is_not_used(self):
        with mock.patch.dict(os.environ, {"VISUAL": "/missing/editor"}), mock.patch(
            "w65c02sxb.shell.shutil.which", lambda name: name if name == "nano" else None
        ):
            self.assertEqual(find_editor(), ["nano"])

    @unittest.skipUnless(shutil.which("ca65"), "needs cc65")
    def test_edit_creates_assembles_and_loads(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "new.s")
            with mock.patch.dict(os.environ, {"VISUAL": "true"}):
                self.do(f"edit {path}")
                self.assertEqual(self.client.memory[0x2000:0x2006].hex(), "a9042003f860")
                path.write_text('.setcpu "65C02"\n.segment "CODE"\nnop\n')
                self.do("edit")
            self.assertEqual(self.client.memory[0x2000], 0xEA)


class DisassemblerTests(unittest.TestCase):
    def test_table_is_complete(self):
        self.assertEqual(len(OPCODES), 256)

    @unittest.skipUnless(shutil.which("ca65"), "needs cc65")
    def test_output_assembles_back_to_the_same_bytes(self):
        # Undefined opcodes are shown as NOP and cannot round-trip.
        code = b"".join(
            bytes([op, 0x34, 0x12])[: len(next(disassemble(0, bytes([op, 0x34, 0x12])))[1])]
            for op, text in enumerate(OPCODES)
            if not text.startswith("NOP") and text not in ("WAI", "STP")
        )
        lines = [text for _, _, text in disassemble(0x2000, code)]
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "all.s")
            source.write_text(
                '.setcpu "65C02"\n.segment "CODE"\n.org $2000\n' + "\n".join(lines) + "\n"
            )
            self.assertEqual(assemble(source), code)


if __name__ == "__main__":
    unittest.main()
