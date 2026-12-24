; UART transmitter, 115200 8N1, on p0. Sends the words it gets from the host, one character each.
.clock 60MHz
.equ BAUD 115200
.thread 0
        cfg  data, 0
        cfg  period, baud(BAUD)
        sync 32clk
        pin  0x01, 0x01          ; idle high
next:   pop  r0
        and  r0, r0, 0xff
        shl  r0, r0, 1           ; start bit 0 in front, stop bit 1 behind
        or   r0, r0, 0x200
        sync 32clk               ; start at once, or straight after the last stop bit
        send r0, 10
        beq  r0, r0, next
