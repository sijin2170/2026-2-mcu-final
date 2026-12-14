// servo_t1.cpp
// Timer1을 Fast PWM 모드 14(TOP = ICR1)로 설정해 두 핀에서 50Hz 서보 신호를 만든다.
//   16MHz / 분주 8 = 2MHz → 1틱 = 0.5us
//   ICR1 = 39999 → 40000틱 = 20ms 주기
//   OCR1A(D9)  = 집게 서보 펄스폭(us) x 2
//   OCR1B(D10) = 리프트 서보 펄스폭(us) x 2
// 같은 타이머의 오버플로 인터럽트(20ms마다)를 게임 시간 기준(틱)으로도 쓴다.
#include "servo_t1.h"
#include "config.h"

static volatile uint8_t tickPending = 0;  // ISR에서 올리고 loop에서 내림
static uint8_t curAngle[2] = {CLAW_OPEN, LIFT_UP};
static uint8_t targetAngle[2] = {CLAW_OPEN, LIFT_UP};
static const uint8_t STEP[2] = {SERVO_STEP, LIFT_STEP};
static const uint8_t EVERY[2] = {1, LIFT_STEP_TICKS};  // 몇 틱마다 한 번 움직일지
static uint8_t divCnt[2] = {0, 0};

ISR(TIMER1_OVF_vect) {
    if (tickPending < 255) tickPending++;
}

static uint16_t angleToCount(uint8_t deg) {
    if (deg > 180) deg = 180;
    uint16_t us = map(deg, 0, 180, 500, 2400);  // SG90 펄스 범위
    return us * 2;                               // 0.5us 단위
}

static void writeReg(uint8_t ch) {
    if (ch == SV_CLAW) OCR1A = angleToCount(curAngle[ch]);
    else OCR1B = angleToCount(curAngle[ch]);
}

void servoTimerInit() {
    pinMode(PIN_SERVO, OUTPUT);
    pinMode(PIN_SERVO_LIFT, OUTPUT);
    TCCR1A = 0;
    TCCR1B = 0;
    TCNT1 = 0;
    ICR1 = 39999;
    writeReg(SV_CLAW);
    writeReg(SV_LIFT);
    TCCR1A = (1 << COM1A1) | (1 << COM1B1) | (1 << WGM11);  // OC1A, OC1B 비반전 PWM
    TCCR1B = (1 << WGM13) | (1 << WGM12) | (1 << CS11);     // 모드 14, 분주 8
    TIMSK1 = (1 << TOIE1);                                  // 오버플로 인터럽트
}

void servoWriteAngle(ServoCh ch, uint8_t deg) {
    curAngle[ch] = targetAngle[ch] = deg;
    writeReg(ch);
}

void servoSetTarget(ServoCh ch, uint8_t deg) {
    targetAngle[ch] = deg;
}

void servoUpdate() {
    for (uint8_t ch = 0; ch < 2; ch++) {
        uint8_t c = curAngle[ch], t = targetAngle[ch], s = STEP[ch];
        if (c == t) { divCnt[ch] = 0; continue; }
        if (++divCnt[ch] < EVERY[ch]) continue;
        divCnt[ch] = 0;
        if (c < t) c = (t - c > s) ? c + s : t;
        else c = (c - t > s) ? c - s : t;
        curAngle[ch] = c;
        writeReg(ch);
    }
}

bool servoAtTarget(ServoCh ch) { return curAngle[ch] == targetAngle[ch]; }
uint8_t servoAngle(ServoCh ch) { return curAngle[ch]; }

bool tickTaken() {
    bool taken = false;
    noInterrupts();
    if (tickPending) {
        tickPending--;
        taken = true;
    }
    interrupts();
    return taken;
}
