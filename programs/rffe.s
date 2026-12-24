; MIPI RFFE master, the bus of the radio parts in a telephone. SCLK at 12 MHz, and it rests for a microsecond between two frames.
; p0 SDATA, driven while p1 is high and pulled low by a resistor; p2 SCLK. Data change when SCLK rises and count when it falls.
; Host words: the command frame in bits 11:0 (four bits of slave address, eight of command), in 20:16 how many frames of the
; host follow, addresses and data, and in 28:24 how many come from the slave. Then the bytes to send,
; four in a word and the first one on top. The program adds the start condition, the parity and the bus park cycles.
; Each byte that was read comes back in a word of its own, or -1 if its parity is wrong. A slave that has nothing to say leaves
; the line low, and that is wrong parity too.
.clock 60MHz
.equ BIT 5clk
.equ REST 64clk
.equ DATA 1
.equ DRIVE 2
.equ CLK 4
.thread 0
        sync 64clk
        pin  DATA | DRIVE | CLK, 0
        cfg  period, BIT
        cfg  data, 0
        cfg  clock, 8 | 2 | 32   ; rests low, high in the first half of a bit
        cfg  timed, 0
        liw  r2, top(1, 1)
        cfg  poly, r2            ; one bit of checksum is the parity
        li   r6, 0
next:   pop  r0
        shr  r3, r0, 16
        and  r3, r3, 31          ; frames to send
        shr  r4, r0, 24          ; frames to receive
        li   r1, 0
fetch:  bge  r1, r3, start
        pop  r5
        shr  r7, r1, 2
        st   r5, [r7 + 0]
        add  r1, r1, 4
        beq  r0, r0, fetch
start:  sync 64clk
        cfg  feed, 1
        cfg  crc, r2             ; it starts as 1, because the parity is odd
        pin  DATA | DRIVE, DATA | DRIVE
        adv  BIT
        pin  DATA, 0
        adv  BIT
        li   r1, 0
        sendm r0, 12
        ld   r7, [r6 + 0x100]
        shr  r7, r7, 31
        sendm r7, 1
frame:  beq  r1, r3, sent
        and  r7, r1, 3
        bne  r7, 0, have
        shr  r7, r1, 2
        ld   r5, [r7 + 0]
have:   shr  r7, r5, 24
        shl  r5, r5, 8
        add  r1, r1, 1
        cfg  crc, r2
        adv  REST
        sendm r7, 8
        ld   r7, [r6 + 0x100]
        shr  r7, r7, 31
        sendm r7, 1
        beq  r0, r0, frame

sent:   jal  r7, park
        beq  r4, 0, next
        li   r1, 0
        cfg  feed, 2
take:   cfg  crc, r2
        adv  REST
        bothm r6, 9
        get  r0
        shr  r0, r0, 1
        ld   r7, [r6 + 0x100]
        beq  r7, 0, good
        li   r0, -1
good:   st   r0, [r1 + 0]
        add  r1, r1, 1
        bne  r1, r4, take
        jal  r7, park
        li   r1, 0
give:   ld   r0, [r1 + 0]
        push r0
        add  r1, r1, 1
        bne  r1, r4, give
        beq  r0, r0, next

park:   adv  REST                ; one clock in which whoever has sent pulls the line low and lets go of it
        pin  DATA | CLK, CLK
        adv  BIT / 2
        pin  DRIVE | CLK, 0
        adv  BIT / 2
        jr   r7
