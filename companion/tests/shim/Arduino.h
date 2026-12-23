// Just enough of the Arduino API to compile pid.h and kinematics.h on a desktop.
#pragma once
#include <cmath>
#include <cstdint>
using std::isfinite;
typedef uint8_t byte;
constexpr int A0 = 14, A1 = 15, A2 = 16, A3 = 17;
#define DEG_TO_RAD 0.017453292519943295769236907684886
#define RAD_TO_DEG 57.295779513082320876798154814105
#define constrain(amt, low, high) ((amt) < (low) ? (low) : ((amt) > (high) ? (high) : (amt)))
#define round(x) ((x) >= 0 ? (long)((x) + 0.5) : (long)((x) - 0.5))
#define sq(x) ((x) * (x))
