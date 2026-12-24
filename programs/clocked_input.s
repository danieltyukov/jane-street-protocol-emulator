; Receives serial data together with its clock: p0 data, p1 clock, p7 valid. Data is read on the rising edge, highest bit first.
; Every WIDTH bits go to the host as a word. Edges at which valid is low do not count; left open, valid is high.
; The other side has a clock of its own, up to 3 MHz. It may run all the time or only with the data, and words may follow each
; other without a pause. Within a word it has to be steady and within 1 % of RATE: only the first edge is looked at, and from its
; time, which is known to a fraction of a clock, the chip places the other samples. (For a clock four times as fast that never
; stops see ac97.s.) The chip keeps four words for the host. If the host falls further behind, the lost flag tells.
.clock 60MHz
.equ RATE 3000000
.equ WIDTH 32                    ; 2 to 32
.equ BIT baud(RATE)
.equ DATA 0
.equ CLK 1
.equ VALID 7                     ; the highest pin, so that one comparison tells
.thread 0
        cfg  timed, CLK | 8 | DATA << 4
        cfg  period, BIT
        liw  r7, 100ms
        sync 0
word:   edge r1, rise, r7, still
        in   r2                  ; the first bit, and valid
        bltu r2, 1 << VALID, word
        adv  BIT / 2
        recvm WIDTH - 1          ; the others, each a whole number of bits after the first edge
        shr  r2, r2, DATA
        and  r2, r2, 1
        shl  r2, r2, WIDTH - 1
        get  r0
        or   r0, r0, r2
        push r0
        beq  r0, r0, word
still:  adv  r7
        beq  r0, r0, word
