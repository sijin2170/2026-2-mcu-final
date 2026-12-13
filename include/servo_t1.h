// servo_t1.h - Timer1 하나로 서보 2개(D9 집게, D10 리프트)의 50Hz PWM과 20ms 게임 틱을 만든다
#pragma once
#include <Arduino.h>

enum ServoCh { SV_CLAW = 0, SV_LIFT = 1 };  // SV_CLAW: OC1A(D9), SV_LIFT: OC1B(D10)

void    servoTimerInit();                        // Timer1 레지스터 설정 + 오버플로 인터럽트 활성화
void    servoWriteAngle(ServoCh ch, uint8_t deg); // 즉시 해당 각도로
void    servoSetTarget(ServoCh ch, uint8_t deg);  // 틱마다 SERVO_STEP씩 천천히 이동
void    servoUpdate();                           // 20ms 틱마다 호출 (두 서보 모두 갱신)
bool    servoAtTarget(ServoCh ch);
uint8_t servoAngle(ServoCh ch);
bool    tickTaken();                             // 처리 안 된 틱이 있으면 하나 꺼내고 true
