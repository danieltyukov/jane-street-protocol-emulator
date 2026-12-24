; USB low-speed device: a mouse that a computer can enumerate. p0 D+, p2 D- (with the 1.5 kohm pull-up), p1 and p3 their
; direction, as in usb_ls_tx.
; Thread 0 is the serial interface: it answers every packet within the 6.5 bit times the standard allows, with whatever
; the endpoint's block in data memory says. Thread 1 looks up control requests and fills in the block of endpoint 0;
; until it has, thread 0 answers "not yet". Thread 2 takes reports from the host processor: buttons in bits 7:0, then the
; movement in x and y.
.clock 60MHz
.equ DP 1
.equ DM 4
.equ DRIVE 10
.equ BIT baud(1500000)
.equ NAK 0x5a
.equ STALL 0x1e

.data 0
ep0:    .word NAK, 0, 0, 0x4b, 0          ; answer (0: send data), address, bytes left, packet name, answer after an ACK
ep1:    .word NAK, 0, 0, 0xc3, NAK
self:   .word 0                           ; our address, and the one that holds after the next ACK
next:   .word 0
poly5:  .word top(5, 5), top(31, 5)       ; checksum of a token: polynomial and start value
poly16: .word top(0x8005, 16), top(0xffff, 16)
request: .word 0, 0
report: .word 0
zero:   .word 0
one:    .word 1
; What we answer: type and request in the low half, value in the high half, then where the answer is and its length.
table:  .word 0x01000680, device, 18,     0x02000680, config, 34,      0x22000681, usage, 50
        .word 0x03000680, language, 4,    0x03010680, name, 16,        0x03020680, name, 16
        .word 0x00010900, zero, 0,        0x00000a21, zero, 0,         0x00000080, zero, 2
        .word 0x00000880, one, 1,         0, 0, 0
device: .byte 18, 1, 0x10, 1, 0, 0, 0, 8,  0x09, 0x12, 0x01, 0x00, 0, 1, 1, 2, 0, 1
config: .byte 9, 2, 34, 0, 1, 1, 0, 0xa0, 50
        .byte 9, 4, 0, 0, 1, 3, 1, 2, 0
        .byte 9, 0x21, 0x11, 1, 0, 1, 0x22, 50, 0
        .byte 7, 5, 0x81, 3, 4, 0, 10
usage:  .byte 5, 1, 9, 2, 0xa1, 1, 9, 1, 0xa1, 0                             ; a mouse, a pointer
        .byte 5, 9, 0x19, 1, 0x29, 3, 0x15, 0, 0x25, 1, 0x95, 3, 0x75, 1, 0x81, 2, 0x95, 1, 0x75, 5, 0x81, 3  ; buttons
        .byte 5, 1, 9, 0x30, 9, 0x31, 0x15, 0x81, 0x25, 0x7f, 0x75, 8, 0x95, 2, 0x81, 6, 0xc0, 0xc0           ; x and y
language: .byte 4, 3, 9, 4
name:   .byte 16, 3, 'V', 0, 'e', 0, 'r', 0, 'n', 0, 'i', 0, 'e', 0, 'r', 0

.thread 0
        cfg  period, BIT
        cfg  data, 2 | 0 << 4 | 1 << 7    ; NRZI on D-, whose idle level is 1, and its complement on D+
        cfg  code, 1
        cfg  timed, 2 << 4 | 8 | 2
        cfg  follow, 3
        li   r7, 0
        sync 32clk
        pin  DP | DM | DRIVE, DM
; ---- wait for a token
listen: ld   r1, [r7 + poly5]
        cfg  poly, r1
        ld   r1, [r7 + poly5 + 1]
        cfg  feed, 0
        cfg  crc, r1
quiet:  cfg  stuff, 6
        li   r0, 500 * BIT
        edge r1, fall, r0, still
        recv 4                            ; half of the synchronisation pattern. Two low lines look different
        get  r1
        bne  r1, 0, low
        recv 12
        get  r1
        and  r2, r1, 0x3f
        bne  r2, 0x18, skip               ; the end of the pattern and the two bits that all tokens share
        cfg  feed, 2
        recv 16
        get  r2
        ld   r3, [r7 + 0x100]
        shr  r3, r3, 27
        bne  r3, 12, over                 ; what a checksum over itself leaves
        and  r2, r2, 0x7ff
        ld   r3, [r7 + self]
        shr  r1, r1, 8                    ; 2 set-up, 6 in, 14 out
        li   r6, ep0
        beq  r2, r3, ours
        add  r3, r3, 0x80
        bne  r2, r3, over
        li   r6, ep1
ours:   beq  r1, 6, give
        beq  r6, ep0, out
over:   adv  4 * BIT                      ; past the end of the packet
        beq  r0, r0, listen
still:  adv  r0
        beq  r0, r0, quiet

; ---- lines low: a keep-alive every millisecond, or a reset
skip:   adv  BIT                          ; somebody else's packet: wait for its end
        in   r1
        and  r1, r1, DP | DM
        bne  r1, 0, skip
low:    li   r2, 0
hold:   adv  BIT
        in   r1
        and  r1, r1, DP | DM
        beq  r1, DM, listen
        add  r2, r2, 1
        bne  r2, 6, hold
        st   r7, [r7 + self]
        st   r7, [r7 + next]
        beq  r0, r0, hold

