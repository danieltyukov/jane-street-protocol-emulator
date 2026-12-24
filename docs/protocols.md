# Protocols

Every protocol is a program in [`programs/`](../programs). The hardware knows line codes, bit stuffing and
checksums, and no protocol: 51 of the 66 programs use none of the three. The first lines of each file say which pins it uses and what the host words mean.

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
| CAN 2.0A, 500 kbit/s, with arbitration and acknowledge | `can` | node | sigrok `can`, a rival node that wins the arbitration |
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

## Three that need several threads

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
