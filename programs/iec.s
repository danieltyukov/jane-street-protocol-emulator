; Commodore serial bus, the computer's side. p0 CLK, p1 DATA, p2 ATN, all open drain.
; Host words: bits 7:0 a byte, 8: it is a command (ATN low), 9: it is the last byte (EOI).
; It answers 0 when a device took the byte and 1 when nobody was there.
.clock 60MHz
.equ CLK 1
.equ DATA 2
.equ ATN 4
.thread 0
        cfg  timed, 1 << 4 | 8 | 1
        liw  r6, 5ms
        sync 32clk
        pin  CLK | DATA | ATN, CLK | DATA | ATN
next:   pop  r0
        and  r1, r0, 0x100
        xor  r1, r1, 0x100
        shr  r1, r1, 6                    ; ATN low for a command
        or   r1, r1, DATA
        sync 32clk
        pin  CLK | DATA | ATN, r1
        adv  1ms
        in   r1                           ; a device holds DATA low from here on
        and  r1, r1, DATA
        bne  r1, 0, nobody
        sync 32clk
        pin  CLK, CLK                     ; ready to send
        edge r1, rise, r6, nobody         ; ready to receive
        and  r1, r0, 0x200
        beq  r1, 0, bits
        edge r1, fall, r6, nobody         ; we wait, it understands that the end is near and says so
        edge r1, rise, r6, nobody
bits:   adv  40us
        li   r2, 8
bit:    and  r1, r0, 1
        shl  r1, r1, 1
        pin  CLK | DATA, r1
        adv  70us
        pin  CLK, CLK
        adv  20us
        shr  r0, r0, 1
        sub  r2, r2, 1
        bne  r2, 0, bit
        pin  CLK | DATA, DATA
        adv  1us
        edge r1, fall, r6, nobody         ; it has the byte
        li   r1, 0
        push r1
        adv  100us
        beq  r0, r0, next
nobody: li   r1, 1
        push r1
        sync 32clk
        pin  CLK | DATA | ATN, CLK | DATA | ATN
        beq  r0, r0, next
