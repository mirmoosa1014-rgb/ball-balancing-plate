# Native build on one Apple Silicon Mac

These are notes from a single machine. The paths under `/private/tmp` exist only there, so most people should use the build steps in the [README](../README.md).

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
