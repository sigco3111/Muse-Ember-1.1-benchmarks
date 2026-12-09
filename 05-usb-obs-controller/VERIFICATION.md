# 검증 기록 — SHOOT 01

작성일: 2026-12-09. 이 문서는 **실제로 실행한 검증**만 기록한다. 하지 않은 검증은 미검증으로 명시한다.

## 실행한 검증

### 1. 펌웨어 컴파일 (실제 빌드)

- 도구: arduino-cli 1.6.0, 코어 rp2040:rp2040, 보드 `rp2040:rp2040:rpipico`
- 라이브러리: Adafruit SSD1306 2.5.18, Adafruit GFX Library 2.0.0
- 명령: `arduino-cli compile --fqbn rp2040:rp2040:rpipico --output-dir /tmp/fwbuild firmware/shoot_controller`
- 결과:

```
Sketch uses 74732 bytes (3%) of program storage space. Maximum is 2093056 bytes.
Global variables use 9836 bytes (3%) of dynamic memory, leaving 252308 bytes for local variables. Maximum is 262144 bytes.
```

- 산출물: `firmware/shoot_controller.ino.uf2` (동봉), 로그 `firmware/compile-log.txt`
- 한계: 컴파일만 검증했다. 실물 Pico에 플래시해 동작시키는 검증은 하지 않았다.

### 2. 호스트 브리지 단위 테스트

- `python3 -m py_compile host/obs_bridge.py` 통과.
- `python3 -m unittest discover -s tests -v` — 7개 단위 테스트 통과:
  - obs-websocket 인증 절차(프로토콜 문서 단계 독립 구현과 대조)
  - JSON 라인 파싱(정상/오류), `(boot_id, seq)` dedupe
  - 상태 메시지 생성(녹화/정지 경과시간), 장면 순환(next/prev 래핑)
- 참고: 프로토콜 문서의 Hello/Identify 예시 값은 서로 짝지어진 쌍이 아니어서(계산 결과 불일치 확인), 스펙 단계 자체를 재구현해 대조했다.

### 3. 모의 OBS 통합 테스트

- 모의 obs-websocket 5.x 서버(`tests/test_mock_obs_integration.py`)로 연결→인증→상태 동기화→REC 토글→scene_next→정지 흐름을 검증.
- 중복 `(boot_id, seq)` 명령이 두 번째 토글을 일으키지 않음을 확인.
- 결과: 1개 테스트 통과 (전체 8개 테스트 1.8초, OK).

### 4. 모의 시리얼 실행

- `obs_bridge.py --mock-serial --obs-port 4499`(OBS 없음): 버튼 입력 시 "OBS 미연결 상태라 버튼 무시" 로그와 `obs:false` 상태 메시지가 반복 전송됨을 확인.

### 5. 케이스 STL 생성·치수 검사

- OpenSCAD 2026.10.11로 `enclosure.scad` 렌더링 성공:
  - `Top level object is a 3D object (manifold): Status: NoError`, Facets 794.
  - 바운딩박스 x[−48,48] y[−32,32] z[0,24] = 96×64×24mm 일치. 동봉한 `enclosure.stl`은 이 렌더링 결과다.
- 파이썬 생성기(`enclosure/tools/generate_stl.py`) 교차 확인:
  - 삼각형 1,404개, 바운딩박스 동일. 바이너리 STL 크기 정합(84 + 1404×50) 확인.
- 간섭 수치 검사:
  - 나사 보스(−42,−26) ↔ 가장 가까운 Pico 스탠드오프 중심거리 약 8.27mm > 반경 합 6.5mm → 겹침 없음.
  - Pico(z 약 8.4–11.4) ↔ OLED(z 14.4–20.6): z 분리.
- 한계: 렌더링까지만 검증했다. 슬라이서 설정과 실제 출력, 실물 fit check는 미실행.

### 6. 미리보기 (시뮬레이션)

- `preview/index.html`을 헤드리스 Chrome(1920×1080)으로 캡처: 조립 상태, 녹화 상태(REC LED·OLED 01:14), 분해 상태 확인.
- 미리보기는 모의 OBS이며 실제 USB/OBS와 연결되지 않는다.

## 검증하지 않은 항목 (실물 필요)

| 항목 | 상태 |
| --- | --- |
| 케이스 실제 출력 및 부품 fit check (Pico 장착홀 길이 방향 위치는 추정값 포함) | 미검증 |
| 택트 스위치/OLED/USB 커넥터 실물 치수 대조 | 미검증 |
| Pico 핀맵 실물 대조 및 납땜 | 미검증 (데이터시트 Fig.2/F4 문서 대조까지만 수행) |
| 펌웨어 실물 동작 (디바운스, OLED 표시, LED) | 미검증 |
| 실제 OBS Studio 연동 (녹화 토글, 장면 전환, 리플레이) | 미검증 (모의 서버로 대체) |
| 소비전류 실측 및 전원 예산 확정 | 미검증 (설계 추정만 존재) |
| USB 열거/CDC 통신 (VID/PID, 재연결) | 미검증 |
| 슬라이서 설정과 실제 출력 | 미검증 (OpenSCAD 렌더링까지만 검증) |

## 실제 기기 인수 테스트 목록 (실물 제작 후 수행)

| ID | 테스트 | 합격 기준 |
| --- | --- | --- |
| AT-1 | 핀맵 대조: 데이터시트 Fig.2와 실물 Pico를 대조해 배선 확인 | GP4/5/14/15/16/17/18, VBUS(핀40) 일치 |
| AT-2 | 기구 fit: Pico 장착홀, OLED 창, 버튼 구멍, USB 컷아웃, 스탠드오프 간섭 확인 | 무리 없이 조립, 헐거움/간섭 없음 |
| AT-3 | 전원 투입 스모크: USB 연결 시 OLED 점등, 하트비트 LED 점멸, hello 수신 | 시리얼 로그에 hello 확인 |
| AT-4 | OBS 연동: 브리지 실행 → REC 버튼 → OBS 녹화 시작, LED가 응답 후 켜짐. OBS에서 직접 녹화를 멈추면 LED가 꺼짐 | LED가 실제 OBS 상태를 따름 |
| AT-5 | 전류 측정: USB 전류계로 녹화 중/대기 중 소비전류 측정 | 500mA 이하, 설계 추정과 비교 기록 |
| AT-6 | 끊김 처리: USB 케이블 분리/브리지 종료 시 OLED NO HOST, LED OFF. 재연결 시 상태 재동기화 | 3초 이내 표시 전환 |
| AT-7 | 장면 전환: SCENE±로 장면이 순환하고 OLED 장면명이 따라감 | 표시와 OBS 프로그램 장면 일치 |
| AT-8 | 디바운스/중복: 버튼 연타 시 의도된 1회 토글, 재부팅 후 seq 재시작에도 중복 토글 없음 | 오작동 없음 |
