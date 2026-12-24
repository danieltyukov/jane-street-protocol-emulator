; The German long-wave time signal, for clocks out of its reach. p0 is high for 100 ms or 200 ms at each second.
; Two host words a minute, all numbers in BCD: minute in 6:0, hour in 13:8, day in 21:16, weekday in 26:24 (Monday is 1), and
; month in 4:0, year in 15:8, bit 16 for summer time.
.clock 60MHz
.thread 0
        liw  r5, 100ms
        sync 32clk
        pin  1, 0
        li   r1, 0
        li   r2, 1
        sync 64clk
        jal  r7, field                    ; the last pulse of a minute
        beq  r0, r0, mark
minute: li   r1, 0                        ; seconds 0 to 16
        li   r2, 17
        jal  r7, field
        shr  r1, r3, 16
        and  r1, r1, 1
        xor  r1, r1, 1
        add  r1, r1, 9                    ; summer time, winter time, no leap second, a 1
        li   r2, 4
        jal  r7, field
        li   r4, 0
        add  r1, r0, 0
        li   r2, 7
        jal  r7, field
        jal  r6, parity
        shr  r1, r0, 8
        li   r2, 6
        jal  r7, field
        jal  r6, parity
        shr  r1, r0, 16
        li   r2, 6
        jal  r7, field
        shr  r1, r0, 24
        li   r2, 3
        jal  r7, field
        add  r1, r3, 0
        li   r2, 5
        jal  r7, field
        shr  r1, r3, 8
        li   r2, 8
        jal  r7, field
        jal  r6, parity
mark:   pop  r0                           ; second 59 has no pulse
        pop  r3
        li   r2, 10
silent: adv  r5
        wait -64clk
        sub  r2, r2, 1
        bne  r2, 0, silent
        beq  r0, r0, minute
parity: add  r1, r4, 0
        li   r2, 1
        jal  r7, field
        li   r4, 0
        jr   r6
field:  xor  r4, r4, r1                   ; r2 bits of r1, a second each. Bit 0 of r4 becomes their parity
        pin  1, 1
        adv  r5
        wait -64clk
        pin  1, r1
        adv  r5
        wait -64clk
        pin  1, 0
        shr  r1, r1, 1
        add  r2, r2, 8 << 8               ; and eight tenths of a second of silence
rest:   adv  r5
        wait -64clk
        sub  r2, r2, 0x100
        bge  r2, 0x100, rest
        sub  r2, r2, 1
        bne  r2, 0, field
        jr   r7
