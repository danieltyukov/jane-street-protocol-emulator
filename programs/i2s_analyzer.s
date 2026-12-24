; Audio analyzer: an I2S controller, 24-bit stereo, that plays a waveform from data memory and adds up what comes back, in step with
; it. Noise averages out and the answer to the waveform stays. p0 data out, p1 bit clock, p2 word select, p3 data in.
; The host puts 48 samples and then the first one again in data memory from 0 on, 24 bits each, played on both sides without a
; pause. Host word to thread 1: over how many frames to add, a multiple of 48. It returns 48 sums for the left side and 48 for the
; right, signed, so with a waveform of 24 bits take 48 * 128 frames at most, and more if what comes back is small.
; 46.875 kHz is a codec's 12 MHz clock over 256. BIT has to round down: the rest of a frame, a fraction of a clock, is added to it.
.clock 60MHz
.equ RATE 46875
.equ OUT 0
.equ CLK 1
.equ SIDE 2
.equ IN 3
.equ N 48
.equ BIT baud(RATE * 64)
.equ REST baud(RATE) - 64 * BIT
.equ WRAP baud(RATE / N) - N * (64 * BIT + REST)
.equ HEARD 56                    ; left, right, and which sample they belong to
.equ LEFT 64
.equ RIGHT LEFT + N
.thread 0
        cfg  period, BIT
        cfg  data, OUT
        cfg  clock, 8 | CLK
        cfg  timed, IN << 4
        li   r0, 0
        li   r2, 0
        pop  r1                  ; any word starts it, once the waveform is there
        ld   r1, [r0]
        sync 64clk
        pin  1 << OUT | 1 << CLK | 1 << SIDE, 0
        adv  1us
frame:  bothm r1, 24
        sendm r2, 7
        pin  1 << SIDE, 1 << SIDE ; one bit before the other side's first
        sendm r2, 1
        get  r3
        bothm r1, 24
        st   r3, [r2 + HEARD]
        add  r0, r0, 1
        st   r0, [r2 + HEARD + 2]
        ld   r1, [r0]
        sendm r2, 3
        get  r3
        st   r3, [r2 + HEARD + 1]
        signal 2
        sendm r2, 2
        bne  r0, N, same
        li   r0, 0
        adv  WRAP
same:   sendm r2, 2
        pin  1 << SIDE, 0
        adv  REST
        sendm r2, 1
        beq  r0, r0, frame

.thread 1
        li   r2, 0
start:  li   r0, 0
clear:  st   r2, [r0 + LEFT]
        add  r0, r0, 1
        bne  r0, 2 * N, clear
        pop  r7
        await                    ; this one may be old
add:    await
        ld   r0, [r2 + HEARD + 2]
        ld   r3, [r2 + HEARD]
        shl  r3, r3, 8
        sar  r3, r3, 8
        ld   r4, [r0 + LEFT - 1]
        add  r4, r4, r3
        st   r4, [r0 + LEFT - 1]
        ld   r3, [r2 + HEARD + 1]
        shl  r3, r3, 8
        sar  r3, r3, 8
        ld   r4, [r0 + RIGHT - 1]
        add  r4, r4, r3
        st   r4, [r0 + RIGHT - 1]
        sub  r7, r7, 1
        bne  r7, 0, add
        li   r0, 0
give:   ld   r1, [r0 + LEFT]
        push r1
        add  r0, r0, 1
        bne  r0, 2 * N, give
        beq  r0, r0, start
