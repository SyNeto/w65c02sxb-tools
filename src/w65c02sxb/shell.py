"""Interactive, Wozmon-style shell. The host does the work; the board only
reads, writes and runs memory through its monitor."""

import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from .build import PROGRAM_ADDRESS, read_program
from .client import validate_exec_address
from .disasm import disassemble
from .terminal import open_terminal

HELP = """\
Direcciones y bytes en hexadecimal.
  2000            16 bytes desde esa dirección
  2000.20FF       un rango
  2000: A9 42     escribe bytes
  2000R           ejecuta desde ahí y muestra los registros al terminar
  r               ejecuta desde $2000
  d [2000[.20FF]] desensambla; sin dirección, continúa
  fill 3000.30FF 00
  edit primos.s   abre tu editor; al salir ensambla y carga. Sin nombre, el último
  load primos.s   ensambla y carga en $2000 (también .bin)
  term            vuelve a la terminal del programa que sigue corriendo
  help, q
Se puede escribir en $0040-$00FF y $0200-$7DFF. Al ejecutar se usa $7DE4-$7DFF."""

TEMPLATE = """\
.setcpu "65C02"

WRITE_BYTE = $F803              ; envía A
READ_BYTE  = $F806              ; espera un byte y lo deja en A
EOT        = $04                ; avisa que el programa terminó

.segment "CODE"

start:

        lda #EOT
        jsr WRITE_BYTE
        rts
"""

RANGE = r"\$?([0-9a-f]{1,4})(?:\.\$?([0-9a-f]{1,4}))?"
CALLER = 0x7DE4


def caller_stub(target: int) -> bytes:
    """Call target, then save A, X, Y and P right after the stub."""
    saved = CALLER + 24
    a, x, y, p = ((saved + n).to_bytes(2, "little") for n in range(4))
    return (
        b"\x20" + target.to_bytes(2, "little")  # JSR target
        + b"\x08"                               # PHP
        + b"\x8d" + a + b"\x8e" + x + b"\x8c" + y  # STA, STX, STY
        + b"\x68\x8d" + p                       # PLA, STA
        + b"\xd8"                               # CLD
        + b"\xa9\x04\x20\x03\xf8"               # send EOT: closes the terminal
        + b"\x60"                               # RTS to the monitor
    )


def format_dump(address: int, data: bytes) -> str:
    lines = []
    for offset in range(0, len(data), 16):
        row = data[offset : offset + 16]
        text = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
        lines.append(f"{address + offset:04X}  {row.hex(' ').upper():<47}  {text}")
    return "\n".join(lines)


def format_registers(a: int, x: int, y: int, p: int) -> str:
    flags = "".join(
        name if p & (0x80 >> bit) else "." for bit, name in enumerate("NV-BDIZC")
    )
    return f"A={a:02X} X={x:02X} Y={y:02X} P={flags}"


def find_editor() -> list:
    chosen = os.environ.get("VISUAL") or os.environ.get("EDITOR")
    if chosen:
        command, *options = shlex.split(chosen)
        # Distrobox inherits EDITOR but keeps the host's programs in /run/host.
        found = shutil.which(command) or shutil.which(f"/run/host{command}")
        if found:
            return [found, *options]
    for name in ("nano", "vim", "vi"):
        if shutil.which(name):
            return [name]
    raise RuntimeError("no encuentro un editor; define la variable EDITOR")


