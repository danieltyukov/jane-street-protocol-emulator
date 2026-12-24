; Dynamixel protocol 2.0, the controller of a chain of servos: half duplex on p0 (pad mode 3), and p1 high while the chip
; drives it, also for an RS-485 driver.
; Host words: bits 7:0 the servo, 15:8 the instruction, 23:16 the number of parameter bytes (up to 200), then those bytes,
; four in a word and the first one lowest. The chip adds header, length, stuffed bytes and CRC. Of the answer it returns the
; servo, the error byte and the parameters, a word each, and then 0x100, or 0x200 if the answer was not in order. Only
; 0x300: nobody answered, or not to the end.
.clock 60MHz
.equ BAUD 1000000
.equ BIT baud(BAUD)
.equ WAIT 600us                  ; a servo answers after up to 508 us, whatever its return delay time says
.data 0
packet: .word 0xff, 0xff, 0xfd, 0        ; a byte in a word: header, then 4 servo, 5 and 6 length, 7 instruction
.thread 0
        cfg  data, 0
        cfg  period, BIT
        li   r7, 0
        li   r5, -0x300          ; the bytes ff ff fd on top of a word
        sync 32clk
        pin  3, 1
next:   pop  r0
        and  r1, r0, 0xff
        st   r1, [r7 + 4]
        shr  r1, r0, 8
        and  r1, r1, 0xff
        st   r1, [r7 + 7]
        shr  r2, r0, 16
        li   r4, 8               ; where the next byte goes
        li   r1, 0
        li   r3, 0               ; the last three bytes, on top
load:   beq  r1, r2, loaded
        and  r6, r1, 3
        bne  r6, 0, have
        pop  r0
have:   and  r6, r0, 0xff
        shr  r0, r0, 8
        st   r6, [r4]
        add  r4, r4, 1
        add  r1, r1, 1
        or   r3, r3, r6
        shl  r3, r3, 8
        bne  r3, r5, load
        li   r6, 0xfd            ; what looks like a header gets one byte more
        st   r6, [r4]
        add  r4, r4, 1
        beq  r0, r0, load
loaded: sub  r1, r4, 5           ; what follows the length: instruction, parameters, CRC
        st   r1, [r7 + 5]
        st   r7, [r7 + 6]
        jal  r6, crc
        st   r3, [r4]
        shr  r3, r3, 8
        st   r3, [r4 + 1]
        add  r4, r4, 2
        li   r1, 0
        cfg  timed, 0
        sync 32clk
        pin  3, 3
        adv  BIT
out:    ld   r0, [r1]
        and  r0, r0, 0xff
        shl  r0, r0, 1           ; start bit in front, stop bit behind
        or   r0, r0, 0x200
        send r0, 10
        add  r1, r1, 1
        bne  r1, r4, out
        pin  2, 0
        cfg  timed, 8

        liw  r2, WAIT
search: li   r1, 0
        li   r4, 7
take:   edge r3, fall, r2, nobody
        adv  BIT
        recv 8
        ld   r3, [r1]
        get  r0
        bge  r1, 4, keep
        bne  r0, r3, search      ; not a header
keep:   st   r0, [r1]
        add  r1, r1, 1
        blt  r1, r4, take
        bne  r1, 7, whole
        ld   r4, [r7 + 5]        ; now the length is known
        ld   r3, [r7 + 6]
        shl  r3, r3, 8
        or   r4, r4, r3
        add  r4, r4, 7
        blt  r4, 11, search      ; no answer is that short, or longer than the memory
        blt  r4, 257, take
        beq  r0, r0, search

whole:  sub  r4, r4, 2
        jal  r6, crc
        ld   r0, [r4]
        ld   r1, [r4 + 1]
        shl  r1, r1, 8
        or   r0, r0, r1
        xor  r2, r3, r0          ; 0 if the CRC is right
        ld   r0, [r7 + 7]
        xor  r0, r0, 0x55        ; and 0 if this is an answer
        or   r2, r2, r0
        ld   r0, [r7 + 4]
        push r0
        li   r1, 8
        li   r3, 0
give:   ld   r0, [r1]
        add  r1, r1, 1
        beq  r3, r5, stuffed
        push r0
stuffed: or  r3, r3, r0
        shl  r3, r3, 8
        bne  r1, r4, give
        li   r0, 0x100
        beq  r2, 0, tell
        li   r0, 0x200
tell:   push r0
        beq  r0, r0, next
nobody: li   r0, 0x300
        beq  r0, r0, tell

crc:    li   r3, 0               ; over the bytes in front of r4: x^16 + x^15 + x^2 + 1, the highest bit first
        li   r1, 0
sum:    ld   r0, [r1]
        shl  r0, r0, 8
        xor  r3, r3, r0
        li   r2, 8
bit:    shl  r3, r3, 1
        and  r0, r3, 0x10000
        beq  r0, 0, even
        xor  r3, r3, 0x18005
even:   sub  r2, r2, 1
        bne  r2, 0, bit
        add  r1, r1, 1
        bne  r1, r4, sum
        jr   r6
