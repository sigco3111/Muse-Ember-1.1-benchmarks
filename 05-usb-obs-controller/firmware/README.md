# 펌웨어 빌드/플래시 안내

대상 스케치: `shoot_controller/shoot_controller.ino`
대상 보드: Raspberry Pi Pico (RP2040, 무선 없음)
필요 라이브러리: Adafruit SSD1306, Adafruit GFX Library
필요 코어: Arduino-Pico (Earle Philhower) — Raspberry Pi Pico 지원, TinyUSB CDC Serial 지원

## Arduino IDE 방식

1. Arduino IDE → 환경설정 → 추가 보드 매니저 URL:
   `https://github.com/earlephilhower/arduino-pico/releases/download/global/package_rp2040_index.json`
2. 보드 매니저에서 `rp2040` 코어(`Raspberry Pi Pico`) 설치.
3. 라이브러리 매니저에서 `Adafruit SSD1306`, `Adafruit GFX Library` 설치.
4. `shoot_controller/shoot_controller.ino` 열기 → 보드 "Raspberry Pi Pico" 선택 → 업로드.
5. USB 종류 메뉴는 기본값(Serial / CDC)으로 둔다. 이 펌웨어는 `Serial`(USB CDC)로 JSON 라인을 주고받는다.

## command line (arduino-cli) 방식

```bash
arduino-cli core update-index --additional-urls https://github.com/earlephilhower/arduino-pico/releases/download/global/package_rp2040_index.json
arduino-cli core install rp2040:rp2040
arduino-cli lib install "Adafruit SSD1306" "Adafruit GFX Library"
arduino-cli compile --fqbn rp2040:rp2040:rpipico shoot_controller
```

## PlatformIO 방식

`platformio.ini` 동봉. `pio run`으로 빌드한다.

## 주의

- OLED 초기화(I2C 주소 0x3C)에 실패해도 펌웨어는 계속 동작한다(시리얼/LED만). 화면이 안 켜지면 주소 점퍼(0x3C/0x3D)와 SDA/SCL 배선을 확인한다.
- 이 펌웨어는 버튼 이벤트만 전송한다. REC LED는 호스트가 OBS 실제 상태를 동기화했을 때만 켜진다.
