; Reads a serial flash over four wires, instruction 6b, with a clock of 15 MHz, one for each instruction of a thread. After 32
; clocks, 16 bytes, it rests for the length of 8: 60 Mbit/s inside a block and 48 Mbit/s from block to block.
; IO0 on p0, IO1 to IO3 on p2 to p4 (inputs), CLK on p5, /CS on p6. p1 stays unconnected: p0 is in the mode that drives
; while p1 is high, and lets go of IO0 for the data. The flash must have its quad enable bit set.
; Host words: the address in bits 23:0, the number of blocks of 16 bytes in 31:24, 1 to 63. Back come the bytes, four in a word
; and the first one on top.
; Each thread receives what comes on one wire. Then thread 0 puts the bits of the four together.
.clock 60MHz
.equ BIT 4clk
.equ GAP 32clk
.equ IO0 1
.equ DRIVE 2
.equ CLK 32
.equ CS 64
.equ FIRST 0xfe                  ; word in data memory: the time of the first data bit
.equ COUNT 0xff                  ; and the number of blocks
.thread 0
        cfg  period, BIT
        cfg  data, 0
        cfg  clock, 8 | 5
        cfg  timed, 0
        sync 64clk
        pin  CS | CLK | DRIVE | IO0, CS | DRIVE | IO0
next:   pop  r0
        li   r7, 0
        shr  r3, r0, 24
        st   r3, [r7 + COUNT]
        li   r6, -1
        lih  r0, 0x6b
        sync 64clk
        pin  CS | DRIVE, DRIVE
        adv  2clk
        gett r2
        add  r2, r2, 40 * BIT + 2 * GAP
        st   r2, [r7 + FIRST]
        signal 2 | 4 | 8
        sendm r0, 32
        pin  DRIVE, 0
        adv  GAP                 ; the clock may rest, and the program needs it: there is an instruction for each bit, no more
        sendm r6, 8              ; the flash prepares itself, nobody drives
        adv  GAP
block:  bothm r6, 32
        sub  r3, r3, 1
        adv  GAP
        get  r0
        st   r0, [r7 + 0]
        add  r7, r7, 4
        bne  r3, 0, block
        pin  CS, CS
        adv  50ns
        wait 0                   ; the other threads have stored their words by now

        li   r7, 0
merge:  ld   r1, [r7 + 0]
        ld   r2, [r7 + 1]
        ld   r3, [r7 + 2]
        ld   r4, [r7 + 3]
        li   r6, 32
half:   shl  r0, r0, 1           ; four bits: IO3 has the highest
        shr  r5, r4, 31
        or   r0, r0, r5
        shl  r4, r4, 1
        shl  r0, r0, 1
        shr  r5, r3, 31
        or   r0, r0, r5
        shl  r3, r3, 1
        shl  r0, r0, 1
        shr  r5, r2, 31
        or   r0, r0, r5
        shl  r2, r2, 1
        shl  r0, r0, 1
        shr  r5, r1, 31
        or   r0, r0, r5
        shl  r1, r1, 1
        sub  r6, r6, 1
        and  r5, r6, 7
        bne  r5, 0, half
        push r0
        bne  r6, 0, half
        add  r7, r7, 4
        ld   r5, [r5 + COUNT]    ; r5 is 0 here
        shl  r5, r5, 2
        bne  r7, r5, merge
        beq  r0, r0, next

.thread 1
        li   r7, 1               ; the place of its words among the others
        cfg  timed, 2 << 4
        beq  r0, r0, wire
.thread 2
        li   r7, 2
        cfg  timed, 3 << 4
        beq  r0, r0, wire
.thread 3
        li   r7, 3
        cfg  timed, 4 << 4
wire:   cfg  period, BIT
start:  await
        li   r1, 0
        ld   r2, [r1 + FIRST]
        ld   r3, [r1 + COUNT]
        add  r1, r7, 0
        sett r2
take:   recvm 32
        sub  r3, r3, 1
        adv  GAP
        get  r0
        st   r0, [r1 + 0]
        add  r1, r1, 4
        bne  r3, 0, take
        beq  r0, r0, start
