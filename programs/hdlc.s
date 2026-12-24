; HDLC or SDLC frames, both directions at once, 500 kbit/s: NRZI (the wire changes for a 0), zero insertion, FCS-16.
; Thread 0 sends on TX, thread 1 receives from RX and thread 2 hands what came to the host, so that the receiver never waits.
; To send: the number of bytes (up to 256), then the bytes from the address on, four in a word and the first one lowest. The
; chip adds the checksum. Between two frames the wire rests at 1.
; Received: 0x100 + a byte for every byte, the last two being the checksum, then 1 if the frame was right or 2 if not.
.clock 60MHz
.equ BIT baud(500000)
.equ TX 0                        ; pin numbers
.equ RX 1
.equ FRAME 0                     ; in data memory: the frame to send, 64 words
.equ RING 128                    ; and what was received, a word each until the host has it
.thread 0
        cfg  data, TX
        cfg  period, BIT
        liw  r1, top(0x1021, 16)
        cfg  poly, r1
        sync 32clk
        pin  1 << TX, 1 << TX
next:   pop  r1
        li   r2, 0
        add  r3, r1, 3
        shr  r3, r3, 2
fill:   pop  r0
        st   r0, [r2 + FRAME]
        add  r2, r2, 1
        bne  r2, r3, fill
        liw  r0, 0xffff0000
        cfg  crc, r0
        sync 96clk
        li   r0, 0x80            ; a flag as levels, coming from 1
        send r0, 8
        cfg  code, 1
        cfg  stuff, 5
        cfg  feed, 1
        li   r2, 0
byte:   shr  r3, r2, 2
        ld   r0, [r3 + FRAME]
        shl  r3, r2, 3
        shr  r0, r0, r3
        send r0, 8
        add  r2, r2, 1
        bne  r2, r1, byte
        li   r3, 0
        ld   r0, [r3 + 0x100]
        cfg  feed, 0
        xor  r0, r0, -1
        shr  r0, r0, 16
        sendm r0, 16
        gett r2                  ; the level of the last bit decides how the flag looks
        sub  r3, r2, BIT / 2
        sett r3
        in   r3
        sett r2
        shr  r3, r3, TX
        and  r3, r3, 1
        add  r0, r3, 0x7f        ; 0x80 after a 1, 0x7f after a 0
        cfg  code, 0
        cfg  stuff, 0
        send r0, 8
        adv  15 * BIT            ; so many ones mean that the line is idle
        pin  1 << TX, 1 << TX    ; if it was at 0, this is a single 0 among them
        adv  16 * BIT
        beq  r0, r0, next

.thread 1
        cfg  timed, 8 | RX
        li   r5, 127
        li   r0, 0
clear:  st   r0, [r5 + RING]     ; nobody knows what is in the memory before
        sub  r5, r5, 1
        bge  r5, 0, clear
        li   r5, 0
        liw  r7, 15 * BIT / 2    ; more than six ones in a row are no data and no flag
        liw  r2, 0xffff
        sync 0
hunt:   jal  r1, ones
        bne  r3, 6, hunt
open:   li   r0, 0               ; the bits of the next byte
        li   r4, 0               ; how many they are
        liw  r2, 0xffff
take:   jal  r1, ones
        beq  r3, 6, flag
        li   r6, 1
        shl  r6, r6, r3
        sub  r6, r6, 1
        shl  r6, r6, r4
        or   r0, r0, r6
        add  r4, r4, r3
        beq  r3, 5, whole        ; the 0 after five ones was put in by the sender
        add  r4, r4, 1
whole:  blt  r4, 8, take
        sub  r4, r4, 8
        and  r3, r0, 0xff
        shr  r0, r0, 8
        or   r6, r3, 0x100
        jal  r1, give
        xor  r3, r3, r2          ; the checksum, a byte at a time
        and  r3, r3, 0xff
        shl  r6, r3, 4
        xor  r3, r3, r6
        and  r3, r3, 0xff
        shr  r2, r2, 8
        shr  r6, r3, 4
        xor  r2, r2, r6
        shl  r6, r3, 3
        xor  r2, r2, r6
        shl  r6, r3, 8
        xor  r2, r2, r6
        beq  r0, r0, take
flag:   liw  r6, 0xffff
        beq  r2, r6, open        ; nothing since the last flag
        liw  r6, 0xf0b8          ; what the checksum over a frame and its own checksum gives
        bne  r2, r6, bad
        bne  r4, 1, bad          ; the flag's first 0, and no bits that are left over
        li   r6, 1
        jal  r1, give
        beq  r0, r0, open
bad:    li   r6, 2
        jal  r1, give
        beq  r0, r0, open

ones:   gett r3                  ; the ones between the last change of the wire and the next
        edge r6, either, r7, quiet
        sub  r6, r6, r3
        li   r3, 0
        sub  r6, r6, 3 * BIT / 2
count:  blt  r6, 0, have
        add  r3, r3, 1
        sub  r6, r6, BIT
        beq  r0, r0, count
have:   jr   r1

quiet:  liw  r6, 0xffff
        beq  r2, r6, rest
        li   r6, 2               ; given up in the middle of a frame
        jal  r1, give
        liw  r2, 0xffff
rest:   adv  r7
        edge r6, either, r7, rest
        beq  r0, r0, hunt

give:   st   r6, [r5 + RING]
        add  r5, r5, 1
        and  r5, r5, 127
        signal 4
        jr   r1

.thread 2
        li   r1, 0
        li   r2, 0
wait:   await
more:   ld   r0, [r1 + RING]
        beq  r0, 0, wait
        push r0
        st   r2, [r1 + RING]
        add  r1, r1, 1
        and  r1, r1, 127
        beq  r0, r0, more
