# SHOOT 01 — USB OBS 촬영 컨트롤러

책상 위 USB 촬영 컨트롤러. 물리 버튼으로 OBS 녹화를 토글하고 장면을 전환하며,
녹화 상태는 호스트 브리지가 **OBS의 실제 상태를 동기화**해 빨간 LED와 OLED에 표시한다.

> 이 폴더의 미리보기(`preview/`)는 브라우저 모의 시뮬레이션이다. 실제 USB/OBS에 연결되지 않는다.
> 실물 제작·실물 테스트는 하지 않았다. 검증 범위와 한계는 `VERIFICATION.md` 참조.

## 구성

| 부분 | 파일 | 설명 |
| --- | --- | --- |
| 요구사항 | `REQUIREMENTS.md` | 기능/비기능 요구 |
| 아키텍처 | `ARCHITECTURE.md` | 구조, 프로토콜, 전원 예산, 선정 근거 |
| 부품 목록 | `BOM.csv` | 공식 출처 링크 포함 |
| 배선 | `WIRING.md`, `wiring.svg` | Pico 핀 연결표와 배선 그림 (CAD 파일 아님) |
| 펌웨어 | `firmware/shoot_controller/shoot_controller.ino` | Pico Arduino 스케치 |
| 빌드 설정 | `firmware/platformio.ini`, `firmware/README.md` | PlatformIO/Arduino IDE |
| 호스트 브리지 | `host/obs_bridge.py`, `host/requirements.txt` | obs-websocket ↔ USB CDC 중계 |
| 케이스 원본 | `enclosure/enclosure.scad` | 파라메트릭 OpenSCAD |
| 케이스 STL | `enclosure/enclosure.stl` + `enclosure/tools/generate_stl.py` | 재생성 가능 |
| 치수 가정 | `enclosure/DIMENSIONS.md` | 간섭 점검과 추정값 명시 |
| 미리보기 | `preview/index.html` | 3D 조립/분해·버튼·OLED 모의 동작 |
| 테스트 | `tests/` | 호스트 단위 + 모의 OBS 통합 테스트 |
| 검증 기록 | `VERIFICATION.md` | 실행한 검증, 로그, 미검증 항목, 인수 테스트 |

## 하드웨어 요약

- MCU: Raspberry Pi Pico (RP2040, 무선 없음) — 데이터시트 핀아웃 기준 GP4/GP5=I2C0, GP14–17=버튼, GP18=REC LED.
- 화면: Adafruit 326 OLED (SSD1306, I2C 0x3C, 128×64).
- 배선 상세는 `WIRING.md`. 납땜 전 데이터시트 Fig.2로 핀을 대조한다.

## 조립 절차 (실물 제작 시)

1. 케이스를 출력한다(`enclosure.stl` 또는 `enclosure.scad` 렌더링). 뒷벽 USB 컷아웃과 버튼 구멍을 실물 부품으로 대조한다.
2. Pico 장착홀 위치(추정치 포함)를 실물 보드와 대조한다. 다르면 `DIMENSIONS.md`의 파라미터를 고쳐 다시 출력한다.
3. OLED를 지지 레일 위에 고정한다. 화면이 리드 창에 맞는지 확인한다.
4. 택트 스위치 4개를 리드 구멍 위치에 맞추고 배선한다(`WIRING.md`).
5. REC LED(330Ω 경유)를 GP18에 배선한다.
6. Pico를 스탠드오프에 고정하고, micro-USB가 뒷벽 컷아웃에 정렬되는지 확인한다.
7. 전원 투입 전 단락을 확인한다. USB 전류는 인수 테스트 AT-5로 측정한다.

## 펌웨어 플래시

```bash
# Arduino IDE: firmware/README.md 참조
# 또는 arduino-cli:
arduino-cli compile --fqbn rp2040:rp2040:rpipico firmware/shoot_controller
arduino-cli upload -p <PORT> --fqbn rp2040:rp2040:rpipico firmware/shoot_controller
```

동봉된 `firmware/shoot_controller.ino.uf2`는 이 저장소에서 실제로 컴파일해 만든 산출물이다
(`firmware/compile-log.txt`). BOOTSEL 방식으로 드래그해 넣는 것도 가능하다.

## 호스트 브리지 실행

전제: OBS Studio에서 obs-websocket 서버 활성화(기본 포트 4455). 비밀번호를 쓰는 경우 환경변수로만 준다.

```bash
cd host
pip install -r requirements.txt
OBS_WS_PASSWORD='your-obs-password' python3 obs_bridge.py --serial /dev/cu.usbmodemXXXX
# 비밀번호 없이(OBS 인증 끔): OBS_WS_PASSWORD 미설정 상태로 실행
# 하드웨어 없이 시험: python3 obs_bridge.py --mock-serial --obs-port 4499
```

동작:
- 버튼 이벤트 수신 → OBS 요청(ToggleRecord / SetCurrentProgramScene / SaveReplayBuffer)
- OBS 상태(녹화/장면/경과시간)를 기기에 동기화 → LED·OLED 표시
- 중복 명령 `(boot_id, seq)` 제거, OBS/시리얼 재연결 자동 처리

## 미리보기 실행

```bash
python3 -m http.server 8000 --bind 127.0.0.1   # 저장소 루트에서
# 브라우저: http://127.0.0.1:8000/05-usb-obs-controller/preview/index.html
```

타임라인 슬라이더(0–12s)로 조립↔분해, 케이스 위 버튼 클릭으로 모의 OBS 상태 동기화를 확인한다.

## 테스트

```bash
cd 05-usb-obs-controller
python3 -m unittest discover -s tests -v
```

## 하지 않은 것

- 실물 제작, 구매, 발주, 배포, 커밋.
- 실제 OBS Studio와의 연동 검증(모의 obs-websocket 서버로 대체).
- 전류 실측, 실물 핀맵 대조, 케이스 출력(fit check).
