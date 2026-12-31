import unittest

from w65c02sxb.client import (
    BANK_PCR,
    BoardInfo,
    SXBClient,
    encode_exec_request,
    encode_read_request,
    encode_u24,
    encode_write_request,
    parse_board_info,
    validate_exec_address,
    validate_write_range,
)


class FakeSerial:
    def __init__(self, incoming):
        self.incoming = bytearray(incoming)
        self.writes = []

    def write(self, data):
        self.writes.append(bytes(data))
        return len(data)

    def flush(self):
        pass

    def read(self, size):
        data = bytes(self.incoming[:size])
        del self.incoming[:size]
        return data


class ProtocolTests(unittest.TestCase):
    def test_u24_encoding_is_little_endian(self):
        self.assertEqual(encode_u24(0xF800), b"\x00\xf8\x00")
        self.assertEqual(encode_u24(32), b"\x20\x00\x00")

    def test_read_request_uses_three_byte_size(self):
        self.assertEqual(
            encode_read_request(0xF800, 32),
            b"\x00\xf8\x00\x20\x00\x00",
        )

    def test_write_request_uses_three_byte_size(self):
        self.assertEqual(
            encode_write_request(0x2000, b"\xa9\x01"),
            b"\x00\x20\x00\x02\x00\x00\xa9\x01",
        )
        for size in (1, 255, 256, 257, 4096):
            with self.subTest(size=size):
                self.assertEqual(encode_u24(size), size.to_bytes(3, "little"))

    def test_exec_request_uses_three_byte_address(self):
        self.assertEqual(encode_exec_request(0x2000), b"\x00\x20\x00")

    def test_write_range_is_inclusive_of_allowed_endpoints(self):
        validate_write_range(0x0200, 1)
        validate_write_range(0x7DFF, 1)
        validate_write_range(0x40, 0xC0)

    def test_write_range_rejects_outside_or_partial_overflow(self):
        for address, size in ((0x3F, 1), (0xFF, 2), (0x01FF, 1), (0x7DFF, 2), (0x7E00, 1), (0x0200, 0)):
            with self.subTest(address=address, size=size):
                with self.assertRaises(ValueError):
                    validate_write_range(address, size)

    def test_exec_range_is_limited_to_ram(self):
        validate_exec_address(0x0200)
        validate_exec_address(0x7DFF)
        for address in (0x01FF, 0x7E00, 0x8000):
            with self.subTest(address=address):
                with self.assertRaises(ValueError):
                    validate_exec_address(address)

    def test_read_memory_handshake_and_packet(self):
        serial_port = FakeSerial(b"\xcc" + bytes(range(4)))
        client = SXBClient(serial_port)

        self.assertEqual(client.read_memory(0xF800, 4), bytes(range(4)))
        self.assertEqual(
            serial_port.writes,
            [
                b"\x55\xaa",
                b"\x03",
                b"\x00\xf8\x00\x04\x00\x00",
            ],
        )

    def test_read_memory_times_out_on_partial_data(self):
        client = SXBClient(FakeSerial(b"\xcc\xaa"))
        with self.assertRaisesRegex(TimeoutError, "expected 4 bytes, received 1"):
            client.read_memory(0x0300, 4)

    def test_board_info_parsing(self):
        info = parse_board_info(
            bytes.fromhex("53 58 42 32 2c 01 00 00 c8 00 00 00")
        )
        self.assertEqual(info, BoardInfo("SXB2", 300, 200))

    def test_board_info_command(self):
        data = bytes.fromhex("53 58 42 32 2c 01 00 00 c8 00 00 00")
        serial_port = FakeSerial(b"\xcc" + data)

        self.assertEqual(
            SXBClient(serial_port).board_info(),
            BoardInfo("SXB2", 300, 200),
        )
        self.assertEqual(serial_port.writes, [b"\x55\xaa", b"\x0c"])

    def test_write_memory_sends_three_byte_size_and_payload_per_byte(self):
        serial_port = FakeSerial(b"\xcc\x00")
        client = SXBClient(serial_port)
        client.write_memory(0x2000, b"\xea\x80\xfd")
        self.assertEqual(serial_port.incoming, b"")
        self.assertEqual(
            serial_port.writes,
            [
                b"\x55\xaa",
                b"\x02",
                b"\x00\x20\x00\x03\x00\x00",
                b"\xea",
                b"\x80",
                b"\xfd",
            ],
        )

    def test_write_memory_rejects_bad_or_missing_status(self):
        for reply, error in ((b"\xcc\x01", IOError), (b"\xcc", TimeoutError)):
            with self.subTest(reply=reply):
                with self.assertRaises(error):
                    SXBClient(FakeSerial(reply)).write_memory(0x2000, b"\xea")

    def test_exec_sends_command_06_and_three_byte_address(self):
        serial_port = FakeSerial(b"\xcc")
        client = SXBClient(serial_port)
        client.exec_memory(0x2000)
        self.assertEqual(
            serial_port.writes,
            [b"\x55\xaa", b"\x06", b"\x00\x20\x00"],
        )

    def test_load_verifies_before_exec_and_executes_only_if_requested(self):
        data = b"\xea\x80\xfd"
        serial_port = FakeSerial(b"\xcc\x00\xcc" + data + b"\xcc")
        client = SXBClient(serial_port)
        self.assertEqual(client.load_and_verify(0x2000, data), data)
        self.assertEqual(
            serial_port.writes,
            [
                b"\x55\xaa",
                b"\x02",
                b"\x00\x20\x00\x03\x00\x00",
                b"\xea",
                b"\x80",
                b"\xfd",
                b"\x55\xaa",
                b"\x03",
                b"\x00\x20\x00\x03\x00\x00",
            ],
        )

    def test_load_does_not_exec_after_verification_failure(self):
        serial_port = FakeSerial(b"\xcc\x00\xcc\x00")
        client = SXBClient(serial_port)
        with self.assertRaisesRegex(IOError, "refusing to execute"):
            client.load_and_verify(0x2000, b"\xea", execute=True)
        self.assertNotIn(b"\x06", serial_port.writes)

    def test_load_exec_is_command_06_after_successful_verification(self):
        data = b"\xea"
        serial_port = FakeSerial(b"\xcc\x00\xcc" + data + b"\xcc")
        SXBClient(serial_port).load_and_verify(0x2000, data, execute=True)
        self.assertEqual(
            serial_port.writes,
            [
                b"\x55\xaa",
                b"\x02",
                b"\x00\x20\x00\x01\x00\x00",
                b"\xea",
                b"\x55\xaa",
                b"\x03",
                b"\x00\x20\x00\x01\x00\x00",
                b"\x55\xaa",
                b"\x06",
                b"\x00\x20\x00",
            ],
        )


