#!/usr/bin/env python3
"""Write and read back RAM from $2000 in several sizes. Runs no code.

Stops at the first failure. Usage: python3 hardware/ram_write_test.py [port]
"""
import sys

from w65c02sxb import SXBClient, open_port

ADDRESS = 0x2000

with open_port(sys.argv[1] if len(sys.argv) > 1 else "/dev/sxb") as port:
    client = SXBClient(port)
    client.connect(on_wait=lambda: print("Press RESET (S2)..."))
    for size in (1, 16, 255, 256, 257, 4096):
        before = client.read_memory(ADDRESS - 1, size + 2)
        pattern = bytes((index * 37 + size) & 0xFF for index in range(size))
        client.load_and_verify(ADDRESS, pattern)
        after = client.read_memory(ADDRESS - 1, size + 2)
        if after != before[:1] + pattern + before[-1:]:
            sys.exit(f"FAILED, size {size}: a neighboring byte changed")
        print(f"OK, size {size}: contents and neighbors verified")
