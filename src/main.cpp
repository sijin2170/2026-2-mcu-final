// main.cpp - 미니 뽑기 머신 메인 (상태 머신 + 명령 처리)
//
// 구조
//   ISR  : INT0(코인), INT1(집기)  → 플래그만 세움
//          TIMER1_OVF(20ms)          → 틱 개수만 올림
//   loop : 센서 갱신 → UART 명령 처리 → 버튼 처리 → 틱 처리 → 상태 실행 → 소리/조명 → 보고
//
// 상태 흐름
//   IDLE → PLAY → DOWN(집게 내림) → GRAB(오므림) → UP(올림) → RETURN(배출구로 운반)
//        → RELEASE(벌림) → CHECK → RESULT → IDLE
//   어디서든 과열/비상정지/이동 시간 초과 → ERROR → (RESET) → IDLE
#include <Arduino.h>
#include "config.h"
#include "servo_t1.h"
#include "buzzer_t2.h"
#include "motor.h"
#include "sensors.h"
#include "fx.h"
#include "protocol.h"

enum State { S_IDLE, S_PLAY, S_DOWN, S_GRAB, S_UP, S_RETURN, S_RELEASE, S_CHECK, S_RESULT, S_ERROR };
static const char* const STATE_NAME[] = {"IDLE", "PLAY", "DOWN", "GRAB", "UP", "RETURN",
                                         "RELEASE", "CHECK", "RESULT", "ERROR"};

// ---- 인터럽트 플래그 ----
static volatile bool coinFlag = false;
static volatile bool dropFlag = false;
static volatile uint32_t coinLastMs = 0;
static volatile uint32_t dropLastMs = 0;

// ---- 게임 상태 ----
static State state = S_IDLE;
static uint32_t stateMs = 0;      // 현재 상태에 들어온 시각
static uint32_t stepMs = 0;       // 상태 안의 세부 단계용 타이머
static uint8_t credits = 0;
static uint8_t playSec = DEFAULT_PLAY_SEC;
static uint8_t rate = DEFAULT_RATE;
static uint8_t tempLimit = DEFAULT_TEMP_LIMIT;
static uint16_t playTicksLeft = 0; // 남은 시간 (20ms 단위)
static int target = POS_HOME;
static int remoteTarget = POS_HOME;
static uint32_t remoteUntil = 0;   // 이 시각 전까지는 PC 조작 우선
static bool dropRequest = false;
static bool riggedLose = false;    // 이번 판을 꽝으로 만들지 (RATE 설정)
static bool won = false;
static uint32_t testMotorUntil = 0;

// ---- 보고 주기 ----
static uint32_t lastStatusMs = 0;

// ================= ISR =================
void isrCoin() {
    uint32_t now = millis();
    if (now - coinLastMs > 200) {  // 디바운스
        coinFlag = true;
        coinLastMs = now;
    }
}

void isrDrop() {
    uint32_t now = millis();
    if (now - dropLastMs > 200) {
        dropFlag = true;
        dropLastMs = now;
    }
}

// ================= 출력 도우미 =================
static void relaySet(bool on) {
    digitalWrite(PIN_RELAY, (on ^ RELAY_ACTIVE_LOW) ? HIGH : LOW);
}

static void ledsSet(bool green, bool yellow) {
    digitalWrite(PIN_LED_GREEN, green);
    digitalWrite(PIN_LED_YELLOW, yellow);
}

static void sendEvent(const char* ev) {
    char buf[20];
    snprintf(buf, sizeof(buf), "EV,%s", ev);
    protoSend(buf);
}

static void sendStatus() {
    char buf[40];
    uint8_t secLeft = (state == S_PLAY) ? (playTicksLeft + 49) / 50 : 0;
    snprintf(buf, sizeof(buf), "ST,%s,%d,%d,%u,%u,%u", STATE_NAME[state], carriagePos(), target,
             secLeft, credits, rate);
    protoSend(buf);
}

static void sendEnv() {
    if (!envValid()) return;
    char t[8], h[8], buf[24];
    dtostrf(envTemp(), 1, 1, t);
    dtostrf(envHum(), 1, 1, h);
    snprintf(buf, sizeof(buf), "ENV,%s,%s", t, h);
    protoSend(buf);
}