class FakeMonitor:
    """Serial port with a board behind it: monitor active, or a deaf program."""

    INFO = b"SXB2" + (300).to_bytes(4, "little") + (200).to_bytes(4, "little")

    def __init__(self, state="sync", output=b""):
        self.state, self.output = state, bytearray(output)
        self.fifo, self.timeout = bytearray(), 4.0
        self.flushed = False

    in_waiting = property(lambda self: len(self.output))

    def reset(self):
        self.state = "sync"
        self._run()

    def reset_output_buffer(self):
        self.flushed = True

    def write(self, data):
        self.fifo += data
        self._run()
        return len(data)

    def read(self, size):
        data = bytes(self.output[:size])
        del self.output[:size]
        return data

    def _run(self):
        while self.fifo and self.state != "program":
            byte = self.fifo.pop(0)
            if self.state == "command":
                self.output += {0x00: b"\x00", 0x0C: self.INFO}.get(byte, b"")
                self.state = "sync"
            elif self.state == "got55" and byte == 0xAA:
                self.output += b"\xcc"
                self.state = "command"
            else:
                self.state = "got55" if byte == 0x55 else "sync"


class ConnectTests(unittest.TestCase):
    info = BoardInfo("SXB2", 300, 200)

    def test_active_monitor_needs_no_reset(self):
        # "command": a previous session died right after the $CC.
        for state in ("sync", "got55", "command"):
            with self.subTest(state=state):
                port = FakeMonitor(state)
                info = SXBClient(port).connect(on_wait=self.fail)
                self.assertEqual(info, self.info)
                self.assertEqual((port.state, port.timeout), ("sync", 4.0))

    def test_waits_for_reset_with_stale_probes_queued(self):
        for stale in (0, 1, 2):
            with self.subTest(stale=stale):
                port = FakeMonitor("program", b"OK...!")
                port.write(b"\x00\x55\xaa" * stale)
                info = SXBClient(port).connect(on_wait=port.reset)
                self.assertEqual(info, self.info)
                self.assertEqual(port.state, "sync")

    def test_gives_up_when_nothing_answers(self):
        port = FakeMonitor("program")
        with self.assertRaisesRegex(TimeoutError, "press RESET"):
            SXBClient(port).connect(timeout=0)
        self.assertTrue(port.flushed)

    def test_rejects_other_boards(self):
        port = FakeMonitor()
        port.INFO = port.INFO.replace(b"SXB2", b"SXB6")
        with self.assertRaisesRegex(RuntimeError, "unsupported"):
            SXBClient(port).connect()


class FakeFlashClient(SXBClient):
    def __init__(self, flash, glitch=False):
        self.flash, self.glitch, self.reads = flash, glitch, 0

    def load_and_verify(self, address, data, *, execute=False):
        start = BANK_PCR.index(data[5]) * 0x8000 + (data[14] << 8) - 0x8000
        self.buffer = self.flash[start : start + 0x4000]

    def read_memory(self, address, size):
        self.reads += 1
        if self.glitch and self.reads == 2:
            return bytes(size)
        if address >= 0x8000:
            return self.flash[0x10000 + address :][:size]
        return self.buffer


class DumpTests(unittest.TestCase):
    flash = b"".join(bytes([n]) * 0x4000 for n in range(1, 9))

    def test_dump_keeps_bank_order(self):
        self.assertEqual(FakeFlashClient(self.flash).dump_flash(), self.flash)

    def test_dump_aborts_when_copies_differ(self):
        with self.assertRaisesRegex(IOError, "reads differ"):
            FakeFlashClient(self.flash, glitch=True).dump_flash()


if __name__ == "__main__":
    unittest.main()
