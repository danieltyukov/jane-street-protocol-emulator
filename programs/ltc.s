; Linear time code of EBU and SMPTE at 25 pictures a second, on p0: 80 bits for every picture, as a sound that recorders keep on a
; track of their own. The level changes at the start of each bit, and in the middle of a 1.
; Host word: the time of the first picture as eight decimal digits, 0x10203004 for 10:20:30 and picture 4. From there on the
; chip counts by itself. The 32 user bits are in data memory at `user`, group 1 in 3:0, and may be changed at any time.
.clock 60MHz
.equ HALF 250us                  ; half a bit: 25 pictures of 80 bits in a second
.data 0
user:   .word 0
.thread 0
        cfg  period, HALF
        cfg  data, 0
        cfg  code, 1             ; a 0 changes the level, a 1 leaves it
        pop  r6
        sync 2us
        li   r0, 0
        send r0, 1               ; low before the first picture. Each one begins with a rising edge
frame:  li   r3, user
        ld   r1, [r3]
        xor  r4, r6, r1          ; how many ones in both, odd or even
        shr  r2, r4, 16
        xor  r4, r4, r2
        shr  r2, r4, 8
        xor  r4, r4, r2
        shr  r2, r4, 4
        xor  r4, r4, r2
        shr  r2, r4, 2
        xor  r4, r4, r2
        shr  r2, r4, 1
        xor  r4, r4, r2
        xor  r4, r4, 1
        shl  r4, r4, 31          ; bit 59 makes it odd. With the 13 ones of the sync word every picture has an even number
        or   r0, r6, r4
        li   r7, 16
group:  add  r2, r0, 0           ; four bits of the time and four user bits in turn
        li   r3, 4
        jal  r5, bits
        add  r0, r1, 0
        add  r1, r2, 0
        sub  r7, r7, 1
        bne  r7, 0, group
        li   r2, 0xbffc          ; sync word
        li   r3, 16
        jal  r5, bits

        liw  r4, 0x24606025      ; hours, minutes, seconds and pictures start again at these
        li   r3, 0
count:  shr  r1, r6, r3
        and  r1, r1, 15
        li   r2, 1
        bne  r1, 9, step
        li   r2, 7               ; the next ten
step:   shl  r2, r2, r3
        add  r6, r6, r2
        xor  r1, r6, r4
        shr  r1, r1, r3
        and  r1, r1, 0xff
        bne  r1, 0, frame
        li   r1, 0xff
        shl  r1, r1, r3
        and  r1, r1, r4
        sub  r6, r6, r1
        add  r3, r3, 8
        bne  r3, 32, count
        beq  r0, r0, frame

bits:   and  r4, r2, 1           ; sends r3 bits of r2 and takes them out of it
        xor  r4, r4, 1
        shl  r4, r4, 1
        send r4, 2
        shr  r2, r2, 1
        sub  r3, r3, 1
        bne  r3, 0, bits
        jr   r5
