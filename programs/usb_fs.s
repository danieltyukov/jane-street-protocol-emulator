; USB full-speed device, 12 Mbit/s or 5 clocks per bit: a mouse that a computer can enumerate. p0 D+ (with the 1.5 kohm
; pull-up), p2 D-, p1 and p3 their direction, as in usb_mouse. Leave p4 and p5 open: threads 1 and 2 send their data there
; once, only to have the checksum calculated.
; The host sends reports to thread 2: buttons in bits 7:0, then the movement in x and y. Nothing comes back.
; Thread 0 is the serial interface. The standard gives it 6.5 bit times to answer, 8 instructions, so everything is ready
; beforehand: the only tokens it reacts to as whole words, and answers complete with their checksums. Thread 1 looks up
; control requests and prepares the answers of endpoint 0; until it has, thread 0 answers "not yet". Thread 2 prepares
; those of endpoint 1. Thread 3 looks for a reset.
.clock 60MHz
.equ DP 1
.equ DM 4
.equ DRIVE 10
.equ BIT baud(12000000)
.equ PAUSE 18 * BIT                       ; how long an answer of the computer can take
.equ REPLY 8 * BIT                        ; from the last bit to our answer: 6 bits after the two of the end of packet

.data 0
; An answer: the PID, and above it where thread 0 goes on; then the data and the checksum.
ep0:    .word 0x5a | short << 8, 0, 0, 0
ep1:    .word 0x5a | short << 8, 0, 0
nak:    .word 0x5a | short << 8
stall:  .word 0x1e | short << 8
ack:    .word 0xd2
data1:  .word 0x4b | last << 8
report: .word 0xc3 | moved << 8
name0:  .word 0                           ; how the next packet of each endpoint begins
name1:  .word 0xc3 | moved << 8
; Tokens as thread 0 sees them: two bits of synchronisation, PID, address, endpoint, checksum. These are IN tokens.
self:   .word 0x04001a6, 0x04001a6 ^ 0x2c20000      ; for our address, endpoints 0 and 1
home:   .word 0x04001a6                   ; for address 0
second: .word 0x2c20000                   ; what endpoint 1 changes, and each bit of the address
flips:  .word 0x3e00400, 0x2e00800, 0x0e01000, 0x1c02000, 0x3804000, 0x2208000, 0x1610000
next:   .word 0                           ; for the address that holds after the next ACK
poly:   .word top(0x8005, 16)
ones:   .word top(0xffff, 16)
start:  .word top(0xda5c, 16)             ; becomes all ones over the end of the pattern and the PID of DATA0
good:   .word top(0x800d, 16)             ; what the checksum leaves when it has gone over itself
request: .word 0, -1, 0                   ; as setup stores it. -1: thread 1 has taken it
left:   .word -1
place:  .word 0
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
        .word 0, 0                        ; read for the empty packet after the name, but not sent

.thread 0
        cfg  period, BIT
        cfg  data, 0 | 2 << 4 | 1 << 7    ; NRZI on D+, whose idle level is 1, and its complement on D-
        cfg  code, 1
        cfg  timed, 8
        cfg  feed, 2
        li   r7, 0
        ld   r1, [r7 + poly]
        cfg  poly, r1
        li   r0, PAUSE + 0x80             ; the low byte is also the synchronisation pattern
        sync 32clk
        pin  DP | DM | DRIVE, DP
; ---- wait for a token
listen: cfg  stuff, 6
wait:   edge r6, fall, r0, still
        adv  6 * BIT                      ; the last two bits of the pattern and the token
        recv 26
        xor  r1, r1, 0x220
        beq  r1, 0, status                ; the token before this one was OUT, and for us
        ld   r2, [r7 + self]
        ld   r3, [r7 + ep0]
        ld   r4, [r7 + ep1]
        ld   r5, [r7 + self + 1]
        get  r1
        beq  r1, r2, in0
        beq  r1, r5, in1
        adv  2 * BIT
        cfg  stuff, 6
        xor  r1, r1, r2                   ; for endpoint 0 only the PID can differ: 0x110 set-up, 0x220 OUT
        beq  r1, 0x110, setup
        and  r6, r1, 12
        beq  r6, 0, wait                  ; some other token
; ---- a packet for somebody else, of any length: wait until the line is quiet
skip:   li   r5, 15 * BIT
more:   edge r6, fall, r5, quiet
        edge r6, fall, r5, quiet
        edge r6, fall, r5, quiet
        edge r6, fall, r5, quiet
        beq  r0, r0, more
quiet:  adv  r5
        beq  r0, r0, listen
still:  adv  r0
        beq  r0, r0, wait

