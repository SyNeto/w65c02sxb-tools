; Blinks the XCS0 LED forever; press RESET (S2) to stop it.
.setcpu "65C02"

XCS0 = $7F00
MARK = $0300

.segment "CODE"

start:
        sei
        cld
        ldx #$FF
        txs
        lda #$42
        sta MARK

loop:
        lda #4
        sta $40
        ldx #0
        ldy #0
on:
        bit XCS0
        dex
        bne on
        dey
        bne on
        dec $40
        bne on
        inc MARK+1

        lda #4
        sta $40
        ldx #0
        ldy #0
off:
        bit MARK
        dex
        bne off
        dey
        bne off
        dec $40
        bne off
        bra loop
