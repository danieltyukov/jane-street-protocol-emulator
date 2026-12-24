; GameCube or N64 controller on p0 (open drain). It answers the console within a few us from data memory, which the host
; fills and may change at any time, in the order of the wire and with the first bit on top:
; words 0 and 1: buttons and sticks (an N64 controller has only word 0). Word 2: the two bytes that end the GameCube's answer
; about the rest positions. Word 3: what the controller is. The chip writes the poll's mode and the motor's state into word 4.
.clock 60MHz
.equ GAMECUBE 1                  ; 0: N64
.equ POLL 1 + 0x3f * GAMECUBE    ; the command that asks for buttons and sticks
.equ STATE 32 + 32 * GAMECUBE    ; bits in the answer
.equ STOP 2us - 1us * GAMECUBE   ; low part of the bit that ends an answer
.thread 0
        cfg  timed, 8
        liw  r5, 4us             ; a bit
        liw  r7, 20us            ; a pause this long ends whatever was going on
        li   r2, 0
        sync 0
quiet:  edge r6, either, r7, idle
        beq  r0, r0, quiet
idle:   adv  r7                  ; not "sync 0": no edge can slip through between two waits
        edge r3, fall, r7, idle
        li   r0, 0
        jal  r1, byte
        li   r6, 24
        beq  r0, 0, who
        beq  r0, 0xff, who
        li   r6, STATE
        beq  r0, POLL, poll
        li   r6, 80 * GAMECUBE   ; an N64 controller knows no other command
        beq  r6, 0, quiet
        beq  r0, 0x41, state     ; the rest positions, asked for once at the start
        bne  r0, 0x42, quiet     ; the same after new ones were set. No answer to anything unknown
        jal  r1, byte
        jal  r1, byte
        li   r6, 80
        beq  r0, r0, state
poll:   bne  r6, 64, state       ; only the GameCube's poll has a mode and a motor byte
        jal  r1, byte
        jal  r1, byte
        and  r0, r0, 0xffff
        st   r0, [r2 + 4]
        li   r6, 64
state:  li   r1, 0
        beq  r0, r0, answer
who:    li   r1, 3

; r6 bits from word r1 on, the highest first. T is the fall of the console's stop bit
answer: adv  6us
        li   r4, 0
load:   ld   r0, [r1 + 0]
        add  r1, r1, 1
bit:    li   r3, 3us             ; a 0 is low for 3 us of its 4, a 1 for 1 us
        bge  r0, 0, low
        li   r3, 1us
low:    pin  1, 0
        adv  r3
        pin  1, 1
        sub  r3, r5, r3
        adv  r3
        shl  r0, r0, 1
        add  r4, r4, 1
        beq  r4, r6, stop
        and  r3, r4, 31
        bne  r3, 0, bit
        beq  r3, 0, load
stop:   pin  1, 0
        adv  STOP
        pin  1, 1
        beq  r0, r0, quiet

; shifts a byte into r0. It begins after the fall of its first bit (time in r3) and ends at the fall that follows its last
byte:   li   r4, 8
take:   edge r6, rise, r7, idle
        sub  r6, r6, r3
        shr  r6, r6, 9
        shl  r0, r0, 1
        bge  r6, 2us / 512, zero
        or   r0, r0, 1
zero:   edge r3, fall, r7, idle
        sub  r4, r4, 1
        bne  r4, 0, take
        jr   r1
