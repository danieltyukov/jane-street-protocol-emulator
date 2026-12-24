; Differential Manchester code (biphase mark), 10 Mbit/s: the level changes at the start of every bit, and in the middle of a 1.
; Which level is which does not matter, so the two wires of a pair may be swapped. Thread 0 sends on p0, thread 1 receives on p2.
; A word of 32 bits goes out as four zeros, by which the receiver finds the bits, then the word, lowest bit first, and one more
; change that ends the last bit. Then the line rests at the level it has, for at least 2 us.
; Host words to thread 0 are sent, and each word received comes back from thread 1. The sender may be 2 % off.
;
; Seen half a bit earlier, this is Manchester code: the change that always comes is then in the middle. The Manchester bit is
; the level after the change, and it differs from the one before it when the data bit is a 0.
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
        li   r2, -1              ; the line rests low: -1, or high: 0
        sync 32clk
        pin  1 << TX, 0
        adv  2us
next:   pop  r0
        xor  r0, r0, -1          ; every bit becomes the sum of the zeros up to it
        shl  r1, r0, 1
        xor  r0, r0, r1
        shl  r1, r0, 2
        xor  r0, r0, r1
        shl  r1, r0, 4
        xor  r0, r0, r1
        shl  r1, r0, 8
        xor  r0, r0, r1
        shl  r1, r0, 16
        xor  r0, r0, r1
        xor  r0, r0, r2
        xor  r1, r2, 0x0a        ; the four zeros and the start of the word
        sync 32clk
        send r1, 5
        send r0, 32
        sar  r2, r0, 31
        xor  r2, r2, -1
        adv  2us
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
idle:   edge r1, either, r7, still       ; the first zero begins
        cfg  timed, LISTEN
        adv  5 * BIT / 2
        in   r2                  ; the level in the third zero is the one at the start of the word
        adv  2 * BIT
        recv 32
        get  r0
        shr  r2, r2, RX
        and  r2, r2, 1
        shl  r1, r0, 1
        or   r1, r1, r2
        xor  r0, r0, r1          ; two equal ones in a row: a data bit of 1
        xor  r0, r0, -1
        push r0
        beq  r0, r0, word
still:  adv  r7
        beq  r0, r0, idle
