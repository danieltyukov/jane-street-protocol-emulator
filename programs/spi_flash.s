; SPI target in mode 0: a serial flash, up to 400 kHz (the first bit of an answer is the hard one). It knows 9f (identify), 05 (status) and 03 (read).
; p0 data in, p1 clock, p2 data out (tri-state), p3 enables p2, p4 select, low while active.
; The contents are data memory, four bytes to a word, lowest byte first. The host can change it at any time.
; The select line is looked at every microsecond, so it has to stay high for longer than that between commands.
.clock 60MHz
.equ DI 0
.equ CLK 1
.equ DO 2
.equ ON 3
.equ CS 4
.equ IDENTITY 0x1640ef           ; first byte lowest: ef 40 16, a 32 Mbit part
.thread 0
        cfg  timed, 8 | CLK
        li   r7, 1us
        liw  r5, IDENTITY
        sync 32clk
        pin  1 << ON | 1 << DO, 1 << DO
idle:   sync 0                   ; wait for the select line
        in   r1
        and  r1, r1, 1 << CS
        bne  r1, 0, idle
        li   r3, 8
        jal  r2, bits            ; the command
        li   r4, 0x9f
        beq  r0, r4, ident
        beq  r0, 5, status
        bne  r0, 3, ignore
        li   r3, 24
        jal  r2, bits            ; the address
        add  r4, r0, 0
next:   shr  r1, r4, 2
        ld   r0, [r1 + 0]
        and  r1, r4, 3
        shl  r1, r1, 3
        shr  r0, r0, r1
        add  r4, r4, 1
        jal  r2, answer
        beq  r0, r0, next
status: li   r0, 0               ; never busy
        jal  r2, answer
        beq  r0, r0, status
ident:  add  r0, r5, 0
        jal  r2, answer
        shr  r0, r5, 8
        jal  r2, answer
        shr  r0, r5, 16
        jal  r2, answer
ignore: sync 0
        in   r1
        and  r1, r1, 1 << CS
        beq  r1, 0, ignore
        beq  r0, r0, done

; r3 bits into r0, highest first. Ends at the clock's last rise.
bits:   li   r0, 0
bit:    edge r6, rise, r7, quiet
        in   r1
        and  r6, r1, 1 << CS
        bne  r6, 0, done         ; deselected in the middle
        and  r1, r1, 1 << DI
        shl  r0, r0, 1
        or   r0, r0, r1
        sub  r3, r3, 1
        bne  r3, 0, bit
        jr   r2
quiet:  adv  r7                  ; nothing came until T + r7: go on exactly there, so that no edge gets lost
        in   r1
        and  r1, r1, 1 << CS
        bne  r1, 0, done
        beq  r0, r0, bit

; the low byte of r0, highest bit first, each bit after a fall of the clock. Every bit is ready before its edge.
answer: li   r3, 8
        shl  r0, r0, 24
shift:  shr  r1, r0, 31 - DO
        and  r1, r1, 1 << DO
        or   r1, r1, 1 << ON
        shl  r0, r0, 1
clock:  edge r6, fall, r7, still
        sync 14clk
        pin  1 << ON | 1 << DO, r1
        sub  r3, r3, 1
        bne  r3, 0, shift
        jr   r2
still:  adv  r7
        in   r6
        and  r6, r6, 1 << CS
        bne  r6, 0, done
        beq  r0, r0, clock
done:   sync 14clk
        pin  1 << ON, 0
        beq  r0, r0, idle
