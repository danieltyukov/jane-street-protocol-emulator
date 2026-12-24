# Protocols

Every protocol is a program in [`programs/`](../programs). The hardware has no notion of any of them. The first lines
of each file say which pins it uses and what the host words mean.

"Judged by" is who decides in the tests whether the signal is right. sigrok's decoders are written by other people for
use with logic analysers; the device models follow the data sheet of the part they stand for. The receiver of this
project is never the judge of its own transmitter.

| Protocol | Program | Role | Judged by |
|---|---|---|---|
| UART, 9600 to 3 M baud | `uart_tx`, `uart_rx` | both ends | model that samples like a receiver, sigrok `uart`; receiving with senders 3 % off |
| MIDI | `uart_tx` at 31250 baud | sender | sigrok `midi` |
| SPI, four modes, up to 15 MHz | `spi_controller` | controller | shift register model, sigrok `spi`, **the codec on the FPGA board** |
| SPI flash, up to 400 kHz | `spi_flash` | target | controller model, sigrok `spiflash` |
| I2C, 400 kHz, with clock stretching | `i2c_controller` | controller | memory model that checks the bus rules of fast mode, sigrok `i2c`, **the codec on the FPGA board** |
| I2C memory, 400 kHz | `i2c_memory` | target | controller model that checks the timing of every answer, sigrok `eeprom24xx` |
| 1-Wire | `onewire` | bus master | sensor model, sigrok `onewire_network` |
| CAN 2.0A, 500 kbit/s, with arbitration and acknowledge | `can` | node | sigrok `can`, a rival node that wins the arbitration |
| USB low speed, 1.5 Mbit/s: a mouse | `usb_mouse` | device | a computer's port that resets it, gives it an address, reads its descriptors and asks for movements, with the bit rate 1.5 % off either way and the answers due within 6.5 bits; sigrok `usb_request` |
| USB low speed, single packets | `usb_ls_tx` | sender | sigrok `usb_packet` |
| USB Power Delivery | `usb_pd` | both messages of an exchange | sigrok `usb_power_delivery` |
| Ethernet 10BASE-T | `ethernet_rx` | receiver, frames up to 900 bytes | another station that loses up to 16 bits of the preamble, moves each edge by up to 12 ns, is 0.01 % off the rate, and sends link pulses and spoiled frames in between |
| Ethernet 10BASE-T | `ethernet_tx` | sender | Manchester receiver that checks the frame and its 32-bit checksum |
| MDIO | `mdio` | controller | PHY model, sigrok `mdio` |
| JTAG | `jtag` | host | sigrok `jtag`, model of a chip's identity register |
| SWD | `swd` | host | sigrok `swd`, debug port model |
| SD card, native command line | `sd_command` | host | card model through identification, sigrok `sdcard_sd` |
| LIN | `lin` | commander | sigrok `lin` |
| FlexRay static frame, 10 Mbit/s | `flexray` | sender | sigrok `flexray`, both checksums |
| Modbus RTU on RS-485 | `modbus_rtu` | controller | sigrok `modbus`, line driver timing |
| DMX512 | `dmx512` | controller | sigrok `uart` |
| DALI | `dali` | controller | sigrok `dali` |
| HDMI CEC, with acknowledge | `cec` | initiator | second device model, sigrok `cec` |
| I2S | `i2s_tx` | sender | sigrok `i2s` |
| S/PDIF | `spdif` | sender | sigrok `spdif` |
| WS2812 light strips | `ws2812` | controller | sigrok `rgb_led_ws281x` |
| PS/2 | `ps2_device` | keyboard | sigrok `ps2` |
| Infrared NEC, RC-5, RC-6 | `ir_nec`, `ir_rc5`, `ir_rc6` | remote control | sigrok `ir_nec`, `ir_rc5`, `ir_rc6` |
| AM2302 humidity sensor | `am2302` | sensor | sigrok `am230x` |
| Wiegand card reader | `wiegand` | reader | sigrok `wiegand` |
| EM4100 identity tag | `em4100` | tag | sigrok `em4100` |
| Qi wireless charging, receiver messages | `qi` | receiver | sigrok `qi` |
| Nintendo game controller | `nes_gamepad` | controller pad | console model, sigrok `nes_gamepad` |

## Two that need several threads

**A USB device** has 6.5 bit times, 65 instructions, to answer a packet. In `usb_mouse` one thread does nothing else:
it checks the address and the checksum and sends what the endpoint's block in data memory says. A second thread looks up
what the computer asked for, and until it is done the first one answers "not yet", as the standard provides for. A third
takes movements from the host.

**An Ethernet bit** lasts six clocks, one and a half instructions. In `ethernet_rx` two threads receive 32 bits each in turn,
so that each has the other's 32 bits to store its own. Where the frame begins is only known after the preamble, so a third
thread moves the stored words into place and checks them. For the checksum it sends the frame once more, to a pin that is an
input: the bits pass the checksum unit and go nowhere. The byte at which the checksum comes out right is the end of the frame.

## Writing one

`programs/wiegand.s` is among the shortest. A bit is a 50 us pulse on one of two wires, every 2 ms:

```
        pin  1, 0        ; low now, at T
        adv  50us
        pin  1, 1        ; high at T + 50 us
        adv  1.95ms      ; the next bit
```

The numbers in the source are the numbers in the standard. There is no loop to tune and nothing to count, and the
same source works at another clock rate after changing the `.clock` line.
