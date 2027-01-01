# w65c02sxb-tools

Linux tools for developing on the Western Design Center **W65C02SXB** board: read memory, then load, verify and run programs in RAM over USB, without WDCTools.

They talk to the factory monitor, **WDCMON 2.0** (the board identifies itself as `SXB2`, monitor `200`). They never write to flash.

## Compatibility

| Board / monitor | Status |
|---|---|
| W65C02SXB, hardware 300, monitor 200 (`SXB2`) | Tested on the board |
| W65C02SXB with WDCMON 2.0.4.3 or earlier | Not compatible: it uses 2-byte sizes. See [kalj/sxb](https://github.com/kalj/sxb) |
| W65C816SXB (`SXB6`) | Not supported. See `sxb6` in [gillham/sxb](https://github.com/gillham/sxb) |

## Installation

You need Python 3.10 or later:

```bash
pipx install git+https://github.com/SyNeto/w65c02sxb-tools
```

The udev rule creates `/dev/sxb` and keeps ModemManager from opening the port. From a clone of this repository:

```bash
sudo cp 60-sxb.rules /etc/udev/rules.d/
sudo udevadm control --reload
```

Then unplug the board and plug it back in. The tools also work without the rule if you name the port: `sxb -d /dev/ttyUSB0 ...`

## Quick start

Assembling requires [cc65](https://cc65.github.io/):

```bash
sxb run examples/greeting.s
```

This assembles the program, loads it at `$2000`, verifies it, runs it and opens a terminal. `greeting.s` prints a message and echoes what you type; `q` ends it and returns to the monitor. **Ctrl+]** closes the terminal without stopping the program.

If the monitor does not answer, the tool asks you to press **S2 (RESET)** and then continues by itself.

### Interactive shell

`sxb shell` uses Wozmon syntax, but the PC interprets the commands; the board only runs its own monitor.

```text
sxb> edit primes.s              open your editor (EDITOR), then assemble and load
sxb> r                          run from $2000 and show A, X, Y and P when it ends
sxb> 2000.200F                  show memory
sxb> 3000: A9 42 60             write bytes
sxb> 3000R                      run from $3000
sxb> d 3000                     disassemble
```

`help` lists every command. The registers are shown only if the program ends with `RTS`. Running a program from the shell uses `$7DE4–$7DFF`.

### When RESET is needed

It is not needed while the monitor is active. It is needed when the board is running a program that does not end.

After RESET or power-up, the monitor listens to USB for about 5 seconds. If nothing arrives and there is a program with the `WDC` signature at `$8000`, the monitor starts it and stops answering. LED D5 shows SRAM activity, not that the monitor is ready.

S1 (NMI) does not return to the monitor: it jumps to `$8007`, in flash.

## Commands

| Command | What it does |
|---|---|
| `sxb info` | Show the model, hardware revision and monitor revision |
| `sxb read ADDR SIZE` | Read memory |
| `sxb run PROGRAM` | Assemble if it is a `.s`, load at `$2000`, verify, run without asking and open the terminal |
| `sxb shell` | Interactive session: view, write, disassemble, edit and run |
| `sxb term` | Terminal for the program that is already running; it does not talk to the monitor |
| `sxb write ADDR FILE` | Write to RAM and verify |
| `sxb load ADDR FILE [--execute]` | Write, verify and, if you confirm, run |
| `sxb dump FILE` | Save the 4 flash banks (128 KB); runs a routine in RAM that only reads flash |
| `sxb exec ADDR` | Run code that is already in RAM |

Safeguards:

- Writes are limited to `$0040–$00FF` and `$0200–$7DFF`; programs can only start in the second range.
- Nothing runs if verification fails.
- Once connected, a timeout aborts the operation without retrying.

## As a library

```python
from w65c02sxb import SXBClient, open_port

program = bytes([0xA9, 0x42, 0x60])  # LDA #$42, RTS

with open_port("/dev/sxb") as port:
    sxb = SXBClient(port)
    sxb.connect(on_wait=lambda: print("Press RESET (S2)"))
    sxb.load_and_verify(0x2000, program, execute=True)
```

Always call `connect()` first. `load_and_verify` raises `IOError` if the data read back does not match, and in that case it runs nothing.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/python -m unittest discover -s tests   # no board needed
.venv/bin/python hardware/link_test.py           # with a board, read-only
.venv/bin/python hardware/ram_write_test.py      # with a board, writes RAM from $2000
```

## Writing a program

- `sxb run` uses [`sxb.cfg`](src/w65c02sxb/sxb.cfg), which places code at `$2000` and zero page from `$40`; the monitor uses the addresses below that.
- To return to the monitor without RESET, end with `RTS` and preserve the stack pointer.
- For USB I/O, call the monitor's routines: `$F803` sends the byte in A, and `$F806` waits for a byte and returns it in A. Enter arrives as `$0D`; to start a new line, send `$0D $0A`.
- Send `$04` before the final `RTS` so that the terminal closes by itself. `sxb shell` does this for you.
- RAM is lost when USB is unplugged.

## Protocol

Each command starts with `55 AA`; the monitor answers `CC` and waits for the command code. Addresses and sizes are 3 bytes, little-endian.

| Code | Function | Sent | Reply |
|---|---|---|---|
| `02` | Write memory | address, size, data | 1 byte: how many bytes failed verification (`00` = good) |
| `03` | Read memory | address, size | data |
| `06` | Execute | address | none |
| `0C` | Information | nothing | 12 bytes: model, hardware, monitor |

Two details that cause intermittent failures:

- **The status byte of `02` must be read.** Otherwise it shows up in place of the next `CC`.
- The [WDCMON 2.0 manual](https://www.westerndesigncenter.com/wdc/documentation/WDCMON_User_Manual_v20.pdf) gives a 2-byte size for `02`, but the monitor reads 3.

> **Danger:** `07`, `09` and `0D` erase or program the flash. `09` erases `$8000–$EFFF` without asking for confirmation. These tools do not implement them.

## References

- [gillham/sxb](https://github.com/gillham/sxb): 3-byte format on the W65C816SXB
- [95westus/STR8-N](https://github.com/95westus/STR8-N): a client that reads the status byte
- [3phemera1/sxb-eater](https://github.com/3phemera1/sxb-eater): notes on the SXB2 boot process
- [kalj/sxb](https://github.com/kalj/sxb): a client for the earlier monitor

## License

[MIT](LICENSE). Independent project, not affiliated with Western Design Center. It includes no WDC firmware.
