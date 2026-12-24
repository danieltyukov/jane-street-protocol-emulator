; HD44780 character display in 4-bit mode. D4 to D7 on p0 to p3 (open drain, pulled up), RS on p4, R/W on p5, E on p6.
; Start it 40 ms after the display got its supply. It sets the display up as the data sheet says, for a supply from 2.7 V on:
; 4 bits, two lines, cleared, on, writing from left to right.
; Host words: bits 7:0 a byte, bit 8 RS (1: a character, 0: an instruction), bit 9 read a byte instead. Every word is answered
; once the display is ready for the next one: with the byte read, 0 after a write, or -1 if it stays busy for 5 ms.
.clock 60MHz
.equ RS 0x10
.equ RW 0x20
.equ E 0x40
.equ LOOKS 1300                  ; at the busy flag, 3.9 us each
.data 0
setup:  .word 0x28, 0x08, 0x01, 0x06, 0x0c, 0        ; two lines, off, clear, to the right, on
.thread 0
        li   r6, 0
        sync 64clk
        pin  E, 0
        adv  500ns
        li   r0, 3               ; three times "8 bits": whatever it was before, it understands the last one
        pin  RS | RW | 15, r0
        jal  r5, strobe
        adv  4.2ms
        jal  r5, strobe
        adv  120us
        jal  r5, strobe
        adv  60us
        li   r0, 2               ; 4 bits, the last instruction with only one half
        pin  15, r0
        jal  r5, strobe
each:   jal  r7, ready
        ld   r0, [r6 + setup]
        add  r6, r6, 1
        beq  r0, 0, next
        jal  r4, byte
        beq  r0, r0, each

next:   pop  r0
        sync 64clk
        li   r6, 0
        and  r1, r0, 0x200
        beq  r1, 0, write
        or   r0, r0, 0xff        ; leaves the lines to the display
        jal  r4, byte
        and  r6, r2, 0xff
        beq  r0, r0, tell
write:  jal  r4, byte
tell:   jal  r7, ready
        push r6
        beq  r0, r0, next

ready:  li   r3, LOOKS
look:   li   r0, 0x2ff
        jal  r4, byte
        and  r2, r2, 0x80
        beq  r2, 0, free
        sub  r3, r3, 1
        bne  r3, 0, look
        li   r6, -1
        push r6
        beq  r0, r0, next
free:   adv  8us                 ; the address counter follows the busy flag 1.5 clocks later, up to 7.9 us
        jr   r7

byte:   shr  r1, r0, 4           ; both halves of r0, the high one first. What the lines show goes to r2
        pin  RS | RW | 15, r1
        jal  r5, strobe
        pin  15, r0
        jal  r5, strobe
        jr   r4

strobe: adv  200ns
        pin  E, E
        adv  450ns
        in   r1                  ; the display has had 450 ns to answer, it needs 360
        and  r1, r1, 15
        shl  r2, r2, 4
        or   r2, r2, r1
        sync 16clk
        pin  E, 0
        adv  800ns               ; time for the instructions up to the next half
        jr   r5
