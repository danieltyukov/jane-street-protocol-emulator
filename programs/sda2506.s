; SDA2506, the 128 byte memory of old television sets. p0 clock, p1 data (open drain), p2 chip enable. 25 kHz.
; Host words: data in 7:0, address in 14:8, bit 15 to write, bit 16 (with 15) to erase, which has to come first.
; It answers with the byte read, or with 0 when a write or an erase is done.
.clock 60MHz
.equ TENTH 4us
.thread 0
        li   r1, 10 * TENTH
        cfg  period, r1
        cfg  data, 1
        cfg  clock, 8 | 0
        cfg  timed, 4
        sync 32clk
        pin  7, 6
next:   pop  r0
        sync 64clk
        and  r1, r0, 0x8000
        beq  r1, 0, read
        send r0, 16
        shr  r1, r0, 15                   ; the data line says what the falling enable means
        pin  2, r1
        adv  5 * TENTH
        pin  4, 0
        li   r2, 5
cell:   adv  2ms                          ; the memory cell needs 10 ms
        sub  r2, r2, 1
        bne  r2, 0, cell
        pin  6, 6
        adv  5 * TENTH
        wait 0
        li   r1, 0
        push r1
        beq  r0, r0, next
read:   shr  r1, r0, 8
        and  r1, r1, 0x7f
        send r1, 8
        pin  2, 2
        adv  5 * TENTH
        pin  4, 0
        li   r2, 8
        li   r3, 0
bit:    adv  2 * TENTH                    ; it puts out a bit after each falling clock edge, the lowest first
        pin  1, 1
        adv  4 * TENTH
        pin  1, 0
        adv  8 * TENTH
        in   r1
        shr  r3, r3, 1
        and  r1, r1, 2
        shl  r1, r1, 6
        or   r3, r3, r1
        sub  r2, r2, 1
        bne  r2, 0, bit
        push r3
        sync 32clk
        pin  4, 4
        adv  5 * TENTH
        beq  r0, r0, next
