# 미니 뽑기 머신

Arduino UNO로 만든 인형뽑기. 다이얼과 버튼, 또는 PC 키보드로 캐리지를 좌우로 움직이고, 리프트 서보로 집게를 내린 뒤 집게 서보로 상품을 쥐고, 다시 올려서 배출구로 옮긴다. PC 프로그램에서 게임 상태를 보고 성공률·제한 시간을 설정할 수 있다.

## 시연 영상

[▶ 시연 영상 보기 (docs/demo.mp4)](docs/demo.mp4)

코인을 넣고 캐리지를 상품 위로 옮긴 뒤, 집게가 내려가 인형을 집어 들어 올리고 배출구 쪽으로 운반하는 30초 영상.

## 폴더 구성

```
platformio.ini
include/config.h      핀 배치와 보정값
src/main.cpp          상태 머신, 명령 처리, ISR
src/servo_t1.cpp      Timer1: 서보 2개(집게 OC1A, 리프트 OC1B) 50Hz PWM + 20ms 틱 인터럽트
src/buzzer_t2.cpp     Timer2: CTC 하드웨어 토글로 부저 음
src/motor.cpp         TB6612 DC모터 + 위치 비례 제어
src/sensors.cpp       가변저항, 조도, 초음파(중앙값 필터), DHT22
src/fx.cpp            NeoPixel 연출
src/protocol.cpp      UART 패킷 파싱, 체크섬
pc/claw_app.py        PC 프로그램 (Python tkinter)
docs/protocol.md      UART 프로토콜 명세
```

## 강의 기법 사용처

| 기법 | 사용처 |
|---|---|
| 외부 인터럽트 | INT0 코인 버튼, INT1 내리기 버튼 (ISR에서 플래그만 세우고 디바운스) |
| 타이머 | Timer1 오버플로 인터럽트 20ms → 제한 시간 카운트다운, 집게 천천히 오므리기 |
| PWM | Timer1 Fast PWM으로 서보 2개 신호(OC1A·OC1B, 레지스터 직접 설정), Timer0 PWM 모터 속도 |
| ADC | 가변저항 → 목표 위치, 조도센서 → 상품 통과 감지 |

## 배선

### 핀 번호표

| 핀 | 연결 | 핀 | 연결 |
|---|---|---|---|
| D2 | 코인 버튼 → GND | D10 | 리프트 서보 신호 (OC1B) |
| D3 | 집기 버튼 → GND | D11 | 수동 부저 + |
| D4 | DHT22 DATA | D12 | 릴레이 IN |
| D5 | TB6612 PWMA | D13 | 노랑 LED (대기 중) |
| D6 | NeoPixel DIN (220Ω 직렬) | A0 | 가변저항 가운데 핀 |
| D7 | TB6612 AIN1 | A1 | 조도센서 분압점 |
| D8 | TB6612 AIN2 | A2 | 초음파 TRIG |
| D9 | 집게 서보 신호 (OC1A) | A3 | 초음파 ECHO |
| | | A4 | 배출구 LED |
| | | A5 | 초록 LED (게임 중) |

### 회로 연결

- **버튼**: 한쪽 다리는 핀, 반대쪽은 GND (내부 풀업 사용, 외부 저항 불필요)
- **가변저항**: 양끝은 5V와 GND, 가운데는 A0
- **조도센서**: 5V — 조도센서 — A1 — 10kΩ — GND
- **DHT22**: VCC 5V, DATA D4, GND (다리 4개짜리 센서면 DATA와 5V 사이에 10kΩ)
- **초음파**: VCC 5V, GND, TRIG A2, ECHO A3
- **LED 3개 (초록·노랑·배출구)**: 핀 — 220Ω — LED 긴 다리, 짧은 다리 — GND. 에러는 NeoPixel 빨간 깜빡임으로 표시
- **부저**: D11 — 부저 + , 부저 − — GND
- **TB6612**: VCC와 STBY는 UNO 5V, GND, AIN1 D7, AIN2 D8, PWMA D5, AO1/AO2 → DC모터, **VM은 릴레이 NO**

### 전원

- UNO는 USB로 전원을 받는다 (PC 통신 겸용).
- 5V 3A 어댑터 → 서보 2개 빨간 선, NeoPixel 5V, 릴레이 모듈 VCC, **릴레이 COM**
- 릴레이 NO → TB6612 VM (게임 중에만 모터 전원이 들어간다)
- 470µF 커패시터: 어댑터 5V와 GND 사이, 서보 가까이 (긴 다리 +, 띠 표시 −)
- **어댑터 GND와 UNO GND는 반드시 연결**, 어댑터 5V와 UNO 5V는 연결하지 않는다.