class Shell:
    def __init__(self, client, on_wait):
        self.client, self.on_wait = client, on_wait
        self.active = True  # False when the monitor may not be in control
        self.source = None
        self.next_disassembly = PROGRAM_ADDRESS

    def loop(self) -> None:
        import readline  # noqa: F401  gives input() history and arrow keys

        print("help muestra los comandos; q sale.")
        while True:
            try:
                line = input("sxb> ").strip()
                if line.lower() in ("q", "quit", "exit"):
                    return
                self.execute(line)
            except EOFError:
                print()
                return
            except KeyboardInterrupt:
                self.active = False
                print()
            except (OSError, ValueError, RuntimeError) as exc:
                if isinstance(exc, OSError):
                    self.active = False
                print(f"error: {exc}")

    def execute(self, line: str) -> None:
        if not line:
            return
        word, _, rest = line.partition(" ")
        word, rest = word.lower(), rest.strip()
        if word in ("help", "?"):
            print(HELP)
        elif word == "edit":
            self.edit(rest)
        elif word == "load" and rest:
            self.load(Path(rest).expanduser())
        elif word == "r" and not rest:
            self.run(PROGRAM_ADDRESS)
        elif word == "term":
            self.terminal()
        elif word == "d" and (not rest or re.fullmatch(RANGE, rest, re.I)):
            self.disassemble(rest)
        elif word == "fill":
            match = re.fullmatch(RANGE + r"\s+\$?([0-9a-f]{1,2})", rest, re.I)
            if not match or not match[2]:
                raise ValueError("uso: fill 3000.30FF 00")
            start, size = self.span(match)
            self.board().load_and_verify(start, bytes([int(match[3], 16)]) * size)
        elif match := re.fullmatch(r"\$?([0-9a-f]{1,4})\s*r", line, re.I):
            self.run(int(match[1], 16))
        elif match := re.fullmatch(r"\$?([0-9a-f]{1,4})\s*:(.*)", line, re.I):
            tokens = match[2].split()
            if not tokens or not all(re.fullmatch("[0-9a-fA-F]{2}", t) for t in tokens):
                raise ValueError("uso: 2000: A9 42 (dos dígitos por byte)")
            self.board().load_and_verify(
                int(match[1], 16), bytes.fromhex("".join(tokens))
            )
        elif match := re.fullmatch(RANGE, line, re.I):
            start, size = self.span(match)
            print(format_dump(start, self.board().read_memory(start, size)))
        else:
            raise ValueError("no entiendo ese comando; prueba help")

    @staticmethod
    def span(match, default: int = 16) -> tuple:
        """Return (start, size) of a RANGE match, clipped to 64 KB."""
        start = int(match[1], 16)
        if not match[2]:
            return start, min(default, 0x10000 - start)
        end = int(match[2], 16)
        if end < start:
            raise ValueError("el rango termina antes de empezar")
        return start, end - start + 1

    def board(self):
        if not self.active:
            self.client.connect(on_wait=self.on_wait)
            self.active = True
        return self.client

    def disassemble(self, text: str) -> None:
        match = re.fullmatch(RANGE, text or f"{self.next_disassembly:X}", re.I)
        start, size = self.span(match, default=48)
        # Two extra bytes complete an instruction that crosses the end.
        data = self.board().read_memory(start, min(size + 2, 0x10000 - start))
        for address, code, instruction in disassemble(start, data):
            if address >= start + size:
                break
            print(f"{address:04X}  {code.hex(' ').upper():<8}  {instruction}")
            self.next_disassembly = (address + len(code)) & 0xFFFF

    def edit(self, name: str) -> None:
        if name:
            self.source = Path(name).expanduser()
        if not self.source:
            raise ValueError("uso: edit programa.s")
        if self.source.suffix != ".s":
            raise ValueError("solo se editan archivos .s")
        if not self.source.exists():
            self.source.write_text(TEMPLATE, encoding="utf-8")
        if subprocess.run([*find_editor(), str(self.source)]).returncode:
            raise RuntimeError("el editor terminó con error; no cargué nada")
        self.load(self.source)

    def load(self, path: Path) -> None:
        data = read_program(path)
        if path.suffix == ".s":
            self.source = path
        if PROGRAM_ADDRESS + len(data) > CALLER:
            raise ValueError(f"no cabe: termina después de ${CALLER - 1:04X}")
        self.board().load_and_verify(PROGRAM_ADDRESS, data)
        end = PROGRAM_ADDRESS + len(data) - 1
        print(f"{len(data)} bytes en {PROGRAM_ADDRESS:04X}.{end:04X}; r lo ejecuta")

    def run(self, address: int) -> None:
        validate_exec_address(address)
        self.board().load_and_verify(CALLER, caller_stub(address), execute=True)
        self.terminal()

    def terminal(self) -> None:
        self.active = False
        if not open_terminal(self.client.serial):
            print("El programa puede seguir corriendo: term regresa a él.")
            return
        saved = self.board().read_memory(CALLER + 24, 4)
        print(format_registers(*saved))
