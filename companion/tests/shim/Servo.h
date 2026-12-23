#pragma once
#include <vector>
extern std::vector<int> pulses;
struct Servo {
  void attach(int, int, int) {}
  void writeMicroseconds(int us) { pulses.push_back(us); }
};
