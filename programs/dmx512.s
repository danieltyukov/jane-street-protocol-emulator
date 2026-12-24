; DMX512 stage lighting on p0. Host words: bits 7:0 a slot, bit 8 starts a new frame with this slot as start code.
.clock 60MHz
.thread 0
        cfg  period, baud(250000)
        cfg  data, 0
next:   pop  r0
        sync 32clk
        and  r1, r0, 0x100
        beq  r1, 0, slot
        pin  1, 0                ; break, then mark
        adv  100us
        pin  1, 1
        adv  12us
slot:   and  r0, r0, 255
        shl  r0, r0, 1
        or   r0, r0, 0x600
        send r0, 11
        beq  r0, r0, next