; ---- the computer wants data
in0:    adv  REPLY
        pin  DRIVE, DRIVE
        send r0, 8
        shr  r6, r3, 8
        send r3, 8
        ld   r5, [r7 + ep0 + 1]
        jr   r6
packet: send r5, 8                        ; eight bytes. A packet of n starts 8 - n steps further on
        shr  r5, r5, 8
        send r5, 8
        shr  r5, r5, 8
        send r5, 8
        shr  r5, r5, 8
        send r5, 8
        ld   r5, [r7 + ep0 + 2]
        send r5, 8
        shr  r5, r5, 8
        send r5, 8
        shr  r5, r5, 8
        send r5, 8
        shr  r5, r5, 8
        send r5, 8
        shr  r5, r5, 8
last:   ld   r5, [r7 + ep0 + 3]
sum:    sendm r5, 16                      ; an empty packet starts here, with its checksum of 0 as the first word
        jal  r6, end
        st   r5, [r7 + ep0]
        signal 2
        beq  r0, r0, listen
in1:    adv  REPLY
        pin  DRIVE, DRIVE
        send r0, 8
        shr  r6, r4, 8
        send r4, 8
        ld   r5, [r7 + ep1 + 1]
        jr   r6
moved:  send r5, 24
        ld   r5, [r7 + ep1 + 2]
        sendm r5, 16
        jal  r6, end
        st   r5, [r7 + ep1]
        signal 4
        beq  r0, r0, listen
end:    pin  DP | DM, 0                   ; both low for two bits, then idle for one
        adv  2 * BIT
        pin  DP | DM, DP
        adv  BIT
        pin  DRIVE, 0
        cfg  stuff, 6
        edge r2, fall, r0, listen         ; no answer: the same packet again next time
        adv  6 * BIT
        recv 10
        ld   r5, [r7 + nak]
        get  r1
        adv  2 * BIT
        xor  r1, r1, 2 | 0xd2 << 2
        bne  r1, 0, skip
        jr   r6                           ; acknowledged

; ---- the computer sends an empty packet, which ends a transfer
status: ld   r5, [r7 + ack]
        get  r1
        bne  r1, 2 | 0x4b << 2, skip
        adv  REPLY
        pin  DRIVE, DRIVE
        send r0, 8
        send r5, 8
        beq  r0, r0, short

; ---- eight bytes of a request. The packet is longer than one recv can be. Between two of them there is time for one
; instruction, and only if each bit is sampled right after it begins, half a clock and not two and a half
setup:  ld   r5, [r7 + start]
        cfg  crc, r5
        edge r6, fall, r0, listen
        adv  6 * BIT - 2clk
        recv 26                           ; two bits of the pattern, PID, type and request
        get  r3
        recv 32                           ; value and index
        get  r4
        recv 32                           ; length and checksum
        ld   r5, [r7 + ack]
        ld   r2, [r7 + good]
        get  r6
        st   r6, [r7 + request + 2]
        ld   r6, [r7 + 0x100]
        bne  r6, r2, skip
        adv  REPLY + 2clk
        pin  DRIVE, DRIVE
        send r0, 8
        st   r3, [r7 + request]
        send r5, 8
        st   r4, [r7 + request + 1]
        signal 2
short:  pin  DP | DM, 0
        adv  2 * BIT
        pin  DP | DM, DP
        adv  BIT
        pin  DRIVE, 0
        beq  r0, r0, listen

; ---- control requests
.thread 1
        li   r7, 0
        cfg  period, BIT
        cfg  data, 4
        cfg  feed, 1
        ld   r1, [r7 + poly]
        cfg  poly, r1
wanted: await
        ld   r0, [r7 + request + 1]
        beq  r0, -1, acked
        ld   r2, [r7 + nak]
        st   r2, [r7 + ep0]
        li   r2, -1
        st   r2, [r7 + request + 1]
        shl  r0, r0, 16                   ; type, request and value
        ld   r2, [r7 + request]
        shr  r2, r2, 10
        or   r0, r0, r2
        ld   r2, [r7 + data1]
        st   r2, [r7 + name0]
        ld   r1, [r7 + request + 2]
        and  r1, r1, 0xffff               ; how much the computer has room for
        and  r4, r0, 0xffff
        xor  r2, r4, 0x500
        bne  r2, 0, look
        ld   r4, [r7 + home]              ; SET_ADDRESS: the new token
        li   r3, flips
        shr  r0, r0, 16
digit:  and  r2, r0, 1
        beq  r2, 0, even
        ld   r2, [r3]
        xor  r4, r4, r2
even:   add  r3, r3, 1
        shr  r0, r0, 1
        bne  r0, 0, digit
        st   r4, [r7 + next]
        li   r1, 0
        beq  r0, r0, build
