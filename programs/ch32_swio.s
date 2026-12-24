; The one-wire debug port (SWIO, SDI) of WCH's CH32V003, the debugger's side, on p0 (open drain with a pull-up).
; Host words: bits 6:0 a register of the debug module, and bit 7 to write it, with the value in the next word. Without bit 7
; the value read comes back. Bit 8 alone resets the port. All ones after a reset mean that the chip's output is still off:
; it has to be switched on by writing 0x5aa50400 to registers 0x7e and 0x7d.
; The port counts in T = 125 ns. The wire is low for 1 to 4 T for a 1, for 6 to 64 T for a 0, and high in between for 1 to 16 T.
; To read, the debugger sends ones, and the chip holds the wire low for longer to make them zeros.
.clock 60MHz
.equ BIT 1.5us                   ; high, then low
.equ ONE 250ns                   ; low part
.equ ZERO 1us
.equ LOOK 625ns                  ; from the fall to the sample when reading
.equ STOP 3.5us                  ; more than 18 T, and the rest of the chip's last zero
.thread 0
        cfg  data, 0
        cfg  code, 3
        cfg  period, BIT
        cfg  high1, BIT - ONE
        cfg  timed, 0
        sync 32clk
        pin  1, 1
        adv  STOP
next:   pop  r0
        and  r1, r0, 0x100
        bne  r1, 0, reset
        cfg  high0, BIT - ZERO
        shl  r2, r0, 1           ; a 1 to start, seven bits of address, and 1 for a write
        and  r2, r2, 0xfe
        shr  r1, r0, 7
        or   r2, r2, r1
        or   r2, r2, 0x100
        beq  r1, 0, read
        pop  r3
        sync 32clk
        sendm r2, 9
        sendm r3, 32
        beq  r0, r0, stop
read:   sync 32clk
        sendm r2, 9
        li   r3, -1
        cfg  high0, BIT - ONE + 2 * LOOK ; no zeros now: this only moves the samples, which lie between high0 and high1
        bothm r3, 32
        pin  1, 1
        adv  STOP
        get  r3
        push r3
        beq  r0, r0, next
stop:   pin  1, 1
        adv  STOP
        beq  r0, r0, next
reset:  sync 32clk
        pin  1, 0
        adv  34us                ; more than 256 T
        beq  r0, r0, stop
