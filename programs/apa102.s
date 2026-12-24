; APA102 LED strip at 15 MHz: p0 data, p1 clock. The LEDs read on the rising edge, highest bit first.
; Host words: the number of LEDs, then a word for each: brightness in 28:24 (0 to 31), blue in 23:16, green 15:8, red 7:0.
; The chip adds the start frame, the three ones before each brightness, and the end frame. It is made of ones, at least 32 and
; at least half as many as there are LEDs, because every LED passes the data on half a clock late.
; The clock may rest between two words, so the host can take its time. A word of -1 comes back when everything is out.
.clock 60MHz
.equ RATE 15000000
.equ DATA 0
.equ CLK 1
.thread 0
        cfg  period, baud(RATE)
        cfg  data, DATA
        cfg  clock, 8 | CLK
        liw  r5, 0xe0000000
        li   r6, -1
        sync 32clk
        pin  1 << DATA | 1 << CLK, 0
next:   pop  r1
        add  r2, r1, 0
        li   r0, 0
        sync 32clk
        sendm r0, 32
led:    beq  r2, 0, last
        pop  r0
        or   r0, r0, r5
        sync 32clk
        sendm r0, 32
        sub  r2, r2, 1
        beq  r0, r0, led
last:   sync 32clk
        sendm r6, 32
        sub  r1, r1, 64          ; 32 ones serve 64 LEDs
        bge  r1, 1, last
        adv  100ns
        wait 0
        push r6
        beq  r0, r0, next
