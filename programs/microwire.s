; Microwire memory 93C66 in words of 16 bits, 1 MHz. p0 to the memory, p1 clock, p2 from it, p3 select, high when active.
; Host words: 1 << 10 | operation << 8 | address, with bit 12 set if 16 bits follow in the next word and bit 13 if the
; memory answers with 16 bits. Every word is answered: with the data, or with 0 when the memory has finished writing.
.clock 60MHz
.equ CS 8
.thread 0
        cfg  period, 1us
        cfg  data, 0
        cfg  clock, 8 | 1
        cfg  timed, 2 << 4 | 8 | 2
        liw  r6, 20ms
        sync 32clk
        pin  15, 0
next:   pop  r0
        and  r2, r0, 0x1000
        beq  r2, 0, go
        pop  r3
go:     sync 64clk
        pin  CS, CS
        adv  500ns
        sendm r0, 11
        and  r1, r0, 0x2000
        bne  r1, 0, read
        beq  r2, 0, done
        sendm r3, 16
        adv  500ns
        pin  CS, 0
        adv  1us
        pin  CS, CS                       ; selected again it holds the line low until it has finished
        edge r1, rise, r6, done
done:   li   r1, 0
        beq  r0, r0, over
read:   li   r1, 0
        cfg  clock, 8 | 1 | 32            ; the memory changes its output at the rising edge: look at the falling one
        sync 32clk
        bothm r1, 16
        get  r1
        cfg  clock, 8 | 1
over:   push r1
        sync 32clk
        adv  500ns
        pin  CS | 1, 0
        adv  1us
        beq  r0, r0, next
