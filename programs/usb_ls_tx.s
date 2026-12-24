; USB low-speed packets, 1.5 Mbit/s. p0 D+, p2 D-, driven only while a packet goes out (pad mode 3, with p1 and p3
; as their direction).
; Host words: bits 7:0 the packet's first byte (PID), 15:8 how many bytes follow, 16 append a 16-bit checksum.
; Then the bytes, four in a word, first byte in the low bits.
.clock 60MHz
.equ DP 1
.equ DM 4
.equ DRIVE 10                    ; p1 and p3
.thread 0
        cfg  period, baud(1500000)
        cfg  data, 2 | 0 << 4 | 1 << 7     ; NRZI on D-, whose idle level is 1, and its complement on D+
        cfg  code, 1
        liw  r1, top(0x8005, 16)
        cfg  poly, r1
        li   r7, 0
        sync 32clk
        pin  DP | DM | DRIVE, DM
next:   pop  r0
        shr  r2, r0, 8
        and  r2, r2, 255
        li   r3, 0
load:   bgeu r3, r2, go          ; fetch the data first: once a packet has begun it cannot wait
        pop  r1
        st   r1, [r3]
        add  r3, r3, 4
        beq  r0, r0, load
go:     cfg  stuff, 6
        li   r1, -0x10000        ; sixteen ones, in the top half
        cfg  crc, r1
        cfg  feed, 0
        sync 64clk
        pin  DP | DM | DRIVE, DM | DRIVE
        adv  baud(1500000)       ; drive the idle level for one bit first
        li   r1, 0x80
        send r1, 8               ; synchronisation
        send r0, 8
        cfg  feed, 1
        li   r3, 0
bytes:  bgeu r3, r2, check
        and  r4, r3, 0xfc
        ld   r1, [r4]
        and  r4, r3, 3
        shl  r4, r4, 3
        shr  r1, r1, r4
        send r1, 8
        add  r3, r3, 1
        beq  r0, r0, bytes
check:  and  r1, r0, 0x10000
        beq  r1, 0, end
        ld   r1, [r7 + 0x100]
        xor  r1, r1, -1
        shr  r1, r1, 16
        cfg  feed, 0
        sendm r1, 16
end:    pin  DP | DM, 0          ; end of packet: both low for two bits, then idle for one
        adv  2 * baud(1500000)
        pin  DP | DM, DM
        adv  baud(1500000)
        pin  DRIVE, 0
        adv  2us
        beq  r0, r0, next
