# Protocols

Every protocol is a program in [`programs/`](../programs). The hardware knows line codes, bit stuffing and
checksums, and no protocol: 79 of the 115 programs use none of the three. The first lines of each file say which pins it uses and what the host words mean.

"Judged by" is who decides in the tests whether the signal is right. sigrok's decoders are written by other people for
use with logic analysers; the device models follow the data sheet of the part they stand for. The receiver of this
project is never the judge of its own transmitter.

The list has gaps wherever its author did not think of a protocol, so somebody else's list decides what belongs on it: the
decoders of sigrok that work on bare pins. Every one that names a protocol and fits on eight pins has a program here that it
reads correctly. [`test_coverage.py`](../test/model/test_coverage.py) compares the two lists. GPIB and the buses of the Z80 and the
MCS-48 need more wires than the chip has.

| Protocol | Program | Role | Judged by |
|---|---|---|---|
| UART, 9600 to 3 M baud | `uart_tx`, `uart_rx` | both ends | model that samples like a receiver, sigrok `uart`; receiving with senders 3 % off |
| MIDI | `uart_tx` at 31250 baud | sender | sigrok `midi` |
| SPI, four modes, up to 15 MHz | `spi_controller` | controller | shift register model, sigrok `spi`, **the codec on the FPGA board** |
| MAX7219 display driver, AVR programming | `spi_controller` | controller | sigrok `max7219`; sigrok `avr_isp` and a model that identifies itself as an ATmega168 |
| SPI flash, up to 400 kHz | `spi_flash` | target | controller model, sigrok `spiflash` |
| I2C, 400 kHz, with clock stretching | `i2c_controller` | controller | memory model that checks the bus rules of fast mode, sigrok `i2c`, **the codec on the FPGA board** |
| DS1307 clock chip | `i2c_controller` | controller | sigrok `ds1307` |
| ST7735 colour display | `st7735` | controller | sigrok `st7735` |
| TLC5620 digital to analog converters | `tlc5620` | controller | sigrok `tlc5620` |
| I2C memory, 400 kHz | `i2c_memory` | target | controller model that checks the timing of every answer, sigrok `eeprom24xx` |
| Microwire memory 93C66 | `microwire` | controller | memory model with write protection and a busy signal, sigrok `eeprom93xx` |
| SDA2506 memory of old television sets | `sda2506` | controller | memory model that insists on 10 ms per erase or write, sigrok `sda2506` |
| Parallel output with a strobe | `parallel` | sender | sigrok `parallel` |
| 1-Wire | `onewire` | bus master | sensor model, sigrok `onewire_network` |
| CAN 2.0A, 500 kbit/s, with arbitration and acknowledge | `can` | node | sigrok `can`, a second node that checks, acknowledges and competes, and the CAN controller of a [Zynq](../fpga/README.md#four-more-controllers-and-a-known-answer) |
| USB low speed, 1.5 Mbit/s: a mouse | `usb_mouse` | device | model of a computer's port that resets it, gives it an address, reads its descriptors and asks for movements, with the bit rate 1.5 % off either way and the answers due within 6.5 bits; sigrok `usb_request` |
| USB low speed, single packets | `usb_ls_tx` | sender | sigrok `usb_packet` |
| USB Power Delivery | `usb_pd` | both messages of an exchange | sigrok `usb_power_delivery` |
| Ethernet 10BASE-T | `ethernet_rx` | receiver, frames up to 900 bytes | model of another station that loses up to 16 bits of the preamble, moves each edge by up to 12 ns, is 0.01 % off the rate, and sends link pulses and spoiled frames in between |
| Ethernet 10BASE-T | `ethernet_tx` | sender | Manchester receiver that checks the frame and its 32-bit checksum |
| MDIO | `mdio` | controller | PHY model, sigrok `mdio` |
| LPC bus of PC boards | `lpc` | host | I/O port models with and without wait states, an address where nobody answers; sigrok `lpc` for reading |
| JTAG | `jtag` | host | sigrok `jtag`, model of a chip's identity register |
| SWD | `swd` | host | sigrok `swd`, debug port model |
| SWIM, the debug port of the STM8 | `swim` | host | model that wakes up only after the right pulses, sigrok `swim` |
| PDI, the programming port of the ATxmega | `avr_pdi` | host | model that lets nobody read before the right key, sigrok `avr_pdi` |
| AUD, the branch trace of the Hitachi SH | `aud` | processor | sigrok `aud` |
| SD card, native command line | `sd_command` | host | card model through identification, sigrok `sdcard_sd` |
| LIN | `lin` | commander | sigrok `lin` |
| FlexRay static frame, 10 Mbit/s | `flexray` | sender | sigrok `flexray`, both checksums |
| Modbus RTU on RS-485 | `modbus_rtu` | controller | sigrok `modbus`, line driver timing |
| DMX512 | `dmx512` | controller | sigrok `uart` |
| DALI | `dali` | controller | sigrok `dali` |
| DSI, its predecessor | `dsi` | controller | sigrok `dsi` |
| HDMI CEC, with acknowledge | `cec` | initiator | second device model, sigrok `cec` |
| I2S | `i2s_tx` | sender | sigrok `i2s` |
| TDM audio, eight channels at 48 kHz | `tdm_audio` | sender | sigrok `tdm_audio` |
| AC '97 | `ac97` | PC side, reading and writing registers | sound chip model with a clock 0.02 % off, sigrok `ac97` |
| S/PDIF | `spdif` | sender | sigrok `spdif` |
| WS2812 light strips | `ws2812` | controller | sigrok `rgb_led_ws281x` |
| PS/2 | `ps2_device` | keyboard | sigrok `ps2` |
| Quadrature encoder | `quadrature` | encoder | sigrok `graycode` |
| Model servos, four at once | `servo` | controller | every pulse and period measured, exact to 1/256 clock; sigrok `pwm` |
| Stepper motor driver, with a ramp | `stepper_motor` | controller | sigrok `stepper_motor` |
| Seven-segment display | `seven_segment` | driver | sigrok `seven_segment` |
| Signature analysis after HP's 5004A | `signature` | the instrument | a board with a known signature, sigrok `signature` |
| Infrared NEC, RC-5, RC-6 | `ir_nec`, `ir_rc5`, `ir_rc6` | remote control | sigrok `ir_nec`, `ir_rc5`, `ir_rc6` |
| Remote control PT2262 | `rc_encode` | transmitter | sigrok `rc_encode` |
| Data over a transmitter that is switched on and off | `ook` | transmitter | sigrok `ook` |
| Morse code | `morse` | sender | sigrok `morse` |
| DCF77, the German time signal | `dcf77` | transmitter | sigrok `dcf77`, a whole minute with its parity bits |
| AM2302 humidity sensor | `am2302` | sensor | sigrok `am230x` |
| Wiegand card reader | `wiegand` | reader | sigrok `wiegand` |
| EM4100 identity tag | `em4100` | tag | sigrok `em4100` |
| T5577 tag, writing | `t55xx` | reader | sigrok `t55xx` |
| EM4305 tag, writing | `em4305` | reader | sigrok `em4305` |
| Contactless cards, ISO 14443A | `miller` | reader to card | sigrok `miller` |
| Qi wireless charging, receiver messages | `qi` | receiver | sigrok `qi` |
| Nintendo game controller | `nes_gamepad` | controller pad | console model, sigrok `nes_gamepad` |
| Sega Maple Bus (Dreamcast) | `maple_bus` | console | sigrok `maple_bus` |
| Commodore serial bus (C64) | `iec` | computer | disk drive model that takes the last byte's signal, sigrok `iec` |

Five more were [drawn by lot](drawn.md), to see what happens with protocols that nobody here chose:

| Protocol | Program | Role | Judged by |
|---|---|---|---|
| PJON over one wire | `pjon` | sender | receiver model that acknowledges |
| GameCube and N64 controller | `joybus` | controller pad | models of both consoles |
| SMBus, 100 kHz, with packet error checking | `smbus` | controller | thermometer model with the examples of its data sheet, sigrok `i2c` |
| SDQ, between a phone and its Lightning cable | `sdq` | phone | cable model that checks every pulse |
| Luos, 1 Mbaud | `luos` | node, sending and receiving | models of other nodes |

The lot was drawn from 28 analyzers that Saleae lists for its logic analyzers and that had no program here. The other 23 followed. What each
leaves out and what it was written from is on [the same page](drawn.md#the-other-23).

| Protocol | Program | Role | Judged by |
|---|---|---|---|
| Anybus CompactCom 40 in SPI mode, 10 MHz | `anybus` | host | model of the module: frame layout, both CRC-32, process data, Get_Attribute answered, repeats after damage in either direction |
| ARINC 429, 100 and 12.5 kbit/s | `arinc429` | transmitter | receiver model that measures every pulse, the bit rate and the gap, and checks the parity |
| CryptoAuthentication single wire, 230.4 kbaud | `swi_atmel` | host controller | ATSHA204A model that checks wake, every token, the CRC-16 and the waiting times, and answers |
| BiSS-C (unidirectional), 2 MHz, any length of cable | `biss_c` | master | encoder model with a line of 2 and of 100 m that counts the clock pulses, spoils a checksum and falls silent |
| CAN FD (ISO 11898-1), 500 kbit/s and 2 Mbit/s, with arbitration and acknowledge | `can_fd` | sender | a node that decodes every bit at both rates, checks stuffed bits, fixed bits, stuff count and checksum, acknowledges, wins the arbitration; two captured frames of a PEAK adapter bit by bit |
| Digital Command Control (NMRA S-9.1, S-9.2) | `dcc` | command station | decoder model on the rails that measures every half bit, checks preamble, error byte and the 5 ms between two packets for one decoder |
| DisplayPort AUX channel, 1 Mbit/s Manchester II | `dp_aux` | source | sink model with registers: native reads and writes, replies from 0.83 to 1.22 Mbit/s with jitter and drift, defer, a broken reply, no reply |
| HD44780 character display, 4-bit mode, with the busy flag | `hd44780` | controller | display model that follows the set-up of its data sheet, refuses anything while it is busy and checks the bus times for the lower supply voltages |
| HDLC/SDLC, 500 kbit/s, NRZI | `hdlc` | station, sending and receiving at the same time | model of another station with a clock 0.5 % off either way, the frames printed in X.25, frames that share a flag, a wrong checksum, an abort, bits left over |
| MIPI I3C Basic, SDR, 12 MHz push-pull and 2.4 MHz open drain | `i3c` | controller | bus model with two LSM6DSO: ENTDAA with arbitration, GETDCR, private write and read, no acknowledge, RSTDAA |
| Smart cards, ISO 7816-3, protocol T=0 | `iso7816` | reader, with the clock | card model that counts its clocks, measures every bit, asks for a character again and sends one with wrong parity |
| MBus of the University of Michigan, 400 kHz | `mbus` | mediator that sends | a ring of three members after the specification: arbitration, addresses, interjection, control bits, acknowledge, a receiver without room, a priority message, an open ring |
| MIPI DSI in low-power mode, 10 Mbit/s | `mipi_dsi_lp` | host | model of the display's lane 0: line states, escape mode, ECC, checksum, short and long packets |
| MIPI RFFE, 12 MHz | `rffe` | master | model of an antenna tuning controller (TCC-206): register 0 write, register write, extended write, register read, no response |
| Spy-Bi-Wire | `spy_bi_wire` | programmer | MSP430 model with the JTAG state machine that checks entry, slots and the 7 us limit |
| Serial flash over four wires, 15 MHz clock | `qspi` | controller, reading | flash model with the output times of a W25Q128JV, wrong data outside them, and the bus rules around /CS |
| TX-2B and RX-2B toy car remote control | `rc_tx2` | both ends | the pulse code of the data sheet, and transmitters 20 % slow and fast |
| Dynamixel protocol 2.0, 57,600 and 1 M baud | `dynamixel` | controller | servo model that checks header, length, stuffing, CRC and the line driver, with the packets of the manual |
| SDI-12, 1200 baud | `sdi12` | data recorder | sensor model that sleeps until a break and checks every time of the standard |
| SDIO card, native mode with one data line | `sdio` | host | card model from the inquiry to CMD53 in both directions, with both checksums and a register that reads differently from what was written |
| SENT (SAE J2716), ticks of 3 us, with and without a pause pulse | `sent` | sensor | engine controller model that calibrates itself on every frame, with published checksums |
| USB full speed, 12 Mbit/s | `usb_fs` | device: a mouse | model of a computer's port, as for the mouse at low speed, with damaged packets and packets for others |
| VAN (ISO 11519-3), 125 kbit/s, with arbitration and acknowledge | `van` | sender | a node that decodes every slot, acknowledges, wins the arbitration with a frame of its own; a captured frame slot by slot |

The official [PIO examples of the RP2040](https://github.com/raspberrypi/pico-examples/tree/master/pio) are what programmable I/O is usually shown with. Every protocol
among them has a program here too, except HUB75, which needs 14 wires. These seven were missing:

| Protocol | Program | Role | Judged by |
|---|---|---|---|
| APA102 light strips, 15 MHz | `apa102` | controller | model of a chain of 70 LEDs, each with its half clock of delay |
| Pulse width modulation on four pins, 0.9 us to 0.1 s | `pwm` | generator | every period and pulse measured to 1/256 clock (model) or a step of the delay line (chip), duty cycles that fall between two clocks, changes without a wrong period |
| Manchester code, 10 Mbit/s | `manchester` | both ends | Manchester receiver that checks every edge; receiving with senders 2 % off |
| Differential Manchester code (biphase mark), 10 Mbit/s | `diff_manchester` | both ends | receiver that looks only at the times of the changes; receiving with senders 2 % off, from either level |
| Serial data with a clock and a valid pin, up to 3 MHz | `clocked_input` | receiver | master with its own clock, 1 % off either way, with jitter, with and without pauses |
| Logic analyzer: times of the edges on three pins after a trigger | `logic_analyzer` | instrument | every reported time held against the edges that were made, to 0.7 ns |
| Incremental encoder, up to 1.2 M steps/s | `quadrature_decoder` | reader, count and speed | encoder model that turns, stops, trembles and changes its speed; the time per step to 0.7 ns |

And nineteen that are common in their field:

| Protocol | Program | Role | Judged by |
|---|---|---|---|
| Audio analyzer over I2S: plays a waveform and adds up what comes back, 24 bit | `i2s_analyzer` | controller, playing and recording | codec model that checks every set-up and hold time, changes the level and answers three samples late, **the codec on the FPGA board** |
| MIL-STD-1553B, 1 Mbit/s | `mil1553` | bus controller | remote terminals that check every half bit, sync, parity, number of words and the pause, and answer right, too late, too early, broken or not at all; one message with all its words from Wikipedia |
| KNX TP1, 9600 bit/s | `knx` | sender of a telegram | a bus with other devices that start at the same moment, acknowledge, refuse, are busy or silent; pulses, characters, checksum and pauses are measured; one recorded telegram |
| M-Bus for meters (EN 13757-2, -3), 2400 baud, 8E1 | `mbus_meter` | master | meters that check the request, answer with clocks 1 % off and with the longest delay allowed; the two example answers of the M-Bus user group |
| IRIG-B (B004), 100 pulses per second | `irig_b` | time code generator | every pulse is measured against the edge of a clock; whole frames compared with the frame drawn in the standard and with a calendar |
| SSI, 25-bit Gray code, 400 kHz | `ssi` | master | encoder model with a monoflop of 29 us whose shaft turns while it is read |
| HX711 converter for scales | `hx711` | host | converter model that checks every pulse and counts them until the next value is ready |
| SHT1x, 417 kHz | `sht1x` | controller | sensor model that checks the start sequence, set-up and hold times and the acknowledge, and answers with CRC-8 |
| TM1637 LED display and key driver, 100 kHz | `tm1637` | controller | chip model with display memory and a key, which acknowledges and checks set-up, hold and clock width |
| DSHOT, 150 to 600 kbit/s, and bidirectional with telemetry | `dshot` | flight controller | motor controller model that measures every pulse and answers in its group code, up to 2 % slow or fast |
| S.BUS, 100,000 baud, 8E2, inverted | `sbus` | radio receiver and flight controller at once | frame reader that checks every edge to 1 % of a bit; a sender 1.5 % slow or fast with faulty frames among the good ones |
| UPDI, 225 kbaud | `updi` | programmer | ATtiny417 model that checks breaks, parity, stop bits, guard time and rate, and answers |
| SWIO, debug port of the CH32V003 | `ch32_swio` | programmer | target model that measures every pulse and answers by stretching the low part |
| C2, 2 MHz | `c2` | programmer | C8051F30x model that checks strobes, set-up times and who drives, and answers with wait |
| PIC ICSP, low-voltage entry, 1 MHz | `pic_icsp` | programmer | PIC12F1822 model that checks the key, the command times and the turn of the line |
| PS/2, 10 to 16.7 kHz | `ps2_host` | computer | keyboard model that makes the clock at both ends of the allowed range, answers commands, waits while it is inhibited, sends again what was cut off, and makes faults |
| Apple Desktop Bus | `adb` | computer | keyboard and mouse models that check every pulse, 28 % slow and fast, one asking for service while the other is addressed |
| PlayStation controller | `psx_pad` | console | models of a digital and an analog pad that acknowledge at different speeds, and of an empty socket |
| Linear time code, 25 pictures/s | `ltc` | generator that counts by itself | reader that checks every change against the EBU tolerance (0.5 % of a bit), the rising edge at the start, the even number of zeros and all fields |

The device models of these 49 were written for this project from the published descriptions, and use the examples and captures printed there wherever
there are any. When they were written, each was tried on wrong versions of its program and refused them. No second decoder reads these signals.

## Four that need several threads

**A USB device** has 6.5 bit times, 65 instructions, to answer a packet. In `usb_mouse` one thread does nothing else:
it checks the address and the checksum and sends what the endpoint's block in data memory says. A second thread looks up
what the computer asked for, and until it is done the first one answers "not yet", as the standard provides for. A third
takes movements from the host.

**An Ethernet bit** lasts six clocks, one and a half instructions. In `ethernet_rx` two threads receive 32 bits each in turn,
so that each has the other's 32 bits to store its own. Where the frame begins is only known after the preamble, so a third
thread moves the stored words into place and checks them. For the checksum it sends the frame once more, to a pin that is an
input: the bits pass the checksum unit and go nowhere. The byte at which the checksum comes out right is the end of the frame.

**AC '97** has the sound chip make the clock: 12.288 MHz, less than five clocks of this chip per bit and never quite the rate it
should be. `ac97` does not follow every edge. It looks at the clock for a moment in each frame, takes the time of one edge to a
fraction of a clock, and places the 56 bits it needs of the next frame from there. A second thread listens and a third takes requests
from the host.

**USB at full speed** has five clocks per bit. In `usb_fs` thread 0 does nothing but answer, and starts 6 bit times after the end of
a packet, inside the 6.5 that the standard gives a device. Threads 1 and 2 prepare what it will say, checksum included, by sending it once to a pin that is left open,
and thread 3 looks up what the computer asks for. A set-up packet has 90 bits and a receive at most 32, so it is taken in parts, sampled half a clock
after each bit begins. That leaves about 4 ns for an edge that is off, and a computer's clock may be 0.05 % off, as the standard allows.

## Writing one

Wiegand, the bus of door card readers, shows the idea. A bit is a 50 us pulse on one of two wires, every 2 ms:

```
        pin  1, 0        ; low now, at T
        adv  50us
        pin  1, 1        ; high at T + 50 us
        adv  1.95ms      ; the next bit
```

The numbers in the source are the numbers in the standard. There is no loop to tune and nothing to count, and the
same source works at another clock rate after changing the `.clock` line.

Three steps make it a protocol of this project:

1. Put the program in `programs/`. `PYTHONPATH=tools python -m vernier.asm programs/wiegand.s` lists its machine
   code or says what is wrong with it.
2. Add a line to [`test/protocols/decoded.py`](../test/protocols/decoded.py): the words the host sends, which pin is which wire, and
   what a sigrok decoder has to read from them. If the program talks to a device, write that device in
   [`devices.py`](../test/protocols/devices.py) and a test next to the others in [`buses.py`](../test/protocols/buses.py).
3. `make model` runs it on the reference model, and `make check` on the chip as well, from the same line.

## Several at once

Programs are written for thread 0 and pin 0. `link` in [`tools/vernier/asm.py`](../tools/vernier/asm.py) puts several on one chip: it
gives each its own threads and its own part of the memory, and pin numbers are set from outside:

```sh
PYTHONPATH=tools python -m vernier.asm programs/i2c_controller.s programs/spi_controller.s:MOSI=2,SCK=3,MISO=4,CS=5 \
    programs/uart_tx.s:TX=6 programs/ws2812.s:PIN=7
```

[`together.py`](../test/protocols/together.py) runs these four at the same time, on all eight pins, and judges each as if it were alone.
