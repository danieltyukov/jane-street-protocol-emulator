; TM1637, a chip that drives a six-digit LED display and scans 16 keys, at 100 kHz. p0 CLK, p1 DIO, both open drain.
; Host words: bits 7:0 a byte (0xff to read the keys), bit 8 start first, bit 9 stop afterwards.
; Every byte returns nine bits: 7:0 the byte on the wire, 8 is 0 if the chip acknowledged it.
; To show six digits: 0x340, then 0x1c0, five digits and the last one with bit 9 set, then 0x38f. To ask for a key: 0x142, 0x2ff.
.clock 60MHz
.equ CLK 1
.equ DIO 2
.thread 0
        sync 64clk
        pin  CLK | DIO, CLK | DIO
        adv  5us
next:   pop  r0
        sync 64clk
        and  r1, r0, 0x100
        beq  r1, 0, data
        pin  DIO, 0              ; start: DIO falls while CLK is high
        adv  5us
        pin  CLK, 0
        adv  1us
data:   or   r2, r0, 0x100       ; the ninth bit leaves the wire to the acknowledge
        shl  r2, r2, 1           ; the lowest bit first, at the place of DIO
        li   r3, 9
        li   r4, 0
bit:    pin  DIO, r2
        shr  r2, r2, 1
        adv  4us
        pin  CLK, CLK
        adv  4us
        in   r1
        and  r1, r1, DIO
        shl  r1, r1, 7
        shr  r4, r4, 1
        or   r4, r4, r1
        adv  1us
        pin  CLK, 0
        adv  1us
        sub  r3, r3, 1
        bne  r3, 0, bit
        push r4
        and  r1, r0, 0x200
        beq  r1, 0, next
        sync 64clk
        pin  DIO, 0              ; stop: DIO rises while CLK is high
        adv  5us
        pin  CLK, CLK
        adv  5us
        pin  DIO, DIO
        adv  5us
        beq  r0, r0, next
