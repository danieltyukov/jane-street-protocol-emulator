; MIL-STD-1553B, the bus controller, 1 Mbit/s. TX and TXN go to the inputs of a transceiver, both 0 at rest. RXN is its inverted
; output, 0 at rest; the other output is not needed.
; Host words: the command word in 15:0, the number of data words to send in 21:16, and the number of words that must come back in
; 29:24, with the status word (0 for a broadcast). Then the data words to send, one in each host word.
; Back come the words of the remote terminal, the status word first. Then 0x10000 and the result: 0 right, 1 no answer within 15 us,
; 2 a wrong answer (sync, code, parity, address, number of words), 3 an answer outside of 4 to 12 us. Bits 31:20 of
; it are the response time in clocks, from the middle of the last bit sent to the middle of the first sync, as the standard counts it.
; An answer brings a word every 20 us, and the chip keeps four for the host. If the host is slower, the lost flag tells.
.clock 60MHz
.equ TX 0                        ; pin numbers
.equ TXN 1
.equ RXN 2
.equ BIT 1us
.equ SYNC 1.5us                  ; half of the sync at the start of a word
.thread 0
        cfg  data, TX << 4 | 0x80 | TXN         ; the engine makes a 1 low, then high: that is how it looks on TXN
        cfg  timed, RXN << 4 | 8 | RXN
        liw  r0, top(1, 1)       ; the checksum of one bit is the parity
        cfg  poly, r0
        sync 32clk
        pin  1 << TX | 1 << TXN, 0
next:   pop  r7
        shr  r2, r7, 16
        and  r2, r2, 0x3f
        li   r3, 0
fill:   beq  r3, r2, begin       ; all of it first, because the words follow each other without a pause
        pop  r0
        st   r0, [r3 + 0]
        add  r3, r3, 1
        beq  r0, r0, fill
begin:  cfg  code, 2
        cfg  period, BIT
        cfg  feed, 1
        sync 64clk
        add  r0, r7, 0
        li   r1, 1 << TX         ; a command starts with TX high
        li   r3, 0
        jal  r6, word
data:   beq  r3, r2, sent
        ld   r0, [r3 + 0]
        li   r1, 1 << TXN        ; data with TX low
        add  r3, r3, 1
        jal  r6, word
        beq  r0, r0, data
sent:   pin  1 << TX | 1 << TXN, 0
        gett r5
        li   r4, 0               ; the response time
        shr  r3, r7, 24          ; the words to come
        beq  r3, 0, right
        cfg  feed, 0
        cfg  code, 0
        cfg  period, BIT / 2     ; both halves of every bit are looked at
        adv  BIT
        liw  r1, 13.5us
        edge r4, rise, r1, none
        sub  r5, r4, r5
        add  r5, r5, BIT / 2
        shr  r4, r5, 8
receive: adv SYNC                ; from the middle of the sync
        recvm 16
        get  r0
        recvm 16
        jal  r6, pairs
        shl  r2, r0, 8
        get  r0
        recvm 2
        jal  r6, pairs
        or   r2, r2, r0
        push r2
        shr  r1, r2, 8
        xor  r1, r1, r2
        shr  r0, r1, 4
        xor  r1, r1, r0
        shr  r0, r1, 2
        xor  r1, r1, r0
        shr  r0, r1, 1
        xor  r1, r1, r0
        and  r1, r1, 1           ; 1 for an odd number of ones, and then the parity bit has to be 0, which is 10
        add  r1, r1, 1
        get  r0
        bne  r0, r1, bad
        beq  r5, 0, more
        xor  r2, r2, r7          ; the first word is the status word: it carries the address of the terminal
        and  r2, r2, 0xf800
        bne  r2, 0, bad
        li   r5, 0
more:   adv  SYNC - 250ns        ; a data word begins with RXN high for half of the sync
        li   r1, 500ns
        sub  r3, r3, 1
        edge r0, fall, r1, silent
        beq  r3, 0, bad          ; a word too many
        beq  r0, r0, receive
silent: bne  r3, 0, bad          ; or too few
        li   r0, 0x10003
        li   r1, 12us / 256
        blt  r1, r4, tell
        li   r1, 4us / 256
        blt  r4, r1, tell
        li   r0, 0x10000
tell:   shl  r4, r4, 20
        or   r0, r0, r4
        wait 0                   ; the last bits of a broadcast may still be on their way
        push r0
        adv  4us
        beq  r0, r0, next
right:  li   r0, 0x10000
        beq  r0, r0, tell
none:   li   r0, 0x10001
        li   r4, 0
        beq  r0, r0, tell
bad:    li   r1, 4us             ; let it end
rest:   edge r0, either, r1, over
        beq  r0, r0, rest
over:   li   r0, 0x10002
        beq  r0, r0, tell

word:   pin  1 << TX | 1 << TXN, r1
        adv  SYNC
        xor  r1, r1, 1 << TX | 1 << TXN
        pin  1 << TX | 1 << TXN, r1
        adv  SYNC
        cfg  crc, 0
        sendm r0, 16
        li   r1, 0
        ld   r1, [r1 + 0x100]
        shr  r1, r1, 31
        xor  r1, r1, 1           ; odd parity
        sendm r1, 1
        jr   r6

pairs:  shr  r1, r0, 1           ; 16 half bits to 8 bits. The halves of a bit are different, and the second one is the bit
        xor  r1, r1, r0
        xor  r1, r1, 0x5555
        and  r1, r1, 0x5555
        bne  r1, 0, bad
        and  r0, r0, 0x5555
        shr  r1, r0, 1
        or   r0, r0, r1
        and  r0, r0, 0x3333
        shr  r1, r0, 2
        or   r0, r0, r1
        and  r0, r0, 0x0f0f
        shr  r1, r0, 4
        or   r0, r0, r1
        and  r0, r0, 0xff
        jr   r6
