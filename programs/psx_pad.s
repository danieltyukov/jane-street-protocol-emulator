; Reads a PlayStation controller, as the console does: p0 command, p1 clock, p2 data from the pad, p3 select, p4 acknowledge.
; Data and acknowledge are open drain and need a pull-up. Bytes go both ways at 250 kHz, lowest bit first.
; Host word: the two bytes for the motors in 15:0, 0 if there are none. The chip sends 01 42 00 and these two, and returns what
; the pad says in words of 16 bits: first what it is, 0x5a41 for a digital pad and 0x5a73 for one with sticks, then the buttons,
; 0 when pressed, then the sticks, right one first, with x in 7:0 and y in 15:8.
; The number of words after the first is in its bits 3:0. If the pad does not acknowledge a byte, -1 comes and nothing after it.
.clock 60MHz
.equ CMD 0
.equ CLK 1
.equ DAT 2
.equ SEL 3
.equ ACK 4
.thread 0
        cfg  period, baud(250000)
        cfg  data, CMD
        cfg  clock, CLK | 8 | 1 << 4 | 1 << 5     ; rests high, falls at the start of a bit and rises in the middle
        cfg  timed, ACK | 8 | DAT << 4
        liw  r5, 100us
        sync 32clk
        pin  1 << CMD | 1 << CLK | 1 << SEL, 1 << CMD | 1 << CLK | 1 << SEL
next:   pop  r0
        and  r0, r0, 0xffff
        li   r1, 0x4201
        li   r4, 0               ; words to come. Not known yet
        sync 64clk
        pin  1 << SEL, 0
        adv  20us
        jal  r7, byte            ; the address. Nobody answers before it
word:   jal  r7, swap
        add  r3, r2, 0
        jal  r7, swap
        shl  r2, r2, 8
        or   r3, r3, r2
        push r3
        bne  r4, 0, count
        add  r1, r0, 0
        sub  r4, r3, 1           ; 0 stands for 16
        and  r4, r4, 15
        add  r4, r4, 2
count:  sub  r4, r4, 1
        bne  r4, 0, word
end:    adv  10us
        sync 32clk
        pin  1 << SEL | 1 << CMD, 1 << SEL | 1 << CMD
        adv  20us
        beq  r0, r0, next
none:   li   r3, -1
        push r3
        beq  r0, r0, end

swap:   edge r2, fall, r5, none  ; the pad has taken the last byte and wants the next
        edge r2, rise, r5, none
        adv  2us
byte:   sync 32clk
        both r1, 8
        shr  r1, r1, 8
        get  r2
        jr   r7
