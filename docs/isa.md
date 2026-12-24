# Vernier: instruction set

The assembler, the reference model and the RTL are written from this page.

## What a program sees

- Four threads. Each runs one instruction every four clocks (15 million a second at 60 MHz).
- Program memory: 512 words of 32 bits, shared. Data memory: 256 words of 32 bits, shared. After power-up it holds anything: a program
  may read what its `.data` lines, a thread or the host has written. (The reference model starts it with 0 and does not notice.)
- Eight registers of 32 bits per thread, `r0` to `r7`. All are ordinary registers.
- `T`, the thread's time cursor.
- Eight protocol pins, `p0` to `p7`.

**Time** is an unsigned 32-bit number in units of 1/256 clock (65 ps at 60 MHz). It wraps after 2^24 clocks, about
0.28 s, so two times are compared by the sign of their difference and must be less than 0.14 s apart. Longer
pauses are made of several `wait`s.

**A start** gives a thread its address and nothing else. Registers, settings, checksum and T stay as they are, bits and edges
half done and a `signal` that nobody waited for are forgotten, and T counts as passed until the program sets it, usually with `sync`. `Host.load` clears registers and
settings, so that a program does not depend on what ran before it.

## What a source file looks like

    .clock 60MHz              ; the times below are converted with it
    .equ BIT baud(1500000)    ; one bit period. Also ns, us, ms, clk, and top(0x1021, 16) for checksums
    .data 0                   ; what follows is in data memory when the program starts
    table:  .word 1, 2, BIT   ; a label there is a word address
    text:   .byte 'a', 'b'    ; four in a word, the first in the low bits
    .thread 0                 ; thread 0 starts here
            li   r1, table
    loop:   ld   r0, [r1]
            liw  r2, 100ms    ; any 32-bit constant, as two instructions
            beq  r0, r0, loop

## Formats

    31    27 26 24 23 21 20 18 17                 0
    | op    | rd  | ra  | rb  | imm               |

Fields an instruction does not use must be zero.

## Instructions

### Arithmetic

| Op | Form | Effect |
|---|---|---|
| 1 | `add/sub/and/or/xor/shl/shr/sar rd, ra, rb` | function in imm[2:0] |
| 2 | the same with a constant: `add rd, ra, imm` | function in the rb field, imm sign-extended from 18 bits |
| 3 | `li rd, imm` | imm[23:0] sign-extended |
| 4 | `lih rd, imm` | replaces rd[31:24]. The ra field repeats rd |

Shifts use the low five bits of their second operand.

### Control

| Op | Form | Effect |
|---|---|---|
| 0 | `halt` | stops the thread. The host sees its running bit go to 0 |
| 5 | `beq/bne/blt/bge/bltu/bgeu ra, rb or constant, target` | condition in rd, target in imm[8:0]. With imm[10] set, the second operand is the signed 10-bit constant {rb, imm[17:11]} |
| 6 | `jal rd, target` | rd = address of the next instruction |
| 7 | `jr ra` | |

### Memory

| Op | Form | Effect |
|---|---|---|
| 8 | `ld rd, [ra + imm]` | word address, imm[7:0] |
| 9 | `st rb, [ra + imm]` | |

### Time

| Op | Form | Effect |
|---|---|---|
| 10 | `adv imm` | T = T + imm, 27 bits unsigned (up to 8.7 ms) |
| 11 | `adv ra` | T = T + ra |
| 12 | `sync imm` | T = now + imm, unless T is already later than that. Opens a lead over the present after a pause, and never moves T back. After a wait for others it comes before any `adv` |
| 13 | `gett rd` / `now rd` / `sett ra` | imm[1:0] = 0, 1, 2 |
| 14 | `wait imm` | holds the thread until now is at least T + imm (signed) |

### Pins

| Op | Form | Effect |
|---|---|---|
| 15 | `pin mask, value` | at T, drive the pins in mask to the bits in value. mask = imm[15:8], value = imm[7:0] |
| 16 | `pin mask, ra` | the same with the value from ra[7:0] |
| 17 | `edge rd, kind, ra, target` | waits for the first edge of that kind on the thread's timed pin that comes no earlier than one clock before T. Older edges are dropped as soon as T has moved past them, and each edge is used once, so the result does not depend on how fast the program runs. The clock of tolerance is there because T and the measured time may differ by the calibration error. rd and T become its time. kind imm[11:10]: 1 rise, 2 fall, 3 either. If none comes before T + ra, jumps to target with T and rd unchanged |
| 18 | `in rd` | rd = level of all eight pins at time T, that is at the first clock that is not before T. Waits until that moment has passed |

A pin in open-drain mode is released by driving it to 1.

### Bit engine

