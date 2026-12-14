// config.h - 핀 배치와 보정값을 한곳에 모아 둔 파일
// 기구를 조립한 뒤 "보정 필요" 표시된 값만 실측해서 바꾸면 된다.
#pragma once
#include <Arduino.h>

// ================= 핀 배치 =================
#define PIN_BTN_COIN    2    // 코인 버튼 (INT0)
#define PIN_BTN_DROP    3    // 내리기 버튼 (INT1)
#define PIN_DHT         4    // DHT22 데이터
#define PIN_MOTOR_PWM   5    // TB6612 PWMA (Timer0 PWM)
#define PIN_NEOPIXEL    6    // NeoPixel DIN
#define PIN_MOTOR_IN1   7    // TB6612 AIN1
#define PIN_MOTOR_IN2   8    // TB6612 AIN2
#define PIN_SERVO       9    // 집게 서보 신호 (Timer1 OC1A)
#define PIN_LED_YELLOW  13   // 대기 중(시작 전) LED (보드 내장 LED도 같이 켜짐)
#define PIN_BUZZER      11   // 수동 부저 (Timer2 OC2A)
#define PIN_RELAY       12   // 릴레이 IN (모터 전원 인터록)
#define PIN_SERVO_LIFT  10   // 리프트 서보 신호 (Timer1 OC1B)
#define PIN_POT         A0   // 가변저항 (다이얼)
#define PIN_CDS         A1   // 조도센서 (배출구)
#define PIN_US_TRIG     A2   // 초음파 TRIG
#define PIN_US_ECHO     A3   // 초음파 ECHO
#define PIN_LED_CHUTE   A4   // 배출구 광원 LED
#define PIN_LED_GREEN   A5   // 게임 진행 중 LED (에러는 NeoPixel 빨간 깜빡임으로 표시)

// ================= 통신 =================
// NeoPixel 갱신(strip.show) 중에는 인터럽트가 꺼져 수신 바이트가 밀릴 수 있다.
// 38400bps면 UART 하드웨어 버퍼(3바이트)가 약 0.78ms를 버텨서 24구 링까지 안전하다.
#define UART_BAUD          38400

// ================= 하드웨어 설정 =================
#define NEO_COUNT          16   // NeoPixel 링 LED 개수 (16구 링)
// 16구 링이 RGBW(LED가 노르스름한 흰색, SK6812 RGBW)면 1, 일반 RGB(WS2812B)면 0.
// 색이 엉뚱하게 나오거나 LED가 한 칸씩 밀린 것처럼 보이면 값을 바꿔 보세요.
#define NEO_IS_RGBW        1
#define NEO_BRIGHTNESS     60   // 0~255, 전류 때문에 낮게 유지
#define RELAY_ACTIVE_LOW   1    // 실측: 점퍼 L 위치, LOW에서 켜지는 릴레이 모듈
#define MOTOR_INVERT       0    // 실측: MT 양수에서 캐리지가 오른쪽(센서에서 멀어짐)으로 감

// ================= 레일 위치 (초음파 센서로부터 거리, mm) =================
#define POS_MIN        18   // 왼쪽 끝 25mm까지 가도록 목표를 살짝 안쪽으로 (DEADBAND 8 → 26 이하에서 도착)
#define POS_MAX        176  // 오른쪽 끝 약 170mm까지 가도록 목표를 살짝 바깥으로 (DEADBAND 8 → 168 이상에서 도착)
#define POS_HOME       18   // 배출구 바로 위 = 왼쪽 끝 (약 25mm)
#define POS_DEADBAND   8    // 목표와 이 거리 안이면 도착으로 판단

// ================= 집게 (서보 각도) =================
// 집게: 고정 손가락 1개 + 서보 혼에 붙은 움직이는 손가락 1개 (2발)
#define CLAW_OPEN      100  // 실측: 활짝 벌린 각도 (이 서보는 숫자가 클수록 벌어짐)
#define CLAW_GRIP      50   // 실측: 상품을 꽉 쥐는 각도
#define CLAW_WEAK      65   // 겨우 닿아서 이동 중 미끄러지는 각도 (꽝 판, 성공률 100%면 안 씀)
#define SERVO_STEP     3    // 20ms마다 움직이는 각도 (클수록 빠름)
#define GRIP_HOLD_MS   400  // 쥔 뒤 들어 올리기 전 대기

// ================= 리프트 (서보 2 각도) =================
// 리프트: 눕힌 서보의 4cm 팔이 세로 막대 위 받침대를 밀어 올리고, 내릴 때는 막대 무게로 내려온다.
#define LIFT_UP        45   // 팔을 올린 각도 (집게가 상품 위를 지나갈 높이)
#define LIFT_DOWN      105  // 실측: 이보다 내리면 팔이 캐리지에 걸림
#define LIFT_STEP      1    // 한 번에 움직이는 각도
#define LIFT_STEP_TICKS 3   // 리프트는 3틱(60ms)마다 1도씩 → 약 17도/초, 아주 천천히
#define LIFT_HOLD_MS   300  // 다 내려간 뒤/올라간 뒤 대기

// ================= 모터 =================
#define MOTOR_MIN_PWM  190  // 실측: 리프트·집게를 싣고 무거워져서 140으로는 중간에 멈춤
#define MOTOR_MAX_PWM  255
#define CARRY_MAX_PWM  230  // 상품을 들고 갈 때는 조금 천천히 (흔들려 떨어지지 않게)
#define MOTOR_KP       2    // 위치 오차 1mm당 PWM

// ================= 게임 =================
#define DEFAULT_PLAY_SEC    30
#define DEFAULT_RATE        100  // 성공률(%), 100이면 조작 없음
#define DEFAULT_TEMP_LIMIT  45   // 이 온도 이상이면 과열 정지
#define MAX_CREDITS         9
#define CHECK_MS            3000 // 배출구 감시 시간
#define RESULT_MS           3000 // 결과 연출 시간
#define MOVE_TIMEOUT_MS     20000 // 배출구 복귀가 이 시간 넘게 안 끝나면 에러
#define HOME_NEAR_MM        30   // 시간 초과여도 배출구에서 이 거리 안이면 그냥 놓기
#define REMOTE_HOLD_MS      1500 // PC 조작 후 이 시간 동안은 다이얼 무시
#define CDS_DROP_PERCENT    70   // 기준 밝기의 70% 아래로 떨어지면 빛 차단
