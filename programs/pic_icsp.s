; In-circuit serial programming of the PIC16F182x and PIC12F1822 families, entered at low voltage: the programmer's side, 1 MHz.
; p0 ICSPDAT (pad mode 3, direction on p1), p2 ICSPCLK, p3 MCLR (open drain).
; A host word is one command: bits 5:0 the command, bits 21:8 its data, and bits 31:24 how long to wait afterwards, in steps of
; 68 us, for the commands that program or erase. The two commands that read, 0x04 and 0x05, return a word.
; 0x40 instead: hold the chip in reset and send the key that lets the programmer in. 0x80: let the chip go.
; All goes lowest bit first. Data changes when the clock rises and is taken when it falls.
.clock 60MHz
.equ BIT 1us
.equ DLY 1.5us                   ; at least 1 us between a command, its data and the next command
.equ KEY 0x4d434850              ; "MCHP"
.equ DAT 1
.equ DRIVE 2
.equ CLK 4
.equ MCLR 8
.thread 0
        cfg  period, BIT
        cfg  data, 0
        cfg  clock, 32 | 8 | 2
        cfg  timed, 0 << 4 | 7
        li   r7, 0
        sync 32clk
        pin  DAT | DRIVE | CLK | MCLR, MCLR
next:   pop  r0
        sync 64clk
        and  r1, r0, 0x40
        bne  r1, 0, enter
        and  r1, r0, 0x80
        bne  r1, 0, leave
        pin  DRIVE, DRIVE
        send r0, 6
        and  r1, r0, 0x3e
        beq  r1, 4, read
        and  r1, r0, 0x3c
        bne  r1, 0, done
        adv  DLY                 ; commands 0, 2 and 3 take data: a zero, 14 bits, a zero
        shr  r1, r0, 7
        and  r1, r1, 0x7ffe
        send r1, 16
done:   adv  DLY
        shr  r1, r0, 24
        shl  r1, r1, 20
        adv  r1
        beq  r0, r0, next
read:   pin  DRIVE, 0
        adv  DLY
        both r7, 16
        get  r1
        shr  r1, r1, 1
        and  r1, r1, 0x3fff
        push r1
        beq  r0, r0, done
enter:  pin  DRIVE | DAT, DRIVE
        adv  1us
        pin  MCLR, 0
        adv  260us               ; at least 250 us
        liw  r1, KEY
        send r1, 32
        send r7, 1               ; the 33rd clock
        beq  r0, r0, done
leave:  pin  MCLR | DRIVE, MCLR
        beq  r0, r0, done