look:   li   r2, table
entry:  ld   r3, [r2]
        beq  r3, r0, found
        add  r2, r2, 3
        bne  r3, 0, entry
        ld   r3, [r7 + stall]
        st   r3, [r7 + ep0]
        beq  r0, r0, wanted
found:  ld   r3, [r2 + 2]
        ld   r2, [r2 + 1]
        bgeu r3, r1, clip
        add  r1, r3, 0
clip:   xor  r4, r4, 0x900
        bne  r4, 0, build
        ld   r3, [r7 + report]            ; SET_CONFIGURATION starts endpoint 1 afresh
        st   r3, [r7 + name1]
        ld   r4, [r7 + ep1]
        ld   r5, [r7 + nak]
        beq  r4, r5, build
        st   r3, [r7 + ep1]
        beq  r0, r0, build
acked:  ld   r4, [r7 + next]
        beq  r4, 0, same
        st   r4, [r7 + self]
        ld   r1, [r7 + second]
        xor  r4, r4, r1
        st   r4, [r7 + self + 1]
        st   r7, [r7 + next]
same:   ld   r1, [r7 + left]
        blt  r1, 0, wanted                ; the last packet was a short one, the transfer is over
        ld   r2, [r7 + place]

; A packet from the r1 bytes at r2
build:  li   r3, 8
        sub  r4, r1, 8
        bge  r4, 0, full
        add  r3, r1, 0
        li   r4, -1
full:   st   r4, [r7 + left]
        ld   r4, [r2]
        ld   r5, [r2 + 1]
        add  r2, r2, 2
        st   r2, [r7 + place]
        st   r4, [r7 + ep0 + 1]           ; the second word holds the last four bytes
        sub  r6, r3, 4
        shl  r1, r6, 3
        sub  r2, r1, 1
        shr  r0, r4, r2
        shr  r0, r0, 1
        sub  r2, r7, r1
        shl  r2, r5, r2
        or   r0, r0, r2
        st   r0, [r7 + ep0 + 2]
        ld   r1, [r7 + ones]
        cfg  crc, r1
        sync 24clk
        blt  r6, 0, few
        send r4, 32
bytes:  beq  r6, 0, ready
        sync 16clk
        send r5, 8
        shr  r5, r5, 8
        sub  r6, r6, 1
        beq  r0, r0, bytes
few:    add  r6, r3, 0
        add  r5, r4, 0
        bne  r3, 0, bytes
        st   r7, [r7 + ep0 + 1]
ready:  ld   r1, [r7 + 0x100]
        xor  r1, r1, -1
        shr  r1, r1, 16
        st   r1, [r7 + ep0 + 3]
        ld   r1, [r7 + name0]
        xor  r2, r1, 0x88               ; DATA0 and DATA1 take turns
        st   r2, [r7 + name0]
        shl  r2, r3, 9
        sub  r1, r1, r2
        bne  r3, 0, offer
        add  r1, r1, sum - last << 8
offer:  ld   r2, [r7 + request + 1]
        bne  r2, -1, wanted               ; the computer already asks for something else
        st   r1, [r7 + ep0]
        beq  r0, r0, wanted

; ---- reports
.thread 2
        li   r7, 0
        cfg  period, BIT
        cfg  data, 5
        cfg  feed, 1
        ld   r1, [r7 + poly]
        cfg  poly, r1
again:  pop  r0
        ld   r1, [r7 + ones]
        cfg  crc, r1
        sync 16clk
        send r0, 24
        ld   r1, [r7 + 0x100]
        xor  r1, r1, -1
        shr  r1, r1, 16
        st   r0, [r7 + ep1 + 1]
        st   r1, [r7 + ep1 + 2]
        ld   r1, [r7 + name1]
        st   r1, [r7 + ep1]
        await
        ld   r1, [r7 + name1]
        xor  r1, r1, 0x88
        st   r1, [r7 + name1]
        beq  r0, r0, again

; ---- a reset: both lines low six times in a row, half a microsecond apart
.thread 3
        li   r7, 0
        sync 0
high:   li   r2, 6
low:    adv  500ns
        in   r1
        and  r1, r1, DP | DM
        bne  r1, 0, high
        sub  r2, r2, 1
        bne  r2, 0, low
        ld   r1, [r7 + home]
        st   r1, [r7 + self]
        ld   r2, [r7 + second]
        xor  r1, r1, r2
        st   r1, [r7 + self + 1]
        st   r7, [r7 + next]
        ld   r1, [r7 + nak]
        st   r1, [r7 + ep0]
        beq  r0, r0, high
