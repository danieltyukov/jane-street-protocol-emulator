; MIPI DSI host in low-power mode, 10 Mbit/s: every packet is its own escape mode transmission (LPDT) on data lane 0.
; p0 Dp, p1 Dn, both high at rest. The wires need a level shifter to 1.2 V.
; Host words: the first three bytes of a packet, data identifier in 7:0. For a long packet its bytes follow, four in a word and
; the first in 7:0. The program adds the ECC, and the checksum of a long packet. Back comes the header with its ECC in 31:24
; once the packet is out.
; Every bit is a mark, one of the wires high, and then a space with both low. Thread 0 sends the marks, one bit on two wires.
; Threads 1 and 2 pull one wire each low again half a bit later. A space may last as long as it likes.
.clock 60MHz
.equ TLPX 50ns                    ; length of a line state
.equ BIT 2 * TLPX
.equ DP 1
.equ DN 2
.equ LPDT 0x87                    ; the entry command, first bit in bit 0
.equ AT 0x20                      ; word in data memory: when the first space of these bytes begins
.equ COUNT 0x21                   ; and the number of bytes
.data 0
code:   .byte 0x07, 0x0b, 0x0d, 0x0e, 0x13, 0x15, 0x16, 0x19    ; what each bit of the header flips in the ECC
        .byte 0x1a, 0x1c, 0x23, 0x25, 0x26, 0x29, 0x2a, 0x2c
        .byte 0x31, 0x32, 0x34, 0x38, 0x1f, 0x2f, 0x37, 0x3b
.thread 0
        cfg  period, BIT
        cfg  data, 0 | 1 << 4 | 0x80
        liw  r1, top(0x1021, 16)
        cfg  poly, r1
        cfg  feed, 1
        li   r6, 0
next:   pop  r0
        shl  r2, r0, 8
        li   r3, 23
        li   r1, 0
ecc:    bge  r2, 0, zero
        shr  r4, r3, 2
        ld   r4, [r4 + code]
        shl  r5, r3, 3
        shr  r4, r4, r5
        xor  r1, r1, r4
zero:   shl  r2, r2, 1
        sub  r3, r3, 1
        bne  r2, 0, ecc
        and  r1, r1, 63
        shl  r1, r1, 24
        or   r0, r0, r1
        sync 64clk
        pin  DN, 0                ; escape mode entry: LP-10, LP-00, LP-01, LP-00
        adv  TLPX
        pin  DP, 0
        adv  TLPX
        pin  DN, DN
        adv  TLPX
        pin  DN, 0
        li   r2, 1
        jal  r7, start
        li   r1, LPDT
        send r1, 8
        li   r2, 4
        jal  r7, start
        send r0, 32
        and  r3, r0, 15           ; data types that end in 9 to f are long packets
        blt  r3, 9, stop
        shl  r5, r0, 8
        shr  r5, r5, 16
        liw  r1, 0xffff0000
        cfg  crc, r1
more:   beq  r5, 0, sum
        pop  r1
        li   r2, 4
        bge  r5, 4, full
        add  r2, r5, 0
full:   sub  r5, r5, r2
        jal  r7, start
byte:   send r1, 8
        shr  r1, r1, 8
        sub  r2, r2, 1
        bne  r2, 0, byte
        beq  r6, 0, more
sum:    li   r2, 2
        jal  r7, start
        ld   r1, [r6 + 0x100]     ; the checksum leaves with the bit first that is on top here
        shr  r1, r1, 16
        sendm r1, 16
stop:   sync 64clk
        pin  DP, DP               ; exit: LP-10, LP-11
        adv  TLPX
        pin  DN, DN
        push r0
        beq  r6, 0, next

start:  sync 64clk                ; r2 bytes begin here: tell the other two
        gett r3
        add  r3, r3, TLPX
        st   r3, [r6 + AT]
        st   r2, [r6 + COUNT]
        signal 2 | 4
        jr   r7

.thread 1
        cfg  data, 0
        beq  r0, r0, low
.thread 2
        cfg  data, 1
low:    cfg  period, BIT
        li   r6, 0
wait:   await
        ld   r1, [r6 + AT]
        sett r1
        ld   r2, [r6 + COUNT]
spaces: send r6, 8
        sub  r2, r2, 1
        bne  r2, 0, spaces
        beq  r6, 0, wait
