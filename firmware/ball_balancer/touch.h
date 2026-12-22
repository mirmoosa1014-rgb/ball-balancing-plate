#pragma once
#include "config.h"

class Panel {
  enum Phase { BEFORE, READ_X, READ_Y, AFTER } phase=BEFORE;
  unsigned long started=0;
  int pendingX=0, pendingY=0;
  bool seeded=false;

  void drive(byte pin, byte level) {
    digitalWrite(pin,level);
    pinMode(pin,OUTPUT);
  }

  void selectPhase(Phase next) {
    phase=next;
    for (byte pin=XP; pin<=YM; ++pin) pinMode(pin,INPUT);
    if (phase==READ_X) {
      drive(XM,LOW);
      drive(XP,HIGH);
    } else if (phase==READ_Y) {
      drive(YM,LOW);
      drive(YP,HIGH);
    } else {
      drive(XM,LOW);
      drive(XP,LOW);
      pinMode(YP,INPUT_PULLUP); // Open panel reads high
    }
    started=micros();
  }

  int median(byte pin) {
    analogRead(pin); // Discard after switching the ADC multiplexer
    int a[5];
    for (byte i=0;i<5;i++) {
      int v=analogRead(pin);
      byte j=i;
      while (j && a[j-1]>v) {
        a[j]=a[j-1];
        --j;
      }
      a[j]=v;
    }
    return a[2];
  }

  float mm(int raw,int lo,int hi,float size,bool invert) {
    return ((constrain(raw,lo,hi)-lo)*size/(hi-lo)-size/2)*(invert?-1:1);
  }

public:
  float x=0,y=0;
  int rx=-1,ry=-1;
  bool ball=false, lost=true;
  unsigned long last=0;

  void begin() { selectPhase(BEFORE); }

  void poll() {
    if (micros()-last>LOSS_US) lost=true;
    if (micros()-started<SETTLE_US) return;
    if (phase==READ_X) {
      pendingX=median(YP);
      selectPhase(READ_Y);
    } else if (phase==READ_Y) {
      pendingY=median(XP);
      selectPhase(AFTER);
    } else if (median(YP)>CONTACT_MAX) {
      ball=seeded=false;
      rx=ry=-1;
      selectPhase(BEFORE);
    } else if (phase==BEFORE) {
      selectPhase(READ_X);
    } else {
      rx=pendingX;
      ry=pendingY;
      float alpha=seeded ? EMA : 1;
      x+=alpha*(mm(rx,RAW_X_MIN,RAW_X_MAX,WIDTH_MM,INVERT_X)-x);
      y+=alpha*(mm(ry,RAW_Y_MIN,RAW_Y_MAX,HEIGHT_MM,INVERT_Y)-y);
      ball=seeded=true;
      last=micros();
      selectPhase(BEFORE);
    }
  }
};
