; MDIO (clause 22) management of an Ethernet PHY, 2 MHz. p0 MDIO (pad mode 3, direction on p1), p2 MDC.
; Host word: the 32 bits after the preamble. Reads (operation 10) return the 16 data bits, writes return nothing.
.clock 60MHz
.thread 0
        cfg  period, 500ns
        cfg  data, 0
        cfg  clock, 8 | 2
        cfg  timed, 0 << 4 | 7
        li   r6, -1
        sync 32clk
        pin  7, 3
next:   pop  r0
        sync 64clk
        pin  2, 2
        send r6, 32
        shr  r1, r0, 28
        and  r1, r1, 3
        beq  r1, 2, read
        sendm r0, 32
        pin  2, 0
        beq  r0, r0, next
read:   shr  r1, r0, 18
        sendm r1, 14
        pin  2, 0                ; the PHY drives from the second turnaround bit on
        bothm r6, 18
        get  r1
        and  r1, r1, 0xffff
        push r1
        beq  r0, r0, next
