"""Interactive terminal for programs that talk over the board's USB port."""

import os
import select
import sys
import termios
from contextlib import contextmanager

EXIT_KEY = b"\x1d"  # Ctrl+]; Ctrl+C goes to the program
PROGRAM_END = b"\x04"  # EOT: the program says that it has finished


@contextmanager
def _raw_keys(fd: int):
    if not os.isatty(fd):
        yield
        return
    saved = termios.tcgetattr(fd)
    mode = termios.tcgetattr(fd)
    # Enter stays as CR; output processing stays on so LF starts a new line.
    mode[0] &= ~(termios.ICRNL | termios.IXON)
    mode[3] &= ~(termios.ICANON | termios.ECHO | termios.ISIG | termios.IEXTEN)
    termios.tcsetattr(fd, termios.TCSADRAIN, mode)
    try:
        yield
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)


def run_terminal(port, keyboard: int = 0, screen: int = 1) -> bool:
    """Relay keys and output. True if the program sent EOT, False on Ctrl+]."""
    watched = [port.fileno(), keyboard]
    with _raw_keys(keyboard):
        try:
            while True:
                ready = select.select(watched, [], [])[0]
                if port.fileno() in ready:
                    output, ended, _ = port.read(port.in_waiting or 1).partition(
                        PROGRAM_END
                    )
                    os.write(screen, output)
                    if ended:
                        return True
                if keyboard in ready:
                    keys = os.read(keyboard, 64)
                    if not keys:
                        watched.remove(keyboard)
                    typed, exit_key, _ = keys.partition(EXIT_KEY)
                    if typed:
                        port.write(typed)
                    if exit_key:
                        return False
        finally:
            # Keys that the program never read would block closing the port.
            port.reset_output_buffer()


def open_terminal(port) -> bool:
    print("--- Terminal: Ctrl+] para salir ---", file=sys.stderr, flush=True)
    ended = run_terminal(port)
    print("\n--- Fin de la terminal ---", file=sys.stderr, flush=True)
    return ended
