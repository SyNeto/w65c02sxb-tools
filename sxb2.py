#!/usr/bin/env python3
"""Safe WDC SXB helper for the 3-byte-length WDCMON protocol.

The CLI can read monitor information and memory, or load a binary into the
documented SRAM work area and execute it. It can back up the whole flash, but
has no flash-writing command.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path


CMD_WRITE_MEMORY = 0x02
CMD_READ_MEMORY = 0x03
CMD_EXEC_DIRECT = 0x06
CMD_BOARD_INFO = 0x0C
SYNC = b"\x55\xaa"
SYNC_REPLY = b"\xcc"
BOARD_INFO_SIZE = 12
WRITE_RAM_START = 0x0200
WRITE_RAM_END = 0x7E00  # exclusive; last permitted byte is $7DFF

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
    if address < WRITE_RAM_START or address + size > WRITE_RAM_END:
        raise ValueError(
            f"write must fit completely in RAM "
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


class SXBClient:
    """Implements WDCMON 2.0 read, RAM-write, and direct-exec commands."""

    def __init__(self, serial_port):
        self.serial = serial_port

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

    def dump_flash(self) -> bytes:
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
            print(f"Banco {bank}: leído y comparado", flush=True)
        return bytes(image)

    def board_info(self) -> BoardInfo:
        self._start_command(CMD_BOARD_INFO)
        return parse_board_info(self._read_exact(BOARD_INFO_SIZE))


def _format_table(address: int, data: bytes) -> str:
    lines = []
    for offset in range(0, len(data), 16):
        chunk = data[offset : offset + 16]
        hex_bytes = " ".join(f"{byte:02x}" for byte in chunk)
        lines.append(f"{address + offset:06x}: {hex_bytes}")
    return "\n".join(lines)


def reset_and_drain(port) -> None:
    # After RESET the monitor waits ~5 s for USB data, then boots flash at $8004.
    input(
        "Puerto abierto. Presiona RESET (S2) y da Enter ENSEGUIDA "
        "(menos de 4 s, sin esperar a los LEDs)... "
    )
    # Leftover text comes from the flash program; the monitor itself is silent.
    pending = port.read(port.in_waiting)
    print(f"Descartados tras RESET: {pending!r}", flush=True)


def _require_sxb2(client: SXBClient) -> BoardInfo:
    info = client.board_info()
    if info.model != "SXB2" or info.monitor_revision != 200:
        raise RuntimeError(
            f"unexpected board/monitor {info.model} / {info.monitor_revision}"
        )
    print(
        f"Identificada {info.model}, hardware {info.hardware_revision}, "
        f"monitor {info.monitor_revision}"
    )
    return info


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-d", "--device", default="/dev/sxb")
    parser.add_argument("--timeout", type=float, default=4.0)
    subparsers = parser.add_subparsers(dest="command", required=True)

    read_parser = subparsers.add_parser("read", help="read memory (no writes)")
    read_parser.add_argument("address", type=lambda value: int(value, 0))
    read_parser.add_argument("size", type=lambda value: int(value, 0))
    read_parser.add_argument(
        "--reset",
        action="store_true",
        help="open port first, then prompt for RESET before reading",
    )

    subparsers.add_parser("info", help="read board/monitor identification")

    dump_parser = subparsers.add_parser(
        "dump",
        help="save all four flash banks (128 KB); runs a small RAM routine",
    )
    dump_parser.add_argument("output", type=Path)

    write_parser = subparsers.add_parser(
        "write", help="write and verify a file in bounded RAM only"
    )
    write_parser.add_argument("address", type=lambda value: int(value, 0))
    write_parser.add_argument("binary", type=Path)

    exec_parser = subparsers.add_parser(
        "exec", help="direct-execute RAM with explicit confirmation"
    )
    exec_parser.add_argument("address", type=lambda value: int(value, 0))
    exec_parser.add_argument(
        "--confirm", action="store_true", help="allow the interactive EXEC prompt"
    )

    load_parser = subparsers.add_parser(
        "load", help="write and verify RAM in one session; never touches flash"
    )
    load_parser.add_argument("address", type=lambda value: int(value, 0))
    load_parser.add_argument("binary", type=Path)
    load_parser.add_argument(
        "--execute",
        action="store_true",
        help="after verification, ask for explicit EXEC confirmation",
    )

    args = parser.parse_args()

    data = None
    if args.command == "dump" and args.output.exists():
        parser.error(f"{args.output} already exists")
    if args.command in ("write", "load"):
        data = args.binary.read_bytes()
        try:
            validate_write_range(args.address, len(data))
        except ValueError as exc:
            parser.error(str(exc))
    elif args.command == "exec":
        if not args.confirm:
            parser.error("exec requires --confirm and an interactive EXEC prompt")
        try:
            validate_exec_address(args.address)
        except ValueError as exc:
            parser.error(str(exc))

    import serial

    with serial.Serial(
        port=args.device,
        baudrate=57600,
        bytesize=8,
        parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,
        timeout=args.timeout,
        write_timeout=args.timeout,
        exclusive=True,
    ) as port:
        client = SXBClient(port)
        if args.command == "read":
            if args.reset:
                reset_and_drain(port)
                _require_sxb2(client)
            data = client.read_memory(args.address, args.size)
            print(_format_table(args.address, data))
        elif args.command == "info":
            info = client.board_info()
            print(f"Modelo: {info.model}")
            print(f"Revisión de hardware: {info.hardware_revision}")
            print(f"Revisión del monitor: {info.monitor_revision}")
        elif args.command == "dump":
            reset_and_drain(port)
            _require_sxb2(client)
            image = client.dump_flash()
            with args.output.open("xb") as output:
                output.write(image)
            print(f"OK: {len(image)} bytes guardados en {args.output}")
        elif args.command == "write":
            reset_and_drain(port)
            _require_sxb2(client)
            client.write_memory(args.address, data)
            actual = client.read_memory(args.address, len(data))
            if actual != data:
                raise IOError("RAM read-back verification failed")
            print(f"OK: {len(data)} bytes escritos y verificados en RAM.")
        elif args.command == "exec":
            reset_and_drain(port)
            _require_sxb2(client)
            confirmation = input(
                f"Escribe EXEC para ejecutar desde ${args.address:04X}: "
            )
            if confirmation != "EXEC":
                print("Cancelado; no se ejecutó código.")
                return 0
            client.exec_memory(args.address)
            print("Comando de ejecución enviado.")
        else:  # load
            reset_and_drain(port)
            _require_sxb2(client)
            print(
                f"Cargando {len(data)} bytes a ${args.address:04X} (RAM).",
                flush=True,
            )
            actual = client.load_and_verify(args.address, data, execute=False)
            print(f"OK: {len(actual)} bytes verificados.")
            if args.execute:
                confirmation = input(
                    f"Verificación correcta. Escribe EXEC para ejecutar "
                    f"desde ${args.address:04X}: "
                )
                if confirmation != "EXEC":
                    print("Cancelado; no se ejecutó código.")
                    return 0
                client.exec_memory(args.address)
                print("Comando de ejecución enviado; RESET vuelve al monitor.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
