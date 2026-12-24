; I2C target: a memory of 128 bytes like a 24C01, at up to 400 kHz. p0 SCL, p1 SDA, both open drain.
; The first byte written sets the address, the others are stored. Reading goes on from there.
; The contents are the low bytes of data memory words 0 to 127, which the host can fill and read at any time.
.clock 60MHz
.equ SCL 0
.equ SDA 1
.equ ADDRESS 0x50
.equ STARTED 0xff                ; word in data memory: a start condition has been seen

.thread 1                        ; a start condition is a fall of SDA while SCL is high
        cfg  timed, 8 | SDA
        liw  r7, 100ms
        li   r1, 1
        li   r2, 0
quiet:  sync 0
watch:  edge r6, fall, r7, quiet
        in   r3
        and  r3, r3, 1 << SCL
        beq  r3, 0, watch
        st   r1, [r2 + STARTED]
        beq  r0, r0, watch

.thread 0
        cfg  timed, 8 | SCL
        liw  r7, 100ms
        li   r2, 0
        li   r3, 0               ; address in the memory
        st   r2, [r2 + STARTED]
lost:   sync 0
idle:   edge r6, fall, r7, lost
        ld   r1, [r2 + STARTED]
        beq  r1, 0, idle
start:  st   r2, [r2 + STARTED]
        jal  r5, byte
        shr  r1, r0, 1
        bne  r1, ADDRESS, idle
        jal  r5, ack
        and  r1, r0, 1
        bne  r1, 0, read
        jal  r5, free
        jal  r5, byte
        and  r3, r0, 0x7f
        jal  r5, ack
        jal  r5, free
write:  jal  r5, byte
        st   r0, [r3 + 0]
        add  r3, r3, 1
        and  r3, r3, 0x7f
        jal  r5, ack
        jal  r5, free
        beq  r0, r0, write

read:   ld   r0, [r3 + 0]
        add  r3, r3, 1
        and  r3, r3, 0x7f
        li   r4, 8
out:    shr  r1, r0, 7 - SDA
        jal  r5, drive
        shl  r0, r0, 1
        edge r6, rise, r7, lost
        edge r6, fall, r7, lost
        sub  r4, r4, 1
        bne  r4, 0, out
        jal  r5, free
        edge r6, rise, r7, lost
        in   r1                  ; the controller's acknowledge asks for another byte
        edge r6, fall, r7, lost
        and  r1, r1, 1 << SDA
        beq  r1, 0, read
        jal  r5, free
        beq  r0, r0, idle

; eight bits into r0. Ends at the fall of SCL after the last one, or at `start`.
byte:   li   r4, 8
        li   r0, 0
bit:    edge r6, rise, r7, lost
        in   r1
        shr  r1, r1, SDA
        and  r1, r1, 1
        shl  r0, r0, 1
        or   r0, r0, r1
        edge r6, fall, r7, lost
        ld   r1, [r2 + STARTED]
        bne  r1, 0, start
        sub  r4, r4, 1
        bne  r4, 0, bit
        jr   r5

; SDA changes 0.3 us after SCL's fall, or as soon as possible
free:   li   r1, 1 << SDA
drive:  adv  0.3us
        sync 14clk
        pin  1 << SDA, r1
        jr   r5
ack:    li   r1, 0
        adv  0.3us
        sync 14clk
        pin  1 << SDA, r1
        edge r6, rise, r7, lost
        edge r6, fall, r7, lost
        jr   r5
