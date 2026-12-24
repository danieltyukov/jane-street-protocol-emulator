; Smart card reader, ISO 7816-3, protocol T=0 with the direct convention. p0 I/O (open drain), p1 CLK, p2 RST.
; Thread 0 talks to the card, thread 1 makes its clock, 5 MHz. The host switches the supply on before it starts them.
; To thread 0: a word 0 resets the card. Its answer to the reset comes back byte by byte, and the chip knows where it ends.
; A command is two words: CLA INS P1 P2, the first byte on top, and P3 in bits 7:0, with bit 8 set if the data goes to the
; card. The bits above say how long a bit is, in 1/256 of a chip clock: 0x117000 for the 372 card clocks after a reset.
; Data for the card follows, four bytes in a word and the first one lowest.
; Back come the bytes that the card sends, then 0x10000 | SW1 << 8 | SW2. The chip obeys the procedure bytes, asks for
; characters with wrong parity again and repeats those that the card did not understand.
; -1: the card was silent for 0.72 s, longer than its waiting time, or refused a byte four times.
.clock 60MHz
.equ IO 1
.equ RST 4
.equ ETU 372 * 200ns
.thread 0
        cfg  timed, 8
        cfg  data, 0
        liw  r1, top(1, 1)       ; a checksum of one bit is the parity
        cfg  poly, r1
        li   r6, 0
        sync 64clk
        pin  IO | RST, IO
next:   shl  r1, r6, 3
        adv  r1                  ; 18 bits from the start of the last character, before the length of a bit may change
        pop  r0
        bne  r0, 0, command
        sync 64clk
        pin  RST, 0
        adv  100us               ; 500 clocks, at least 400
        pin  RST, RST
        li   r6, ETU
        cfg  period, r6
        cfg  crc, 0
        cfg  feed, 2

        jal  r7, tell            ; TS, always 3b
        jal  r7, tell            ; T0: bits 3:0 the number of historical bytes, 7:4 which of TA, TB, TC and TD follow
        and  r3, r0, 15
        li   r5, 0
group:  shr  r4, r0, 4
        or   r4, r4, 16          ; a mark behind TD
each:   and  r1, r4, 1
        shr  r4, r4, 1
        beq  r1, 0, none
        jal  r7, tell
none:   bge  r4, 4, each
        beq  r4, 2, history      ; no TD
        jal  r7, tell            ; TD: the protocol in 3:0, and what follows this time
        and  r1, r0, 15
        beq  r1, 0, group
        li   r5, 1               ; where not only T=0 is offered, a check byte ends the answer
        beq  r0, r0, group
history: add r3, r3, r5
rest:   beq  r3, 0, next
        jal  r7, tell
        sub  r3, r3, 1
        beq  r0, r0, rest

command: pop r3
        and  r6, r3, -0x200
        cfg  period, r6
        and  r1, r3, 0x100
        beq  r1, 0, head
        li   r2, 0
fill:   and  r1, r3, 0xff        ; keeps the data for the card in memory
        shl  r5, r2, 2
        bge  r5, r1, head
        pop  r5
        st   r5, [r2 + 0]
        add  r2, r2, 1
        beq  r0, r0, fill
head:   shr  r4, r0, 16
        and  r4, r4, 0xff        ; INS
        sync 64clk
        li   r5, 4
        add  r2, r0, 0
bytes:  shr  r0, r2, 24
        shl  r2, r2, 8
        jal  r7, put
        sub  r5, r5, 1
        bne  r5, 0, bytes
        and  r0, r3, 0xff
        jal  r7, put
        li   r5, 0               ; number of data bytes that have passed

ask:    jal  r7, char            ; a procedure byte
        beq  r0, 0x60, ask       ; "wait"
        beq  r0, r4, all
        xor  r1, r4, 0xff
        beq  r0, r1, one
        shl  r4, r0, 8           ; or the first byte of the status
        jal  r7, char
        or   r0, r0, r4
        or   r0, r0, 0x10000
        push r0
        beq  r0, r0, next
all:    or   r4, r4, 0x100       ; all the bytes, not one
one:    and  r1, r3, 0x100
        beq  r1, 0, read
        shl  r1, r6, 3
        adv  r1                  ; as long as before a command
write:  shr  r1, r5, 2
        ld   r0, [r1 + 0]
        shl  r1, r5, 3
        shr  r0, r0, r1
        jal  r7, put
        beq  r0, r0, passed
read:   jal  r7, tell
passed: add  r5, r5, 1
        xor  r1, r5, r3
        and  r1, r1, 0xff        ; P3 = 0 stands for 256 bytes from the card
        beq  r1, 0, ask
        and  r1, r4, 0x100
        beq  r1, 0, ask
        and  r1, r3, 0x100
        beq  r1, 0, read
        beq  r0, r0, write

; receives a character into r0. After "tell" the host gets it too: "jr" does not look at bit 9
tell:   or   r7, r7, 0x200
char:   li   r2, 8
wait:   liw  r1, 90ms
        edge r0, fall, r1, later
        adv  r6
        recv 9                   ; eight bits and their parity
        get  r0
        li   r1, 0
        ld   r1, [r1 + 0x100]
        beq  r1, 0, good
        cfg  crc, 0
        shr  r1, r6, 1
        adv  r1
        pin  IO, 0               ; 10.5 bits after its start: once more, please
        adv  r1
        adv  r6
        pin  IO, IO
        beq  r0, r0, char
good:   and  r0, r0, 0xff
        and  r1, r7, 0x200
        beq  r1, 0, back
        push r0
back:   jr   r7
later:  adv  r1
        sub  r2, r2, 1
        bne  r2, 0, wait
        beq  r0, r0, silent

; sends the character in r0 and counts the refusals above bit 8 of r7
put:    cfg  feed, 1
again:  and  r1, r0, 0xff
        shl  r1, r1, 1
        send r1, 9               ; start bit and eight bits
        li   r1, 0
        ld   r1, [r1 + 0x100]
        shr  r1, r1, 31
        send r1, 1
        pin  IO, IO
        adv  r6
        in   r1                  ; low 11 bits after the start: the card wants it again
        and  r1, r1, IO
        adv  r6
        bne  r1, 0, sent
        adv  r6
        adv  r6
        add  r7, r7, 0x200
        shr  r1, r7, 11
        beq  r1, 0, again
silent: li   r0, -1
        cfg  crc, 0
        cfg  feed, 2
        push r0
        beq  r0, r0, next
sent:   cfg  feed, 2
        jr   r7

.thread 1
        cfg  period, 200ns
        cfg  data, 1
        cfg  code, 2             ; a 1 in Manchester code is one clock: low, then high
        li   r0, -1
        sync 64clk
        pin  2, 0
clock:  send r0, 32
        beq  r0, r0, clock