; ---- the computer wants data
give:   ld   r3, [r6]
        bne  r3, 0, answer
        ld   r1, [r7 + poly16]
        cfg  feed, 0
        cfg  poly, r1
        ld   r1, [r7 + poly16 + 1]
        cfg  crc, r1
        cfg  stuff, 6
        ld   r4, [r6 + 1]
        ld   r5, [r6 + 2]
        ld   r3, [r6 + 3]
        adv  5 * BIT
        pin  DP | DM | DRIVE, DM | DRIVE
        adv  BIT
        li   r1, 0x80
        send r1, 8
        send r3, 8
        cfg  feed, 1
        bltu r5, 8, few
        li   r5, 8
few:    li   r2, 0
bytes:  bgeu r2, r5, check
        and  r1, r2, 3
        bne  r1, 0, more
        ld   r0, [r4]
        add  r4, r4, 1
more:   send r0, 8
        shr  r0, r0, 8
        add  r2, r2, 1
        beq  r0, r0, bytes
check:  ld   r1, [r7 + 0x100]
        xor  r1, r1, -1
        shr  r1, r1, 16
        cfg  feed, 0
        sendm r1, 16
        jal  r1, end
        cfg  stuff, 6
        li   r0, 18 * BIT
        edge r1, fall, r0, listen         ; no answer: the same data again next time
        recv 16
        get  r1
        shr  r1, r1, 8
        bne  r1, 0xd2, over
        xor  r3, r3, 0x88                 ; acknowledged: the other packet name, the next bytes
        st   r3, [r6 + 3]
        st   r4, [r6 + 1]
        ld   r2, [r6 + 2]
        sub  r2, r2, r5
        st   r2, [r6 + 2]
        ld   r2, [r6 + 4]
        st   r2, [r6]
        ld   r2, [r7 + next]
        st   r2, [r7 + self]
        signal 4
        beq  r0, r0, over

; ---- the computer sends data: eight bytes of a request, or an empty packet that ends a transfer
out:    adv  2 * BIT
        ld   r2, [r7 + poly16]
        cfg  feed, 0
        cfg  poly, r2
        ld   r2, [r7 + poly16 + 1]
        cfg  crc, r2
        cfg  stuff, 6
        li   r0, 18 * BIT
        edge r3, fall, r0, listen
        recv 16
        get  r3
        cfg  feed, 2
        bne  r1, 2, empty
        recv 32
        get  r4
        recv 32
        get  r5
empty:  recv 16
        get  r3
        ld   r3, [r7 + 0x100]
        shr  r3, r3, 16
        xor  r3, r3, 0x800d               ; what this checksum leaves
        bne  r3, 0, over
        li   r3, 0xd2
        bne  r1, 2, answer
        st   r4, [r7 + request]
        st   r5, [r7 + request + 1]
        li   r4, NAK
        st   r4, [r7 + ep0]
        signal 2
; ---- one of the short answers, in r3
answer: cfg  feed, 0
        cfg  stuff, 6
        adv  5 * BIT                     ; two bits after its end, even if a stuffed bit comes first
        pin  DP | DM | DRIVE, DM | DRIVE
        adv  BIT
        li   r1, 0x80
        send r1, 8
        send r3, 8
        jal  r1, end
        beq  r0, r0, listen
end:    pin  DP | DM, 0
        adv  2 * BIT
        pin  DP | DM, DM
        adv  BIT
        pin  DRIVE, 0
        jr   r1

; ---- control requests
.thread 1
        li   r7, 0
wanted: await
        ld   r0, [r7 + request]
        ld   r1, [r7 + request + 1]
        shr  r1, r1, 16                   ; how much the computer has room for
        li   r2, 0x4b
        st   r2, [r7 + ep0 + 3]
        st   r7, [r7 + ep0 + 2]
        li   r6, STALL
        and  r4, r0, 0xffff
        xor  r2, r4, 0x500
        bne  r2, 0, look                  ; not SET_ADDRESS
        shr  r0, r0, 16
        st   r0, [r7 + next]
        li   r6, 0
        beq  r0, r0, done
look:   li   r2, table
entry:  ld   r3, [r2]
        beq  r3, 0, done
        beq  r3, r0, found
        add  r2, r2, 3
        beq  r0, r0, entry
found:  li   r6, 0
        ld   r3, [r2 + 1]
        st   r3, [r7 + ep0 + 1]
        ld   r3, [r2 + 2]
        bltu r3, r1, fits
        add  r3, r1, 0
fits:   st   r3, [r7 + ep0 + 2]
        xor  r4, r4, 0x900
        bne  r4, 0, done                  ; SET_CONFIGURATION starts endpoint 1 afresh
        li   r2, 0xc3
        st   r2, [r7 + ep1 + 3]
done:   st   r6, [r7 + ep0]
        beq  r0, r0, wanted

; ---- reports
.thread 2
        li   r7, 0
        li   r1, report
        li   r2, 3
again:  pop  r0
        st   r0, [r7 + report]
        st   r1, [r7 + ep1 + 1]
        st   r2, [r7 + ep1 + 2]
        st   r7, [r7 + ep1]
taken:  await
        ld   r0, [r7 + ep1]
        beq  r0, 0, taken
        beq  r0, r0, again
