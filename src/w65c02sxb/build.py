"""Turn a program file into the bytes to load at PROGRAM_ADDRESS."""

import shutil
import subprocess
import tempfile
from pathlib import Path

PROGRAM_ADDRESS = 0x2000  # must match sxb.cfg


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


def read_program(path: Path) -> bytes:
    return assemble(path) if path.suffix == ".s" else path.read_bytes()
