; Saluda por USB y repite lo que teclees; con q regresa al monitor.
.setcpu "65C02"

WRITE_BYTE = $F803              ; envía A
READ_BYTE  = $F806              ; espera un byte y lo deja en A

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
        jsr WRITE_BYTE          ; Enter: CR y luego LF
        lda #$0A
send:
        jsr WRITE_BYTE
        bra echo

done:
        rts                     ; la pila está intacta: vuelve al monitor

.segment "RODATA"

message:
        .byte "Hola desde el 65C02!", $0D, $0A
        .byte "Teclea algo; q para terminar.", $0D, $0A, 0
