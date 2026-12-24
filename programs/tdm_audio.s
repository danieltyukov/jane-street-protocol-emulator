; Eight audio channels on one wire: 16 bits each, 48 kHz, 6.144 Mbit/s. p0 data, p1 bit clock, p2 frame.
; Host words: two channels, the first in the upper half. A frame needs four; the pulse on p2 comes one bit before it.
; Thread 0 fetches one frame while thread 1 sends the one before, and thread 2 makes the pulse.
.clock 60MHz
.equ BIT baud(48000 * 128)
.data 0
buffer: .word 0, 0, 0, 0,  0, 0, 0, 0
start:  .word 0
.thread 0
        li   r2, buffer
        jal  r7, fill
        signal 2
more:   jal  r7, fill
        await                             ; the other half has been sent
        beq  r0, r0, more
fill:   pop  r0
        st   r0, [r2]
        add  r2, r2, 1
        and  r1, r2, 3
        bne  r1, 0, fill
        and  r2, r2, 7
        jr   r7
.thread 1
        cfg  period, BIT
        cfg  data, 0
        cfg  clock, 8 | 1
        li   r2, buffer
        li   r7, 0
        sync 32clk
        pin  7, 0
        await
        sync 128clk
        gett r1                           ; thread 2 starts from the same moment and keeps the same time
        st   r1, [r7 + start]
        signal 4
        li   r1, 0
        send r1, 1                        ; the pulse comes one bit before the first channel
        ld   r0, [r2]
frame:  sendm r0, 32
        ld   r0, [r2 + 1]
        sendm r0, 32
        ld   r0, [r2 + 2]
        sendm r0, 32
        ld   r0, [r2 + 3]
        signal 1                          ; done with this half
        xor  r2, r2, 4
        sendm r0, 32
        ld   r0, [r2]
        beq  r0, r0, frame
.thread 2
        li   r7, 0
        await
        ld   r1, [r7 + start]
        sett r1
pulse:  pin  4, 4
        adv  BIT
        pin  4, 0
        adv  127 * BIT
        beq  r0, r0, pulse
