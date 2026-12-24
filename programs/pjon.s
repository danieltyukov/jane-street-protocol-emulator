; PJON over one wire: sends packets and waits for the acknowledge (PJDL v5.0, mode 1, and PJON v4.0, local mode).
; p0 the wire, driven while p1 is high. Set p0 to "push-pull while the neighbour is high" and pull the wire down.
; Host words: receiver, header << 8, number of data bytes << 16. Then the data, four bytes in a word and the first one lowest.
; The chip adds the length and both checksums (CRC-32 for more than 15 bytes in all) and waits until the wire is free.
; It returns 0 if the packet was sent and, where the header asks for it (bit 2), acknowledged, and 1 if nobody acknowledged.
.clock 60MHz
.equ PAD 110us
.equ BIT 44us
.equ LATENCY 13us
.thread 0
        cfg  data, 0
        li   r1, BIT
        cfg  period, r1
        sync 32clk
        pin  3, 0
next:   pop  r5                  ; the packet is put together in data memory, in the order of the wire
        shr  r4, r5, 16
        li   r3, 1
        add  r4, r4, 3
        shr  r4, r4, 2
        add  r4, r4, 1           ; the word after the last
        beq  r0, r0, filled
fill:   pop  r0
        st   r0, [r3 + 0]
        add  r3, r3, 1
filled: bne  r3, r4, fill
        shr  r4, r5, 16
        add  r6, r4, 5           ; receiver, header, length, checksum, data, checksum
        blt  r6, 16, short
        or   r5, r5, 0x2000
short:  and  r1, r5, 0x2000
        beq  r1, 0, length
        add  r6, r6, 3
length: shl  r6, r6, 16
        and  r5, r5, 0xffff
        or   r5, r5, r6
        li   r3, 0
        st   r5, [r3 + 0]
        li   r4, 3
        li   r2, 0
        liw  r7, 0x97
        jal  r5, crc
        shl  r2, r2, 24          ; the first checksum covers the three bytes before it
        li   r3, 0
        ld   r0, [r3 + 0]
        or   r0, r0, r2
        st   r0, [r3 + 0]
        shr  r4, r0, 16
        and  r4, r4, 0xff
        and  r1, r0, 0x2000
        bne  r1, 0, long
        sub  r4, r4, 1
        li   r2, 0
        jal  r5, crc
        beq  r0, r0, send
long:   sub  r4, r4, 4
        li   r2, -1
        liw  r7, 0xedb88320
        jal  r5, crc
        xor  r2, r2, -1

send:   cfg  timed, 8            ; look at the wire only while there is something to send
free:   sync 0                   ; the wire has to be low for a byte, the latency and a random time of up to 68 us
        in   r1
        and  r1, r1, 1
        bne  r1, 0, free
        now  r1
        shl  r1, r1, 12
        shr  r1, r1, 12
        liw  r0, PAD + 9 * BIT + LATENCY
        add  r1, r1, r0
        edge r0, rise, r1, clear
        beq  r0, r0, free
clear:  adv  r1
        sync 64clk
        pin  2, 2
        li   r6, 3               ; three pads start a frame
start:  pin  1, 1
        adv  PAD
        pin  1, 0
        adv  BIT
        sub  r6, r6, 1
        bne  r6, 0, start
        li   r3, 0
out:    shr  r1, r3, 2
        ld   r0, [r1 + 0]
        shl  r1, r3, 3
        shr  r0, r0, r1
        jal  r5, byte
        add  r3, r3, 1
        bne  r3, r4, out
        li   r4, 0
        beq  r7, 0x97, last
        li   r4, 24
last:   shr  r0, r2, r4          ; the highest byte of a CRC-32 goes first
        jal  r5, byte
        sub  r4, r4, 8
        bge  r4, 0, last
        li   r7, 0
        ld   r0, [r7 + 0]
        and  r1, r0, 0x400
        beq  r1, 0, release
        shr  r1, r0, 16          ; wait for 20 us per byte and twice the latency
        and  r1, r1, 0xff
        gett r4
        liw  r2, 20us
limit:  add  r4, r4, r2
        sub  r1, r1, 1
        bne  r1, 0, limit
        liw  r2, 2 * LATENCY
        add  r4, r4, r2
        beq  r0, r0, busy
again:  adv  r2                  ; nothing yet
        sync 32clk
busy:   gett r1
        sub  r1, r1, r4
        bge  r1, 0, silent
        pin  3, 3                ; keep the wire busy, so that nobody else begins
        adv  BIT / 4
        pin  3, 0
        liw  r2, 2 * LATENCY
        jal  r5, pad
        liw  r2, 2 * BIT         ; the answer's own pad follows the low bit of the first
        jal  r5, pad
        adv  BIT
        recv 8
        get  r0
        bne  r0, 6, silent
        beq  r0, r0, done
release: pin 3, 0
done:   cfg  timed, 0
        push r7
        beq  r0, r0, next
silent: li   r7, 1
        beq  r0, r0, done

pad:    edge r1, rise, r2, again ; returns at the fall of a pad that begins within r2
        liw  r2, 2 * PAD
        edge r6, fall, r2, silent
        sub  r6, r6, r1
        liw  r2, PAD / 2
        blt  r6, r2, again       ; something else
        jr   r5

byte:   pin  1, 1                ; a pad, then the lowest byte of r0
        adv  PAD
        pin  1, 0
        adv  BIT
        send r0, 8
        jr   r5

crc:    li   r3, 0               ; the bytes before number r4 into r2, polynomial r7, lowest bit first. Leaves r3 = r4
fold:   shr  r1, r3, 2
        ld   r0, [r1 + 0]
        shl  r1, r3, 3
        shr  r0, r0, r1
        and  r0, r0, 0xff
        xor  r2, r2, r0
        li   r6, 8
turn:   and  r1, r2, 1
        shr  r2, r2, 1
        beq  r1, 0, even
        xor  r2, r2, r7
even:   sub  r6, r6, 1
        bne  r6, 0, turn
        add  r3, r3, 1
        bne  r3, r4, fold
        jr   r5
