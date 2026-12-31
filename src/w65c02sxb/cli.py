"""Command line for the W65C02SXB: `sxb --help`."""

import argparse
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

import serial

from .client import SXBClient, open_port, validate_exec_address, validate_write_range
from .terminal import run_terminal

PROGRAM_ADDRESS = 0x2000  # must match sxb.cfg


def _number(text: str) -> int:
    return int(text.replace("$", "0x", 1), 0)


def _format_table(address: int, data: bytes) -> str:
    return "\n".join(
        f"{address + offset:06x}: {data[offset : offset + 16].hex(' ')}"
        for offset in range(0, len(data), 16)
    )


def assemble(source: Path) -> bytes:
    """Build a ca65 source with the package's memory map."""
    config = Path(__file__).with_name("sxb.cfg")
    with tempfile.TemporaryDirectory() as folder:
        obj, binary = Path(folder, "program.o"), Path(folder, "program.bin")
        for command in (
            ["ca65", source, "-o", obj],
            ["ld65", "-C", config, obj, "-o", binary],
        ):
            if not shutil.which(command[0]):
                raise RuntimeError(f"no encuentro {command[0]}; instala cc65")
            if subprocess.run(command).returncode:
                raise RuntimeError(f"{command[0]} falló con {source}")
        return binary.read_bytes()


def _terminal(port) -> None:
    print("--- Terminal: Ctrl+] para salir ---", file=sys.stderr, flush=True)
    run_terminal(port)
    print("\n--- Fin de la terminal ---", file=sys.stderr)


def _confirm_and_exec(client: SXBClient, address: int) -> None:
    if input(f"Escribe EXEC para ejecutar desde ${address:04X}: ") != "EXEC":
        print("Cancelado; no se ejecutó código.")
        return
    client.exec_memory(address)
    print("Comando de ejecución enviado.")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sxb",
        description="Herramientas para la W65C02SXB. Ningún comando graba la flash.",
    )
    parser.add_argument("-d", "--device", default="/dev/sxb", help="puerto serie")
    parser.add_argument(
        "--version", action="version", version=version("w65c02sxb-tools")
    )
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("info", help="identifica la placa y el monitor")

    read = commands.add_parser("read", help="lee memoria")
    read.add_argument("address", type=_number)
    read.add_argument("size", type=_number)

    write = commands.add_parser("write", help="escribe un archivo en RAM y verifica")
    write.add_argument("address", type=_number)
    write.add_argument("binary", type=Path)

    run = commands.add_parser(
        "run", help="carga un .s o .bin en $2000, lo ejecuta y abre la terminal"
    )
    run.add_argument("program", type=Path)

    commands.add_parser(
        "term", help="terminal con el programa que ya está corriendo"
    )

    load = commands.add_parser(
        "load", help="como write; con --execute, además ejecuta si confirmas"
    )
    load.add_argument("address", type=_number)
    load.add_argument("binary", type=Path)
    load.add_argument("--execute", action="store_true")

    execute = commands.add_parser("exec", help="ejecuta código que ya está en RAM")
    execute.add_argument("address", type=_number)

    dump = commands.add_parser(
        "dump", help="respalda los 4 bancos de flash (corre una rutina en RAM)"
    )
    dump.add_argument("output", type=Path)
    return parser


def _run(args: argparse.Namespace) -> None:
    if args.command in ("write", "load"):
        data = args.binary.read_bytes()
        validate_write_range(args.address, len(data))
    elif args.command == "run":
        source = args.program
        data = assemble(source) if source.suffix == ".s" else source.read_bytes()
        validate_write_range(PROGRAM_ADDRESS, len(data))
    elif args.command == "exec":
        validate_exec_address(args.address)
    elif args.command == "dump" and args.output.exists():
        raise FileExistsError(f"{args.output} ya existe")

    with open_port(args.device) as port:
        if args.command == "term":
            _terminal(port)  # sends nothing on its own: the program is in control
            return
        client = SXBClient(port)
        info = client.connect(
            on_wait=lambda: print(
                "El monitor no contesta: presiona RESET (S2)...",
                file=sys.stderr,
                flush=True,
            )
        )
        if args.command == "info":
            print(f"Modelo: {info.model}")
            print(f"Revisión de hardware: {info.hardware_revision}")
            print(f"Revisión del monitor: {info.monitor_revision}")
        elif args.command == "read":
            print(_format_table(args.address, client.read_memory(args.address, args.size)))
        elif args.command == "run":
            client.load_and_verify(PROGRAM_ADDRESS, data, execute=True)
            _terminal(port)
        elif args.command == "exec":
            _confirm_and_exec(client, args.address)
        elif args.command == "dump":
            image = client.dump_flash(
                on_bank=lambda bank: print(f"Banco {bank}: verificado", flush=True)
            )
            with args.output.open("xb") as output:
                output.write(image)
            print(f"OK: {len(image)} bytes guardados en {args.output}")
        else:
            client.load_and_verify(args.address, data)
            print(f"OK: {len(data)} bytes escritos y verificados en RAM.")
            if args.command == "load" and args.execute:
                _confirm_and_exec(client, args.address)


def main() -> int:
    args = _parser().parse_args()
    try:
        _run(args)
    except (OSError, ValueError, RuntimeError, serial.SerialException) as exc:
        print(f"sxb: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0
