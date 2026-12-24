; The single-wire interface of the ATSHA204A and its relatives (CryptoAuthentication), the host's side, on p0 (open drain).
; Host words: the flag in bits 7:0. 0x77 is followed by a command: its length in bits 15:8, and the bytes in the next words,
; four in each and the first one lowest. The program adds the count and the CRC-16, and then leaves the chip alone while it
; works: bits 31:24, in steps of 273 us. 0xbb: idle, 0xcc: sleep. 0: wake.
; 0x88 fetches an answer: its bytes come back without count and CRC, one in a word, and then 0x100, or 0x101 if the CRC is
; wrong. 0x200: nothing came, or not all of it.
; Every bit starts with a low pulse. A second one makes it a zero. All goes lowest bit first.
.clock 60MHz
.equ PULSE baud(230400)
.equ WAKE_HIGH 2.6ms             ; at least 2.5 ms until the chip listens
.equ SAVED 64                    ; a word above the command
.thread 0
        cfg  data, 0
        cfg  period, PULSE
        cfg  timed, 0
        sync 32clk
        pin  1, 1
next:   pop  r0
        and  r4, r0, 0xff
        beq  r4, 0, wake
        shr  r1, r0, 8
        and  r1, r1, 0xff
        li   r2, 0
load:   shl  r3, r2, 2
        bge  r3, r1, flag
        pop  r3
        st   r3, [r2]
        add  r2, r2, 1
        beq  r0, r0, load
flag:   sync 64clk
        li   r2, 8
        jal  r6, say
        and  r3, r0, 0xff
        beq  r3, 0x88, listen
        beq  r1, 0, next
        st   r0, [r2 + SAVED]
        li   r5, 0
        add  r4, r1, 3
        li   r2, 8
        jal  r6, say
        li   r0, 0
body:   shr  r4, r0, 2
        ld   r4, [r4]
        shl  r3, r0, 3
        shr  r4, r4, r3
        li   r2, 8
        jal  r6, say
        add  r0, r0, 1
        bne  r0, r1, body
        add  r4, r5, 0
        li   r2, 16
        jal  r6, say
        ld   r3, [r2 + SAVED]
        shr  r3, r3, 24
        shl  r3, r3, 22
        adv  r3
        beq  r0, r0, next
wake:   sync 64clk
        pin  1, 0
        adv  80us                ; at least 60 us
        pin  1, 1
        adv  WAKE_HIGH
        beq  r0, r0, next

listen: wait 0
        cfg  timed, 8
        li   r5, 0
        jal  r6, hear            ; the count, with itself and the CRC
        sub  r1, r4, 3
        blt  r1, 1, wrong
data:   jal  r6, hear
        push r4
        sub  r1, r1, 1
        bne  r1, 0, data
        st   r5, [r2 + SAVED]
        jal  r6, hear
        add  r0, r4, 0
        jal  r6, hear
        shl  r4, r4, 8
        or   r4, r4, r0
        ld   r5, [r2 + SAVED]
        li   r0, 0x100
        beq  r4, r5, tell
wrong:  li   r0, 0x101
tell:   push r0
        cfg  timed, 0
        adv  180us               ; the rest of the last bit, and at least 93 us
        beq  r0, r0, next
silent: li   r0, 0x200
        beq  r0, r0, tell

say:    and  r3, r4, 1           ; r2 bits of r4
        shl  r3, r3, 2
        or   r3, r3, 0x1fa       ; low, high, then low for a zero, and high for the rest of the nine
        send r3, 9
        and  r3, r4, 1
        jal  r7, check
        shr  r4, r4, 1
        sub  r2, r2, 1
        bne  r2, 0, say
        jr   r6
hear:   li   r4, 0               ; a byte
        li   r2, 8
start:  li   r3, 100us           ; a bit takes up to 78 us, and the first one comes up to 92 us after the flag
        edge r7, fall, r3, silent
        li   r3, 25us            ; the second fall comes after 9 to 17 us, the next bit after 41 or more
        edge r7, fall, r3, one
        li   r3, 0
        beq  r0, r0, bit
one:    li   r3, 1
bit:    shr  r4, r4, 1
        shl  r7, r3, 7
        or   r4, r4, r7
        jal  r7, check
        sub  r2, r2, 1
        bne  r2, 0, start
        jr   r6
check:  shl  r3, r3, 15          ; CRC-16 with 0x8005 of the bit in r3
        xor  r5, r5, r3
        and  r3, r5, 0x8000
        and  r5, r5, 0x7fff
        shl  r5, r5, 1
        beq  r3, 0, even
        xor  r5, r5, 0x8005
even:   jr   r7
