// sensors.cpp
#include "sensors.h"
#include "config.h"
#include <DHT.h>

static DHT dht(PIN_DHT, DHT22);

// ---- 초음파 ----
static int usHist[3] = {-1, -1, -1};  // 최근 3개 측정값 (중앙값 필터)
static uint8_t usIdx = 0;
static uint8_t usFailCount = 0;
static int usPos = -1;
static uint32_t usLastMs = 0;

// ---- DHT22 ----
static float tempC = NAN, hum = NAN;
static bool envNew = false;
static uint32_t dhtLastMs = 0;

// ---- 조도센서 ----
static int cdsBase = 0;

void sensorsInit() {
    pinMode(PIN_US_TRIG, OUTPUT);
    pinMode(PIN_US_ECHO, INPUT);
    digitalWrite(PIN_US_TRIG, LOW);
    dht.begin();
}

static int usMeasureOnce() {
    digitalWrite(PIN_US_TRIG, LOW);
    delayMicroseconds(2);
    digitalWrite(PIN_US_TRIG, HIGH);
    delayMicroseconds(10);
    digitalWrite(PIN_US_TRIG, LOW);
    // pulseIn 제한시간에는 ECHO가 올라오기 전 대기도 포함된다.
    // 일부 모듈은 ECHO 시작이 3ms 이상 늦어서 4ms로는 약 12cm까지만 잡혔다 → 25ms로 늘림
    unsigned long dur = pulseIn(PIN_US_ECHO, HIGH, 25000UL);
    if (dur == 0) return -1;
    return (int)(dur * 343UL / 2000UL);  // 음속 343m/s, 왕복이므로 /2
}

static int median3(int a, int b, int c) {
    if (a > b) { int t = a; a = b; b = t; }
    if (b > c) { int t = b; b = c; c = t; }
    if (a > b) { int t = a; a = b; b = t; }
    return b;
}

void sensorsUpdate() {
    uint32_t now = millis();

    if (now - usLastMs >= 60) {  // 초음파는 60ms 이상 간격 권장
        usLastMs = now;
        int d = usMeasureOnce();
        if (d < 0) {
            if (usFailCount < 255) usFailCount++;
            if (usFailCount >= 5) usPos = -1;  // 연속 실패 시 위치 모름
        } else {
            usFailCount = 0;
            usHist[usIdx] = d;
            usIdx = (usIdx + 1) % 3;
            if (usHist[0] >= 0 && usHist[1] >= 0 && usHist[2] >= 0)
                usPos = median3(usHist[0], usHist[1], usHist[2]);
            else
                usPos = d;
        }
    }

    if (now - dhtLastMs >= 2000) {  // DHT22는 2초에 한 번만 읽을 수 있다
        dhtLastMs = now;
        float t = dht.readTemperature();
        float h = dht.readHumidity();
        if (!isnan(t) && !isnan(h)) {
            tempC = t;
            hum = h;
            envNew = true;
        }
    }
}

int potRaw() { return analogRead(PIN_POT); }

int potTargetMm() {
    long sum = 0;
    for (uint8_t i = 0; i < 4; i++) sum += analogRead(PIN_POT);
    int mm = map(sum / 4, 0, 1023, POS_MIN, POS_MAX);
    return (mm / 5) * 5;  // 5mm 단위로 끊어서 떨림 방지
}

int carriagePos() { return usPos; }

int cdsRaw() { return analogRead(PIN_CDS); }

void cdsCalibrate() {
    long sum = 0;
    for (uint8_t i = 0; i < 16; i++) sum += analogRead(PIN_CDS);
    cdsBase = sum / 16;
}

bool cdsBeamBroken() {
    if (cdsBase < 100) return false;  // 기준이 너무 어두우면 판정 불가
    return (long)cdsRaw() * 100 < (long)cdsBase * CDS_DROP_PERCENT;
}

int cdsBaseline() { return cdsBase; }

bool envValid() { return !isnan(tempC); }
float envTemp() { return tempC; }
float envHum() { return hum; }

bool envUpdated() {
    bool n = envNew;
    envNew = false;
    return n;
}
