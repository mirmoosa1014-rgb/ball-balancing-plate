# RRS ball-balancing plate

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

Place STEP and spec PDF files in cad/ and mesh exports in cad/stl/.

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

### Native build on this Apple Silicon Mac

The bundled AVR executables are Intel binaries. This build used Arduino CLI,
AVR core 1.8.8, Servo 1.3.0 and Homebrew AVR GCC 14.4 with avr-binutils.
The temporary core copy omits four unused parameter names in new.cpp.
While the temporary directory exists, use these commands from the repository.
Install native avrdude once if needed with `brew install avrdude`.

```sh
T=/private/tmp/rrsuno
export ARDUINO_DIRECTORIES_DATA="$T/data" ARDUINO_DIRECTORIES_USER="$T/user"
"$T/arduino-cli" compile --clean --warnings all --fqbn arduino:avr:uno \
  --build-property compiler.path="$T/bin/" --output-dir "$T/out" firmware/ball_balancer
"$T/arduino-cli" board list
# Replace the example with your UNO port. Close any serial monitor before flashing.
PORT=/dev/cu.usbmodemXXXX
avrdude -p atmega328p -c arduino -P "$PORT" -b 115200 -D -U "flash:w:$T/out/ball_balancer.ino.hex:i"
"$T/arduino-cli" monitor -p "$PORT" --config baudrate=115200
```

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
| PID | Balance at SET, initially 0,0 mm. Streams telemetry about every 50 ms |
| CIRCLE | Track a 25 mm radius about center every 10 s. Streams the same telemetry |
| P 0.055 / I 0.002 / D 0.026 | Send separately. Both axes share gains (0–10) and have independent state. Units use degrees, mm and seconds |
| TRIM 1 -0.5 | Servo 1–3, absolute offset ±10° |
| SET 5 -3 | Target within ±76 mm X and ±45.5 mm Y. Allow margin for the ball |
| STATUS | Mode, gains, trims and static target |

Modes and tuning changes reset controller history. Derivative acts on measured
position with low-pass filtering. Integration stops when driving deeper into
saturation and its contribution is limited to ±1°. Starting gains are untested
on hardware. Record results in the wiring guide.

In PID and CIRCLE the sketch also prints a telemetry line when the reply buffer
is empty, at most every 50 ms, and only when formatting can finish before the
next 20 ms control tick:

```
t=<ms> mm=<x>,<y> set=<sx>,<sy> tilt=<pitch>,<roll> ball=<0|1>
```

TOUCH still reports raw counts, millimetres and contact at 10 Hz. HOME and
SWEEP stay silent unless STATUS is sent. Existing commands are unchanged.

## Companion dashboard and simulator

`companion/` is a browser dashboard for tuning and recording. It starts in
Simulator mode, so it runs with no hardware. Live mode talks to the UNO over
USB Serial at 115200 baud.

```sh
python3 -m pip install -r companion/requirements.txt
python3 companion/app.py
```

Then open http://localhost:8000. The backend is a small Python server plus a
Canvas page, which keeps the install light on macOS Apple Silicon, including
Python 3.15. Dependencies are `pyserial` and `websockets`.

Simulator mode uses the constants and control math from `config.h`, `pid.h`,
`kinematics.h` and the sketch: 50 Hz ticks, derivative on measurement, the
`py = -cy.update(...)` sign, and the 5° tilt and 0.2° step limits. Click the
plate to move the setpoint. Center, Step test, Circle, Figure-8 and Square
are one-click presets. Nudge ball and Drop ball apply disturbances. Step
metrics are settling time, overshoot and steady-state error. Export CSV
saves the current run.

For Live hardware, upload the firmware, switch the toggle, pick the USB port
(`/dev/cu.usb*` on macOS) and connect. The dashboard parses the telemetry
stream and sends the existing Serial commands. Figure-8 and Square stream
`SET` updates every 0.4 s so each line fits the 47-character buffer and the
UNO can reply before the next one.

```sh
python3 -m unittest discover -s companion/tests -t companion
```
