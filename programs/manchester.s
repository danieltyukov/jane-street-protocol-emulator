; Manchester code as in IEEE 802.3, 10 Mbit/s: a 1 is low, then high; a 0 is high, then low. Thread 0 sends on p0, thread 1
; receives on p2, and neither waits for the other.
; The line rests low. A word of 32 bits goes out as four zeros, by which the receiver finds the bits, and then the word, lowest
; bit first. Between two words the line rests for at least 1 us.
; Host words to thread 0 are sent, and each word received comes back from thread 1. The receiver follows the edges, so the
; sender may be 2 % off.
.clock 60MHz
.equ RATE 10000000
.equ BIT baud(RATE)
.equ TX 0
.equ RX 2
.equ LISTEN RX << 4 | RX         ; sample the pin at its exact time
.thread 0
        cfg  period, BIT
        cfg  data, TX
        cfg  code, 2
        li   r1, 0
        sync 32clk
        pin  1 << TX, 0
        adv  1us
next:   pop  r0
        sync 32clk
        send r1, 4
        send r0, 32
        pin  1 << TX, 0
        adv  1us
        beq  r0, r0, next

.thread 1
        cfg  period, BIT
        cfg  code, 2
        cfg  follow, 2           ; every edge takes away half of the error
        liw  r7, 100ms
        li   r6, 3 * BIT
word:   cfg  timed, LISTEN | 8
        sync 0
busy:   edge r1, either, r6, idle        ; whatever is on its way without a pause before it is not for us
        beq  r0, r0, busy
idle:   edge r1, rise, r7, still ; the first zero begins
        cfg  timed, LISTEN       ; more edges now than a program can look at: only the sampler sees them
        adv  4 * BIT
        recv 32
        get  r0
        push r0
        beq  r0, r0, word
still:  adv  r7
        beq  r0, r0, idle
