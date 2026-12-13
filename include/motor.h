// motor.h - TB6612FNG로 DC모터(캐리지) 구동
#pragma once
#include <Arduino.h>

void motorInit();
void motorDrive(int pwm);                // -255 ~ 255, +는 초음파 센서에서 멀어지는 방향
void motorStop();
// 목표 위치로 비례 제어, 도착하면 true. maxPwm으로 최고 속도 제한
bool motorTrack(int targetMm, int posMm, int maxPwm = 255);
