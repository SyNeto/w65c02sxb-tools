#!/usr/bin/env python3
"""Probe SXB memory-read length protocol; does not write memory or flash."""
import sys
import time

import serial

CMD_READ = 0x03
CMD_BOARD_INFO = 0x0C
ADDR = 0xF800
SIZE = 32


def show(label, data):
    print(f"{label} ({len(data)} bytes): {data.hex(' ') or '(nada)'}", flush=True)


def handshake(ser, cmd):
    ser.reset_input_buffer()
    ser.write(b"\x55\xaa")
    resp = ser.read(1)
    if resp != b"\xcc":
        show("Saludo fallido, respuesta", resp)
        sys.exit("Presiona RESET, espera a que terminen los LEDs y repite.")
    ser.write(bytes([cmd]))


def main():
    dev = sys.argv[1] if len(sys.argv) > 1 else "/dev/sxb"
    with serial.Serial(dev, 57600, timeout=2, write_timeout=2) as ser:
        handshake(ser, CMD_READ)
        ser.write(bytes([ADDR & 0xFF, ADDR >> 8, 0, SIZE & 0xFF, SIZE >> 8]))
        data = ser.read(SIZE)
        if data:
            show("Respondio con tamano de 2 bytes", data)
            if len(data) == SIZE:
                print("RESULTADO: protocolo viejo; kalj/sxb deberia servir.")
            else:
                print("RESULTADO: lectura incompleta; posible problema del enlace.")
            return

        print("Sin respuesta con 2 bytes de tamano; mando un tercer byte en 0.", flush=True)
        ser.write(b"\x00")
        data = ser.read(SIZE)
        show("Respuesta con tamano de 3 bytes", data)
        if len(data) != SIZE:
            print("RESULTADO: no es (solo) el tamano. Presiona RESET.")
            return
        print("RESULTADO: protocolo nuevo; el tamano lleva 3 bytes.")

        time.sleep(0.2)
        handshake(ser, CMD_BOARD_INFO)
        show("Board info", ser.read(12))


if __name__ == "__main__":
    main()
