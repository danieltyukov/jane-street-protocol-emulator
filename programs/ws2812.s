; WS2812 light strip on p0. One host word per light: green 23:16, red 15:8, blue 7:0.
.clock 60MHz
.equ PIN 0
.thread 0
        cfg  period, 1.25us
        cfg  high0, 0.35us
        cfg  high1, 0.7us
        cfg  code, 3             ; pulse width: every bit is one high pulse
        cfg  data, PIN
        sync 32clk
        pin  1 << PIN, 0
        adv  300us               ; the reset pause
next:   pop  r0
        sync 32clk
        sendm r0, 24
        beq  r0, r0, next
