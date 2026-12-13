// buzzer_t2.cpp
// Timer2를 CTC 모드로 두고 비교 일치 때마다 OC2A(D11) 핀을 하드웨어가 토글한다.
//   출력 주파수 f = 16MHz / (2 x N x (OCR2A + 1))
// CPU가 핀을 직접 껐다 켤 필요가 없어서 다른 작업에 영향을 주지 않는다.
#include "buzzer_t2.h"
#include "config.h"

struct Note {
    uint16_t hz;  // 0이면 쉼표
    uint16_t ms;
};

static const Note seqCoin[]  = {{1319, 60}, {1760, 120}};
static const Note seqStart[] = {{784, 100}, {988, 100}, {1175, 100}, {1568, 200}};
static const Note seqTick[]  = {{2000, 40}};
static const Note seqDrop[]  = {{1200, 60}, {900, 60}, {600, 120}};
static const Note seqWin[]   = {{1047, 120}, {1319, 120}, {1568, 120}, {2093, 300}, {0, 80}, {2093, 300}};
static const Note seqLose[]  = {{523, 250}, {466, 250}, {392, 500}};
static const Note seqError[] = {{2500, 150}, {0, 100}, {2500, 150}, {0, 100}, {2500, 150}};

static const Note* curSeq = nullptr;
static uint8_t curLen = 0;
static uint8_t curIdx = 0;
static uint32_t noteStart = 0;

void buzzerInit() {
    pinMode(PIN_BUZZER, OUTPUT);
    digitalWrite(PIN_BUZZER, LOW);
    TCCR2A = (1 << WGM21);  // CTC 모드, 출력은 아직 연결 안 함
    TCCR2B = 0;             // 타이머 정지
}

void buzzerTone(uint16_t hz) {
    if (hz == 0) {
        TCCR2B = 0;
        TCCR2A = (1 << WGM21);
        digitalWrite(PIN_BUZZER, LOW);
        return;
    }
    uint16_t n;
    uint8_t cs;
    if (hz >= 490) {
        n = 64;
        cs = (1 << CS22);                // 분주 64
    } else {
        n = 256;
        cs = (1 << CS22) | (1 << CS21);  // 분주 256
    }
    uint32_t ocr = 16000000UL / (2UL * n * hz) - 1;
    if (ocr > 255) ocr = 255;
    OCR2A = (uint8_t)ocr;
    TCCR2A = (1 << WGM21) | (1 << COM2A0);  // 비교 일치 시 OC2A 토글
    TCCR2B = cs;
}

static void startNote() {
    buzzerTone(curSeq[curIdx].hz);
    noteStart = millis();
}

void buzzerPlay(Sfx sfx) {
    switch (sfx) {
        case SFX_COIN:  curSeq = seqCoin;  curLen = sizeof(seqCoin) / sizeof(Note);  break;
        case SFX_START: curSeq = seqStart; curLen = sizeof(seqStart) / sizeof(Note); break;
        case SFX_TICK:  curSeq = seqTick;  curLen = sizeof(seqTick) / sizeof(Note);  break;
        case SFX_DROP:  curSeq = seqDrop;  curLen = sizeof(seqDrop) / sizeof(Note);  break;
        case SFX_WIN:   curSeq = seqWin;   curLen = sizeof(seqWin) / sizeof(Note);   break;
        case SFX_LOSE:  curSeq = seqLose;  curLen = sizeof(seqLose) / sizeof(Note);  break;
        case SFX_ERROR: curSeq = seqError; curLen = sizeof(seqError) / sizeof(Note); break;
    }
    curIdx = 0;
    startNote();
}

void buzzerUpdate() {
    if (!curSeq) return;
    if (millis() - noteStart < curSeq[curIdx].ms) return;
    curIdx++;
    if (curIdx >= curLen) {
        buzzerTone(0);
        curSeq = nullptr;
        return;
    }
    startNote();
}
