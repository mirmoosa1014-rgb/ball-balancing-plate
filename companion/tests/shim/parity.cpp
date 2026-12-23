// Runs the firmware's own controller and kinematics on inputs from stdin.
#include <cstdio>
#include <vector>
#include "pid.h"
#include "kinematics.h"
std::vector<int> pulses;

int main() {
  Controller controller;
  Plate plate;
  plate.begin();
  char kind;
  while (scanf(" %c", &kind) == 1) {
    if (kind == 'r') controller.reset();
    if (kind == 'u') {
      float goal, measured, dt, gains[3];
      scanf("%f %f %f %f %f %f", &goal, &measured, &dt, gains, gains + 1, gains + 2);
      printf("%.9g\n", controller.update(goal, measured, dt, gains));
    }
    if (kind == 'm') {
      float pitch, roll;
      scanf("%f %f %f %f %f", &pitch, &roll, plate.trim, plate.trim + 1, plate.trim + 2);
      pulses.clear();
      plate.move(pitch, roll);
      printf("%d %d %d\n", pulses[0], pulses[1], pulses[2]);
    }
  }
}
