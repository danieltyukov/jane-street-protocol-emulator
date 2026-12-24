; Data over a 433 MHz transmitter that is only switched on and off: p0 to the transmitter. Manchester code, 1 kbit/s.
; Host words: 32 bits, the most significant first. Each word follows sixteen 1s for the receiver to settle on.
.clock 60MHz
.thread 0
        liw  r1, 1ms
        cfg  period, r1
        cfg  data, 0
        cfg  code, 2
        li   r1, 0
        sync 32clk
        pin  1, 0
next:   pop  r0
        xor  r0, r0, -1                   ; a 1 is on and then off
        sync 64clk
        send r1, 16
        sendm r0, 32
        pin  1, 0
        adv  8ms
        adv  8ms
        beq  r0, r0, next
