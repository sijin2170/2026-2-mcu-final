// buzzer_t2.h - Timer2 CTC 하드웨어 토글로 부저 음을 내고, 효과음은 millis로 순서대로 재생
#pragma once
#include <Arduino.h>

enum Sfx { SFX_COIN, SFX_START, SFX_TICK, SFX_DROP, SFX_WIN, SFX_LOSE, SFX_ERROR };

void buzzerInit();
void buzzerTone(uint16_t hz);  // 0이면 정지
void buzzerPlay(Sfx sfx);      // 효과음 시작 (멈추지 않고 loop에서 진행)
void buzzerUpdate();           // loop에서 계속 호출
