; MBus, the chip-to-chip bus of the University of Michigan (not the one for meters): the mediator, which makes the clock, as the
; sender of messages at 400 kHz. A ring: DATA and CLK go to the first member, DIN and CIN come from the last one.
; Host words: number of bytes with the address, then the bytes, four in a word and the first on top.
; The answer has the two control bits in 1:0 (2 received, 3 not received, 1 the receiver had no room, 0 broken off), and from bit 8
; on how many bits were sent, with the one in which a member stopped it. It is 4 if another node had a priority message, which
; resets the bus, and 5 if the ring is open.
; Messages of the members would have to pass a mediator within 10 ns, which a program cannot do.
.clock 60MHz
.equ HALF 1.25us
.equ HOLD 4clk                   ; data moves so long after the clock has fallen: before that it would look like a pulse
.equ DATA 1                      ; masks: p0 and p1 are outputs
.equ CLK 2
.equ DIN 2                       ; pin numbers, next to each other
.equ CIN 3
.thread 0
        sync 32clk
        pin  DATA | CLK, DATA | CLK
next:   pop  r7
        shl  r7, r7, 3
        li   r6, 0
        li   r3, 1               ; first control bit: the whole message was sent
        li   r2, 3               ; pulses that make an interjection
        sync 64clk
        pin  DATA, 0             ; ask for the bus. The mediator has the highest priority
        adv  HALF
        in   r0
        adv  HALF
        shr  r0, r0, DIN
        and  r0, r0, 1
        bne  r0, 0, open
        pin  CLK, 0              ; time for the others to wake up
        adv  4 * HALF
        jal  r1, rise            ; arbitration
        pin  CLK, 0
        adv  HALF
        jal  r1, rise            ; if data is 1 now, somebody has a priority message
        and  r4, r0, 1
        pin  CLK, 0              ; a reserved cycle
        adv  HALF
        jal  r1, rise
        beq  r4, 0, bit
        li   r3, 0
        li   r2, 7               ; its sender passes nothing on before it has seen three pulses itself
        beq  r0, r0, stop
bit:    beq  r6, r7, stop
        and  r0, r6, 31
        bne  r0, 0, have
        pop  r5
        sync 64clk
have:   shr  r0, r5, 31
        shl  r5, r5, 1
        pin  CLK, 0              ; clock low, then the next bit
        adv  HOLD
        pin  DATA, r0
        adv  HALF - HOLD
        jal  r1, rise
        add  r6, r6, 1
        beq  r0, 0, bit
        beq  r0, 1, bit
        pin  CLK, 0              ; the clock does not come back: a member wants to stop this. One more cycle
        adv  HALF
        jal  r1, rise
stop:   pin  DATA, DATA          ; pulses on data while the clock is high
        adv  HALF
pulse:  pin  DATA, 0
        adv  HALF
        pin  DATA, DATA
        adv  HALF
        sub  r2, r2, 1
        bne  r2, 0, pulse
        pin  CLK, 0
        adv  HALF
        jal  r1, rise
        jal  r1, control
        add  r5, r0, 0
        jal  r1, control
        shl  r5, r5, 1
        or   r5, r5, r0
        pin  CLK, 0              ; back to rest
        adv  HOLD
        pin  DATA, DATA
        adv  HALF - HOLD
        jal  r1, rise
        beq  r3, 0, lost
        shl  r0, r6, 8
        or   r5, r5, r0
tell:   add  r6, r6, 31          ; the host has sent the whole message: drop the words that were not needed
        and  r6, r6, -32
drop:   bge  r6, r7, done
        pop  r0
        add  r6, r6, 32
        beq  r0, r0, drop
done:   push r5
        beq  r0, r0, next
lost:   li   r5, 4
        beq  r0, r0, tell
open:   pin  DATA, DATA
        li   r5, 5
        beq  r0, r0, tell

rise:   pin  CLK, CLK            ; clock high for half a period. r0: data in bit 0 and the clock in bit 1 as they came around before
        gett r0
        sub  r0, r0, 8clk
        sett r0
        in   r0
        adv  HALF + 8clk
        shr  r0, r0, DIN
        and  r0, r0, 3
        jr   r1

control: pin CLK, 0              ; a control bit: pass on what comes around, because the receiver drives it
        adv  HOLD
        pin  DATA, r3
        adv  21clk
        in   r0
        shr  r0, r0, DIN
        adv  33clk
        pin  DATA, r0
        and  r0, r0, 1
        adv  HALF - HOLD - 54clk
        pin  CLK, CLK
        adv  HALF
        jr   r1
