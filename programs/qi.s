; Qi wireless charging, messages of the receiver, 2 kbit/s on p0. Host words: bits 7:0 a byte of the message, bit 8 on
; the first one, bit 9 on the last one. The program adds start, parity and stop bits and the checksum.
.clock 60MHz
.thread 0
        cfg  period, 250us       ; half cells
        cfg  data, 0
        cfg  code, 1             ; a 0 changes the level: "01" is a data 0, "00" a data 1
        li   r5, 0
next:   pop  r0
        and  r1, r0, 0x100
        beq  r1, 0, byte
        li   r5, 0               ; checksum
        li   r1, 0
        sync 64clk
        send r1, 30              ; fifteen ones
byte:   and  r2, r0, 0xff
        xor  r5, r5, r2
        jal  r7, char
        and  r1, r0, 0x200
        beq  r1, 0, next
        add  r2, r5, 0
        jal  r7, char
        li   r1, 2               ; ends the last bit
        send r1, 1
        li   r1, 3               ; silence between messages
pause:  adv  8ms
        wait 0
        sub  r1, r1, 1
        bne  r1, 0, pause
        beq  r0, r0, next
char:   shr  r3, r2, 4           ; odd parity
        xor  r3, r3, r2
        shr  r4, r3, 2
        xor  r3, r3, r4
        shr  r4, r3, 1
        xor  r3, r3, r4
        xor  r3, r3, 1
        and  r3, r3, 1
        shl  r3, r3, 9
        shl  r2, r2, 1
        or   r2, r2, r3
        or   r2, r2, 0x400
        li   r4, 11
bit:    xor  r3, r2, 1
        and  r3, r3, 1
        shl  r3, r3, 1
        send r3, 2
        shr  r2, r2, 1
        sub  r4, r4, 1
        bne  r4, 0, bit
        jr   r7