// ================= 상태 전이 =================
static void enterState(State s) {
    state = s;
    stateMs = millis();
    stepMs = 0;

    switch (s) {
        case S_IDLE:
            motorStop();
            relaySet(false);
            servoSetTarget(SV_CLAW, CLAW_OPEN);
            servoSetTarget(SV_LIFT, LIFT_UP);
            fxSetMode(FX_IDLE);
            ledsSet(false, true);  // 대기: 노랑
            break;

        case S_PLAY:
            relaySet(true);  // 게임 중에만 모터 전원 연결
            playTicksLeft = (uint16_t)playSec * 50;
            dropRequest = false;
            remoteUntil = 0;
            riggedLose = (uint8_t)random(100) >= rate;
            fxSetMode(FX_PLAY);
            ledsSet(true, false);  // 게임 시작: 초록
            buzzerPlay(SFX_START);
            sendEvent("START");
            break;

        case S_DOWN:  // 집게를 벌린 채로 상품 높이까지 내림
            motorStop();
            servoSetTarget(SV_CLAW, CLAW_OPEN);
            servoSetTarget(SV_LIFT, LIFT_DOWN);
            fxSetMode(FX_BUSY);
            buzzerPlay(SFX_DROP);
            break;

        case S_GRAB:
            // 꽝으로 정해진 판은 약하게 쥐어서 올리거나 운반할 때 미끄러지게 한다 (실제 뽑기의 확률 설정)
            servoSetTarget(SV_CLAW, riggedLose ? CLAW_WEAK : CLAW_GRIP);
            break;

        case S_UP:  // 쥔 채로 끝까지 올려서 다른 상품 위로 지나갈 수 있게
            servoSetTarget(SV_LIFT, LIFT_UP);
            break;

        case S_RETURN:
            target = POS_HOME;
            break;

        case S_RELEASE:
            motorStop();
            cdsCalibrate();  // 상품이 떨어지기 전 밝기를 기준으로
            won = false;
            servoSetTarget(SV_CLAW, CLAW_OPEN);
            break;

        case S_CHECK:
            break;

        case S_RESULT:
            relaySet(false);
            if (won) {
                fxSetMode(FX_WIN);
                buzzerPlay(SFX_WIN);
                sendEvent("WIN");
            } else {
                fxSetMode(FX_LOSE);
                buzzerPlay(SFX_LOSE);
                sendEvent("LOSE");
            }
            break;

        case S_ERROR:
            motorStop();
            relaySet(false);
            servoSetTarget(SV_CLAW, CLAW_OPEN);  // 서보가 힘을 계속 주지 않도록 집게를 연다
            servoSetTarget(SV_LIFT, LIFT_UP);
            fxSetMode(FX_ERROR);  // 에러는 NeoPixel 빨간 깜빡임으로 표시
            ledsSet(false, false);
            buzzerPlay(SFX_ERROR);
            break;
    }
    sendStatus();
}

static void raiseError(const char* why) {
    sendEvent(why);
    enterState(S_ERROR);
}

// 같은 상태 안에서 "서보 도착 후 ms만큼 기다렸는지" 확인
static bool servoSettled(ServoCh ch, uint16_t ms) {
    if (!servoAtTarget(ch)) return false;
    if (stepMs == 0) stepMs = millis();
    return millis() - stepMs >= ms;
}

// ================= 20ms 틱 =================
static void onTick() {
    servoUpdate();
    if (state == S_PLAY && playTicksLeft > 0) {
        playTicksLeft--;
        // 마지막 5초는 1초마다 경고음
        if (playTicksLeft > 0 && playTicksLeft <= 250 && playTicksLeft % 50 == 0) buzzerPlay(SFX_TICK);
    }
}

