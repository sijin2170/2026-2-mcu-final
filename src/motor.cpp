// motor.cpp
// AIN1/AIN2로 방향을 정하고 PWMA(D5, Timer0 PWM)로 속도를 정한다.
// STBY 핀은 5V에 직접 연결해 항상 활성 상태로 둔다.
#include "motor.h"
#include "config.h"

void motorInit() {
    pinMode(PIN_MOTOR_IN1, OUTPUT);
    pinMode(PIN_MOTOR_IN2, OUTPUT);
    pinMode(PIN_MOTOR_PWM, OUTPUT);
    motorStop();
}

void motorDrive(int pwm) {
    pwm = constrain(pwm, -255, 255);
    if (MOTOR_INVERT) pwm = -pwm;
    if (pwm > 0) {
        digitalWrite(PIN_MOTOR_IN1, HIGH);
        digitalWrite(PIN_MOTOR_IN2, LOW);
    } else if (pwm < 0) {
        digitalWrite(PIN_MOTOR_IN1, LOW);
        digitalWrite(PIN_MOTOR_IN2, HIGH);
    } else {
        digitalWrite(PIN_MOTOR_IN1, LOW);
        digitalWrite(PIN_MOTOR_IN2, LOW);
    }
    analogWrite(PIN_MOTOR_PWM, abs(pwm));
}

void motorStop() {
    motorDrive(0);
}

bool motorTrack(int targetMm, int posMm, int maxPwm) {
    if (posMm < 0) {  // 초음파 값이 없으면 안전하게 정지
        motorStop();
        return false;
    }
    int err = targetMm - posMm;
    if (abs(err) <= POS_DEADBAND) {
        motorStop();
        return true;
    }
    int pwm = constrain(abs(err) * MOTOR_KP, MOTOR_MIN_PWM, min(maxPwm, MOTOR_MAX_PWM));
    motorDrive(err > 0 ? pwm : -pwm);
    return false;
}
