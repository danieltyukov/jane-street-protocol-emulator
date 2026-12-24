; Signature analyser after the HP 5004A: finds faults in a digital board by the checksum of a signal.
; p0 START, p1 STOP, p2 CLOCK, p3 DATA, all inputs, sampled at falling clock edges up to 500 kHz.
; It gives the host the 16-bit register each time the gate closes.
.clock 60MHz
.thread 0
        cfg  timed, 8 | 2
        liw  r7, 100ms
        li   r3, 0                        ; the pins at the clock edge before
        li   r5, 0                        ; the gate is open
        sync 0
next:   edge r0, fall, r7, idle
        in   r1
        bne  r5, 0, open
        and  r2, r1, 1
        beq  r2, 0, keep
        and  r2, r3, 1
        bne  r2, 0, keep
        li   r5, 1                        ; START has risen
        li   r4, 0
        beq  r0, r0, shift
open:   and  r2, r1, 2
        beq  r2, 0, shift
        and  r2, r3, 2
        bne  r2, 0, shift
        li   r5, 0                        ; STOP has risen
        push r4
        beq  r0, r0, keep
shift:  shr  r2, r4, 4                    ; x^16 + x^12 + x^9 + x^7 + 1
        xor  r2, r2, r4
        shr  r6, r4, 7
        xor  r2, r2, r6
        shr  r6, r4, 9
        xor  r2, r2, r6
        shr  r6, r1, 3
        xor  r2, r2, r6
        shl  r2, r2, 31
        shr  r2, r2, 16
        shr  r4, r4, 1
        or   r4, r4, r2
keep:   add  r3, r1, 0
        beq  r0, r0, next
idle:   sync 0
        beq  r0, r0, next
