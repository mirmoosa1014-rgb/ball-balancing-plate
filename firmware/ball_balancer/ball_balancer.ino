#include "touch.h"
#include "pid.h"
#include "kinematics.h"

enum Mode { HOME, SWEEP, TOUCH, PID, CIRCLE };
const char *const names[]={"HOME","SWEEP","TOUCH","PID","CIRCLE"};
Mode mode=HOME;
Panel panel;
Plate plate;
Controller cx,cy;
float gains[]={KP,KI,KD}, sx=0,sy=0,goalX=0,goalY=0,pitch=0,roll=0;
unsigned long nextTick,epoch,reportAt;
byte missed=0;

// Drain replies only as UART space becomes available.
class Reply : public Print {
  char data[256];
  byte head=0,tail=0;
public:
  size_t write(uint8_t c) override {
    if (byte(head+1)==tail) return 0;
    data[head++]=c;
    return 1;
  }
  bool empty() { return head==tail; }
  void flushSome() {
    while (!empty() && Serial.availableForWrite()) Serial.write(data[tail++]);
  }
} reply;

void resetControl() {
  cx.reset();
  cy.reset();
  missed=0;
}

void control() {
  float px=0,py=0;
  float phase=TWO_PI*((millis()-epoch)%TOUR_MS)/TOUR_MS;
  if (mode==SWEEP) {
    px=SWEEP_DEG*cos(phase);
    py=SWEEP_DEG*sin(phase);
  } else if (mode==PID || mode==CIRCLE) {
    goalX=mode==PID ? sx : CIRCLE_MM*cos(phase);
    goalY=mode==PID ? sy : CIRCLE_MM*sin(phase);
    // Hold briefly through dropouts. A longer gap invalidates D history too.
    if (panel.lost || micros()-panel.last>LOSS_US) resetControl();
    else if (!panel.ball) {
      ++missed;
      return;
    }
    if (panel.ball) {
      panel.lost=false;
      float dt=DT*(1+missed);
      missed=0;
      px=cx.update(goalX,panel.x,dt,gains);
      py=-cy.update(goalY,panel.y,dt,gains);
    }
  }
  pitch+=constrain(px-pitch,-STEP_DEG,STEP_DEG);
  roll+=constrain(py-roll,-STEP_DEG,STEP_DEG);
  plate.move(pitch,roll);
}

void statusReport() {
  reply.print(names[mode]);
  reply.print(F(" P I D="));
  for (float g:gains) { reply.print(g,5); reply.print(' '); }
  reply.print(F("TRIM="));
  for (float t:plate.trim) { reply.print(t); reply.print(' '); }
  reply.print(F("SET="));
  reply.print(sx); reply.print(' '); reply.println(sy);
}

bool command(char *line) {
  const char *sep=" \t";
  char *op=strtok(line,sep);
  if (!op) return true;
  float arg[2]={};
  byte n=0;
  for (char *token=strtok(NULL,sep); token; token=strtok(NULL,sep)) {
    if (n==2) return false;
    char *end;
    float value=strtod(token,&end);
    if (*end || !isfinite(value)) return false;
    arg[n++]=value;
  }
  if (!n) {
    if (!strcmp(op,"STATUS")) { statusReport(); return true; }
    byte i=0;
    while (i<5 && strcmp(names[i],op)) ++i;
    if (i==5) return false;
    mode=Mode(i);
    epoch=millis();
  } else if (n==1) {
    const char *keys="PID";
    const char *key=strchr(keys,*op);
    if (!key || op[1] || arg[0]<0 || arg[0]>10) return false;
    gains[key-keys]=arg[0];
  } else if (!strcmp(op,"TRIM") && arg[0]>=1 && arg[0]<=3 &&
             floor(arg[0])==arg[0] && fabs(arg[1])<=TRIM_LIMIT) {
    plate.trim[int(arg[0])-1]=arg[1];
  } else if (!strcmp(op,"SET") && fabs(arg[0])<=WIDTH_MM/2 &&
             fabs(arg[1])<=HEIGHT_MM/2) {
    sx=arg[0];
    sy=arg[1];
  } else return false;
  resetControl();
  reply.println(F("OK"));
  return true;
}

void printPair(const __FlashStringHelper *label,float a,float b) {
  reply.print(label); reply.print(a); reply.print(','); reply.print(b);
}

void telemetry() {
  if (mode!=PID && mode!=CIRCLE) return;
  if (!reply.empty() || millis()-reportAt<TELEMETRY_MS) return;
  // Start formatting only when it can finish before the next control tick.
  if (long(nextTick-micros())<long(FORMAT_US)) return;
  reportAt=millis();
  reply.print(F("t=")); reply.print(reportAt);
  printPair(F(" mm="),panel.x,panel.y);
  printPair(F(" set="),goalX,goalY);
  printPair(F(" tilt="),pitch,roll);
  reply.print(F(" ball=")); reply.println(panel.ball?1:0);
}

void serviceSerial() {
  static char line[48];
  static byte len=0;
  static bool overflow=false;
  reply.flushSome();
  for (byte i=0;i<16 && reply.empty() && Serial.available();i++) {
    char c=Serial.read();
    if (c=='\r' || c=='\n') {
      line[len]=0;
      if (overflow || !command(line)) reply.println(F("ERR"));
      overflow=false;
      len=0;
    } else if (len<sizeof(line)-1 && c) line[len++]=c;
    else overflow=true;
  }
  if (mode==TOUCH && reply.empty() && millis()-reportAt>=REPORT_MS) {
    reportAt=millis();
    reply.print(F("raw=")); reply.print(panel.rx); reply.print(',');
    reply.print(panel.ry); reply.print(F(" mm=")); reply.print(panel.x);
    reply.print(','); reply.print(panel.y); reply.print(F(" ball="));
    reply.println(panel.ball?1:0);
  }
  telemetry();
}

void setup() {
  Serial.begin(BAUD);
  plate.begin();
  panel.begin();
  nextTick=micros();
  statusReport();
}

void loop() {
  if (long(micros()-nextTick)>=0) {
    nextTick+=PERIOD_US;
    control();
    if (long(micros()-nextTick)>=0) nextTick=micros()+PERIOD_US;
  }
  panel.poll();
  serviceSerial();
}
