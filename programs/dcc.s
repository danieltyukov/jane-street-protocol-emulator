; Digital Command Control for model railways (NMRA S-9.1 and S-9.2), the command station. p0 and p1 are always opposite and
; go to the two halves of the bridge that feeds the track.
; The packets to send are in data memory, where the host may change them at any time: eight places of two words, first the
; bytes of the packet, up to four and the first on top, then their number, 0 for an empty place. The chip repeats them in
; turn, adds the error byte, and sends an idle packet after each one, so that no decoder gets two in a row.
; The track is dead until the host sends a word, whatever it is.
.clock 60MHz
.equ PREAMBLE 14                 ; at least, says the standard. 16 leaves room for RailCom
.equ PLACES 8
.equ BYTES 0
.equ COUNT 1
.data 0
        .word 0, 0,  0, 0,  0, 0,  0, 0,  0, 0,  0, 0,  0, 0,  0, 0
.thread 0
        sync 32clk
        pin  3, 0
        pop  r0
        sync 400clk              ; time to look at all places once
        li   r7, 0
next:   li   r2, PLACES
look:   beq  r2, 0, idle         ; they are all empty
        ld   r0, [r7 + BYTES]
        ld   r1, [r7 + COUNT]
        add  r7, r7, 2
        and  r7, r7, 2 * PLACES - 1
        sub  r2, r2, 1
        beq  r1, 0, look
        jal  r6, packet
idle:   liw  r0, 0xff000000
        li   r1, 2
        jal  r6, packet
        beq  r0, r0, next

packet: li   r2, -1
        li   r4, PREAMBLE
        jal  r5, bits
        li   r3, 0
byte:   shr  r4, r0, 24
        xor  r3, r3, r4
        shr  r2, r0, 1           ; a 0, then the byte
        li   r4, 9
        jal  r5, bits
        shl  r0, r0, 8
        sub  r1, r1, 1
        bne  r1, 0, byte
        shl  r2, r3, 1           ; a 0, the error byte and a 1
        or   r2, r2, 1
        shl  r2, r2, 22
        li   r4, 10
        jal  r5, bits
        jr   r6

bits:   blt  r2, 0, one          ; r4 bits from the top of r2 down
        pin  3, 1
        adv  100us
        pin  3, 2
        adv  100us
        beq  r0, r0, sent
one:    pin  3, 1
        adv  58us
        pin  3, 2
        adv  58us
sent:   shl  r2, r2, 1
        sub  r4, r4, 1
        bne  r4, 0, bits
        jr   r5
