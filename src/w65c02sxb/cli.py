"""Command line for the W65C02SXB: `sxb --help`."""

import argparse
import sys
from importlib.metadata import version
from pathlib import Path

import serial

from .build import PROGRAM_ADDRESS, read_program
from .client import SXBClient, open_port, validate_exec_address, validate_write_range
from .shell import Shell
from .terminal import open_terminal


def _number(text: str) -> int:
    return int(text.replace("$", "0x", 1), 0)


def _format_table(address: int, data: bytes) -> str:
    return "\n".join(
        f"{address + offset:06x}: {data[offset : offset + 16].hex(' ')}"
        for offset in range(0, len(data), 16)
    )


def _ask_for_reset() -> None:
    print("No answer from the monitor: press RESET (S2)...", file=sys.stderr, flush=True)


def _confirm_and_exec(client: SXBClient, address: int) -> None:
    if input(f"Type EXEC to run from ${address:04X}: ") != "EXEC":
        print("Cancelled; nothing was run.")
        return
    client.exec_memory(address)
    print("Exec command sent.")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sxb",
        description="Tools for the W65C02SXB. No command writes to flash.",
    )
    parser.add_argument("-d", "--device", default="/dev/sxb", help="serial port")
    parser.add_argument(
        "--version", action="version", version=version("w65c02sxb-tools")
    )
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("info", help="identify the board and its monitor")

    read = commands.add_parser("read", help="read memory")
    read.add_argument("address", type=_number)
    read.add_argument("size", type=_number)

    write = commands.add_parser("write", help="write a file to RAM and verify it")
    write.add_argument("address", type=_number)
    write.add_argument("binary", type=Path)

    run = commands.add_parser(
        "run", help="load a .s or .bin at $2000, run it and open the terminal"
    )
    run.add_argument("program", type=Path)

    commands.add_parser(
        "shell", help="interactive session: view, write, edit and run"
    )

    commands.add_parser(
        "term", help="terminal for the program that is already running"
    )

    load = commands.add_parser(
        "load", help="like write; with --execute, also run it after you confirm"
    )
    load.add_argument("address", type=_number)
    load.add_argument("binary", type=Path)
    load.add_argument("--execute", action="store_true")

    execute = commands.add_parser("exec", help="run code that is already in RAM")
    execute.add_argument("address", type=_number)

    dump = commands.add_parser(
        "dump", help="back up the 4 flash banks (runs a routine in RAM)"
    )
    dump.add_argument("output", type=Path)
    return parser


def _run(args: argparse.Namespace) -> None:
    if args.command in ("write", "load"):
        data = args.binary.read_bytes()
        validate_write_range(args.address, len(data))
    elif args.command == "run":
        data = read_program(args.program)
        validate_write_range(PROGRAM_ADDRESS, len(data))
    elif args.command == "exec":
        validate_exec_address(args.address)
    elif args.command == "dump" and args.output.exists():
        raise FileExistsError(f"{args.output} already exists")

    with open_port(args.device) as port:
        if args.command == "term":
            open_terminal(port)  # sends nothing on its own: the program is in control
            return
        client = SXBClient(port)
        info = client.connect(on_wait=_ask_for_reset)
        if args.command == "info":
            print(f"Model: {info.model}")
            print(f"Hardware revision: {info.hardware_revision}")
            print(f"Monitor revision: {info.monitor_revision}")
        elif args.command == "read":
            print(_format_table(args.address, client.read_memory(args.address, args.size)))
        elif args.command == "shell":
            Shell(client, _ask_for_reset).loop()
        elif args.command == "run":
            client.load_and_verify(PROGRAM_ADDRESS, data, execute=True)
            open_terminal(port)
        elif args.command == "exec":
            _confirm_and_exec(client, args.address)
        elif args.command == "dump":
            image = client.dump_flash(
                on_bank=lambda bank: print(f"Bank {bank}: verified", flush=True)
            )
            with args.output.open("xb") as output:
                output.write(image)
            print(f"OK: {len(image)} bytes saved to {args.output}")
        else:
            client.load_and_verify(args.address, data)
            print(f"OK: {len(data)} bytes written to RAM and verified.")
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
