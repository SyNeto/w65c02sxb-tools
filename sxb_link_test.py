#!/usr/bin/env python3
"""Mide la estabilidad del enlace con WDCMON 2.x (tamano de 3 bytes).

Abre el puerto UNA vez, pide RESET con el puerto ya abierto y repite
info + lectura de ROM. No escribe RAM ni flash y no ejecuta codigo.

Uso: python3 sxb_link_test.py /dev/sxb [ciclos]
"""
import sys

import serial

from sxb2 import reset_and_drain

ADDR = 0xF800
SIZE = 32


def command(ser, cmd, payload, reply_len):
    """Devuelve (etapa_fallida, datos); etapa_fallida es None si todo salio bien."""
    ser.write(b"\x55\xaa")
    ack = ser.read(1)
    if ack != b"\xcc":
        return "saludo", ack
    ser.write(bytes([cmd]) + payload)
    data = ser.read(reply_len)
    if len(data) != reply_len:
        return "datos", data
    return None, data


def main():
    dev = sys.argv[1] if len(sys.argv) > 1 else "/dev/sxb"
    cycles = int(sys.argv[2]) if len(sys.argv) > 2 else 50
    read_args = bytes([ADDR & 0xFF, ADDR >> 8, 0, SIZE & 0xFF, SIZE >> 8, 0])

    with serial.Serial(
        dev,
        57600,
        timeout=4,
        write_timeout=2,
        exclusive=True,
    ) as ser:
        reset_and_drain(ser)

        reference = None
        for i in range(1, cycles + 1):
            for name, cmd, payload, size in (
                ("info", 0x0C, b"", 12),
                ("read", 0x03, read_args, SIZE),
            ):
                failed, data = command(ser, cmd, payload, size)
                if failed:
                    print(
                        f"FALLO en ciclo {i}, {name}, etapa {failed}; "
                        f"recibido: {data.hex(' ') or '(nada)'}"
                    )
                    return 1
                if name == "read":
                    if reference is None:
                        reference = data
                        print("ROM:", data.hex(" "))
                    elif data != reference:
                        print(f"FALLO en ciclo {i}: la ROM se leyo distinta")
                        print("    ", data.hex(" "))
                        return 1
        print(f"OK: {cycles} ciclos sin errores")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
