"""65C02 disassembler."""

# One entry per opcode. Operands: # immediate, z zero page, a absolute,
# r relative, zr zero page + relative; x and y are index registers.
OPCODES = (
    "BRK, ORA (zx), NOP #, NOP, TSB z, ORA z, ASL z, RMB0 z, PHP, ORA #, "
    "ASL A, NOP, TSB a, ORA a, ASL a, BBR0 zr, BPL r, ORA (z)y, ORA (z), "
    "NOP, TRB z, ORA zx, ASL zx, RMB1 z, CLC, ORA ay, INC A, NOP, TRB a, "
    "ORA ax, ASL ax, BBR1 zr, JSR a, AND (zx), NOP #, NOP, BIT z, AND z, "
    "ROL z, RMB2 z, PLP, AND #, ROL A, NOP, BIT a, AND a, ROL a, BBR2 zr, "
    "BMI r, AND (z)y, AND (z), NOP, BIT zx, AND zx, ROL zx, RMB3 z, SEC, "
    "AND ay, DEC A, NOP, BIT ax, AND ax, ROL ax, BBR3 zr, RTI, EOR (zx), "
    "NOP #, NOP, NOP z, EOR z, LSR z, RMB4 z, PHA, EOR #, LSR A, NOP, JMP "
    "a, EOR a, LSR a, BBR4 zr, BVC r, EOR (z)y, EOR (z), NOP, NOP zx, EOR "
    "zx, LSR zx, RMB5 z, CLI, EOR ay, PHY, NOP, NOP a, EOR ax, LSR ax, BBR5 "
    "zr, RTS, ADC (zx), NOP #, NOP, STZ z, ADC z, ROR z, RMB6 z, PLA, ADC "
    "#, ROR A, NOP, JMP (a), ADC a, ROR a, BBR6 zr, BVS r, ADC (z)y, ADC "
    "(z), NOP, STZ zx, ADC zx, ROR zx, RMB7 z, SEI, ADC ay, PLY, NOP, JMP "
    "(ax), ADC ax, ROR ax, BBR7 zr, BRA r, STA (zx), NOP #, NOP, STY z, STA "
    "z, STX z, SMB0 z, DEY, BIT #, TXA, NOP, STY a, STA a, STX a, BBS0 zr, "
    "BCC r, STA (z)y, STA (z), NOP, STY zx, STA zx, STX zy, SMB1 z, TYA, "
    "STA ay, TXS, NOP, STZ a, STA ax, STZ ax, BBS1 zr, LDY #, LDA (zx), LDX "
    "#, NOP, LDY z, LDA z, LDX z, SMB2 z, TAY, LDA #, TAX, NOP, LDY a, LDA "
    "a, LDX a, BBS2 zr, BCS r, LDA (z)y, LDA (z), NOP, LDY zx, LDA zx, LDX "
    "zy, SMB3 z, CLV, LDA ay, TSX, NOP, LDY ax, LDA ax, LDX ay, BBS3 zr, "
    "CPY #, CMP (zx), NOP #, NOP, CPY z, CMP z, DEC z, SMB4 z, INY, CMP #, "
    "DEX, WAI, CPY a, CMP a, DEC a, BBS4 zr, BNE r, CMP (z)y, CMP (z), NOP, "
    "NOP zx, CMP zx, DEC zx, SMB5 z, CLD, CMP ay, PHX, STP, NOP a, CMP ax, "
    "DEC ax, BBS5 zr, CPX #, SBC (zx), NOP #, NOP, CPX z, SBC z, INC z, "
    "SMB6 z, INX, SBC #, NOP, NOP, CPX a, SBC a, INC a, BBS6 zr, BEQ r, SBC "
    "(z)y, SBC (z), NOP, NOP zx, SBC zx, INC zx, SMB7 z, SED, SBC ay, PLX, "
    "NOP, NOP a, SBC ax, INC ax, BBS7 zr "
).strip().split(", ")

FORMATS = {
    "": (1, ""),
    "A": (1, "A"),
    "#": (2, "#${0:02X}"),
    "z": (2, "${0:02X}"),
    "zx": (2, "${0:02X},X"),
    "zy": (2, "${0:02X},Y"),
    "(z)": (2, "(${0:02X})"),
    "(zx)": (2, "(${0:02X},X)"),
    "(z)y": (2, "(${0:02X}),Y"),
    "r": (2, "${1:04X}"),
    "a": (3, "${0:04X}"),
    "ax": (3, "${0:04X},X"),
    "ay": (3, "${0:04X},Y"),
    "(a)": (3, "(${0:04X})"),
    "(ax)": (3, "(${0:04X},X)"),
    "zr": (3, "${0:02X},${1:04X}"),
}


def disassemble(address: int, data: bytes):
    """Yield (address, bytes, text) for each complete instruction in data."""
    offset = 0
    while offset < len(data):
        name, _, mode = OPCODES[data[offset]].partition(" ")
        size, template = FORMATS[mode]
        code = data[offset : offset + size]
        if len(code) < size:
            return
        here = address + offset
        operand = code[1:2] if mode == "zr" else code[1:]
        value = int.from_bytes(operand, "little")
        target = here + size + int.from_bytes(code[-1:], "little", signed=True)
        text = f"{name} {template.format(value, target & 0xFFFF)}".rstrip()
        yield here, code, text
        offset += size
