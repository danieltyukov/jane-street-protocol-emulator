; Apple Desktop Bus, the computer's side: asks the keyboards and mice of older Macintoshes. One open-drain wire on p0.
; Host word: the command in 7:0, that is the device's address, two bits for the kind (3 Talk, 2 Listen) and the register. For a
; Listen also bit 8, and the register's new value in 31:16.
; Every command returns a word: bit 17 when some device asked for service, bit 16 when the one that was asked has answered, and
; then its register in 15:0. -1: the wire stayed low, or an answer broke off.
.clock 60MHz
.equ CELL 100us                  ; a bit is low for 35 % of it for a 1 and for 65 % for a 0, then high
.thread 0
        cfg  timed, 8
        liw  r6, CELL
        liw  r7, 400us           ; longer than anything a device may do
        sync 32clk
        pin  1, 1
next:   pop  r0
        sync 64clk
        adv  CELL                ; the last bit of what was before may still be going on
        pin  1, 0                ; attention
        adv  800us
        pin  1, 1                ; sync
        adv  65us
        shl  r1, r0, 24
        li   r2, 8
        jal  r5, send
        gett r3
        edge r1, rise, r7, wrong ; the wire rises when we let go, unless a device holds it to ask for service
        sub  r3, r1, r3
        shr  r3, r3, 12
        li   r4, 0
        blt  r3, 30us / 4096, calm
        li   r4, 0x20000
calm:   and  r2, r0, 0x100
        bne  r2, 0, listen
        edge r1, fall, r7, none
        li   r0, 0
        li   r2, 17              ; the start bit, which is a 1, and the register
bit:    edge r3, rise, r7, wrong
        sub  r5, r3, r1
        edge r1, fall, r7, wrong
        sub  r3, r1, r3
        shl  r0, r0, 1
        bge  r5, r3, zero        ; longer low than high, however fast or slow the device is
        or   r0, r0, 1
zero:   sub  r2, r2, 1
        bne  r2, 0, bit
        edge r3, rise, r7, wrong ; the end of the stop bit
        or   r4, r4, r0
        and  r0, r0, 0x10000
        beq  r0, 0, wrong
none:   push r4
        beq  r0, r0, next
wrong:  li   r4, -1
        push r4
        beq  r0, r0, next

listen: adv  200us
        shr  r1, r0, 1           ; a start bit in front of the register
        li   r2, 1
        shl  r2, r2, 31
        or   r1, r1, r2
        li   r2, 17
        jal  r5, send
        wait 0
        push r4
        beq  r0, r0, next

send:   li   r3, 65us            ; r2 bits of r1, the highest first, and a stop bit
        bge  r1, 0, low
        li   r3, 35us
low:    pin  1, 0
        adv  r3
        pin  1, 1
        sub  r3, r6, r3
        adv  r3
        shl  r1, r1, 1
        sub  r2, r2, 1
        bne  r2, 0, send
        pin  1, 0
        adv  70us
        pin  1, 1
        jr   r5
