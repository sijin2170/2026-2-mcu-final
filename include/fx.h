// fx.h - NeoPixel 링 연출
#pragma once
#include <Arduino.h>

enum FxMode { FX_IDLE, FX_PLAY, FX_BUSY, FX_WIN, FX_LOSE, FX_ERROR };

void fxInit();
void fxSetMode(FxMode m);
void fxSetProgress(uint8_t pct);  // FX_PLAY에서 남은 시간 게이지 (0~100)
void fxUpdate();                  // loop에서 계속 호출, 40ms마다 갱신
