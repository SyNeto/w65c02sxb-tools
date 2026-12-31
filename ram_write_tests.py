#!/usr/bin/env python3
"""Ordered, read-back RAM write tests for the SXB2 3-byte-size protocol.

Read-only except for the explicitly bounded SRAM test area starting at $2000.
Stops at the first mismatch or serial timeout; never executes code.
"""
import sys

import serial

from sxb2 import SXBClient, reset_and_drain, validate_write_range


ADDRESS = 0x2000
SIZES = (1, 255, 256, 257, 4096)


def fail(message):
    print(f"FALLO: {message}", flush=True)
    raise SystemExit(1)


def main():
    device = sys.argv[1] if len(sys.argv) > 1 else "/dev/sxb"
    with serial.Serial(
        device,
        57600,
        bytesize=8,
        parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,
        timeout=4,
        write_timeout=2,
        exclusive=True,
    ) as port:
        reset_and_drain(port)

        client = SXBClient(port)
        info = client.board_info()
        if info.model != "SXB2" or info.monitor_revision != 200:
            fail(
                f"placa/monitor inesperado: "
                f"{info.model}/{info.monitor_revision}"
            )
        print(
            f"Placa {info.model}, hardware {info.hardware_revision}, "
            f"monitor {info.monitor_revision}"
        )

        original = client.read_memory(ADDRESS, 16)
        print(f"Paso 1: lectura inicial $2000: {original.hex(' ')}")
        pattern16 = bytes.fromhex("a5 5a 3c c3 96 69 f0 0f 12 34 56 78 9a bc de f1")
        validate_write_range(ADDRESS, len(pattern16))
        client.write_memory(ADDRESS, pattern16)
        actual16 = client.read_memory(ADDRESS, len(pattern16))
        if actual16 != pattern16:
            fail("paso 1: patrón de 16 bytes no coincide")
        print("OK paso 1: 16 bytes escritos y verificados")

        for size in SIZES:
            validate_write_range(ADDRESS, size)
            before = client.read_memory(ADDRESS - 1, size + 2)
            pattern = bytes((index * 37 + size) & 0xFF for index in range(size))
            client.write_memory(ADDRESS, pattern)
            actual = client.read_memory(ADDRESS, size)
            if actual != pattern:
                fail(f"paso 2, tamaño {size}: datos no coinciden")

            after = client.read_memory(ADDRESS - 1, size + 2)
            if after[0] != before[0] or after[-1] != before[-1]:
                fail(f"paso 2, tamaño {size}: cambió un byte vecino")
            print(f"OK paso 2, tamaño {size}: contenido y vecinos verificados")

        print("OK: todas las pruebas de escritura RAM pasaron; no se ejecutó código.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
