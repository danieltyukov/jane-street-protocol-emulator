; Philips RC-5 infrared remote control. p0: the envelope, low while the light is on, as a receiver module shows it.
; Host words: address in bits 10:6, command in 5:0, toggle bit in 11.
.clock 60MHz
.equ HALF 889us
.thread 0
        sync 32clk
        pin  1, 1
next:   pop  r0
        or   r0, r0, 0x3000      ; two start bits
        li   r3, 14
        sync 32clk
bit:    sub  r3, r3, 1
        shr  r1, r0, r3
        and  r1, r1, 1
        pin  1, r1               ; a 1 has its light in the second half
        adv  HALF
        xor  r1, r1, 1
        pin  1, r1
        adv  HALF
        bne  r3, 0, bit
        pin  1, 1
        li   r1, 11              ; to the next frame
pause:  adv  8ms
        wait 0
        sub  r1, r1, 1
        bne  r1, 0, pause
        beq  r0, r0, next
