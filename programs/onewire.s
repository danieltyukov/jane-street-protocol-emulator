; 1-Wire bus master on p0 (open drain). A host word with bit 8 set is a reset and returns 0x100 if nobody answers,
; 0 if somebody does. Any other word is a byte: it is written while the bus is read, so 0xff reads a byte.
.clock 60MHz
.thread 0
next:   pop  r0
        sync 32clk
        and  r1, r0, 0x100
        beq  r1, 0, byte
        pin  1, 0
        adv  480us
        pin  1, 1
        adv  70us
        in   r1
        and  r1, r1, 1
        shl  r1, r1, 8
        push r1
        adv  430us
        beq  r0, r0, next
byte:   li   r2, 8
bit:    pin  1, 0
        and  r1, r0, 1
        bne  r1, 0, one
        adv  60us
        pin  1, 1
        adv  10us
        beq  r0, r0, shift
one:    adv  6us
        pin  1, 1
        adv  9us
        in   r1                  ; what the bus made of it, 15 us into the slot
        and  r1, r1, 1
        shl  r1, r1, 8
        or   r0, r0, r1
        adv  55us
shift:  shr  r0, r0, 1
        sub  r2, r2, 1
        bne  r2, 0, bit
        push r0
        beq  r0, r0, next
