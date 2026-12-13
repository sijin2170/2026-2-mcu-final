// sensors.h - 가변저항, 조도센서, 초음파, DHT22
#pragma once
#include <Arduino.h>

void  sensorsInit();
void  sensorsUpdate();      // loop에서 계속 호출 (초음파 60ms, DHT22 2초 주기)

int   potRaw();
int   potTargetMm();        // 다이얼 값을 레일 목표 위치로 변환

int   carriagePos();        // 필터링된 캐리지 위치(mm), 측정 실패 시 -1

int   cdsRaw();
void  cdsCalibrate();       // 현재 밝기를 기준값으로 저장
bool  cdsBeamBroken();      // 기준 대비 어두워졌으면 true
int   cdsBaseline();

bool  envValid();
float envTemp();
float envHum();
bool  envUpdated();         // 새 DHT22 값이 들어왔으면 한 번만 true
