#!/usr/bin/env python3
"""Mide la estabilidad del enlace: repite info + lectura de ROM. No escribe nada.

Uso: python3 hardware/link_test.py [puerto] [ciclos]
"""
import sys

from w65c02sxb import SXBClient, open_port

device = sys.argv[1] if len(sys.argv) > 1 else "/dev/sxb"
cycles = int(sys.argv[2]) if len(sys.argv) > 2 else 50

with open_port(device) as port:
    client = SXBClient(port)
    expected = client.connect(on_wait=lambda: print("Presiona RESET (S2)..."))
    reference = client.read_memory(0xF800, 32)
    print("ROM:", reference.hex(" "))
    for cycle in range(1, cycles + 1):
        if client.board_info() != expected or client.read_memory(0xF800, 32) != reference:
            sys.exit(f"FALLO en ciclo {cycle}: respuesta distinta")
print(f"OK: {cycles} ciclos sin errores")
