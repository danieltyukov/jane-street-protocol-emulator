; NEC infrared remote control. p0: the envelope, low while the light is on, as a receiver module shows it.
; Host word: 32 bits, lowest first (address, its complement, command, its complement).
.clock 60MHz
.equ UNIT 562.5us
.thread 0
next:   pop  r0
        sync 64clk
        pin  1, 0
        adv  8 * UNIT
        adv  8 * UNIT
        pin  1, 1
        adv  8 * UNIT
        li   r2, 32
bit:    pin  1, 0
        adv  UNIT
        pin  1, 1
        adv  UNIT
        and  r1, r0, 1
        beq  r1, 0, zero
        adv  2 * UNIT
zero:   shr  r0, r0, 1
        sub  r2, r2, 1
        bne  r2, 0, bit
        pin  1, 0
        adv  UNIT
        pin  1, 1
        li   r2, 5               ; 40 ms of silence
pause:  adv  8ms
        wait 0
        sub  r2, r2, 1
        bne  r2, 0, pause
        beq  r0, r0, next
