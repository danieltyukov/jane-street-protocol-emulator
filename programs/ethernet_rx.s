; 10BASE-T receiver: p2 is the line behind a comparator. No external chip decodes anything.
; Threads 0 and 1 take turns, 32 bits each, because at six clocks a bit one thread cannot store a word and be back in time
; for the next. Thread 2 finds the frame in what they stored, moves it into place and checks it.
; To the host: the number of bytes in the frame without its checksum, then the bytes, four in a word, first byte in the low
; bits. Frames with a wrong checksum are dropped. The longest frame is 900 bytes.
.clock 60MHz
.equ RX 2
.equ BIT 100ns
.equ RAW RX << 4 | RX            ; sample the pin at its exact time
.equ EDGES RAW | 8               ; the same, and collect its edges
.data 0
ends:   .word 0, 0
poly:   .word 0x04c11db7, 0xc704dd7b      ; CRC-32, and what it leaves when it has gone over itself
buffer: .word 0

.thread 0
        li   r2, buffer
        li   r6, 40 * BIT - BIT / 2       ; from the first edge, the middle of a bit, to the end of the preamble
        li   r0, ends
        beq  r0, r0, take
.thread 1
        li   r2, buffer + 1
        li   r6, 72 * BIT - BIT / 2
        li   r0, ends + 1
take:   cfg  period, BIT
        cfg  code, 2
        cfg  follow, 5
arm:    await
        cfg  timed, EDGES
        li   r5, 5000 * BIT
        sync 0
idle:   li   r4, 6 * BIT
        edge r1, rise, r5, still
        adv  BIT                          ; the first edge can be half a bit. The next rising one is the middle of a 1
        edge r1, rise, r4, idle           ; or there is none: a link pulse
        cfg  timed, RAW
        add  r1, r1, r6
        sett r1
        add  r3, r2, 0
word:   recv 32
        get  r1
        st   r1, [r3]
        add  r3, r3, 2
        gett r5
        cfg  timed, EDGES
        edge r1, either, r4, over         ; a frame has an edge in every bit
        cfg  timed, RAW
        sett r5
        adv  32 * BIT
        bltu r3, 254, word
over:   cfg  timed, RAW
        st   r3, [r0]
        signal 4
        beq  r0, r0, arm
still:  adv  r5
        beq  r0, r0, idle

.thread 2
        li   r7, 0
        cfg  data, RX                     ; an input: the bits go to the checksum and nowhere else
        cfg  period, 4clk
        ld   r1, [r7 + poly]
        cfg  poly, r1
        cfg  feed, 1
ready:  st   r7, [r7 + ends]
        st   r7, [r7 + ends + 1]
        signal 3
half:   await
        ld   r1, [r7 + ends]
        beq  r1, 0, half
        ld   r3, [r7 + ends + 1]
        beq  r3, 0, half
        bltu r1, r3, less
        add  r1, r3, 0
less:   sub  r1, r1, 1                    ; the last word both threads agree on: nothing but silence in it
        st   r1, [r7 + ends]
        ld   r0, [r7 + buffer]
        shr  r1, r0, 1
        and  r1, r1, r0
        beq  r1, 0, ready                 ; a link pulse or noise: no two ones in a row
        li   r2, 1
find:   and  r3, r1, 1
        bne  r3, 0, begin
        shr  r1, r1, 1
        add  r2, r2, 1
        beq  r0, r0, find
begin:  li   r1, -1                       ; the frame begins at bit r2 + 1
        cfg  crc, r1
        li   r6, buffer
        li   r4, -4
move:   ld   r0, [r6]
        shr  r0, r0, r2
        shr  r0, r0, 1
        ld   r1, [r6 + 1]
        xor  r3, r2, 31
        shl  r1, r1, r3
        or   r0, r0, r1
        st   r0, [r6]
        ld   r3, [r7 + poly + 1]
        li   r5, 4
byte:   sync 16clk
        send r0, 8
        shr  r0, r0, 8
        add  r4, r4, 1
        ld   r1, [r7 + 0x100]
        beq  r1, r3, good
        sub  r5, r5, 1
        bne  r5, 0, byte
        add  r6, r6, 1
        ld   r1, [r7 + ends]
        bltu r6, r1, move
        beq  r0, r0, ready
good:   push r4
        li   r6, buffer
give:   ld   r0, [r6]
        push r0
        add  r6, r6, 1
        sub  r4, r4, 4
        blt  r4, 1, ready
        beq  r0, r0, give
