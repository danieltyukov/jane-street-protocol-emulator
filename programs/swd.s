; Serial Wire Debug host, 1 MHz. p0 SWDIO (pad mode 3, direction on p1), p2 SWCLK.
; Host words: the eight request bits, first one lowest, then for a write the data. Bit 8 sends a line reset instead.
; Answers: the three acknowledge bits; a read adds the data and then the parity bit. The data phase always follows,
; as it does on a target with overrun detection switched on.
.clock 60MHz
.equ DIO 1
.equ DRIVE 2
.thread 0
        cfg  period, 1us
        cfg  data, 0
        cfg  clock, 8 | 2
        cfg  timed, 0 << 4 | 7
        li   r6, -1
        sync 32clk
        pin  7, DIO | DRIVE
next:   pop  r0
        sync 64clk
        and  r1, r0, 0x100
        beq  r1, 0, ask
        send r6, 32
        send r6, 24
        li   r1, 0
        send r1, 8
        beq  r0, r0, next
ask:    and  r1, r0, 4
        bne  r1, 0, read
        pop  r5                  ; write: fetch the data and work out its parity
        shr  r2, r5, 16
        xor  r2, r2, r5
        shr  r3, r2, 8
        xor  r2, r2, r3
        shr  r3, r2, 4
        xor  r2, r2, r3
        shr  r3, r2, 2
        xor  r2, r2, r3
        shr  r3, r2, 1
        xor  r2, r2, r3
        sync 64clk
        send r0, 8
        pin  DRIVE, 0
        both r6, 5               ; turnaround, acknowledge, turnaround
        pin  DRIVE, DRIVE
        send r5, 32
        send r2, 1
        get  r3
        shr  r3, r3, 1
        and  r3, r3, 7
        push r3
        beq  r0, r0, idle
read:   send r0, 8
        pin  DRIVE, 0
        both r6, 32              ; turnaround, acknowledge, 28 bits of data
        get  r3
        both r6, 6               ; the other four, parity, turnaround
        pin  DRIVE, DRIVE
        get  r4
        shr  r1, r3, 1
        and  r1, r1, 7
        push r1
        shr  r1, r3, 4
        shl  r2, r4, 28
        or   r1, r1, r2
        push r1
        shr  r1, r4, 4
        and  r1, r1, 1
        push r1
        sync 32clk
idle:   li   r1, 0
        send r1, 8               ; idle clocks let the target finish
        beq  r0, r0, next
