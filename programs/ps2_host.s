; PS/2, the computer's side, for a keyboard or a mouse. p0 data, p1 clock, both open drain. The device makes the clock, 10 to
; 16.7 kHz.
; Host word, to thread 1: a byte for the device. Thread 0 returns 0x200 when it was acknowledged, and 0x300 when no clock or no
; acknowledge came. A byte from the device comes as it is, with bit 8 set when start bit, parity (odd) or stop bit are wrong, as
; 0x100 when the clock stopped halfway. After each byte the clock is held low until the chip has passed the word on, so that
; nothing gets lost.
.clock 60MHz
.equ DAT 0
.equ CLK 1
.equ PAUSE 200us                 ; longer than any bit
.equ ANSWER 15ms                 ; the device may take so long to begin
.data 0
todo:   .word 0                  ; a byte that waits to be sent, plus 0x100
.thread 0
        cfg  timed, 8 | CLK
        liw  r6, PAUSE
        li   r7, 0
        sync 32clk
        pin  1 << DAT | 1 << CLK, 1 << DAT | 1 << CLK
idle:   edge r1, fall, r6, look
        li   r2, 11
        li   r3, 0
        li   r5, 0               ; parity
bit:    adv  15us
        in   r4
        and  r4, r4, 1 << DAT
        xor  r5, r5, r4
        shl  r4, r4, 11
        or   r3, r3, r4
        shr  r3, r3, 1
        sub  r2, r2, 1
        beq  r2, 0, whole
        edge r1, fall, r6, short
        beq  r0, r0, bit
short:  sync 2us
        li   r3, 0
whole:  and  r4, r3, 0x401
        xor  r4, r4, 0x400       ; start bit 0, stop bit 1,
        or   r4, r4, r5          ; and with the stop bit an even number of ones
        shr  r0, r3, 1
        and  r0, r0, 0xff
        beq  r4, 0, tell
        or   r0, r0, 0x100
tell:   adv  10us
        pin  1 << CLK, 0         ; the device has to wait
        push r0
        sync 2us
        adv  100us
        ld   r0, [r7 + todo]
        bne  r0, 0, ask
        pin  1 << CLK, 1 << CLK
        beq  r0, r0, idle

look:   adv  r6
        ld   r0, [r7 + todo]
        beq  r0, 0, idle
        sync 2us
        pin  1 << CLK, 0
        adv  100us
ask:    st   r7, [r7 + todo]
        shr  r4, r0, 8           ; the 1 in bit 8 makes the parity odd
        xor  r4, r4, r0
        shr  r5, r4, 4
        xor  r4, r4, r5
        shr  r5, r4, 2
        xor  r4, r4, r5
        shr  r5, r4, 1
        xor  r4, r4, r5
        and  r4, r4, 1
        shl  r4, r4, 8
        and  r3, r0, 0xff
        or   r3, r3, r4
        or   r3, r3, 0x200       ; stop bit
        pin  1 << DAT, 0         ; request to send, which is the start bit too
        adv  5us
        pin  1 << CLK, 1 << CLK
        liw  r1, ANSWER
        edge r1, fall, r1, failed
        li   r2, 10
out:    adv  3us                 ; data changes while the clock is low
        pin  1 << DAT, r3
        shr  r3, r3, 1
        sub  r2, r2, 1
        edge r1, fall, r6, failed
        bne  r2, 0, out
        adv  15us
        in   r0                  ; low: acknowledged
        and  r0, r0, 1 << DAT
        shl  r0, r0, 8
        or   r0, r0, 0x200
        beq  r0, r0, tell
failed: sync 2us
        pin  1 << DAT, 1 << DAT
        li   r0, 0x300
        beq  r0, r0, tell

.thread 1
        li   r7, 0
more:   pop  r0
        or   r0, r0, 0x100
full:   ld   r1, [r7 + todo]
        bne  r1, 0, full
        st   r0, [r7 + todo]
        beq  r0, r0, more