## 업로드와 실행

1. VS Code + PlatformIO에서 이 폴더를 열고 Upload. 라이브러리(Adafruit NeoPixel, DHT sensor library)는 자동 설치된다.
2. PC 프로그램: `pip install pyserial` 후 `python pc/claw_app.py`
3. 포트를 고르고 연결 → 2초 뒤 상태가 표시되면 성공
4. PlatformIO 시리얼 모니터와 PC 프로그램은 동시에 포트를 쓸 수 없으니 하나만 켠다.

## 단계별 테스트와 보정 (PC 프로그램 콘솔 사용)

콘솔에 명령만 입력하면 `$`와 체크섬은 자동으로 붙는다. 테스트 명령은 IDLE 상태에서만 동작한다.

1. **센서 확인**: `RAW` 를 여러 번 보내며 값이 바뀌는지 확인
   - 다이얼을 돌리면 첫 번째 값(0~1023)이 변한다.
   - 조도센서를 손으로 가리면 두 번째 값이 내려간다.
   - 초음파 앞에서 손을 움직이면 세 번째 값(mm)이 변한다.
   - 온도·습도가 -99가 아니면 DHT22 정상.
2. **집게 각도 찾기**: 상품을 집게 사이에 두고 `SV,20`, `SV,70`, `SV,90` 처럼 바꿔 보며 각도를 찾아 `config.h`에 적는다.
   - `CLAW_OPEN`: 활짝 벌린 각도
   - `CLAW_GRIP`: 쥐고 흔들어도 안 떨어지는 각도
   - `CLAW_WEAK`: 겨우 닿아서 흔들면 떨어지는 각도 (성공률 설정의 꽝 판에 사용)
   - 서보가 상품을 누른 채 오래 있으면 뜨거워지니 확인 후 `SV,20`으로 열어 둔다.
3. **리프트 각도 찾기**: `LV,45`, `LV,90`, `LV,135` 처럼 바꿔 보며, 집게가 다 올라간 각도와 상품 높이까지 내려간 각도를 찾아 `LIFT_UP`, `LIFT_DOWN`에 적는다. 서보 팔이 붙은 방향에 따라 두 값의 크고 작음이 바뀔 수 있다. 팔이 캐리지 판에 닿기 직전 각도까지만 쓴다.
4. **부저**: `BZ,1000` → `BZ,0`
5. **모터와 릴레이**: `MT,120` → 릴레이가 딸깍하고 1초간 돈다.
   - 양수일 때 캐리지가 초음파 센서에서 **멀어져야** 한다. 반대면 `MOTOR_INVERT`를 1로.
   - 값을 줄여 가며 겨우 움직이는 값을 `MOTOR_MIN_PWM`에 적는다.
   - 릴레이가 반대로 동작하면 `RELAY_ACTIVE_LOW`를 0으로.
6. **레일 위치**: 캐리지를 손으로 왼쪽 끝, 오른쪽 끝, 배출구 위에 두고 `RAW`의 위치 값을 읽어 `POS_MIN`, `POS_MAX`, `POS_HOME`에 적는다. PC 프로그램 위쪽의 같은 상수도 똑같이 바꾼다.
7. **NeoPixel (16구 링)**: 대기 중 16구가 모두 노란색으로 켜지면 정상. 색이 이상하거나 LED가 밀린 것처럼 보이면 `config.h`의 `NEO_IS_RGBW`를 0↔1로 바꿔 다시 업로드.
8. **한 판 플레이**: 코인 버튼 → 다이얼로 이동 → 집기 버튼 → 내리기 → 집기 → 올리기 → 자동 운반 → 판정.

성공률(`RATE`)을 낮추면 일부 판은 `CLAW_WEAK`로 약하게 쥐어서 운반 중에 떨어진다. 실제 뽑기 기계의 확률 설정과 같은 방식이다.

## 오류 처리 시연 방법

| 콘솔 입력 | 기대 응답 |
|---|---|
| `HELLO` | `ERR,1,HELLO` |
| `RATE,200` | `ERR,2,RATE` |
| `$RATE,30*00` | `ERR,3,CS` |
| IDLE에서 `DROP` | `ERR,5,DROP` |
| `TLIM,25` 후 DHT22에 손을 대거나 입김 | `EV,HOT` → 에러 상태, `TLIM,45` 후 `RESET`으로 복구 |

## 사용 라이브러리

- Adafruit NeoPixel (MIT), Adafruit DHT sensor library (MIT), pyserial (BSD)