// ================= 상태 실행 =================
static void runState() {
    int pos = carriagePos();
    uint32_t elapsed = millis() - stateMs;

    switch (state) {
        case S_IDLE:
            if (testMotorUntil && millis() > testMotorUntil) {  // MT 테스트 자동 정지
                motorStop();
                relaySet(false);
                testMotorUntil = 0;
            }
            if (credits > 0) {
                credits--;
                enterState(S_PLAY);
            }
            break;

        case S_PLAY:
            target = (millis() < remoteUntil) ? remoteTarget : potTargetMm();
            motorTrack(target, pos);
            fxSetProgress((uint32_t)playTicksLeft * 100 / ((uint16_t)playSec * 50));
            if (dropRequest || playTicksLeft == 0) enterState(S_DOWN);
            break;

        case S_DOWN:
            if (servoSettled(SV_LIFT, LIFT_HOLD_MS)) enterState(S_GRAB);
            break;

        case S_GRAB:
            if (servoSettled(SV_CLAW, GRIP_HOLD_MS)) enterState(S_UP);
            break;

        case S_UP:
            if (servoSettled(SV_LIFT, LIFT_HOLD_MS)) enterState(S_RETURN);
            break;

        case S_RETURN:  // 상품을 쥔 채 천천히 배출구로
            if (motorTrack(POS_HOME, pos, CARRY_MAX_PWM)) enterState(S_RELEASE);
            else if (elapsed > MOVE_TIMEOUT_MS) {
                // 배출구 근처(HOME_NEAR_MM 안)까지 왔으면 그냥 놓는다. 바퀴가 끝에서 살짝 미끄러져도 게임이 멈추지 않게
                if (pos >= 0 && pos <= POS_HOME + HOME_NEAR_MM) { motorStop(); enterState(S_RELEASE); }
                else raiseError("MOVE_TIMEOUT");
            }
            break;

        case S_RELEASE:
            if (cdsBeamBroken()) won = true;
            if (servoSettled(SV_CLAW, 300)) enterState(S_CHECK);
            break;

        case S_CHECK:
            if (cdsBeamBroken()) won = true;
            if (won || elapsed > CHECK_MS) enterState(S_RESULT);
            break;

        case S_RESULT:
            if (elapsed > RESULT_MS) enterState(S_IDLE);
            break;

        case S_ERROR:
            break;  // RESET 명령이나 집기 버튼으로만 빠져나감
    }
}

static void tryReset() {
    if (state != S_ERROR) return;
    if (envValid() && envTemp() >= tempLimit - 2) {
        sendEvent("STILL_HOT");
        return;
    }
    enterState(S_IDLE);
}

// ================= 버튼 =================
static void handleButtons() {
    noInterrupts();
    bool coin = coinFlag, drop = dropFlag;
    coinFlag = dropFlag = false;
    interrupts();

    if (coin && state != S_ERROR && credits < MAX_CREDITS) {
        credits++;
        buzzerPlay(SFX_COIN);
        sendEvent("COIN");
    }
    if (drop) {
        if (state == S_PLAY) dropRequest = true;
        else if (state == S_ERROR) tryReset();
    }
}

