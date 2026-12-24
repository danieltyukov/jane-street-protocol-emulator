![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg)

# Vernier

A chip that speaks hardware protocols from firmware: four small processors that share eight pins, and that can place and
time every edge **between** two clock cycles. By team **Off the Clock** (Daniel Tyukov), for the Jane Street
[protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/), in IHP's
130 nm CMOS5L process through Tiny Tapeout, 8x4 tiles.

**[Open the page](https://danieltyukov.github.io/jane-street-protocol-emulator/)** to place an edge, follow it down to the transistors that
delay it, and run the programs in your browser.

<a href="https://danieltyukov.github.io/jane-street-protocol-emulator/"><img src="docs/img/dive.webp" width="100%" alt="A flight from the whole die into one delay line. The wires an edge runs through light up blue, then the metal layers come off one by one until only the transistors are left."></a>

Drawn from the layout file the chip is made from.

## Why time is a number here

On the programmable I/O of a microcontroller, such as the PIO of an RP2040, an edge happens when an instruction runs. A Vernier
program says *when* an edge has to happen, in steps of 1/256 clock, and hardware puts it there:

```
        pin  1, 0        ; low now, at T
        adv  50us
        pin  1, 1        ; high at T + 50 us, wherever that falls between two clock edges
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/edge_dark.svg">
  <img src="docs/img/edge_light.svg" alt="An edge asked for at 2.73 clocks leaves on the falling clock edge at 2.5 and takes 17 delay steps more, so the pin changes at 2.73.">
</picture>

- Bit rates need not divide the clock. 115200 baud from 60 MHz comes out within 3 parts per million.
- The numbers in a program are the numbers in the protocol's standard. There are no delay loops to count.
- Four threads run side by side and cannot disturb each other's timing, unless they share a pin. One of the tests has the chip be an I2C
  controller, an SPI controller, a UART and a driver for a light strip, all at once.
- An action that comes too late raises a flag. It is never late in silence.
- **The chip can measure what it talks to.** A register shifts all edges of a pin while the program runs unchanged. Move the
  data towards the clock until the other device misreads, and you have its real setup and hold time.

This is that measurement, made with this design on an FPGA. The device is the audio codec of the board, and the
program is the ordinary SPI controller:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/codec_spi_dark.svg">
  <img src="docs/img/codec_spi_light.svg" alt="Map of right and wrong transfers over SPI clock rate and data timing. Transfers fail only in a band about 3 ns wide around the clock edge, at every rate from 5 to 10 MHz.">
</picture>

The clock period of the design in this test was 25 ns, more than the whole width of the figure.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/blocks_dark.svg">
  <img src="docs/img/blocks_light.svg" alt="Block diagram. Programs in instruction memory run on four threads. Their timed actions go through the pin stage to eight edge placers and the pins. Four edge timers send the times of input edges back to the threads.">
</picture>

## Reprogrammed after the hardware was written

The hardware knows line codes, bit stuffing and checksums, and no protocol. Everything else is a program:

- **66 programs**, in the families below. 51 of them use none of the line codes, stuffing or checksums.
- **The last 33 were written without touching the RTL**: [the USB mouse](https://github.com/danieltyukov/jane-street-protocol-emulator/commit/e200843),
  [the Ethernet receiver](https://github.com/danieltyukov/jane-street-protocol-emulator/commit/a0e6e33), [ten more](https://github.com/danieltyukov/jane-street-protocol-emulator/commit/ba57a37) and
  [sixteen more](https://github.com/danieltyukov/jane-street-protocol-emulator/commit/e098a5d) and the five of the next point. The RTL changed after that for speed and to fix defects, never to make a
  protocol possible.
- **Five were drawn by lot.** The rules, and the state of the RTL, were
  [committed](https://github.com/danieltyukov/jane-street-protocol-emulator/commit/c92fd1b) before a public random number picked them from Saleae's lists of analyzers:
  PJON, the GameCube and N64 controller, SMBus with error codes, SDQ (the wire on which an iPhone asks its cable what it is)
  and Luos. All five run in simulation. [docs/drawn.md](docs/drawn.md) says how, who judges them and what they leave out.
- **Most of the list is not our own choice either.** The sigrok project has decoders for some fifty protocols that run over bare wires, and
  every one that fits on eight pins has a program here. sigrok reads each of them correctly, and
  [a test](test/model/test_coverage.py) compares the two lists.
- **Programs are small.** The middle one of the 66 has 40 instructions, and the largest, the USB mouse, 205. The memory holds 512.
  56 of the programs need only one of the four threads.

| Family | Examples |
|---|---|
| Computers and networks | **USB low-speed mouse, 10BASE-T Ethernet sent and received**, USB Power Delivery, LPC, MDIO, PS/2, SD card |
| Chip to chip | SPI and I2C as controller and as target, 1-Wire, Microwire, parallel bus, displays, WS2812 |
| Vehicles and industry | **CAN with arbitration**, FlexRay, LIN, Modbus, DMX512, DALI, stepper motors, servos |
| Debug and programming | JTAG, SWD, SWIM, PDI |
| Sound and picture | I2S, TDM, **AC '97, where the sound chip makes the clock**, S/PDIF, HDMI CEC |
| Radio, light and cards | infrared and radio remotes, contactless cards, three kinds of identity tags, Wiegand, Qi charging |

[docs/protocols.md](docs/protocols.md) lists all of them and says who judges each in the tests: a decoder written by others, or a
model of the device at the other end. What does not fit are buses of more than eight wires and bits shorter than about four clocks.

## Run one now

[The page](https://danieltyukov.github.io/jane-street-protocol-emulator/#bench) runs the programs in the browser, on the reference model and with
the test devices at the other end. Change a program, zoom in until single clocks are visible, and shift a pin's edges until the
device misreads. `make web` serves the same page locally.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/web_dark.png">
  <img src="docs/img/web_light.png" alt="An SPI transfer on the page: the data edge has been shifted to 3.4 ns before the clock edge, and the device's answer is wrong.">
</picture>

## Status

| | |
|---|---|
| Design | complete: 47,558 cells and two memories on 1724 x 711 um |
| Layout | done, 60 MHz met at the slow corner, no design rule errors, all 10 of Tiny Tapeout's prechecks pass. [docs/layout.md](docs/layout.md) |
| Tests | 110 on the chip. On the reference model 176 of protocols and 300 of the bit engine in random settings. Random programs on both, proofs. [docs/verification.md](docs/verification.md) |
| FPGA | runs on a PYNQ-Z2 at 40 MHz and talks to a real chip over I2C and SPI. [fpga/README.md](fpga/README.md) |

## Try it

Needs [`uv`](https://docs.astral.sh/uv/), Yosys, Verilator and Icarus Verilog 13
([Tiny Tapeout's build](https://github.com/TinyTapeout/iverilog/releases/tag/v13.0); version 12 leaves
the CMOS5L flip-flops unknown). sigrok-cli adds the independent decoders. Set `IVERILOG13` if it is not in `~/.local/opt/iverilog-13/bin`.

```sh
make setup       # once: support tools, Python environment, cell library
make model       # every protocol program on the reference model, two minutes
make -j4 check   # everything
```

To write a program, start from [Writing one](docs/protocols.md#writing-one) and [the instruction set](docs/isa.md). On hardware,
[`tools/vernier/host.py`](tools/vernier/host.py) calibrates the chip, loads a program and exchanges words with it. It reaches the
chip through the Tiny Tapeout demo board ([`demoboard.py`](tools/vernier/demoboard.py)) or, on the FPGA, through JTAG
([`jtag.py`](tools/vernier/jtag.py)).

## Where things are

| | |
|---|---|
| [docs/architecture.md](docs/architecture.md) | how it works and why it is built this way, with its limits |
| [docs/isa.md](docs/isa.md) | the instruction set. The assembler, the model and the RTL are written from it |
| [docs/protocols.md](docs/protocols.md) | the programs |
| [docs/layout.md](docs/layout.md) | how it became a layout, and which attempts failed |
| [docs/verification.md](docs/verification.md) | what is tested, what is proved, and what is not |
| [docs/info.md](docs/info.md) | datasheet page with the register map |
| [`src/`](src) | RTL and layout configuration |
| [`tools/vernier/`](tools/vernier) | assembler, reference model, host library |
| [`programs/`](programs) | one file per protocol |
| [`web/`](web), [`scripts/`](scripts) | the page, and how its data and pictures are made from the layout file |
| [`test/`](test), [`fpga/`](fpga) | tests, and the FPGA version |

## License

Apache-2.0, see [LICENSE](LICENSE).
