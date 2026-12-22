#pragma once
#include <Servo.h>
#include "config.h"

class Plate {
  Servo motor[3];
  float u[3],v[3],home;

  // Outward crank branch, measured up from radial horizontal.
  float crank(float r,float z) {
    float c=(r*r+z*z+sq(L_crank)-sq(L_link))/(2*L_crank*sqrt(r*r+z*z));
    return atan2(z,r)-acos(constrain(c,-1.f,1.f));
  }

public:
  float trim[3]={TRIM_S1,TRIM_S2,TRIM_S3};

  void begin() {
    home=crank(R_plate-R_base,Z_neutral);
    for (byte i=0;i<3;i++) {
      u[i]=cos(AZIMUTH[i]*DEG_TO_RAD);
      v[i]=sin(AZIMUTH[i]*DEG_TO_RAD);
      motor[i].attach(SERVO_PIN[i],MIN_US,MAX_US);
    }
    move(0,0);
  }

  void move(float pitch,float roll) {
    // Minimal rotation about horizontal axis (roll,pitch,0).
    float p=pitch*DEG_TO_RAD, r=roll*DEG_TO_RAD;
    float theta=sqrt(p*p+r*r);
    float s=theta>0 ? sin(theta)/theta : 1;
    float k=s*s/(1+cos(theta));
    float a=1-k*p*p, b=k*p*r, d=1-k*r*r;
    // Translation required to keep all three joints in radial planes.
    float tx=R_plate*(a-d)/2, ty=-R_plate*b;
    for (byte i=0;i<3;i++) {
      float x=u[i], y=v[i];
      float radial=x*tx+y*ty+R_plate*(a*x*x+2*b*x*y+d*y*y)-R_base;
      float z=Z_neutral+R_plate*s*(r*y-p*x);
      float delta=DIR_SIGN[i]*(crank(radial,z)-home)*RAD_TO_DEG;
      float angle=trim[i]+constrain(delta,-LIMIT_DEG,LIMIT_DEG);
      int pulse=MID_US+round(angle*US_PER_DEG);
      motor[i].writeMicroseconds(constrain(pulse,MIN_US,MAX_US));
    }
  }
};
