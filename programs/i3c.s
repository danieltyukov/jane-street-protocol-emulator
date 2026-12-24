; MIPI I3C Basic controller in SDR mode for a bus with I3C targets only: 12 MHz push-pull, 2.4 MHz open drain.
; p0 SDA, driven while p1 is high (pull-up on the bus), p2 SCL. For the hold time of 3 ns the host gives p0 and p1 a skew of 5 ns.
; Host words: a command, and then the bytes to write, four in a word and the first one on top. The command has the target's address
; in bits 6:0, how many bytes to write in 15:8, a common command code in 23:16 or 0, and how many bytes to read in 31:24.
; On the bus: start, 7e, the code, then the target written to and read from, each after a repeated start, and stop. Parts that
; were not asked for are left out. The code 07, ENTDAA, gives every target that has no address one: the first gets the address
; of the command, the next one the address after it.
; Answer: the number of bytes that follow, or -1 if a target did not acknowledge. The bytes come four in a word, the last word
; has the rest in its low bits. ENTDAA brings eight bytes for each target: its identity, BCR and DCR.
.clock 60MHz
.equ FAST 5clk
.equ SLOW 25clk                  ; low for 200 ns at least
.equ STEP 150ns                  ; between the edges of a start or a stop
.equ REST 1.1us                  ; SCL stays low between two bytes written
.equ SDA 1
.equ DRIVE 2
.equ SCL 4
.equ PUSH_PULL 0                 ; values of the setting data: the bits go to p0,
.equ OPEN_DRAIN 1 << 4 | 0x80    ; or to p0 and inverted to p1, so that a 1 lets go
.thread 0
        cfg  clock, 8 | 2
        cfg  timed, 0
        cfg  feed, 1
        liw  r2, top(1, 1)
        cfg  poly, r2            ; one bit of checksum is the parity
        li   r6, -1
        sync 64clk
        pin  SDA | DRIVE | SCL, SDA | SCL
        adv  1us
next:   pop  r0
        shr  r4, r0, 8
        and  r4, r4, 255
        li   r1, 0
fetch:  bge  r1, r4, begin
        pop  r5
        shr  r2, r1, 2
        st   r5, [r2 + 0]
        add  r1, r1, 4
        beq  r0, r0, fetch
begin:  cfg  data, OPEN_DRAIN
        cfg  period, SLOW
        sync 64clk
        pin  SDA | DRIVE, DRIVE  ; start
        adv  STEP
        pin  SCL, 0
        adv  STEP
        li   r1, -1
        li   r2, 0xfc
        jal  r7, header
        bne  r3, 0, stop
        cfg  data, PUSH_PULL
        cfg  period, FAST
        li   r1, 0
        shr  r2, r0, 16
        and  r2, r2, 255
        beq  r2, 0, write
        jal  r7, byte
        shr  r2, r0, 16
        and  r2, r2, 255
        beq  r2, 7, assign

write:  beq  r4, 0, read
        shl  r2, r0, 1
        and  r2, r2, 0xfe
        jal  r7, address
        bne  r3, 0, nobody
put:    and  r2, r1, 3
        bne  r2, 0, have
        shr  r2, r1, 2
        ld   r5, [r2 + 0]
have:   shr  r2, r5, 24
        shl  r5, r5, 8
        jal  r7, byte
        add  r1, r1, 1
        bne  r1, r4, put

read:   li   r1, 0
        shr  r4, r0, 24
        beq  r4, 0, stop
        shl  r2, r0, 1
        and  r2, r2, 0xfe
        or   r2, r2, 1
        jal  r7, address
        bne  r3, 0, nobody
take:   bothm r6, 8
        adv  50ns
        in   r3                  ; the bit T, read before SCL rises: then the target lets go of it
        get  r2
        shl  r5, r5, 8
        or   r5, r5, r2
        shr  r2, r1, 2
        st   r5, [r2 + 0]
        add  r1, r1, 1
        and  r2, r1, 3
        bne  r2, 0, part
        li   r5, 0
part:   and  r3, r3, SDA
        sync 32clk
        bne  r3, 0, more
        pin  SDA | DRIVE, DRIVE  ; the target has no more. Hold the line, or it would rise and be a stop
more:   pin  SCL, SCL
        adv  STEP
        bne  r1, r4, on
        pin  SDA | DRIVE, DRIVE  ; enough: a repeated start tells the target
        beq  r0, r0, last
on:     beq  r3, 0, last
        pin  SCL, 0
        adv  STEP
        beq  r0, r0, take
last:   adv  STEP
        pin  SCL, 0
        beq  r0, r0, stop

assign: li   r2, 0xfd
        jal  r7, address
        bne  r3, 0, stop         ; all of them have an address
        cfg  data, OPEN_DRAIN
        cfg  period, SLOW
        sync 32clk
        bothm r6, 32             ; the targets send together, and the lowest number wins
        get  r2
        shr  r3, r1, 2
        st   r2, [r3 + 0]
        sync 32clk
        bothm r6, 32
        get  r2
        st   r2, [r3 + 1]
        add  r1, r1, 8
        liw  r3, top(1, 1)
        cfg  crc, r3
        sync 32clk
        sendm r0, 7
        ld   r3, [r3 + 0x100]
        shr  r3, r3, 31
        sendm r3, 1
        jal  r7, answer
        bne  r3, 0, nobody
        add  r0, r0, 1
        cfg  data, PUSH_PULL
        cfg  period, FAST
        beq  r0, r0, assign

nobody: li   r1, -1
stop:   sync 64clk
        pin  SDA | DRIVE, DRIVE
        adv  STEP
        pin  SCL, SCL
        adv  STEP
        pin  SDA | DRIVE, SDA
        adv  1us
        push r1
        li   r2, 0
give:   bge  r2, r1, next
        shr  r3, r2, 2
        ld   r3, [r3 + 0]
        push r3
        add  r2, r2, 4
        beq  r0, r0, give

address: sync 64clk              ; a repeated start first
        pin  SDA | DRIVE, SDA | DRIVE
        adv  STEP
        pin  SCL, SCL
        adv  STEP
        pin  SDA, 0
        adv  STEP
        pin  SCL, 0
        adv  STEP
header: sendm r2, 8
answer: pin  SDA | DRIVE, SDA    ; lets go, and gives the pull-up time
        adv  200ns
        both r6, 1
        get  r3
        sync 32clk
        jr   r7

byte:   sync 64clk
        liw  r3, top(1, 1)       ; starts as 1: the parity is odd
        cfg  crc, r3
        pin  DRIVE, DRIVE
        sendm r2, 8
        ld   r3, [r3 + 0x100]
        shr  r3, r3, 31
        adv  100ns               ; SCL may stay low for longer, and the program needs it
        sendm r3, 1
        adv  REST
        jr   r7
