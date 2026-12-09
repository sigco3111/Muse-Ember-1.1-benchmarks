# 아키텍처 — SHOOT 01 USB OBS 컨트롤러

## 전체 구조

```
[물리 버튼 4개] ─┐
[REC LED]        │   USB CDC        [호스트 브리지 (Python)]     obs-websocket      [OBS Studio]
[OLED 128×64] ── Raspberry Pi Pico ════════════► obs_bridge.py ═══════════════► localhost:4455
                 (RP2040 펌웨어)   JSON lines      │  obs-websocket 5.x        녹화/장면 제어
                                                  └─ 환경변수 OBS_WS_PASSWORD (파일에 넣지 않음)
```

- 기기는 "버튼 이벤트"만 보낸다. 녹화 토글의 최종 판단과 OBS 상태 확인은 호스트가 한다.
- 호스트는 OBS의 실제 상태(`RecordStateChanged` 이벤트 + `GetRecordStatus` 폴링)를 기기에 되돌려 보낸다.
  기기의 빨간 LED는 이 동기화된 상태를 그대로 표시한다. 즉 LED는 "버튼이 눌렸다"가 아니라 "OBS가 녹화 중이다"를 뜻한다.
- 통신이 끊기면(시리얼 부재 또는 상태 메시지 stale 3초 초과) 기기는 LED를 끄고 화면에 NO HOST를 표시한다.

## 통신 프로토콜 (USB CDC, JSON lines, 115200bps 관례)

기기 → 호스트:

```json
{"type":"hello","boot_id":12345,"fw":"shoot01-1.0"}
{"type":"button","id":"rec","seq":7,"boot_id":12345,"ts_ms":18234}
```

- `id`: `rec` | `scene_prev` | `scene_next` | `snap`
- `seq`: 부팅 이후 단조 증가. 호스트는 `(boot_id, seq)`로 중복 명령을 제거한다.

호스트 → 기기:

```json
{"type":"state","obs":true,"recording":true,"elapsed_s":95,"scene":"Main","err":null}
{"type":"state","obs":false,"recording":false,"elapsed_s":0,"scene":"","err":"OBS 연결 없음"}
```

## MCU / 부품 선정 근거

| 부품 | 선정 | 근거 (공식 문서) |
| --- | --- | --- |
| MCU 보드 | Raspberry Pi Pico (RP2040, **무선 없음**) | 데이터시트: 51×21mm, micro-USB, VBUS 5V±10%, 3V3 핀 권장 부하 <300mA. GP25=온보드 LED, GP24=VBUS 감지. Pico W(무선)는 제외 조건에 따라 미선정 |
| 빌드 환경 | Arduino-Pico 코어 (Earle Philhower) | Raspberry Pi Pico 지원, TinyUSB CDC Serial 지원 (공식 README Features) |
| 화면 | Adafruit 326 OLED (SSD1306) | 제품 페이지: PCB 29.2×26.7mm, 화면 26.6×19mm, 두께 6.2mm, 장착홀 간격 24mm, I2C 주소 0x3C–0x3D, 온보드 레귤레이터로 5V-ready, 전류는 켜진 픽셀 수에 의존(약 20mA 실측 예시) |
| OLED 라이브러리 | Adafruit SSD1306 + Adafruit GFX | Adafruit 공식 Arduino 라이브러리 |
| 스위치 | 12×12mm 택트 스위치 ×4 | REC(큰 버튼), SCENE−/+, SNAP. 풋프린트는 구매 변형의 데이터시트로 대조 (미검증 항목) |
| 표시등 | 3mm 적색 LED + 330Ω | REC 상태 동기화 표시. 전류 ≈ (3.3−2.0)/330 ≈ 4mA |
| OBS 통신 | obs-websocket 5.x (공식 프로토콜) | Hello→Identify(SHA256 인증)→Identified, 요청 `ToggleRecord`, `GetSceneList`, `SetCurrentProgramScene`, `SaveReplayBuffer`, `GetRecordStatus` |

Pico 핀 (데이터시트 Fig.2/Fig.4로 확인):

| 신호 | GPIO | 물리 핀 | 비고 |
| --- | --- | --- | --- |
| OLED SDA | GP4 | 6 | I2C0 SDA (기본 기능) |
| OLED SCL | GP5 | 7 | I2C0 SCL (기본 기능) |
| OLED VCC | — | 40 (VBUS) | 5V 인가 (보드 온보드 레귤레이터) |
| OLED GND | — | 8 | |
| REC 버튼 | GP14 | 19 | 내부 풀업, 눌림=LOW |
| SCENE− 버튼 | GP15 | 20 | 내부 풀업 |
| SCENE+ 버튼 | GP16 | 21 | 내부 풀업 |
| SNAP 버튼 | GP17 | 22 | 내부 풀업 |
| REC LED | GP18 | 24 | 330Ω 경유 |
| 온보드 LED | GP25 | (보드 내부) | 하트비트 |

## 전원 예산 (설계 추정 — 실물 측정으로 검증 필요)

USB 입력 5V 기준. Pico 온보드 SMPS가 3.3V를 만든다.

| 부하 | 전압 | 전류 추정 | 근거 |
| --- | --- | --- | --- |
| Pico 본체 (RP2040+플래시, 동작 중) | 3V3 | 50–90mA | 설계 추정. 데이터시트는 3V3 핀 외부 부하 <300mA 권장 |
| OLED (Adafruit 326) | 5V (VBUS) | 약 20mA (표시 내용 의존, 최대 수십 mA) | 제품 페이지 기술 설명 |
| REC LED | 3V3 경유 | 약 4mA | (3.3−Vf2.0)/330Ω |
| 버튼 풀업 | 3V3 | <0.1mA | 내부 풀업(수십 kΩ) |
| **합계** | | **대략 80–130mA @5V 상당** | USB 2.0 장치 예산 500mA 대비 여유 |

주의: 위 수치는 설계 추정이다. 실제 소비전류는 실물 인수 테스트(AT-5)에서 측정해 확정한다.

## 케이스 (요약 — 상세는 enclosure/)

- 외형: 96×64×24mm, 벽 두께 2.4mm, 하부 쉘 + 상부 리드(3mm).
- Pico(51×21mm)는 뒷벽 USB 컷아웃에 맞춰 배치, 장착홀(Ø2.1mm, 폭 방향 간격 17.78mm — 데이터시트 Fig.3)용 스탠드오프 배치.
- OLED 창: 화면 26.6×19mm + 클리어런스 1mm. 버튼 구멍: 택트 스위치 12×12mm + 0.5mm.
- 나사: M3 ×4 모서리. 치수 가정과 간섭은 enclosure/DIMENSIONS.md에 명시한다.
- 원본: `enclosure/enclosure.scad` (파라메트릭). STL은 `enclosure/tools/generate_stl.py`로 재생성한다.

## 소프트웨어 구성

- `firmware/shoot_controller/shoot_controller.ino` — 버튼 디바운스, 이벤트 전송, 상태 수신·표시, LED 구동.
- `host/obs_bridge.py` — 시리얼 JSON 파싱, obs-websocket 인증/요청/이벤트, 상태 동기화, 재연결, 중복 제거.
- `preview/index.html` — 브라우저 3D 모의 미리보기(실제 USB/OBS 미연결, 시뮬레이션 명시).
