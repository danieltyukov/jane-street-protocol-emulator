# Five protocols drawn by lot

The programs in this project were chosen by its author, or by the sigrok project's list of decoders. Neither says what happens
with a protocol that nobody thought of. So five more are drawn from someone else's list.

## The rules

They were committed before the lot was drawn.

- **The list** is every analyzer that Saleae names for its logic analyzers, its [own](https://support.saleae.com/protocol-analyzers/supported-protocols)
  and those [shared by users](https://support.saleae.com/community/community-shared-protocols), as of 24 December 2026. The 28 that have no program here
  and that no line of the table below rules out go into the hat: they are in [`scripts/draw.py`](../scripts/draw.py).
- **The lot** is round 35111172 of the [drand](https://drand.love) randomness beacon, due on 24 December 2026, 18:28:00 UTC. Nobody can know it earlier,
  and everybody can look it up later. `python3 scripts/draw.py` repeats the draw.
- **The hardware stays as it is.** The RTL in `src/` is git tree `b709ba3ff025`, and `git rev-parse HEAD:src` shows it.
- **All five are reported here**, also those that turn out not to work, with the size of the program, who judges it and what it leaves out.

| Not in the hat | Why |
|---|---|
| 1-Wire, asynchronous serial, CAN 2.0B, DHT2x, DMX512, HDMI CEC, I2C, I2S, infrared, JTAG, LIN, LPC, MDIO, MIDI (a UART at 31,250 baud), Modbus, parallel buses, PS/2, quadrature, SD card, S/PDIF, SPI, SPI flash, SWD, TDM, USB at low speed, Wiegand | has a program already |
| NAND flash | more than eight wires |
| 10BASE-T1S | half a bit lasts 40 ns, 2.4 clocks. The limit of about four clocks is in [architecture.md](architecture.md#limits) |
| CAN XL | its description is not public |
| Manchester code, PWM, time between edges | not protocols |

## The result

Round 35111172 is `bd2a1f9a8ba6f680046d8ae2b4cc5c780a0abdba7f37484b25a2d6ea9ab383dd`, which draws:

1. PJON
2. GameCube and N64 controller
3. SMBus with packet error checking
4. SDQ
5. Luos

All five run, on the reference model and on the RTL of the tree above. The programs are ordinary ones in [`programs/`](../programs), and the
judges are in [`test/protocols/drawn.py`](../test/protocols/drawn.py).

| Protocol | Program | What it does | Left out |
|---|---|---|---|
| PJON | `pjon`, 163 instructions | sends packets of up to 255 bytes at 16 kbaud. Waits until the wire is free, adds the length and both checksums (CRC-8 or CRC-32), keeps the wire busy until the receiver acknowledges | receiving. Sending again when nobody answers is up to the host |
| GameCube and N64 controller | `joybus`, 68 | is the controller of either console: says what it is, answers polls from the buttons in data memory, takes the motor command | the console's side, the N64's memory and rumble packs, the GameCube's other poll formats |
| SMBus with packet error checking | `smbus`, 87 | is the controller at 100 kHz, with clock stretching. Computes the code it sends and checks the one it receives | the target's side, giving out addresses (ARP), the alert line |
| SDQ, the wire on which an iPhone asks its Lightning cable what it is | `sdq`, 87 | is the phone: wakes the accessory, sends requests, checks the answer's CRC | the accessory's side |
| Luos | `luos`, 171 | is a node of the network at 1 Mbaud. One thread waits for a quiet bus, sends, notices collisions and waits for the acknowledge. A second one receives, checks and acknowledges | finding out in which order the nodes are wired, which takes two more pins. Time stamps |

Who says that they are right:

| Protocol | Judge | Written from |
|---|---|---|
| PJON | a receiver that measures the pads, samples the bits, checks both checksums and acknowledges. One more device talks first, and one is not there | the project's [PJON 4.0](https://github.com/gioblu/PJON/blob/master/specification/PJON-protocol-specification-v4.0.md) and [PJDL 5.0](https://github.com/gioblu/PJON/blob/master/src/strategies/SoftwareBitBang/specification/PJDL-specification-v5.0.md) specifications |
| GameCube and N64 controller | both consoles, which read each bit 2 us after it began and check every pulse | the [N64brew wiki](https://n64brew.dev/wiki/Joybus_Protocol) and [Jeff Longo's measurements](https://jefflongo.dev/posts/gc-controller-reverse-engineering-part-1/) |
| SMBus with packet error checking | a thermometer that insists on the times of the bus and refuses a wrong code. sigrok reads the bytes | the data sheet of the [MLX90614](https://media.melexis.com/-/media/files/documents/datasheets/mlx90614-datasheet-melexis.pdf). Two of its examples, with the codes 30 and 48, are in the test |
| SDQ | a cable that checks every pulse against the least and the most in the table, and the CRC | [an article by nyansatan](https://nyansatan.github.io/lightning/), who worked it out: Apple publishes nothing about it. Its example, 74 00 02 with the CRC 1F, is in the test |
| Luos | other nodes, which send to this one, to others and with a wrong bit, acknowledge, and disturb | the [source of the Luos engine](https://github.com/Luos-io/luos_engine), for want of a full description |

sigrok has no decoder for the other four, so their only judges are models written for this test. None of the five has met a real device.

The simulation of the chip found a mistake that the reference model had let pass: when the host was slow with its next word, `sdq` left
itself too little time for the edge after it. The model's host had always been fast. With one that takes 0.5 ms per word, `smbus` failed in the
same way. Both are corrected, and all five are now tested with a slow host too.

## The other 23

The lot left 23 names in the hat. They have programs now as well, again on the RTL of the tree above, so all 28 run on the reference model and on
the chip in simulation. [`test_coverage.py`](../test/model/test_coverage.py) holds the list against the programs. None of the 23 has met a real device.

| Protocol | Program | Left out | Written from |
|---|---|---|---|
| Anybus CompactCom over SPI | `anybus`, 102 instructions | toggling and repeating, which the host's driver decides, the three-wire mode, the interrupt line, 50 MHz | HMS's [software design guide](https://hmsnetworks.blob.core.windows.net/nlw/docs/default-source/products/anybus/manuals-and-guides---manuals/hms-hmsi-216-125.pdf), with its three examples of the checksum |
| ARINC 429 | `arinc429`, 30 | the slopes of the pulses, which a line driver makes, and a schedule of labels | [Alta's tutorial](https://altadt.com/download/arinc-tutorial-and-reference) and the word printed bit by bit in [Wikipedia](https://en.wikipedia.org/wiki/ARINC_429) |
| Atmel and Microchip SWI | `swi_atmel`, 111 | the meaning of the commands, and getting back in step after a time-out | the data sheet of the [ATSHA204A](https://ww1.microchip.com/downloads/en/DeviceDoc/ATSHA204A-Data-Sheet-40002025A.pdf) and its examples |
| BiSS-C | `biss_c`, 67 | access to registers, several encoders in a chain, positions over 32 bits | the BiSS association's protocol description and application note AN21, with its example |
| CAN FD | `can_fd`, 150 | receiving, 29-bit identifiers, frames without a change of rate, error frames | Bosch's specification 1.0 and two [frames captured by the sigrok project](https://sigrok.org/gitweb/?p=sigrok-dumps.git), bit by bit |
| Digital Command Control | `dcc`, 51 | stretched zeros, the RailCom gap, service mode | NMRA [S-9.1](https://www.nmra.org/sites/default/files/s-91-2004-07.pdf) and S-9.2, with the packet of its figure 1 |
| DisplayPort AUX | `dp_aux`, 104 | repeating a request, which the host does, I2C over AUX, Fast AUX. The pair needs a differential driver | TI's [SDAA295](https://www.ti.com/lit/pdf/SDAA295), [SLLA680](https://www.ti.com/lit/pdf/SLLA680) and [SN65DSI86](https://www.ti.com/lit/ds/symlink/sn65dsi86.pdf), with captured requests. The standard is not public |
| HD44780 display | `hd44780`, 63 | displays with one line or 5x10 dots | [Hitachi's data sheet](https://www.sparkfun.com/datasheets/LCD/HD44780.pdf) |
| HDLC and SDLC | `hdlc`, 148 | NRZ, the 32-bit checksum, everything above the frame | RFC 1662 and ITU-T X.25, with all four frames of its appendix I, bit by bit |
| I3C | `i3c`, 164 | in-band interrupts, hot-join, the faster HDR modes, I2C devices on the same bus | ST's [AN5879](https://www.st.com/resource/en/application_note/an5879-introduction-to-i3c-for-stm32-mcus-stmicroelectronics.pdf), with its worked example, and TI's times for the [AM68A](https://www.ti.com/lit/ds/symlink/am68a.pdf) |
| ISO 7816 smart card | `iso7816`, 162 | T=1, the inverse convention, changing the speed by request | [ETSI TS 102 221](https://www.etsi.org/deliver/etsi_ts/102200_102299/102221/17.01.00_60/ts_102221v170100p.pdf), with its examples C.1.2 and C.1.3 |
| MBus | `mbus`, 106 | messages of the members. A member has to pass every edge on within 10 ns, and a program needs 0.3 us, so the chip can only be the mediator, the node that makes the clock | the University of Michigan's [specification](https://github.com/mbus/mbus/blob/master/m3_mbus_releases/r04p2g/doc/MBus_Specification.pdf) |
| MIPI DSI in low-power mode | `mipi_dsi_lp`, 88 | reading from the display, the ultra-low-power state, the high-speed mode | ST's [AN4860](https://www.st.com/resource/en/application_note/an4860-introduction-to-dsi-host-on-stm32-mcus-and-mpus-stmicroelectronics.pdf), with its packets. The standard is not public |
| MIPI RFFE | `rffe`, 76 | 26 MHz, several masters, interrupts. Extended reads are not tested | the data sheet of onsemi's [TCC-206](https://datasheet.chipsmall.com/TCC-206A-RT/548779.pdf). The standard is not public |
| MSP430 Spy-Bi-Wire | `spy_bi_wire`, 69 | the clock for the processor, and with it access to its memory | TI's [SLAU320](https://www.ti.com/lit/ug/slau320aj/slau320aj.pdf), with its examples |
| QSPI | `qspi`, 89 | writing, and reading with the address on four wires | the data sheet of the [W25Q128JV](https://www.pjrc.com/teensy/W25Q128JV.pdf) |
| Realtek TX2/RX2 remote control | `rc_tx2`, 62 | the carrier of the infrared version | Silan's data sheet of the TX-2B and RX-2B. Realtek's own does not print the code |
| Robotis Dynamixel | `dynamixel`, 120 | calls that several servos answer | [Robotis's manual](https://emanual.robotis.com/docs/en/dxl/protocol2/), with its packets |
| SDI-12 | `sdi12`, 87 | repeating a command, checking the CRC that ends some answers, service requests | [the specification](https://www.sdi-12.org/specification), version 1.4, with its examples |
| SDIO | `sdio`, 168 | four data lines, block mode, interrupts | the simplified specifications of the SD Association |
| SENT | `sent`, 33 | the slow channel, frames with fewer than six digits | Allegro's AN296177, with four of its frames, and Microchip's DS70005629 |
| USB at full speed | `usb_fs`, 293 | suspend and resume, data from the computer, packets of more than 8 bytes | the [USB 2.0 specification](https://www.pjrc.com/tmp/usb20.pdf) |
| VAN | `van`, 89 | receiving, the reply inside a frame, repeating a lost frame | the [notes of an analyzer's author](https://github.com/morcibacsi/VanAnalyzer), with a captured frame, slot by slot. The standard is not public |

[docs/protocols.md](protocols.md) says for each who is at the other end of the wires in the tests.
