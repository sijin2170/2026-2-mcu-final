// fx.cpp
// 주의: strip.show()는 데이터 전송 동안(LED당 약 30us) 인터럽트를 잠깐 끈다.
// 그래서 40ms에 한 번만 갱신하고, 초음파/DHT 측정과 겹치지 않게 loop에서 순서대로 호출한다.
#include "fx.h"
#include "config.h"
#include <Adafruit_NeoPixel.h>

static Adafruit_NeoPixel strip(NEO_COUNT, PIN_NEOPIXEL, (NEO_IS_RGBW ? NEO_GRBW : NEO_GRB) + NEO_KHZ800);
static FxMode mode = FX_IDLE;
static uint8_t progress = 100;
static uint16_t frame = 0;
static uint32_t lastMs = 0;

static uint32_t wheel(uint8_t pos) {  // 0~255 → 무지개 색
    pos = 255 - pos;
    if (pos < 85) return strip.Color(255 - pos * 3, 0, pos * 3);
    if (pos < 170) {
        pos -= 85;
        return strip.Color(0, pos * 3, 255 - pos * 3);
    }
    pos -= 170;
    return strip.Color(pos * 3, 255 - pos * 3, 0);
}

void fxInit() {
    strip.begin();
    strip.setBrightness(NEO_BRIGHTNESS);
    strip.clear();
    strip.show();
}

void fxSetMode(FxMode m) {
    mode = m;
    frame = 0;
}

void fxSetProgress(uint8_t pct) { progress = pct > 100 ? 100 : pct; }

void fxUpdate() {
    if (millis() - lastMs < 40) return;
    lastMs = millis();
    frame++;
    strip.clear();

    switch (mode) {
        case FX_IDLE:  // 천천히 도는 무지개
            for (uint8_t i = 0; i < NEO_COUNT; i++)
                strip.setPixelColor(i, wheel((i * 256 / NEO_COUNT + frame * 2) & 255));
            break;

        case FX_PLAY: {  // 남은 시간 게이지: 초록 → 빨강
            uint8_t lit = (uint16_t)NEO_COUNT * progress / 100;
            uint32_t c = progress > 50 ? strip.Color(0, 200, 0)
                       : progress > 25 ? strip.Color(220, 160, 0)
                                       : strip.Color(220, 0, 0);
            for (uint8_t i = 0; i < lit; i++) strip.setPixelColor(i, c);
            break;
        }

        case FX_BUSY: {  // 노란 점이 빙글빙글
            uint8_t head = (frame / 2) % NEO_COUNT;
            strip.setPixelColor(head, strip.Color(255, 180, 0));
            strip.setPixelColor((head + NEO_COUNT - 1) % NEO_COUNT, strip.Color(60, 40, 0));
            break;
        }

        case FX_WIN:  // 빠르게 깜빡이는 무지개
            if ((frame / 3) % 2 == 0)
                for (uint8_t i = 0; i < NEO_COUNT; i++)
                    strip.setPixelColor(i, wheel((i * 256 / NEO_COUNT + frame * 8) & 255));
            break;

        case FX_LOSE:  // 느린 빨간 깜빡임
            if ((frame / 10) % 2 == 0)
                for (uint8_t i = 0; i < NEO_COUNT; i++) strip.setPixelColor(i, strip.Color(120, 0, 0));
            break;

        case FX_ERROR:  // 빨강 경고 깜빡임
            if ((frame / 4) % 2 == 0)
                for (uint8_t i = 0; i < NEO_COUNT; i += 2) strip.setPixelColor(i, strip.Color(255, 0, 0));
            break;
    }
    strip.show();
}
