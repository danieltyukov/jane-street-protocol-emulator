; Low Pin Count bus of a PC board, host side, one-byte I/O cycles at 500 kHz. p0 to p3 LAD (open drain), p4 clock, p5 LFRAME#.
; Host words: address in bits 15:0, data in 23:16, bit 24 set to write. It answers with the byte read, 0 after a write, and
; 0x100 if nobody answered.
.clock 60MHz
.equ LAD 15
.equ LCLK 16
.equ LFRAME 32
.equ HALF 1us
.thread 0
        cfg  timed, 7
        sync 32clk
        pin  LAD | LCLK | LFRAME, LAD | LFRAME
next:   pop  r0
        sync 64clk
        pin  LFRAME, 0
        pin  LAD | LCLK, 0                ; start
        adv  HALF
        pin  LCLK, LCLK
        adv  100ns
        pin  LFRAME, LFRAME
        adv  HALF - 100ns
        shr  r1, r0, 23
        and  r1, r1, 2
        jal  r7, clock                    ; an I/O cycle, read or write
        li   r2, 16
addr:   sub  r2, r2, 4
        shr  r1, r0, r2
        jal  r7, clock
        bne  r2, 0, addr
        shr  r3, r0, 24
        and  r3, r3, 1
        beq  r3, 0, turn
        shr  r1, r0, 16
        jal  r7, clock
        shr  r1, r0, 20
        jal  r7, clock
turn:   li   r1, 15                       ; let go of the lines
        jal  r7, clock
        jal  r7, clock
        li   r2, 8
        li   r5, 0x100
ready:  jal  r7, clock
        and  r4, r4, LAD
        beq  r4, 0, yes
        sub  r2, r2, 1
        bne  r2, 0, ready
        beq  r0, r0, over
yes:    li   r5, 0
        bne  r3, 0, over
        jal  r7, clock
        and  r5, r4, LAD
        jal  r7, clock
        and  r4, r4, LAD
        shl  r4, r4, 4
        or   r5, r5, r4
over:   jal  r7, clock
        jal  r7, clock
        push r5
        beq  r0, r0, next
clock:  and  r1, r1, LAD
        pin  LAD | LCLK, r1               ; the low half brings the new nibble
        adv  HALF
        pin  LCLK, LCLK
        in   r4                           ; what was there at the rising edge
        adv  HALF
        jr   r7
