; Philips RC-6 infrared remote control, mode 0. p0: the envelope, low while the light is on, as a receiver module shows
; it. Host words: toggle bit in 16, address in 15:8, command in 7:0.
.clock 60MHz
.equ UNIT 444.444us
.thread 0
        sync 32clk
        pin  1, 1
next:   pop  r0
        li   r3, 21
        liw  r4, 0x100000        ; start bit, three mode bits 0
        or   r0, r0, r4
        sync 64clk
        pin  1, 0                ; leader
        adv  6 * UNIT
        pin  1, 1
        adv  2 * UNIT
bit:    sub  r3, r3, 1
        liw  r4, UNIT
        bne  r3, 16, usual       ; the toggle bit takes twice as long
        shl  r4, r4, 1
usual:  shr  r1, r0, r3
        xor  r1, r1, 1
        and  r1, r1, 1
        pin  1, r1               ; a 1 has its light in the first half
        adv  r4
        xor  r1, r1, 1
        pin  1, r1
        adv  r4
        bne  r3, 0, bit
        pin  1, 1
        li   r1, 8               ; to the next frame
pause:  adv  8ms
        wait 0
        sub  r1, r1, 1
        bne  r1, 0, pause
        beq  r0, r0, next