// ================= UART 명령 =================
static void handleCommand(const Command& c) {
    long v;
    char ack[20];
    snprintf(ack, sizeof(ack), "ACK,%s", c.name);
    bool isIdle = (state == S_IDLE);

    if (!strcmp(c.name, "PING")) {
        protoSend(ack);
    } else if (!strcmp(c.name, "GET")) {
        sendStatus();
        sendEnv();
    } else if (!strcmp(c.name, "COIN")) {
        if (state == S_ERROR) return protoSendErr(ERR_STATE, c.name);
        if (credits >= MAX_CREDITS) return protoSendErr(ERR_ARG, c.name);
        credits++;
        buzzerPlay(SFX_COIN);
        protoSend(ack);
    } else if (!strcmp(c.name, "MV")) {
        if (state != S_PLAY) return protoSendErr(ERR_STATE, c.name);
        if (!c.hasArg) return protoSendErr(ERR_ARG, c.name);
        if (!strcmp(c.arg, "L")) remoteTarget = POS_MIN;
        else if (!strcmp(c.arg, "R")) remoteTarget = POS_MAX;
        else if (!strcmp(c.arg, "S")) remoteTarget = carriagePos() < 0 ? target : carriagePos();
        else return protoSendErr(ERR_ARG, c.name);
        remoteUntil = millis() + REMOTE_HOLD_MS;
        protoSend(ack);
    } else if (!strcmp(c.name, "POS")) {
        if (state != S_PLAY) return protoSendErr(ERR_STATE, c.name);
        if (!parseIntArg(c, POS_MIN, POS_MAX, v)) return protoSendErr(ERR_ARG, c.name);
        remoteTarget = v;
        remoteUntil = millis() + REMOTE_HOLD_MS;
        protoSend(ack);
    } else if (!strcmp(c.name, "DROP")) {
        if (state != S_PLAY) return protoSendErr(ERR_STATE, c.name);
        dropRequest = true;
        protoSend(ack);
    } else if (!strcmp(c.name, "RATE")) {
        if (!parseIntArg(c, 0, 100, v)) return protoSendErr(ERR_ARG, c.name);
        rate = v;
        protoSend(ack);
    } else if (!strcmp(c.name, "TIME")) {
        if (!parseIntArg(c, 5, 60, v)) return protoSendErr(ERR_ARG, c.name);
        playSec = v;
        protoSend(ack);
    } else if (!strcmp(c.name, "TLIM")) {
        if (!parseIntArg(c, 20, 80, v)) return protoSendErr(ERR_ARG, c.name);
        tempLimit = v;
        protoSend(ack);
    } else if (!strcmp(c.name, "STOP")) {
        protoSend(ack);
        raiseError("ESTOP");
    } else if (!strcmp(c.name, "RESET")) {
        if (state != S_ERROR) return protoSendErr(ERR_STATE, c.name);
        protoSend(ack);
        credits = 0;  // 리셋하면 남은 코인도 비움 (바로 다음 게임이 시작되지 않게)
        tryReset();
    } else if (!strcmp(c.name, "RAW")) {  // 보정용 원시값
        char t[8], h[8], buf[40];
        dtostrf(envValid() ? envTemp() : -99, 1, 1, t);
        dtostrf(envValid() ? envHum() : -99, 1, 1, h);
        snprintf(buf, sizeof(buf), "RAW,%d,%d,%d,%s,%s", potRaw(), cdsRaw(), carriagePos(), t, h);
        protoSend(buf);
    } else if (!strcmp(c.name, "SV")) {  // 테스트: 집게 서보 각도
        if (!isIdle) return protoSendErr(ERR_STATE, c.name);
        if (!parseIntArg(c, 0, 180, v)) return protoSendErr(ERR_ARG, c.name);
        servoWriteAngle(SV_CLAW, v);
        protoSend(ack);
    } else if (!strcmp(c.name, "LV")) {  // 테스트: 리프트 서보 각도
        if (!isIdle) return protoSendErr(ERR_STATE, c.name);
        if (!parseIntArg(c, 0, 180, v)) return protoSendErr(ERR_ARG, c.name);
        servoSetTarget(SV_LIFT, v);  // 테스트도 실제 게임처럼 천천히 움직이게
        protoSend(ack);
    } else if (!strcmp(c.name, "MT")) {  // 테스트: 모터 PWM 1초
        if (!isIdle) return protoSendErr(ERR_STATE, c.name);
        if (!parseIntArg(c, -255, 255, v)) return protoSendErr(ERR_ARG, c.name);
        relaySet(v != 0);
        motorDrive(v);
        testMotorUntil = v ? millis() + 1000 : 0;
        protoSend(ack);
    } else if (!strcmp(c.name, "BZ")) {  // 테스트: 부저 주파수 (0이면 정지)
        if (!parseIntArg(c, 0, 5000, v)) return protoSendErr(ERR_ARG, c.name);
        buzzerTone(v);
        protoSend(ack);
    } else {
        protoSendErr(ERR_UNKNOWN, c.name);
    }
}

// ================= 안전 감시 =================
static void checkSafety() {
    if (state != S_ERROR && envValid() && envTemp() >= tempLimit) raiseError("HOT");
}

// ================= setup / loop =================
void setup() {
    protoInit(UART_BAUD);

    pinMode(PIN_BTN_COIN, INPUT_PULLUP);
    pinMode(PIN_BTN_DROP, INPUT_PULLUP);
    pinMode(PIN_RELAY, OUTPUT);
    pinMode(PIN_LED_GREEN, OUTPUT);
    pinMode(PIN_LED_YELLOW, OUTPUT);
    pinMode(PIN_LED_CHUTE, OUTPUT);
    relaySet(false);
    digitalWrite(PIN_LED_CHUTE, HIGH);  // 배출구 광원은 항상 켬

    motorInit();
    sensorsInit();
    fxInit();
    buzzerInit();
    servoTimerInit();

    attachInterrupt(digitalPinToInterrupt(PIN_BTN_COIN), isrCoin, FALLING);
    attachInterrupt(digitalPinToInterrupt(PIN_BTN_DROP), isrDrop, FALLING);

    randomSeed(analogRead(PIN_CDS) ^ micros());
    sendEvent("BOOT");
    enterState(S_IDLE);
}

void loop() {
    sensorsUpdate();

    Command cmd;
    if (protoPoll(cmd)) handleCommand(cmd);

    handleButtons();
    while (tickTaken()) onTick();
    runState();
    checkSafety();

    buzzerUpdate();
    fxUpdate();

    if (millis() - lastStatusMs >= 200) {
        lastStatusMs = millis();
        sendStatus();
    }
    if (envUpdated()) sendEnv();
}
