; Saluda por USB y repite lo que teclees; con q regresa al monitor.
.setcpu "65C02"

WRITE_BYTE = $F803              ; envía A
READ_BYTE  = $F806              ; espera un byte y lo deja en A
ESC        = $1B                ; inicia un código ANSI: [1;32m verde, [0m normal
EOT        = $04                ; avisa a la terminal que el programa terminó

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
        lda #EOT
        jsr WRITE_BYTE
        rts                     ; la pila está intacta: vuelve al monitor

.segment "RODATA"

message:
        .byte "Hola desde el ", ESC, "[1;32m65C02", ESC, "[0m!", $0D, $0A
        .byte "Teclea algo; q para terminar.", $0D, $0A, 0
