; ATxmega programming interface PDI, host side, 1 MHz. p0 clock (the chip's reset pin), p1 data (open drain).
; Host words: a byte to send in 7:0. Bit 8: receive a byte instead. Bit 9: switch the interface on.
; It answers to bit 8 only: byte in 7:0, its parity in 8, stop bits in 10:9, or 0 if nothing came.
.clock 60MHz
.thread 0
        cfg  period, 1us
        cfg  data, 1
        cfg  clock, 8 | 0
        cfg  timed, 1 << 4
        sync 32clk
        pin  3, 2
next:   pop  r0
        and  r1, r0, 0x200
        bne  r1, 0, enable
        and  r1, r0, 0x100
        bne  r1, 0, receive
        and  r0, r0, 0xff
        shr  r1, r0, 4                    ; even parity
        xor  r1, r1, r0
        shr  r2, r1, 2
        xor  r1, r1, r2
        shr  r2, r1, 1
        xor  r1, r1, r2
        and  r1, r1, 1
        shl  r1, r1, 9
        shl  r0, r0, 1
        or   r0, r0, r1
        or   r0, r0, 0xc00                ; two stop bits
        sync 32clk
        send r0, 12
        beq  r0, r0, next
enable: sync 32clk
        adv  2us                          ; the clock pin low this long ends its life as a reset pin
        li   r0, -1
        send r0, 20
        beq  r0, r0, next
receive: li  r1, -1
        li   r2, 200
        li   r3, 0
        sync 32clk
start:  both r1, 1                        ; clock until there is a start bit
        get  r0
        sync 32clk
        beq  r0, 0, byte
        sub  r2, r2, 1
        bne  r2, 0, start
        push r3
        beq  r0, r0, next
byte:   both r1, 11
        get  r3
        push r3
        beq  r0, r0, next