| Op | Form | Effect |
|---|---|---|
| 21 | `send ra, n` | sends n bits of ra (1 to 32) from T on, one per bit period, in the configured line code, least significant bit first. T moves to the end of the last bit. n is in imm[5:0] |
| 22 | `recv n` | takes n samples from T on, one per bit period, half a period into each bit. T moves as in `send` |
| 23 | `both ra, n` | sends and receives over the same n bits |
| | `sendm`, `recvm`, `bothm` | the same with the most significant bit first, imm[6] set. They send bits n-1 to 0 of ra |
| 24 | `get rd` | waits for the samples of the last `recv` or `both`, in the n low bits of rd. After a `recv` with bit stuffing or clock recovery it also sets T to the end of the last bit, which only the receiver knows: until then T does not count stuffed bits, and `edge` may drop an edge that belongs to what follows |

`send` returns once its bits are queued, so a program can prepare the next word while this one leaves. A thread's
queue holds three actions (a `pin`, or one bit of a `send`), and an instruction that finds it full waits.

With bit stuffing, a word whose last bits reach the limit is followed at once by its stuffed bit, and T moves past that too. The
receiver takes such a bit out when it comes, so after a `recv` it is still on its way: it is dropped by the next `recv`, not
by an `edge` or an `in`.

### Host and threads

| Op | Form | Effect |
|---|---|---|
| 19 | `cfg index, ra` | writes a setting, index in imm[4:0] |
| 20 | `cfg index, imm` | index in bits 26:22, value in bits 21:0, unsigned |
| 25 | `push ra` | one word to the host. Waits while the mailbox is full |
| 26 | `pop rd` | one word from the host. Waits for it |
| 27 | `signal mask` | sets the event flags of the threads in mask, imm[3:0] |
| 28 | `await` | waits for the thread's own event flag and clears it |

Unused operation codes stop the thread and set its fault flag.

## Settings, per thread

| Index | Name | Meaning |
|---|---|---|
| 0 | `period` | bit period in 1/256 clock. With 0, `send ra, 1` is a `pin` whose number is a setting, and T stays |
| 1 | `data` | pin that `send` drives (bits 2:0), complement pin (6:4) and its enable (7) |
| 2 | `clock` | clock pin (2:0), enable (3), idle level (4), phase (5) |
| 3 | `timed` | bits 2:0: pin on the thread's edge timer. Bit 3: the timer collects edges. Bits 6:4: pin that `recv` samples. When both are the same pin the sample is taken at its exact time, otherwise at the first clock that is not before it |
| 4 | `code` | 0 plain, 1 toggle on zero (NRZI), 2 Manchester (a 1 is low, then high), 3 pulse width (high for `high0` or `high1`, then low) |
| 5 | `high0` | pulse width of a 0 in 1/256 clock |
| 6 | `high1` | pulse width of a 1 in 1/256 clock |
| 7 | `stuff` | bits 3:0: insert a bit after this many, 2 to 15. 0: off. Bit 4: count equal bits (CAN) instead of ones (USB). Writing it also starts the line afresh: no bits counted, level 1 |
| 8 | `poly` | CRC polynomial, in the top bits of the word: write `top(0x1021, 16)` for a 16-bit one |
| 9 | `crc` | CRC value, in the top bits likewise. Write it to start, and read it back with `ld` at address 0x100 |
| 10 | `feed` | what goes into the CRC: 0 nothing, 1 the bits `send` and `both` put out, 2 the bits received |
| 11 | `follow` | clock recovery while receiving on the timed pin: every edge moves the next sample by its error divided by 2^(follow - 1). 0: off. Pulse widths (`code` 3) are received without it |

`cfg` waits until it cannot disturb work in progress: until the receiver is idle, and for the settings that shape
the bits going out (0 to 2 and 4 to 7) also until the thread's queue is empty.

## Settings, per pin, written by the host

| Name | Meaning |
|---|---|
| `mode` | 0 input, 1 push-pull, 2 open drain, 3 push-pull while the output of the neighbour pin (0 with 1, 2 with 3 and so on) is high and off while it is low. The neighbour can itself be an input, or drive the direction pin of a line driver |
| `skew` | signed, up to 4 clocks either way in 1/256 clock. Moves every edge of the pin. The running program does not notice |

## Long waits

T wraps, so a T more than 0.14 s behind the clock would look like the future. A program knows how long its own pauses are, but not how
long it will wait for the host or for another thread. So `pop`, `push` and `await` take a T along that has fallen more than 2^30
(70 ms) behind: it becomes the present minus 2^29 (35 ms). However long the wait was, T is then in the past, older edges are gone,
`sync` opens a new lead, and an action without one is late and says so.

## What can go wrong, and how it shows

Each flag stays set until the host clears it. The first late action's time is kept for the host.

| Flag | Meaning |
|---|---|
| `late` | an action reached the pin stage after its time |
| `close` | an edge of this pin is not exactly where it was asked to be: it followed another one too soon for the edge placer, or left late because a queue or another thread held it up. If two threads want a pin in the same clock, the lower one goes first, whatever the fractions |
| `blur` | a pulse shorter than a clock came and went on the timed pin between two samples. If another edge follows it within the same clock, that edge is reported and the pulse is not |
| `lost` | an input edge arrived while the edge queue was full |
| `fault` | an unused operation code. Cleared by the next start |
