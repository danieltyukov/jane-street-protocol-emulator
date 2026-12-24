; Sensirion's SHT1x and SHT7x humidity and temperature sensors, controller, 417 kHz. p0 DATA (open drain), p1 SCK.
; A host word is one command: bits 7:0 the command, bits 15:8 where the checksum starts (the low four bits of the sensor's status
; register, reversed, in the upper half: 0 after power-up), and bits 31:24 the new status for command 0x06.
; One word comes back: what 0x03 (temperature), 0x05 (humidity) or 0x07 (status) returned, and otherwise 0.
; 0x10000 is added if the checksum was wrong. 0x20000: no acknowledge. 0x40000: the measurement does not end.
; After power-up, the host leaves the sensor alone for 11 ms.
.clock 60MHz
.equ Q 600ns                     ; a quarter of a clock
.equ LONG 100ms                  ; four of these are enough for a measurement with 14 bits, 320 ms
.equ DATA 1
.equ SCK 2
.thread 0
        sync 32clk
        pin  DATA | SCK, DATA
        cfg  timed, 0
next:   pop  r0
        li   r4, -1
        jal  r7, byte            ; nine clocks with the data high end whatever went on before
        sync 32clk
        pin  SCK, SCK            ; transmission start: the data falls and rises while the clock is high, with a low pulse between
        adv  Q
        pin  DATA, 0
        adv  Q
        pin  SCK, 0
        adv  2 * Q
        pin  SCK, SCK
        adv  Q
        pin  DATA, DATA
        adv  Q
        pin  SCK, 0
        adv  Q
        shr  r6, r0, 8
        and  r6, r6, 0xff
        and  r4, r0, 0xff
        jal  r7, tell            ; the command
        and  r1, r0, 0xff
        beq  r1, 6, write
        beq  r1, 0x1e, reset
        beq  r1, 7, status
        wait 0
        cfg  timed, 8
        li   r1, 4
        liw  r2, LONG
ready:  edge r3, fall, r2, slow  ; the sensor pulls the data low when it has finished
        cfg  timed, 0
        li   r1, 2
        beq  r0, r0, read
slow:   adv  r2
        sub  r1, r1, 1
        bne  r1, 0, ready
        cfg  timed, 0
        li   r0, 0x40000
        beq  r0, r0, answer
status: li   r1, 1
read:   li   r0, 0
in1:    li   r4, 0x1fe           ; eight bits from the sensor, and an acknowledge
        jal  r7, byte
        shl  r0, r0, 8
        shr  r3, r5, 1
        or   r0, r0, r3
        sub  r1, r1, 1
        bne  r1, 0, in1
        li   r2, 8               ; the sensor sends its checksum from the other end
turn:   shl  r1, r1, 1
        and  r3, r6, 1
        or   r1, r1, r3
        shr  r6, r6, 1
        sub  r2, r2, 1
        bne  r2, 0, turn
        add  r6, r1, 0
        li   r4, 0x1fe
        jal  r7, byte            ; the same byte leaves zero
        beq  r6, 0, answer
        or   r0, r0, 0x10000
answer: push r0
        beq  r0, r0, next
write:  shr  r4, r0, 24
        jal  r7, tell
        li   r0, 0
        beq  r0, r0, answer
reset:  li   r0, 0
        push r0
        adv  6ms                 ; at least 11 ms until the next command
        adv  6ms
        beq  r0, r0, next

tell:   shl  r4, r4, 1           ; sends r4, and does not come back if nobody acknowledges
        or   r4, r4, 1
        add  r1, r7, 0
        jal  r7, byte
        and  r3, r5, 1
        li   r2, 0x20000
        beq  r3, 0, heard
        add  r0, r2, 0
        beq  r0, r0, answer
heard:  jr   r1

byte:   sync 32clk               ; nine bits of r4 out, the highest first, and what was on the wire into r5
        li   r5, 0
        li   r2, 9
bit:    shr  r3, r4, 8
        pin  DATA, r3
        adv  Q
        pin  SCK, SCK
        adv  Q
        in   r3
        adv  Q
        pin  SCK, 0
        adv  Q
        and  r3, r3, 1
        shl  r5, r5, 1
        or   r5, r5, r3
        shl  r4, r4, 1
        sub  r2, r2, 1
        bne  r2, 0, bit
        shr  r3, r5, 1           ; the checksum of the first eight: x8 + x5 + x4 + 1
        xor  r6, r6, r3
        li   r2, 8
crc:    and  r3, r6, 0x80
        shl  r6, r6, 1
        beq  r3, 0, same
        xor  r6, r6, 0x131
same:   sub  r2, r2, 1
        bne  r2, 0, crc
        jr   r7
