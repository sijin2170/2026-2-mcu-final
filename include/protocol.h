// protocol.h - UART 패킷 송수신
// 패킷 형식: $본문*CS\n   (CS = 본문 바이트 XOR 값, 16진수 대문자 2자리)
// 본문 형식: 명령[,인자]   예) $RATE,30*2D
#pragma once
#include <Arduino.h>

#define PROTO_MAX_LINE 32

// 오류 코드
#define ERR_UNKNOWN   1  // 알 수 없는 명령
#define ERR_ARG       2  // 인자 없음/범위 밖
#define ERR_FORMAT    3  // $, * 형식 오류 또는 체크섬 불일치
#define ERR_OVERFLOW  4  // 한 줄이 너무 김
#define ERR_STATE     5  // 현재 상태에서 실행할 수 없음

struct Command {
    char name[8];
    char arg[12];
    bool hasArg;
};

void protoInit(uint32_t baud);
bool protoPoll(Command& cmd);           // 올바른 명령이 완성되면 true (형식 오류는 내부에서 응답)
void protoSend(const char* body);       // $ * 체크섬 \n 을 붙여 전송
void protoSendErr(uint8_t code, const char* what);
bool parseIntArg(const Command& cmd, long minV, long maxV, long& out);
