"""Client for the WDCMON 2.0 monitor of the W65C02SXB (3-byte sizes)."""

import time
from contextlib import contextmanager
from dataclasses import dataclass

import serial


CMD_WRITE_MEMORY = 0x02
CMD_READ_MEMORY = 0x03
CMD_EXEC_DIRECT = 0x06
CMD_BOARD_INFO = 0x0C
SYNC = b"\x55\xaa"
SYNC_REPLY = b"\xcc"
# Leading $00 ("sync" command) frees a monitor left waiting for a command byte.
PROBE = b"\x00" + SYNC
BOARD_INFO_SIZE = 12
WRITE_RAM_START = 0x0200
WRITE_RAM_END = 0x7E00  # exclusive; last permitted byte is $7DFF
USER_ZERO_PAGE = 0x0040  # the monitor uses the addresses below

FLASH_START = 0x8000
FLASH_CHUNK = 0x4000  # half a bank per copy, so it fits in RAM
# VIA PCR ($7FEC) values that map each 32 KB flash bank at $8000.
BANK_PCR = (0xCC, 0xCE, 0xEC, 0xEE)
STUB_ADDRESS = 0x0200
COPY_BUFFER = 0x2000


def encode_u24(value: int) -> bytes:
    if not 0 <= value <= 0xFFFFFF:
        raise ValueError("value must fit in 24 bits")
    return value.to_bytes(3, "little")


def encode_read_request(address: int, size: int) -> bytes:
    if size <= 0:
        raise ValueError("size must be positive")
    return encode_u24(address) + encode_u24(size)


def encode_write_request(address: int, data: bytes) -> bytes:
    if not data:
        raise ValueError("data must not be empty")
    return encode_u24(address) + encode_u24(len(data)) + bytes(data)


def encode_exec_request(address: int) -> bytes:
    return encode_u24(address)


def bank_copy_stub(bank: int, source: int) -> bytes:
    """65C02 routine: copy FLASH_CHUNK bytes of a flash bank to COPY_BUFFER.

    Runs from RAM because switching banks unmaps the monitor. Never stores to
    $8000 or above; reselects bank 3 before returning to the monitor.
    """
    return bytes(
        [
            0xAD, 0xEC, 0x7F,               # LDA $7FEC
            0x48,                           # PHA
            0xA9, BANK_PCR[bank],           # LDA #pcr
            0x8D, 0xEC, 0x7F,               # STA $7FEC
            0x64, 0x40,                     # STZ $40
            0x64, 0x42,                     # STZ $42
            0xA9, source >> 8, 0x85, 0x41,  # source page -> $41
            0xA9, COPY_BUFFER >> 8, 0x85, 0x43,
            0xA0, 0x00,                     # LDY #0
            0xA2, FLASH_CHUNK >> 8,         # LDX #pages
            0xB1, 0x40,                     # loop: LDA ($40),Y
            0x91, 0x42,                     # STA ($42),Y
            0xC8,                           # INY
            0xD0, 0xF9,                     # BNE loop
            0xE6, 0x41,                     # INC $41
            0xE6, 0x43,                     # INC $43
            0xCA,                           # DEX
            0xD0, 0xF2,                     # BNE loop
            0xA9, 0xEE, 0x8D, 0xEC, 0x7F,   # drive bank 3 high first
            0x68, 0x8D, 0xEC, 0x7F,         # then restore the original PCR
            0x60,                           # RTS to the monitor
        ]
    )


def validate_write_range(address: int, size: int) -> None:
    if size <= 0:
        raise ValueError("size must be positive")
    end = address + size
    if not (
        WRITE_RAM_START <= address and end <= WRITE_RAM_END
        or USER_ZERO_PAGE <= address and end <= 0x100
    ):
        raise ValueError(
            f"write must fit completely in ${USER_ZERO_PAGE:04X}-$00FF or "
            f"${WRITE_RAM_START:04X}-${WRITE_RAM_END - 1:04X}"
        )


def validate_exec_address(address: int) -> None:
    if not WRITE_RAM_START <= address < WRITE_RAM_END:
        raise ValueError(
            f"exec address must be in RAM "
            f"${WRITE_RAM_START:04X}-${WRITE_RAM_END - 1:04X}"
        )


@dataclass(frozen=True)
class BoardInfo:
    model: str
    hardware_revision: int
    monitor_revision: int


def parse_board_info(data: bytes) -> BoardInfo:
    if len(data) != BOARD_INFO_SIZE:
        raise ValueError(f"expected {BOARD_INFO_SIZE} info bytes, got {len(data)}")
    return BoardInfo(
        model=data[:4].decode("ascii", errors="replace"),
        hardware_revision=int.from_bytes(data[4:8], "little"),
        monitor_revision=int.from_bytes(data[8:12], "little"),
    )


def open_port(device: str = "/dev/sxb", timeout: float = 4.0) -> serial.Serial:
    # The board uses a USB FIFO: the baud rate is required but has no effect.
    return serial.Serial(
        device, 57600, timeout=timeout, write_timeout=timeout, exclusive=True
    )


