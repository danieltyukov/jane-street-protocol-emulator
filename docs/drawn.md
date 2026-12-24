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
