; Greets over USB and echoes what you type; q returns to the monitor.
.setcpu "65C02"

WRITE_BYTE = $F803              ; sends A
READ_BYTE  = $F806              ; waits for a byte and returns it in A
ESC        = $1B                ; starts an ANSI code: [1;32m green, [0m normal
EOT        = $04                ; tells the terminal that the program ended

.segment "CODE"

start:
        ldx #0
print:
        lda message,x
        beq echo
        jsr WRITE_BYTE
        inx
        bra print

echo:
        jsr READ_BYTE
        cmp #'q'
        beq done
        cmp #$0D
        bne send
        jsr WRITE_BYTE          ; Enter: CR, then LF
        lda #$0A
send:
        jsr WRITE_BYTE
        bra echo

done:
        lda #EOT
        jsr WRITE_BYTE
        rts                     ; the stack is untouched: back to the monitor

.segment "RODATA"

message:
        .byte "Hello from the ", ESC, "[1;32m65C02", ESC, "[0m!", $0D, $0A
        .byte "Type something; q to quit.", $0D, $0A, 0