class SXBClient:
    """Talks to the monitor. Call connect() before any other command."""

    def __init__(self, serial_port):
        self.serial = serial_port

    def connect(self, timeout: float = 30.0, on_wait=lambda: None) -> BoardInfo:
        """Reach the monitor and identify the board.

        Needs no RESET if the monitor is already active. Otherwise calls
        on_wait() once, so the caller can ask for RESET, and keeps probing.
        """
        deadline = time.monotonic() + timeout
        wait = 1.5  # a board that just started spends ~1.2 s blinking LEDs
        while True:
            self.serial.write(PROBE)
            if self._wait_for_sync(wait):
                info = self._identify()
                if info:
                    if (info.model, info.monitor_revision) != ("SXB2", 200):
                        raise RuntimeError(
                            "unsupported board/monitor "
                            f"{info.model}/{info.monitor_revision}"
                        )
                    return info
            if time.monotonic() >= deadline:
                self.serial.reset_output_buffer()
                raise TimeoutError("the monitor did not answer; press RESET (S2)")
            if wait == 1.5:
                on_wait()
                # Slow enough not to fill the 128-byte USB FIFO, yet at least
                # twice within the ~5 s the monitor listens after RESET.
                wait = 2.0

    def _wait_for_sync(self, seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        with self._read_timeout(0.05):
            while time.monotonic() < deadline:
                # Anything else is output from the program that was running.
                if SYNC_REPLY in self.serial.read(max(1, self.serial.in_waiting)):
                    return True
        return False

    def _identify(self):
        """Settle queued probes, then return the board info or None."""
        self._drain()
        self.serial.write(b"\x00")
        self._drain()
        with self._read_timeout(1.0):
            try:
                info = self.board_info()
            except TimeoutError:
                return None
        return info if info.model.startswith("SXB") else None

    def _drain(self) -> None:
        deadline = time.monotonic() + 1.0
        with self._read_timeout(0.1):
            while self.serial.read(256) and time.monotonic() < deadline:
                pass

    @contextmanager
    def _read_timeout(self, seconds: float):
        saved, self.serial.timeout = self.serial.timeout, seconds
        try:
            yield
        finally:
            self.serial.timeout = saved

    def _start_command(self, command: int) -> None:
        self.serial.write(SYNC)
        reply = self.serial.read(1)
        if reply != SYNC_REPLY:
            raise TimeoutError(
                f"no SXB sync reply (received {reply.hex() or 'nothing'})"
            )
        self.serial.write(bytes([command]))

    def _read_exact(self, size: int) -> bytes:
        data = self.serial.read(size)
        if len(data) != size:
            raise TimeoutError(f"expected {size} bytes, received {len(data)}")
        return data

    def read_memory(self, address: int, size: int) -> bytes:
        request = encode_read_request(address, size)
        self._start_command(CMD_READ_MEMORY)
        self.serial.write(request)
        return self._read_exact(size)

    def write_memory(self, address: int, data: bytes) -> None:
        data = bytes(data)
        validate_write_range(address, len(data))
        self._start_command(CMD_WRITE_MEMORY)
        self.serial.write(encode_u24(address) + encode_u24(len(data)))
        # Match the WDCMON 2.0 uploader's byte-at-a-time payload writes.
        for byte in data:
            self.serial.write(bytes([byte]))
        self.serial.flush()
        # The monitor ends every write with its count of mismatched bytes.
        status = self._read_exact(1)[0]
        if status:
            raise IOError(f"SXB reported {status} bad byte(s) while writing RAM")

    def exec_memory(self, address: int) -> None:
        validate_exec_address(address)
        self._start_command(CMD_EXEC_DIRECT)
        self.serial.write(encode_exec_request(address))
        self.serial.flush()

    def load_and_verify(
        self, address: int, data: bytes, *, execute: bool = False
    ) -> bytes:
        """Write and read-verify RAM; direct-exec only when explicitly requested."""
        data = bytes(data)
        validate_write_range(address, len(data))
        self.write_memory(address, data)
        written = self.read_memory(address, len(data))
        if written != data:
            raise IOError("RAM read-back verification failed; refusing to execute")
        if execute:
            self.exec_memory(address)
        return written

    def dump_flash(self, on_bank=lambda bank: None) -> bytes:
        """Read all four flash banks, copying each chunk twice to verify it."""
        image = bytearray()
        for bank in range(len(BANK_PCR)):
            for source in (FLASH_START, FLASH_START + FLASH_CHUNK):
                copies = []
                for _ in range(2):
                    self.load_and_verify(
                        STUB_ADDRESS, bank_copy_stub(bank, source), execute=True
                    )
                    copies.append(self.read_memory(COPY_BUFFER, FLASH_CHUNK))
                # Bank 3 is also visible without the stub: cross-check it.
                if bank == 3:
                    copies.append(self.read_memory(source, FLASH_CHUNK))
                if any(copy != copies[0] for copy in copies):
                    raise IOError(f"flash bank {bank} ${source:04X}: reads differ")
                image += copies[0]
            on_bank(bank)
        return bytes(image)

    def board_info(self) -> BoardInfo:
        self._start_command(CMD_BOARD_INFO)
        return parse_board_info(self._read_exact(BOARD_INFO_SIZE))
