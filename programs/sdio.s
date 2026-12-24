; SDIO host in the SD card's native mode, one data line, 400 kHz. p0 CMD, p1 CLK, p2 DAT0, open drain with the pull-ups that the bus has.
; To thread 0: a word with the command number in bits 5:0 and, for CMD53, the number of data bytes in 17:8 and bit 31 if they
; go to the card; then the argument. The program adds the CRC-7 and checks the answer.
; Back come 0 and the 32 bits of the answer; or 1 and nothing more if the card stays silent for 64 clocks, or 2 and the bits if
; the answer has a wrong number, checksum or end. CMD5 is answered with another number and no checksum.
; Reading: then the data, four bytes in a word and the first one on top, and 0 if its CRC-16 is right, 1 if it never came, 2 if
; it is wrong. Writing: when the answer is right, the host sends the data in the same way, and gets 0 once the card has
; accepted it and is no longer busy, or 2 if it has refused it.
; Thread 1 receives data, which may begin while the card still answers. The bytes wait in data memory.
.clock 60MHz
.equ BIT baud(400000)
.equ WHEN 0xf0                   ; words in data memory: the time from which the card may send data,
.equ COUNT 0xf1                  ; the number of bytes
.equ DONE 0xf2                   ; and how it went, -1 until then
.thread 0
        cfg  period, BIT
        cfg  data, 0
        cfg  clock, 8 | 1        ; rests low, both sides take a bit at the rise
        li   r6, -1
        li   r7, 0
        sync 64clk
        pin  1 | 2 | 4, 1 | 4
        send r6, 32              ; at least 74 clocks to begin with
        send r6, 32
        send r6, 16
next:   pop  r0
        pop  r1
        cfg  data, 0
        cfg  timed, 0
        liw  r2, top(0x09, 7)
        cfg  poly, r2
        cfg  crc, 0
        cfg  feed, 1
        and  r3, r0, 0x3f
        or   r2, r3, 0x40        ; start bit 0, then 1: from the host
        sync 64clk
        sendm r2, 8
        sendm r1, 32
        ld   r2, [r7 + 0x100]
        shr  r2, r2, 24
        or   r2, r2, 1
        cfg  feed, 0
        sendm r2, 8
        shl  r4, r0, 14
        shr  r4, r4, 22
        st   r4, [r7 + COUNT]
        beq  r4, 0, reply
        blt  r0, 0, reply
        gett r2
        st   r2, [r7 + WHEN]
        st   r6, [r7 + DONE]
        signal 2
reply:  bne  r3, 5, poll
        li   r3, 0x3f            ; what CMD5 is answered with
poll:   li   r5, 66
start:  bothm r6, 1              ; a sent 1 leaves the line to the card
        get  r2
        beq  r2, 0, answer
        sub  r5, r5, 1
        bne  r5, 0, start
        li   r5, 1
        beq  r0, r0, ended
answer: cfg  crc, 0
        cfg  feed, 2
        li   r5, 2
        bothm r6, 7
        get  r2
        bothm r6, 32
        get  r4
        bothm r6, 7
        cfg  feed, 0
        bothm r6, 1
        bne  r2, r3, ended       ; sent by the card, and the number of the command
        get  r2
        beq  r2, 0, ended
        beq  r3, 0x3f, right
        ld   r2, [r7 + 0x100]    ; the checksum over itself is 0
        bne  r2, 0, ended
right:  li   r5, 0
ended:  send r6, 8               ; the card needs eight clocks after everything
        ld   r3, [r7 + COUNT]
        beq  r3, 0, tell
        blt  r0, 0, tell
data:   send r6, 8               ; clocks until thread 1 is done
        ld   r2, [r7 + DONE]
        beq  r2, r6, data
tell:   push r5
        beq  r5, 1, silent
        push r4
silent: beq  r3, 0, next
        blt  r0, 0, write
        li   r1, 0
give:   ld   r2, [r1 + 0]
        push r2
        add  r1, r1, 1
        shl  r2, r1, 2
        blt  r2, r3, give
        ld   r2, [r7 + DONE]
        push r2
        beq  r0, r0, next

write:  bne  r5, 0, next
        cfg  data, 2
        cfg  timed, 2 << 4
        liw  r2, top(0x1021, 16)
        cfg  poly, r2
        cfg  crc, 0
        sync 64clk
        sendm r7, 1              ; start bit
        cfg  feed, 1
        li   r1, 0
byte:   and  r2, r1, 3
        bne  r2, 0, have
        pop  r4
        sync 64clk               ; the clock has rested if the host was slow
have:   shr  r2, r4, 24
        shl  r4, r4, 8
        sendm r2, 8
        add  r1, r1, 1
        bne  r1, r3, byte
        ld   r2, [r7 + 0x100]
        shr  r2, r2, 16
        cfg  feed, 0
        sendm r2, 16
        bothm r6, 8              ; end bit, two clocks, and the card's 0 010 1
        get  r2
        and  r2, r2, 0x1f
        li   r5, 0
        beq  r2, 5, busy
        li   r5, 2
busy:   bothm r6, 1              ; it holds DAT0 low while it works on the data
        get  r2
        beq  r2, 0, busy
        send r6, 8
        push r5
        beq  r0, r0, next

.thread 1
        cfg  period, BIT
        cfg  timed, 2 << 4
        liw  r0, top(0x1021, 16)
        cfg  poly, r0
        li   r7, 0
wait:   await
        cfg  feed, 0
        cfg  crc, 0
        ld   r3, [r7 + COUNT]
        ld   r2, [r7 + WHEN]
        sett r2
        li   r4, 4096            ; 10 ms
        li   r6, 1
look:   recvm 1
        get  r0
        beq  r0, 0, begin
        sub  r4, r4, 1
        bne  r4, 0, look
        beq  r0, r0, over
begin:  cfg  feed, 2
        li   r1, 0
take:   recvm 8
        and  r2, r1, 3
        bne  r2, 0, more
        li   r5, 0
more:   shl  r2, r2, 3
        get  r0
        shl  r0, r0, 24
        shr  r0, r0, r2
        or   r5, r5, r0
        shr  r2, r1, 2
        st   r5, [r2 + 0]
        add  r1, r1, 1
        bne  r1, r3, take
        li   r6, 2
        recvm 16
        cfg  feed, 0
        recvm 1
        ld   r1, [r7 + 0x100]
        bne  r1, 0, over
        get  r0
        beq  r0, 0, over
        li   r6, 0
over:   st   r6, [r7 + DONE]
        beq  r0, r0, wait
