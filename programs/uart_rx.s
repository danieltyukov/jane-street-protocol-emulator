; UART receiver, 115200 8N1, on p0. Every character goes to the host; a bad stop bit sets bit 8.
.clock 60MHz
.equ BAUD 115200
.equ BIT baud(BAUD)
.equ RX 0                        ; pin number
.thread 0
        cfg  timed, RX << 4 | 8 | RX
        cfg  period, BIT
        liw  r7, 100ms
        sync 0
next:   edge r0, fall, r7, idle  ; T is now the start of the start bit, to a fraction of a clock
        li   r1, BIT
        adv  r1
        recv 9                   ; eight data bits and the stop bit
        gett r2                  ; look for the next start bit from the middle of the stop bit on
        li   r1, BIT / 2
        sub  r2, r2, r1
        sett r2
        get  r0
        xor  r0, r0, 0x100
        push r0
        beq  r0, r0, next
idle:   sync 0
        beq  r0, r0, next
