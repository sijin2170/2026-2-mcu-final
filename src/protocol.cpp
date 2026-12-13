// protocol.cpp
#include "protocol.h"
#include <stdlib.h>
#include <string.h>

static char line[PROTO_MAX_LINE + 1];
static uint8_t len = 0;
static bool overflow = false;

static uint8_t xorSum(const char* s, uint8_t n) {
    uint8_t cs = 0;
    for (uint8_t i = 0; i < n; i++) cs ^= (uint8_t)s[i];
    return cs;
}

static int hexVal(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    return -1;
}

void protoInit(uint32_t baud) {
    Serial.begin(baud);  // 8N1 (아두이노 기본값)
}

void protoSend(const char* body) {
    char cs[3];
    uint8_t v = xorSum(body, strlen(body));
    cs[0] = "0123456789ABCDEF"[v >> 4];
    cs[1] = "0123456789ABCDEF"[v & 0x0F];
    cs[2] = 0;
    Serial.print('$');
    Serial.print(body);
    Serial.print('*');
    Serial.print(cs);
    Serial.print('\n');
}

void protoSendErr(uint8_t code, const char* what) {
    char buf[24];
    snprintf(buf, sizeof(buf), "ERR,%u,%s", code, what);
    protoSend(buf);
}

// 한 줄을 검사하고 Command로 나눈다
static bool parseLine(Command& cmd) {
    if (len < 4 || line[0] != '$') {
        protoSendErr(ERR_FORMAT, "FMT");
        return false;
    }
    char* star = strchr(line, '*');
    if (!star || (star - line) < 2 || strlen(star) != 3) {
        protoSendErr(ERR_FORMAT, "FMT");
        return false;
    }
    int hi = hexVal(star[1]), lo = hexVal(star[2]);
    uint8_t bodyLen = star - line - 1;
    if (hi < 0 || lo < 0 || (uint8_t)(hi * 16 + lo) != xorSum(line + 1, bodyLen)) {
        protoSendErr(ERR_FORMAT, "CS");
        return false;
    }
    *star = 0;  // 본문만 남긴다
    char* body = line + 1;
    char* comma = strchr(body, ',');
    if (comma) *comma = 0;

    if (strlen(body) >= sizeof(cmd.name)) {
        protoSendErr(ERR_UNKNOWN, "?");
        return false;
    }
    strcpy(cmd.name, body);
    for (char* p = cmd.name; *p; p++) *p = toupper(*p);

    cmd.hasArg = false;
    cmd.arg[0] = 0;
    if (comma) {
        char* a = comma + 1;
        if (strlen(a) >= sizeof(cmd.arg) || strlen(a) == 0) {
            protoSendErr(ERR_ARG, cmd.name);
            return false;
        }
        strcpy(cmd.arg, a);
        for (char* p = cmd.arg; *p; p++) *p = toupper(*p);
        cmd.hasArg = true;
    }
    return true;
}

bool protoPoll(Command& cmd) {
    while (Serial.available()) {
        char c = Serial.read();
        if (c == '\r') continue;
        if (c == '\n') {
            bool ok = false;
            if (overflow) {
                protoSendErr(ERR_OVERFLOW, "LEN");
            } else if (len > 0) {
                line[len] = 0;
                ok = parseLine(cmd);
            }
            len = 0;
            overflow = false;
            if (ok) return true;  // 한 번에 명령 하나씩 처리
            continue;
        }
        if (len < PROTO_MAX_LINE) line[len++] = c;
        else overflow = true;
    }
    return false;
}

bool parseIntArg(const Command& cmd, long minV, long maxV, long& out) {
    if (!cmd.hasArg) return false;
    char* end;
    long v = strtol(cmd.arg, &end, 10);
    if (*end != 0 || v < minV || v > maxV) return false;
    out = v;
    return true;
}
