; Spy-Bi-Wire, the two-wire JTAG of TI's MSP430: the programmer's side. p0 SBWTDIO, which is also the chip's reset (pad mode 3,
; direction on p1), p2 SBWTCK. Every JTAG clock takes three time slots on the data wire: TMS, TDI and, from the chip, TDO.
; Host words:
;   0x100            connect, and reset the JTAG state machine
;   0x200            disconnect: the chip runs
;   n, data          shift n bits (1 to 32) through the data register, highest first, and return what came out
;   0x40 | 8, code   the same through the instruction register. It wants the lowest bit first, so reverse the code
; The clock must not stay low for more than 7 us, or the chip leaves this mode. It is high while the program waits.
.clock 60MHz
.equ SLOT 500ns
.equ DIO 1
.equ DRIVE 2
.equ CK 4
.thread 0
        cfg  period, SLOT
        cfg  data, 0
        cfg  clock, 16 | 8 | 2   ; high, then low: the chip takes TMS and TDI when it falls
        cfg  timed, 7
next:   pop  r0
        sync 64clk
        and  r1, r0, 0x300
        bne  r1, 0, leave
        and  r2, r0, 63
        pop  r4
        li   r3, 32
        sub  r3, r3, r2
        shl  r4, r4, r3          ; the first bit is now on top
        li   r1, 3               ; TMS in bit 0, TDI in bit 1, which stays high outside of the shift: it is the CPU's clock
        jal  r7, tick            ; Select-DR
        and  r3, r0, 0x40
        beq  r3, 0, enter
        jal  r7, tick            ; Select-IR
enter:  li   r1, 2
        jal  r7, tick            ; Capture
        jal  r7, tick            ; Shift
        li   r5, 0
shift:  shr  r1, r4, 30
        and  r1, r1, 2
        shl  r4, r4, 1
        sub  r2, r2, 1
        bne  r2, 0, more
        or   r1, r1, 1           ; the last bit goes with the step to Exit1
more:   jal  r7, tick
        shl  r5, r5, 1
        or   r5, r5, r6
        bne  r2, 0, shift
        li   r1, 3
        jal  r7, tick            ; Update
        li   r1, 2
        jal  r7, tick            ; Run-Test/Idle
        push r5
        beq  r0, r0, next

leave:  pin  DIO | DRIVE | CK, DIO | DRIVE
        adv  110us               ; 100 us low end the mode
        and  r1, r0, 0x100
        beq  r1, 0, next
        pin  CK, CK
        adv  2us                 ; at least 1 us
        pin  CK, 0               ; one clock with the data wire high chooses two wires and not four
        adv  SLOT
        pin  CK, CK
        adv  SLOT
        li   r1, 3
        li   r2, 6
reset:  jal  r7, tick
        sub  r2, r2, 1
        bne  r2, 0, reset
        li   r1, 2
        jal  r7, tick            ; Run-Test/Idle
        beq  r0, r0, next

tick:   sync 32clk               ; one JTAG clock with r1. TDO in r6
        pin  DRIVE, DRIVE
        send r1, 2
        pin  DRIVE, 0
        adv  SLOT / 2
        pin  CK, 0
        adv  SLOT
        in   r6                  ; the chip drives the wire while the clock is low
        and  r6, r6, 1
        adv  SLOT
        pin  CK, CK
        adv  SLOT / 2
        jr   r7
