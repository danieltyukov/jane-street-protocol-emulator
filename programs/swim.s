; STM8 programming interface SWIM, host side, low speed. One open-drain wire, p0. A bit lasts 2.75 us, and is a 1 when it is
; low for the short part of it.
; Host words: bit 8 wakes the chip up. Bit 10: a command of three bits in 2:0. Bit 9: receive a byte. Otherwise: send the
; byte in 7:0. It answers with the byte received, or with 1 when the chip acknowledged; 0x100 when it said nothing.
.clock 60MHz
.equ LONG 2.5us
.equ SHORT 250ns
.thread 0
        cfg  timed, 8
        liw  r6, 2ms
        sync 32clk
        pin  1, 1
next:   pop  r0
        and  r1, r0, 0x100
        bne  r1, 0, enter
        li   r5, 0
        li   r2, 10
        and  r1, r0, 0x200
        bne  r1, 0, listen
        and  r1, r0, 0x400
        beq  r1, 0, byte
        li   r2, 5
byte:   and  r0, r0, 0xff
        shr  r1, r0, 4                    ; parity
        xor  r1, r1, r0
        shr  r3, r1, 2
        xor  r1, r1, r3
        shr  r3, r1, 1
        xor  r1, r1, r3
        and  r1, r1, 1
        shl  r0, r0, 1
        or   r0, r0, r1
        xor  r1, r2, 31                   ; to the top: a 0, the bits, the parity
        add  r1, r1, 1
        shl  r0, r0, r1
        sync 64clk
bit:    jal  r7, put
        shl  r0, r0, 1
        sub  r2, r2, 1
        bne  r2, 0, bit
        jal  r7, take
        push r5
        beq  r0, r0, next
listen: sync 0
hear:   jal  r7, take
        sub  r2, r2, 1
        bne  r2, 0, hear
        adv  1.5us
        li   r0, -1
        jal  r7, put                      ; acknowledge
        shr  r5, r5, 1
        and  r5, r5, 0xff
        push r5
        beq  r0, r0, next

put:    pin  1, 0                         ; the top bit of r0
        bge  r0, 0, zero
        adv  SHORT
        pin  1, 1
        adv  LONG
        jr   r7
zero:   adv  LONG
        pin  1, 1
        adv  SHORT
        jr   r7
take:   edge r1, fall, r6, silent         ; one more bit into r5
        adv  1.375us
        in   r1
        and  r1, r1, 1
        shl  r5, r5, 1
        or   r5, r5, r1
        jr   r7
silent: li   r5, 0x100
        push r5
        beq  r0, r0, next

enter:  sync 64clk
        pin  1, 0
        adv  16us
        pin  1, 1
        liw  r1, 500us
        jal  r7, four                     ; four pulses at 1 kHz, four at 2 kHz
        shr  r1, r1, 1
        jal  r7, four
        adv  1us
        jal  r7, answer
        adv  20us
        pin  1, 0                         ; a long low resets the connection, and it answers again
        adv  16us
        pin  1, 1
        adv  1us
        jal  r7, answer
        li   r5, 1
        push r5
        beq  r0, r0, next
four:   li   r2, 4
pulse:  adv  r1
        pin  1, 0
        adv  r1
        pin  1, 1
        sub  r2, r2, 1
        bne  r2, 0, pulse
        jr   r7
answer: edge r3, fall, r6, silent         ; 128 periods of its clock
        edge r3, rise, r6, silent
        adv  10us
        jr   r7
