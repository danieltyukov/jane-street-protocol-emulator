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

None of them has been tried yet.
