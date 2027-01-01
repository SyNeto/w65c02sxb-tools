; Blinks the four XCS LEDs at different rates; press RESET (S2) to stop it.
.setcpu "65C02"

XCS0  = $7F00
XCS1  = $7F20
XCS2  = $7F40
XCS3  = $7F60
FRAME = $40
DELAY = $41

.segment "CODE"

start:
        sei
        cld
        ldx #$FF
        txs
        stz FRAME

loop:
        jsr pulse0                  ; XCS0: every pass (fastest)

        lda FRAME
        and #$01
        bne skip1
        jsr pulse1                  ; XCS1: every 2 passes
skip1:
        lda FRAME
        and #$03
        bne skip2
        jsr pulse2                  ; XCS2: every 4 passes
skip2:
        lda FRAME
        and #$07
        bne skip3
        jsr pulse3                  ; XCS3: every 8 passes (slowest)
skip3:
        jsr delay_frame
        inc FRAME
        bra loop

; Each pulse is a visible burst of chip-select accesses.
pulse0:
        ldy #$20
pulse0_outer:
        ldx #$00
pulse0_inner:
        bit XCS0
        dex
        bne pulse0_inner
        dey
        bne pulse0_outer
        rts

pulse1:
        ldy #$20
pulse1_outer:
        ldx #$00
pulse1_inner:
        bit XCS1
        dex
        bne pulse1_inner
        dey
        bne pulse1_outer
        rts

pulse2:
        ldy #$20
pulse2_outer:
        ldx #$00
pulse2_inner:
        bit XCS2
        dex
        bne pulse2_inner
        dey
        bne pulse2_outer
        rts

pulse3:
        ldy #$20
pulse3_outer:
        ldx #$00
pulse3_inner:
        bit XCS3
        dex
        bne pulse3_inner
        dey
        bne pulse3_outer
        rts

; About 200 ms, so that the different rates can be told apart.
delay_frame:
        lda #$05
        sta DELAY
delay_outer:
        ldy #$00
delay_middle:
        ldx #$00
delay_inner:
        dex
        bne delay_inner
        dey
        bne delay_middle
        dec DELAY
        bne delay_outer
        rts
