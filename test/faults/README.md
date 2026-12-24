# Planted faults

`faults.py` breaks the design by rule, one place at a time: every `&&` becomes `||`, every constant is once one higher and once one
lower, every assignment is left out once, and so on, 2,190 faults in all. Nobody picks them, so nobody can pick the easy ones. Each has
to make a test fail.

```sh
make faults                      # all of them: a day of processor time
make faults FAULTS="--only 1382" # one
.venv/bin/python test/faults/faults.py list
```

42 of the 2,190 do not compile. Of the other 2,148, **1,848 make a test fail** and 300 do not. Each of the 300 has its reason
[below](#what-cannot-be-noticed). For 250 of them it is that a register starts with another value and is set before anything looks at it.

## What the tests did not notice at first

A fault that nothing notices is either no fault or a hole in the tests, so each was looked at by hand. These were holes. The design was
right in every case, but nothing would have said so if it had not been. Each has a test now that passes on the design and
fails with the fault:

| The fault | What it breaks | The test |
|---|---|---|
| "T has passed" is no longer remembered | A program that polls memory for 0.2 s without waiting: its T is so far behind that it looks like the future, and the pin does not move | `action_after_a_busy_wait` |
| Time ahead is compared with one bit too few, in three places | An action 70 to 140 ms ahead happens at once | `action_far_ahead` |
| A start does not clear the thread's event | A thread that is started again goes on at an `await` without a new signal | `event_before_a_start` |
| The correction of clock recovery loses its sign | Bits longer than half a millisecond are read wrong when an edge comes early | `slow_bits_followed` |
| The word that a memory delivers is not kept for the host | The host reads the memories wrong. Programs do not, and the FPGA tests would have shown it, but no simulation did | `memories_through_the_host` |
| The port's bit counter is not cleared between frames | After a frame that broke off, all that follow are shifted | `memories_through_the_host`, which breaks frames off |
| A write from the host is dropped when its frame ends before the memory was free | The word is missing. Only happens while the threads keep the memory busy | `busy_memory` |
| The next word for the host counts as taken at its first bit, or one bit before its last | A frame that breaks off loses it | `word_stays` |
| A tap that settled the wrong way is not filled in | An edge that was caught in the middle of the tap's change is reported nanoseconds off | the edge timer's bench with one wrong tap in every sample |
| An edge exactly one clock old is not clipped | It is reported as new, a clock off. Takes a step length at which some number of steps is exactly 256/256 clock, which 53 of 381 have | the same bench at such a step, 407 ps |
| The first bit of the status is the second one | The host is not told that a word waits, and sees it only in the count | `status_word`, which checks every bit in every state |
| The count of words that the host knows of does not go down | A host that reads more words than the status counted takes one out that arrives in the meantime, and cannot know that it is one | `words_not_counted` |
| `blur` or `close` is never set, is set for another pin, or cannot be cleared; clearing one flag clears others too (30 faults) | The host trusts an edge that is not where it should be. Until then no chip test looked at these two flags | `every_flag` |
| A correction of clock recovery outlives the start of a thread | A thread that is started again in the middle of a receive has a wrong T after its next `get` | random programs that do nothing else, `run.py --first 1048576` |
| An unused bit or address does not read as zero, or the calibration reads wrong after a reset (30 faults) | The host sees a value that means nothing | `every_register` |
| The time or the thread of the first late action is replaced by a later one, or is not 0 after a reset (9 faults) | The host looks for the mistake in the wrong thread | `every_flag`, `every_register` |
| A pin in mode 3 follows the wrong neighbour | An odd pin drives when it should not. The programs that use this mode only do so on an even pin | `every_pin_mode` |
| The host's stop does not stop, or stops another thread | | `one_thread_stopped` |
| A checksum starts with another value, or survives a reset | Only shows in a program that the host loads right after a reset without clearing it. `Host.load` clears it | `after_a_reset`, which resets a chip that is full of ones |

Six more need rare moments: up to 1,600 random programs on top of the 224 that a fault gets here. The design itself has passed 6,000.
Six faults in the counters that keep the placer's edges apart are caught by nothing but its [proof](../formal), which is part of the campaign now.

## What cannot be noticed

| The fault | Number | Why it changes nothing |
|---|---:|---|
| A register between two stages of the pipeline, or in the history of the pins, starts with another value | 127 | It takes a new value on every clock, and no thread runs before the host has sent a whole word |
| A thread's address, event, line level, queues or receiver start with another value | 68 | The start of a thread sets them all |
| The registers of a receive, of a host frame or of the words told to the host start with another value | 40 | The start of a receive or the pause before a frame sets them |
| The marks for "a word was written" start with another value | 15 | They last one clock, and in that clock no thread runs |
| The host port's marks for the idle byte and the zeros behind the status change between frames | 6 | The end of every header sets the mark anew, and the zeros never leave the chip |
| The last bit's value is not cleared where the count of equal bits is | 6 | With a count of 0 it is not looked at |
| The limits of the edge timer's clipping and of `blur` are one unit off | 6 | 1/256 clock, less than a delay step. The margin of `blur` is 24 units wide |
| A line without an edge counts as 63 or 65 steps instead of 64, or its last tap is filled in | 4 | From 63 steps on the result is clipped to one clock, at every step length in the range |
| The host port takes its signals from the first of two synchronising flip-flops | 4 | A simulation has no metastability, which is what the second is for |
| Both flip-flops of a pair in the placer start at 1 | 3 | The pin is their exclusive or |
| `sync` and `T has passed` at exact equality | 3 | T is then set to the value it already has |
| An input that the design does not use is not the one named as unused | 3 | It is named only to keep the linter quiet |
| MISO moves in the idle byte and while the host writes | 3 | No one listens then |
| Setting number 12 is accepted | 2 | It does not exist: a shifted 1 falls out of the word |
| The next word is fetched one bit earlier or later | 2 | Half a word is left for it either way |
| An action counts as long gone one clock later than now | 1 | It is late either way, with the largest skew too, and leaves at once |
| The reset that the chip uses ends one clock earlier | 1 | The second flip-flop of the pair is there for metastability, which a simulation does not have |
| A loop over 32 bits runs once more | 1 | The extra bit is outside the word |
| The word for the calibration register changes in the first of its two clocks | 1 | The latches take it in the second. The version for the FPGA uses the first, and with it `every_register` fails as it should |
| Setting 7 waits for the receiver by two conditions instead of one | 1 | The other condition is already there |
| An unused branch code is taken | 1 | The assembler has no name for it |
| The sign of a time is taken from the bit below it | 1 | The value is always far smaller than either |
| Reading a register also reads a memory | 1 | The answer is not used, and the threads go first |
