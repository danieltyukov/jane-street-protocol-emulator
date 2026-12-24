; AM2302 (DHT22) humidity and temperature sensor on p0, open drain. The chip is the sensor.
; Host word: humidity in tenths of a percent in the high half, temperature in tenths of a degree in the low half.
.clock 60MHz
.thread 0
        cfg  timed, 8 | 0
        liw  r7, 100ms
        liw  r6, 0.8ms           ; the shortest request
        pop  r0
        shr  r1, r0, 8           ; checksum: the four bytes added up
        add  r5, r0, r1
        shr  r1, r0, 16
        add  r5, r5, r1
        shr  r1, r0, 24
        add  r5, r5, r1
again:  sync 0
idle:   edge r1, fall, r7, again
        edge r2, rise, r7, again
        sub  r2, r2, r1
        blt  r2, r6, idle
        adv  30us
        pin  1, 0
        adv  80us
        pin  1, 1
        adv  80us
        add  r2, r0, 0
        li   r4, 32
        jal  r3, bits
        shl  r2, r5, 24
        li   r4, 8
        jal  r3, bits
        pin  1, 0
        adv  50us
        pin  1, 1
        adv  10us
        beq  r0, r0, idle
bits:   pin  1, 0                ; r4 bits of r2, highest first
        adv  50us
        pin  1, 1
        adv  26us
        bge  r2, 0, zero
        adv  44us
zero:   shl  r2, r2, 1
        sub  r4, r4, 1
        bne  r4, 0, bits
        jr   r3
