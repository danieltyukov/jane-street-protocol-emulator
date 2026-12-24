; AUD, the debug trace of Hitachi's SH processors: every branch address, 1 MHz. p0 clock, p1 sync (active low), p2 to p5 data.
; Host words: addresses. Only the low digits that differ from the address before go out: 1, 2, 4 or 8 of them.
.clock 60MHz
.equ HALF 500ns
.thread 0
        li   r5, 0
        sync 32clk
        pin  63, 2
next:   pop  r0
        xor  r1, r0, r5
        add  r5, r0, 0
        li   r2, 1
        li   r3, 8
        bltu r1, 16, go
        li   r2, 2
        li   r3, 9
        shr  r1, r1, 8
        beq  r1, 0, go
        li   r2, 4
        li   r3, 10
        shr  r1, r1, 8
        beq  r1, 0, go
        li   r2, 8
        li   r3, 11
go:     sync 64clk
        shl  r1, r3, 2                    ; how many follow, with sync still high
        or   r1, r1, 2
        jal  r7, clock
digit:  and  r1, r0, 15
        shl  r1, r1, 2
        jal  r7, clock
        shr  r0, r0, 4
        sub  r2, r2, 1
        bne  r2, 0, digit
        li   r1, 2 | 3 << 2               ; idle
        jal  r7, clock
        beq  r0, r0, next
clock:  pin  63, r1
        adv  HALF
        pin  1, 1
        adv  HALF
        jr   r7
