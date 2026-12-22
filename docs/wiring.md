# Wiring and commissioning

| Device | UNO R3 connection |
|---|---|
| S1 signal, 0° (+X) | D9 |
| S2 signal, 120° | D10 |
| S3 signal, 240° | D11 |
| X+ / X− | A0 / A1 |
| Y+ / Y− | A2 / A3 |
| USB | Power for UNO and serial at 115200 |
| External supply negative | UNO GND and all servo grounds |

**Power all three servo positive leads from the external regulated 5 V, 4 A rail only.**
Keep its positive rail separate from UNO 5V. Use a common ground and route motor
return currents directly to the supply through suitably rated distribution wiring.
4 A is the specified supply rating. Simultaneous starts or stalls may exceed it.
Check the actual servo current ratings and rail voltage under load. Cut motor power
if a joint binds, the supply sags, or the board resets. Keep fingers clear of links
and disconnect power before rewiring or fitting horns.
See [Arduino servo power guidance](https://docs.arduino.cc/learn/electronics/servo-motors/).

## First power-on

1. Leave horns disconnected and motor power off. Verify polarity, signal order and common ground. Connect USB, upload and open Serial Monitor at 115200 with Newline.
2. Send `HOME`, then enable servo power. Let shafts center. Switch off and fit horns pointing radially outward, nearly horizontal. Recheck HOME unloaded before joining the links with power off. Use small trims to level.
3. With no ball, power up in HOME and send `SWEEP`. The +X edge should dip first, then the +Y edge should rise a quarter cycle later. Stop for binding or reversed servos. Correct DIR signs in config and re-upload as needed.
4. Send `TOUCH`. Confirm ball=0 unloaded and ball=1 with the actual ball. Record raw extrema near each active edge. Set increasing RAW minima/maxima and invert axes as needed. Re-upload and confirm center near (0,0), +X toward S1 and +Y toward 90° counterclockwise from S1 viewed from above.
5. Start with `SET 0 0`, `I 0`, then `PID`. Place the ball near center. An offset toward S1 should raise that edge. Remove the ball and return to HOME if feedback runs away. Confirm smooth leveling after loss. Try CIRCLE only after stable centering.

## Tuning log

Use small changes. Increase P for weak correction, add D to damp oscillation,
then add only enough I to remove persistent bias. Check leveling first.

| Date | Ball | P | I | D | Trim 1/2/3 | Overshoot / settling / notes |
|---|---|---|---|---|---|---|
| | | | | | | |
