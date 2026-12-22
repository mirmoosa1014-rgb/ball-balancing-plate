#pragma once
#include "config.h"

struct Controller {
  float integral=0, previous=0, velocity=0;
  bool ready=false;

  void reset() {
    integral=velocity=0;
    ready=false;
  }

  float update(float goal, float measured, float dt, const float gains[]) {
    float rate=ready ? (measured-previous)/dt : 0;
    ready=true;
    previous=measured;
    velocity+=D_ALPHA*(rate-velocity);
    float error=goal-measured;
    float candidate=integral+gains[1]*error*dt;
    candidate=constrain(candidate,-I_LIMIT,I_LIMIT);
    float pd=gains[0]*error-gains[2]*velocity;
    if (fabs(pd+candidate)<=TILT_LIMIT || (pd+candidate)*error<0)
      integral=candidate;
    return constrain(pd+integral,-TILT_LIMIT,TILT_LIMIT);
  }
};
