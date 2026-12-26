# RRS ball-balancing plate

A plate on three servo-driven legs that finds a ball with a touchscreen and tilts to bring it to the center.

> **Status: in progress.** The firmware and CAD are written, but the plate isn't balancing a ball yet. The starting PID gains are untested on hardware.

<img src="docs/geometry.png" width="560" alt="Side view of one leg: a servo turns a 35 mm crank, which moves a 60 mm link attached under the touch panel">

*One of the three legs, from the [CAD spec](cad/ball-balancing-plate-cad-spec.pdf). The full model is in [STEP format](cad/ball-balancing-plate-v2.step).*

## How it works

An UNO R3 reads a resistive panel and controls three revolute–revolute–spherical legs.
The 50 Hz controller holds center height fixed and commands pitch and roll.
The panel runs a separate settling state machine with contact checks before and
after each pair of five-reading medians. An EMA smooths valid positions.
Loss holds the last tilt for up to 150 ms, then clears PID history and slews
toward level. HOME is the startup mode.

## Hardware and geometry

- Arduino UNO R3, USB data cable, three MG996R servos and horns
- Regulated external 5 V / 4 A supply, power distribution, wiring and accessible disconnect
- 7-inch four-wire resistive panel (approximately 152 × 91 mm), ball heavy enough to register
- Base, plate, three cranks, connecting links, pivots, spherical joints and fasteners

| Supplied verified dimension | mm |
|---|---:|
| Base pivot radius | 55.0 |
| Plate joint radius | 55.0 |
| Crank length | 35.0 |
| Link length | 60.0 |
| Neutral joint-plane separation | 48.7 |

The model assumes corresponding joints at 0°, 120°, 240° counterclockwise from
+X viewed from above. Cranks swing in vertical radial planes, pointing outward
at neutral (about −0.056° from horizontal). The solver accounts for lateral
translation during tilt. Positive pitch lowers +X and positive roll raises +Y.
Verify this assembly, 1500 µs center, nominal 1000 µs per 180° and direction
on the bench. Tilt is limited to 5° per axis with 0.2° steps per tick.
Each crank change is limited to ±28° around trimmed home, then pulses are
bounded to 1000–2000 µs. Trim changes take effect directly.

The STEP model and spec PDF are in `cad/`. Mesh exports go in `cad/stl/`.

## Build and run

Read [wiring and the five commissioning steps](docs/wiring.md) before energizing motors.
Open firmware/ball_balancer/ball_balancer.ino in Arduino IDE with Arduino AVR
Boards and Servo installed. Choose Arduino Uno and the USB port, verify, then upload.
With a compatible Arduino CLI toolchain the equivalent commands from this repo are

```sh
arduino-cli core update-index
arduino-cli core install arduino:avr
arduino-cli lib install Servo
arduino-cli compile --fqbn arduino:avr:uno firmware/ball_balancer
arduino-cli board list
# Set PORT to the UNO device from the list
arduino-cli upload -p "$PORT" --fqbn arduino:avr:uno firmware/ball_balancer
arduino-cli monitor -p "$PORT" --config baudrate=115200
```

Notes from one Apple Silicon build are in [docs/apple-silicon-build.md](docs/apple-silicon-build.md).

## Serial commands

Send uppercase lines terminated by LF or CR at 115200 baud. Wait for OK or a
report before the next command. ERR means invalid syntax or range. Opening
the port can reset the UNO. Live changes are volatile. Save chosen defaults
in config.h and re-upload. ADC endpoints initially span 0–1023 and need calibration.

| Line | Effect |
|---|---|
| HOME | Slew to trimmed neutral |
| SWEEP | 2° tilt circle in 10 s, no ball |
| TOUCH | Level and report raw X,Y, filtered mm and contact at 10 Hz. With no contact raw is −1,−1 and mm holds the last value |
| PID | Balance at SET, initially 0,0 mm |
| CIRCLE | Track a 25 mm radius about center every 10 s |
| P 0.055 / I 0.002 / D 0.026 | Send separately. Both axes share gains (0–10) and have independent state. Units use degrees, mm and seconds |
| TRIM 1 -0.5 | Servo 1–3, absolute offset ±10° |
| SET 5 -3 | Target within ±76 mm X and ±45.5 mm Y. Allow margin for the ball |
| STATUS | Mode, gains, trims and static target |

Modes and tuning changes reset controller history. Derivative acts on measured
position with low-pass filtering. Integration stops when driving deeper into
saturation and its contribution is limited to ±1°. Starting gains are untested
on hardware. Record results in the wiring guide.

## License

[MIT licensed](LICENSE).
