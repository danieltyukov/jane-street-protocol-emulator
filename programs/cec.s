; HDMI consumer electronics control on p0, open drain. Host words: bits 7:0 a byte, bit 8 last byte of the message,
; bit 9 start first. The level during each acknowledge slot goes back to the host (0: somebody acknowledged).
.clock 60MHz
.thread 0
next:   pop  r0
        sync 64clk
        and  r1, r0, 0x200
        beq  r1, 0, byte
        pin  1, 0                ; start
        adv  3.7ms
        pin  1, 1
        adv  0.8ms
byte:   shr  r5, r0, 8           ; the bits in the order they go: eight of data, then end of message
        and  r5, r5, 1
        and  r0, r0, 0xff
        shl  r0, r0, 1
        or   r0, r0, r5
        li   r4, 9
bit:    sub  r4, r4, 1
        shr  r2, r0, r4
        and  r2, r2, 1
        pin  1, 0
        beq  r2, 0, zero
        adv  0.6ms
        pin  1, 1
        adv  1.8ms
        bne  r4, 0, bit
        beq  r0, r0, ack
zero:   adv  1.5ms
        pin  1, 1
        adv  0.9ms
        bne  r4, 0, bit
ack:    pin  1, 0
        adv  0.6ms
        pin  1, 1
        adv  0.45ms
        in   r1
        and  r1, r1, 1
        push r1
        adv  1.35ms
        beq  r0, r0, next
