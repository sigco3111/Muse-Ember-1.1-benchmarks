# 배선표 — SHOOT 01

핀 번호는 Raspberry Pi Pico 데이터시트 Fig.2(핀 할당)/Fig.4(물리 번호)로 확인했다.
실제 납땜 전 데이터시트 그림과 실물 보드를 한 번 더 대조한다 (인수 테스트 AT-1).

## 연결표

| 출발 (Pico) | GPIO/핀 | 도착 | 전압/신호 | 비고 |
| --- | --- | --- | --- | --- |
| 핀 40 VBUS | — | OLED VCC | 5V | Adafruit 326은 온보드 레귤레이터로 5V-ready |
| 핀 8 GND | — | OLED GND | GND | |
| 핀 6 GP4 | I2C0 SDA | OLED SDA | 3.3V 논리 I2C | Adafruit 보드 내장 풀업/레벨 처리 전제. 주소 0x3C 기본 |
| 핀 7 GP5 | I2C0 SCL | OLED SCL | 3.3V 논리 I2C | 400kHz 사용 |
| 핀 19 GP14 | 입력(풀업) | REC 스위치 → GND | LOW=눌림 | 택트 스위치 한쪽은 GP14, 다른 쪽 GND |
| 핀 20 GP15 | 입력(풀업) | SCENE− 스위치 → GND | LOW=눌림 | |
| 핀 21 GP16 | 입력(풀업) | SCENE+ 스위치 → GND | LOW=눌림 | |
| 핀 22 GP17 | 입력(풀업) | SNAP 스위치 → GND | LOW=눌림 | |
| 핀 24 GP18 | 출력 | 330Ω → 적색 LED (+극) → GND | HIGH=켜짐 | REC LED. 호스트가 동기화한 OBS 실제 녹화 상태일 때만 HIGH |
| 핀 40 VBUS | — | Pico micro-USB | 5V±10% | 호스트 USB 포트에서 공급 |

## 주의

- Pico 핀 36(3V3)은 외부 회로용 3.3V 출력이다. OLED VCC는 3V3 핀이 아닌 **VBUS(핀40)**에 연결한다(Adafruit 326의 5V-ready 온보드 레귤레이터 사용). 3V3 핀의 권장 외부 부하는 300mA 미만(데이터시트).
- 스위치는 내부 풀업(`INPUT_PULLUP`)을 쓴다. 외부 풀업 저항 불필요.
- LED 전류: (3.3V − VF 약 2.0V) / 330Ω ≈ 4mA.
- USB 케이블은 데이터+전원 케이블을 쓴다. 충전 전용 케이블은 동작하지 않는다.
- 이 문서는 배선도(`wiring.svg`)와 함께 본다. 단순 그림이며 전기 CAD 파일이 아니다.
