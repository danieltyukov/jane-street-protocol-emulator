; SPI controller, most significant bit first. The chip select is low while active.
; Host words: bits 7:0 data, bit 8 last byte of the transfer. Each byte sent returns the byte received.
.clock 60MHz
.equ MODE 0                      ; 0 to 3
.equ RATE 4000000
.equ MOSI 0                      ; pin numbers
.equ SCK 1
.equ MISO 2
.equ CS 3
.thread 0
        cfg  period, baud(RATE)
        cfg  data, MOSI
        cfg  clock, 8 | SCK | (MODE >> 1) << 4 | (MODE & 1) << 5
        cfg  timed, MISO << 4
        sync 32clk
        pin  1 << CS | 1 << SCK | 1 << MOSI, 1 << CS | (MODE >> 1) << SCK
start:  pop  r0
        sync 32clk
        pin  1 << CS, 0
        adv  100ns
byte:   and  r2, r0, 0x100
        bothm r0, 8
        bne  r2, 0, stop
        get  r1
        push r1
        pop  r0
        sync 32clk
        beq  r0, r0, byte
stop:   adv  100ns               ; queue the end before waiting for the last samples
        pin  1 << CS, 1 << CS
        adv  200ns
        get  r1
        push r1
        wait 0
        beq  r0, r0, start
