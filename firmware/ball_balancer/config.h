#pragma once
#include <Arduino.h>

constexpr unsigned long BAUD=115200, PERIOD_US=20000, LOSS_US=150000,
                        SETTLE_US=1500, REPORT_MS=100, TELEMETRY_MS=50,
                        FORMAT_US=3000, TOUR_MS=10000;
constexpr float DT=PERIOD_US*1e-6f;
constexpr byte XP=A0, XM=A1, YP=A2, YM=A3, SERVO_PIN[]={9,10,11};
constexpr int RAW_X_MIN=0, RAW_X_MAX=1023, RAW_Y_MIN=0, RAW_Y_MAX=1023;
constexpr bool INVERT_X=false, INVERT_Y=false;
constexpr float WIDTH_MM=152, HEIGHT_MM=91, EMA=0.45f;
constexpr int CONTACT_MAX=400;
constexpr float R_base=55, R_plate=55, L_crank=35, L_link=60, Z_neutral=48.7f;
constexpr float AZIMUTH[]={0,120,240}, LIMIT_DEG=28, TRIM_LIMIT=10;
constexpr float TRIM_S1=0, TRIM_S2=0, TRIM_S3=0;
constexpr int DIR_S1=1, DIR_S2=1, DIR_S3=1;
constexpr int DIR_SIGN[]={DIR_S1,DIR_S2,DIR_S3};
constexpr int MIN_US=1000, MID_US=1500, MAX_US=2000;
constexpr float US_PER_DEG=1000.f/180, TILT_LIMIT=5, STEP_DEG=0.2f,
                SWEEP_DEG=2, CIRCLE_MM=25;
constexpr float KP=.055f, KI=.002f, KD=.026f, D_ALPHA=.25f, I_LIMIT=1;
