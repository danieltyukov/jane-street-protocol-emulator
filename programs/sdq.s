; SDQ, the single wire on which a device asks its Lightning accessory what it is. The device's side, on p0 (open drain).
; Host words: the number of bytes in the request, then the bytes, four in a word and the first one lowest. The chip puts a
; break before and after them and adds the CRC. The bytes of the answer come back one by one, its CRC included, and then
; 0x100 if that CRC is right, 0x200 if not, 0x300 if nobody answered. A request of 0 bytes is a wake-up pulse.
.clock 60MHz
.equ POLY 0x8c                   ; 0x31 with the lowest bit first, starting from 0xff
.thread 0
        cfg  timed, 8
next:   pop  r1
        sync 64clk
        bne  r1, 0, ask
        pin  1, 0
        adv  24us
        pin  1, 1
        adv  1.1ms
        beq  r0, r0, next
ask:    pin  1, 0                ; break
        adv  14us
        pin  1, 1
        adv  4.5us
        li   r3, 0xff
        li   r7, 0
send:   and  r6, r7, 3
        bne  r6, 0, have
        pop  r0
        sync 64clk
have:   jal  r5, byte
        add  r7, r7, 1
        bne  r7, r1, send
        add  r0, r3, 0
        jal  r5, byte
        pin  1, 0
        adv  14us
        pin  1, 1

        li   r3, 0xff
        li   r1, 0               ; bytes received, kept until the end
        liw  r7, 2.2ms           ; the accessory has this long to begin
new:    li   r4, 8
take:   edge r2, fall, r7, end
        edge r6, rise, r7, end
        liw  r7, 40us            ; and this long between two bits
        sub  r6, r6, r2
        shr  r6, r6, 9
        bge  r6, 10us / 512, new ; a break
        shr  r0, r0, 1
        and  r0, r0, 0x7f
        bge  r6, 4us / 512, zero
        or   r0, r0, 0x80
zero:   shr  r6, r0, 7
        jal  r5, crc
        sub  r4, r4, 1
        bne  r4, 0, take
        st   r0, [r1 + 0]
        add  r1, r1, 1
        beq  r0, r0, new
end:    li   r0, 0x300
        beq  r1, 0, tell
        li   r2, 0
give:   ld   r0, [r2 + 0]
        push r0
        add  r2, r2, 1
        bne  r2, r1, give
        li   r0, 0x100
        beq  r3, 0, tell         ; the CRC over the answer and its own CRC is 0
        li   r0, 0x200
tell:   push r0
        beq  r0, r0, next

byte:   li   r4, 8               ; sends the lowest byte of r0
        add  r2, r5, 0
bit:    and  r6, r0, 1
        jal  r5, crc
        pin  1, 0
        and  r6, r0, 1
        bne  r6, 0, one
        adv  7us
        pin  1, 1
        adv  3us
        beq  r0, r0, sent
one:    adv  1.7us
        pin  1, 1
        adv  8.5us
sent:   shr  r0, r0, 1
        sub  r4, r4, 1
        bne  r4, 0, bit
        adv  13us                ; more room after a byte
        jr   r2

crc:    xor  r6, r6, r3          ; takes in the bit in r6
        and  r6, r6, 1
        shr  r3, r3, 1
        beq  r6, 0, even
        xor  r3, r3, POLY
even:   jr   r5
