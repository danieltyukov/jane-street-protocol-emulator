; C2, the debug and programming port of Silicon Labs' 8051 chips: the programmer's side, 2 MHz. p0 C2D (pad mode 3, direction
; on p1), p2 C2CK, which is also the chip's reset.
; Host words are the bits as they go over the wire, first one lowest:
;   3 | address << 2     write the address register, which selects a data register
;   2                    read it: one word comes back
;   0 | (n - 1) << 2     read n bytes of data: 1 comes back when the chip was ready, and then the data. 0 if it never was
;   1 | (n - 1) << 2     write n bytes of data, which are the next word: 1 comes back, or 0
;   0x80000000           reset the chip
; The chip takes a bit when the clock rises, and puts out its own at the same moment. So the clock is low first while bits go
; to the chip, and high first while they come from it: they are looked at when it falls again.
.clock 60MHz
.equ BIT 500ns
.equ DIO 1
.equ DRIVE 2
.equ CK 4
.equ ENDLESS 1000                ; this many bits of waiting are too many
.thread 0
        cfg  period, BIT
        cfg  data, 0
        cfg  timed, 0 << 4 | 7
        li   r6, -1
        sync 32clk
        pin  DIO | DRIVE | CK, DIO | CK
next:   pop  r0
        and  r1, r0, 3
        bne  r1, 1, start
        pop  r5
start:  sync 64clk
        blt  r0, 0, reset
        jal  r7, strobe          ; START
        cfg  clock, 32 | 16 | 8 | 2
        sync 48clk
        pin  DRIVE, DRIVE
        shr  r4, r0, 2
        and  r4, r4, 3
        beq  r1, 3, select
        beq  r1, 2, status
        send r0, 4
        beq  r1, 0, turn
        add  r3, r4, 0
out:    send r5, 8
        shr  r5, r5, 8
        sub  r3, r3, 1
        bge  r3, 0, out
turn:   jal  r7, release
        li   r3, ENDLESS
hold:   sync 32clk
        both r6, 1               ; zeros until the chip is ready, then a one. The strobe after that one ends a write
        get  r2
        bne  r2, 0, ready
        sub  r3, r3, 1
        bne  r3, 0, hold
ready:  push r2
        beq  r2, 0, next
        bne  r1, 0, next
read:   li   r5, 0
        li   r3, 0
bytes:  sync 32clk
        both r6, 8               ; the last strobe is STOP
        get  r2
        shl  r2, r2, r3
        or   r5, r5, r2
        add  r3, r3, 8
        sub  r4, r4, 1
        bge  r4, 0, bytes
        push r5
        beq  r0, r0, next
select: send r0, 10
        jal  r7, release         ; STOP
        beq  r0, r0, next
status: send r0, 2
        jal  r7, release
        li   r4, 0
        beq  r0, r0, read
reset:  pin  CK, 0
        adv  25us                ; at least 20 us
        pin  CK, CK
        adv  2.5us               ; at least 2 us
        beq  r0, r0, next

release: pin DRIVE, 0
        adv  BIT / 2
        cfg  clock, 16 | 8 | 2
        sync 32clk
strobe: pin  CK, 0
        adv  BIT / 2
        pin  CK, CK
        adv  BIT / 2
        jr   r7
