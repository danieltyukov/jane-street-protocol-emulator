; DisplayPort AUX channel, source side: Manchester II at 1 Mbit/s over one pair, a request and the reply to it.
; p0 AUX+ and p2 AUX-, each driven while its neighbour (p1, p3) is high; or p0 to a line driver and p1 to its enable input.
; p4 comes from a comparator that is high while AUX+ is above AUX-.
; Host words: the request as it goes out: command in 31:28 (9 native read, 8 native write), address in 27:8, number of bytes less
; one in 7:0. For a write the bytes follow, four in a word and the first one on top. The program adds precharge, sync and stop.
; Answer: the number of bytes in the reply and then the bytes, packed like that, with the rest in the low bits of the last word.
; The first byte has the sink's verdict in 7:4: 0 done, 1 refused, 2 ask again later. -1: no reply in 400 us, -2: a broken one.
.clock 60MHz
.equ BIT 1us
.equ PLUS 1
.equ MINUS 4
.equ DRIVE 2 | 8
.equ RAW 4 << 4 | 4              ; samples p4 at the exact time
.equ EDGES RAW | 8
.thread 0
        cfg  data, 2 | 0 << 4 | 0x80      ; a 1 falls on AUX+ and rises on AUX-, and the code of the bit engine rises for a 1
        li   r6, 0
        sync 64clk
        pin  PLUS | MINUS | DRIVE, MINUS
next:   pop  r0
        li   r1, 0
        li   r4, 0
        shl  r2, r0, 3
        blt  r2, 0, request      ; bit 28: a read, nothing to fetch
        and  r4, r0, 15
        add  r4, r4, 1
fetch:  pop  r5
        shr  r2, r1, 2
        st   r5, [r2 + 0]
        add  r1, r1, 4
        blt  r1, r4, fetch
request: cfg code, 2
        cfg  period, BIT
        sync 64clk
        pin  DRIVE, DRIVE
        sendm r6, 32             ; 16 zeros of precharge and 16 of sync
        jal  r7, mark
        sendm r0, 32
        li   r1, 0
data:   bge  r1, r4, sent
        and  r2, r1, 3
        bne  r2, 0, have
        shr  r2, r1, 2
        ld   r5, [r2 + 0]
have:   shr  r2, r5, 24
        shl  r5, r5, 8
        add  r1, r1, 1
        sendm r2, 8
        beq  r0, r0, data
sent:   jal  r7, mark
        pin  DRIVE, 0
        adv  1us

        cfg  code, 0
        cfg  timed, EDGES
        liw  r5, 400us
        edge r1, rise, r5, silent
        li   r4, 4us
        li   r5, 1.3us
zero:   edge r2, fall, r4, broken
        sub  r3, r2, r1
        bge  r3, r5, begin       ; high for two bits and a half: the end of the sync pattern
        edge r3, rise, r4, broken
        sub  r0, r3, r1          ; the sink's bit period, which may be 20% off
        add  r1, r3, 0
        beq  r0, r0, zero
begin:  shl  r3, r0, 1
        add  r2, r2, r3
        sett r2                  ; data begin after two bits of low
        shr  r0, r0, 1
        cfg  timed, RAW
        cfg  period, r0          ; two samples for each bit, that must differ
        cfg  follow, 2
        li   r1, 0
        li   r5, 0
        recvm 16
byte:   get  r2
        recvm 16                 ; the next byte comes while this one is put together
        shr  r3, r2, 1
        xor  r3, r3, r2
        li   r4, 0x5555
        and  r3, r3, r4
        bne  r3, r4, stop
        li   r3, 8
half:   shl  r5, r5, 1           ; the first half of a bit is its value
        shr  r4, r2, 15
        and  r4, r4, 1
        or   r5, r5, r4
        shl  r2, r2, 2
        sub  r3, r3, 1
        bne  r3, 0, half
        shr  r4, r1, 2
        st   r5, [r4 + 0]
        add  r1, r1, 1
        and  r4, r1, 3
        bne  r4, 0, byte
        li   r5, 0
        beq  r0, r0, byte
stop:   shr  r2, r2, 8
        bne  r2, 0xf0, broken    ; two bits high, two low
        push r1
        li   r2, 0
give:   shr  r3, r2, 2
        ld   r3, [r3 + 0]
        push r3
        add  r2, r2, 4
        blt  r2, r1, give
        beq  r0, r0, next
silent: li   r2, -1
        push r2
        beq  r0, r0, next
broken: li   r2, -2
        push r2
        beq  r0, r0, next

mark:   pin  PLUS | MINUS, PLUS  ; two bits high and two low, which no data can look like
        adv  2 * BIT
        pin  PLUS | MINUS, MINUS
        adv  2 * BIT
        jr   r7
