; HX711, a 24-bit converter for scales. p0 PD_SCK, p1 DOUT (an input).
; The host sends one word for each reading: the number of clock pulses, which chooses what the converter measures next.
; 25: channel A with a gain of 128, 26: channel B with 32, 27: channel A with 64. The chip waits until the converter has a
; new value, reads it and returns it with its sign, -0x800000 to 0x7fffff.
; 0 turns the converter off after the present measurement, until the next word comes, and has no answer.
.clock 60MHz
.equ SCK 1
.equ DOUT 2
.thread 0
        cfg  period, 2us
        cfg  clock, 8 | 0 | 1 << 5       ; high in the first half of a bit, low in the second
        cfg  data, 1                     ; only the clock matters: DOUT stays an input
        cfg  timed, 1 << 4
        li   r6, -1
        sync 64clk
        pin  SCK, 0
next:   pop  r0
        sync 64clk
        pin  SCK, 0
ready:  sync 0
        in   r1
        and  r1, r1, DOUT
        bne  r1, 0, ready
        sync 64clk
        beq  r0, 0, off                  ; not before: until then more pulses would change the choice
        bothm r6, 24                     ; each bit is read 1 us after the rise that brought it
        sub  r0, r0, 24
more:   send r6, 1
        sub  r0, r0, 1
        bne  r0, 0, more
        get  r1
        shl  r1, r1, 8
        sar  r1, r1, 8
        push r1
        wait 0
        beq  r0, r0, next
off:    adv  2us
        pin  SCK, SCK
        adv  70us                        ; it notices after 60
        beq  r0, r0, next
