; SPI controller, most significant bit first. p0 MOSI, p1 SCK, p2 MISO, p3 chip select (low while active).
; Host words: bits 7:0 data, bit 8 last byte of the transfer. Each byte sent returns the byte received.
.clock 60MHz
.equ MODE 0                      ; 0 to 3
.equ RATE 4000000
.thread 0
        cfg  period, baud(RATE)
        cfg  data, 0
        cfg  clock, 8 | 1 | (MODE >> 1) << 4 | (MODE & 1) << 5
        cfg  timed, 2 << 4
        cfg  code, 0x10
        sync 32clk
        pin  0x0b, 0x08 | (MODE >> 1) << 1
start:  pop  r0
        sync 32clk
        pin  0x08, 0x00
        adv  100ns
byte:   both r0, 8
        and  r2, r0, 0x100
        bne  r2, 0, stop
        get  r1
        push r1
        pop  r0
        sync 32clk
        beq  r0, r0, byte
stop:   adv  100ns               ; queue the end before waiting for the last samples
        pin  0x08, 0x08
        adv  200ns
        get  r1
        push r1
        wait 0
        beq  r0, r0, start
