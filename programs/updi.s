; UPDI, the programming and debug port of modern AVR chips: the programmer's side, on p0 (open drain). Characters have eight
; bits, even parity and two stop bits.
; Each host word is one instruction or part of one: bits 4:0 how many bytes to send, 12:8 how many to receive, bit 13: a SYNCH
; character goes first, bit 14: wake the port up before that, bit 15: begin with two BREAKs, which end any error. Then come
; the bytes to send, four in a word and the first one lowest. Every byte received comes back as a word, with bit 8 set if its
; parity or stop bit is wrong. 0x200 instead: the chip did not answer, and the rest is dropped.
.clock 60MHz
.equ BAUD 225000                 ; the most that a chip takes before its UPDI clock is raised from 4 MHz
.equ BIT baud(BAUD)
.equ BREAK 24.6ms                ; enough for any rate the chip may have measured before
.equ PATIENCE 160 * BIT          ; a chip leaves up to 128 idle bits before it answers
.thread 0
        cfg  data, 0
        cfg  period, BIT
        sync 32clk
        pin  1, 1
next:   pop  r0
        and  r1, r0, 31
        li   r2, 0
load:   shl  r3, r2, 2
        bge  r3, r1, loaded
        pop  r3
        st   r3, [r2]
        add  r2, r2, 1
        beq  r0, r0, load
loaded: cfg  timed, 0
        sync 64clk
        and  r3, r0, 0x8000
        beq  r3, 0, wake
        liw  r2, BREAK
        jal  r6, low
        jal  r6, low
wake:   and  r3, r0, 0x4000
        beq  r3, 0, synch
        pin  1, 0
        adv  500ns               ; 200 ns to 1 us
        pin  1, 1
        wait 0
        cfg  timed, 8
        li   r7, 250us
        edge r3, rise, r7, nobody        ; the chip now holds the wire until its clock is ready, 10 to 200 us
        adv  250us               ; 200 us to 14 ms
        cfg  timed, 0
synch:  and  r3, r0, 0x2000
        beq  r3, 0, bytes
        li   r4, 0x55
        jal  r6, byte
bytes:  li   r2, 0
more:   beq  r2, r1, listen
        shr  r3, r2, 2
        ld   r4, [r3]
        shl  r3, r2, 3
        shr  r4, r4, r3
        and  r4, r4, 0xff
        jal  r6, byte
        add  r2, r2, 1
        beq  r0, r0, more

listen: shr  r1, r0, 8
        and  r1, r1, 31
        beq  r1, 0, next
        wait 0
        cfg  timed, 8
hear:   liw  r7, PATIENCE
        edge r3, fall, r7, nobody
        adv  BIT
        recv 10                  ; up to the first stop bit
        get  r4
        jal  r5, parity
        shr  r7, r4, 9
        xor  r7, r7, 1
        or   r3, r3, r7
        and  r4, r4, 0xff
        shl  r3, r3, 8
        or   r4, r4, r3
        push r4
        sub  r1, r1, 1
        bne  r1, 0, hear
        adv  2 * BIT             ; the other stop bit, and one of rest before the direction changes
        beq  r0, r0, next
nobody: li   r4, 0x200
        push r4
        beq  r0, r0, next

low:    pin  1, 0
        adv  r2
        pin  1, 1
        adv  12 * BIT
        jr   r6
byte:   jal  r5, parity
        shl  r3, r3, 9
        shl  r4, r4, 1
        or   r4, r4, r3
        or   r4, r4, 0xc00
        sync 32clk
        send r4, 12
        jr   r6
parity: shr  r3, r4, 8           ; bits 8:0 of r4 added up, modulo 2
        and  r3, r3, 1
        xor  r3, r3, r4
        shr  r7, r4, 4
        xor  r3, r3, r7
        shr  r7, r3, 2
        xor  r3, r3, r7
        shr  r7, r3, 1
        xor  r3, r3, r7
        and  r3, r3, 1
        jr   r5
