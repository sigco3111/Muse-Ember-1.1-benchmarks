// SHOOT 01 — USB OBS 촬영 컨트롤러 펌웨어 (Raspberry Pi Pico / RP2040)
// 빌드: Arduino-Pico 코어 (Earle Philhower). 라이브러리: Adafruit SSD1306, Adafruit GFX.
// 프로토콜: USB CDC Serial, JSON lines. (상세: ARCHITECTURE.md)
//
// 동작 원칙:
// - 버튼 이벤트만 호스트로 보낸다. 녹화 판단은 호스트(OBS)가 한다.
// - REC LED(GP18)는 호스트가 동기화한 "OBS 실제 상태"일 때만 켜진다.
// - 상태 메시지 stale(3초 초과) 또는 OLED 초기화 실패 시에도 시리얼은 계속 동작한다.

#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

// ---- 핀 할당 (Pico 데이터시트 Fig.2 확인) ----
static const uint8_t PIN_SDA = 4;    // GP4, 물리 핀 6, I2C0 SDA
static const uint8_t PIN_SCL = 5;    // GP5, 물리 핀 7, I2C0 SCL
static const uint8_t PIN_REC = 14;   // GP14, 물리 핀 19
static const uint8_t PIN_SCENE_PREV = 15; // GP15, 물리 핀 20
static const uint8_t PIN_SCENE_NEXT = 16; // GP16, 물리 핀 21
static const uint8_t PIN_SNAP = 17;  // GP17, 물리 핀 22
static const uint8_t PIN_REC_LED = 18;    // GP18, 물리 핀 24 (330Ω 경유)
static const uint8_t PIN_ONBOARD_LED = 25; // GP25 온보드 LED

static const uint8_t OLED_ADDR = 0x3C;
static const char* FW_VERSION = "shoot01-1.0";
static const unsigned long DEBOUNCE_MS = 30;
static const unsigned long STATE_STALE_MS = 3000;

Adafruit_SSD1306 display(128, 64, &Wire, -1);
bool oledOk = false;

// ---- 상태 ----
struct ObsState {
  bool obsConnected = false;
  bool recording = false;
  long elapsed_s = 0;
  char scene[24] = "";
  char err[40] = "";
  unsigned long lastUpdateMs = 0;
  bool hasState = false;
};
ObsState gState;

struct Button {
  uint8_t pin;
  const char* id;
  int lastRaw;          // 마지막으로 읽은 레벨 (HIGH/LOW)
  int stableLevel;      // 디바운스 확정 레벨
  unsigned long lastChangeMs;
};
Button buttons[] = {
  {PIN_REC, "rec", HIGH, HIGH, 0},
  {PIN_SCENE_PREV, "scene_prev", HIGH, HIGH, 0},
  {PIN_SCENE_NEXT, "scene_next", HIGH, HIGH, 0},
  {PIN_SNAP, "snap", HIGH, HIGH, 0},
};
static const int NUM_BUTTONS = 4;

uint32_t gBootId = 0;
uint32_t gSeq = 0;
String gRxLine;
unsigned long gLastHeartbeatMs = 0;
unsigned long gLastDisplayMs = 0;

static void sendLine(const char* line) {
  Serial.println(line);
}

static void formatElapsed(long s, char* buf, size_t n) {
  long mm = s / 60;
  long ss = s % 60;
  snprintf(buf, n, "%02ld:%02ld", mm, ss);
}

// 최소 JSON 파싱: 키 존재/불리언/수치만 찾는다 (ArduinoJson 의존성 제거).
static bool jsonGetBool(const String& src, const char* key, bool dflt) {
  String pat = String("\"") + key + "\":";
  int i = src.indexOf(pat);
  if (i < 0) return dflt;
  i += pat.length();
  while (i < (int)src.length() && (src[i] == ' ' || src[i] == '\t')) i++;
  if (src.startsWith("true", i)) return true;
  if (src.startsWith("false", i)) return false;
  return dflt;
}
static long jsonGetLong(const String& src, const char* key, long dflt) {
  String pat = String("\"") + key + "\":";
  int i = src.indexOf(pat);
  if (i < 0) return dflt;
  i += pat.length();
  while (i < (int)src.length() && (src[i] == ' ' || src[i] == '\t')) i++;
  char* endp = nullptr;
  long v = strtol(src.c_str() + i, &endp, 10);
  if (endp == src.c_str() + i) return dflt;
  return v;
}
static void jsonGetString(const String& src, const char* key, char* out, size_t n) {
  out[0] = '\0';
  String pat = String("\"") + key + "\":";
  int i = src.indexOf(pat);
  if (i < 0) return;
  i += pat.length();
  while (i < (int)src.length() && (src[i] == ' ' || src[i] == '\t')) i++;
  if (i >= (int)src.length() || src[i] != '"') return;
  i++;
  size_t o = 0;
  while (i < (int)src.length() && src[i] != '"' && o + 1 < n) {
    if (src[i] == '\\' && i + 1 < (int)src.length()) i++;
    out[o++] = src[i++];
  }
  out[o] = '\0';
}

static void handleStateLine(const String& line) {
  // {"type":"state",...} 일 때만 적용
  if (line.indexOf("\"state\"") < 0) return;
  gState.obsConnected = jsonGetBool(line, "obs", false);
  gState.recording = jsonGetBool(line, "recording", false);
  gState.elapsed_s = jsonGetLong(line, "elapsed_s", 0);
  jsonGetString(line, "scene", gState.scene, sizeof(gState.scene));
  jsonGetString(line, "err", gState.err, sizeof(gState.err));
  gState.lastUpdateMs = millis();
  gState.hasState = true;
}

static void updateButtons(unsigned long now) {
  for (int i = 0; i < NUM_BUTTONS; i++) {
    Button& b = buttons[i];
    int raw = digitalRead(b.pin);
    if (raw != b.lastRaw) {
      b.lastRaw = raw;
      b.lastChangeMs = now;
    }
    if ((now - b.lastChangeMs) >= DEBOUNCE_MS && raw != b.stableLevel) {
      b.stableLevel = raw;
      if (raw == LOW) {
        gSeq++;
        char buf[128];
        snprintf(buf, sizeof(buf),
                 "{\"type\":\"button\",\"id\":\"%s\",\"seq\":%lu,\"boot_id\":%lu,\"ts_ms\":%lu}",
                 b.id, (unsigned long)gSeq, (unsigned long)gBootId, now);
        sendLine(buf);
      }
    }
  }
}

static void updateDisplay(unsigned long now, bool hostAlive) {
  if (!oledOk) return;
  if (now - gLastDisplayMs < 200) return;
  gLastDisplayMs = now;
  display.clearDisplay();
  display.setTextSize(2);
  display.setTextColor(SSD1306_WHITE);
  char el[16];
  formatElapsed(gState.elapsed_s, el, sizeof(el));
  if (!hostAlive) {
    display.setCursor(6, 8);
    display.println("NO HOST");
    display.setTextSize(1);
    display.setCursor(6, 36);
    display.println("USB+bridge check");
  } else if (gState.recording) {
    display.setCursor(6, 8);
    display.print("\x01 "); // REC 표시용 원형 글리프가 없으면 빈칸 대체 (폰트 의존)
    display.println(el);
    display.setTextSize(1);
    display.setCursor(6, 36);
    display.print("SCENE ");
    display.println(gState.scene[0] ? gState.scene : "-");
  } else {
    display.setCursor(6, 8);
    display.println(el);
    display.setTextSize(1);
    display.setCursor(6, 36);
    display.print("SCENE ");
    display.println(gState.scene[0] ? gState.scene : "-");
    if (gState.err[0]) {
      display.setCursor(6, 50);
      display.println(gState.err);
    }
  }
  display.display();
}

void setup() {
  pinMode(PIN_ONBOARD_LED, OUTPUT);
  pinMode(PIN_REC_LED, OUTPUT);
  digitalWrite(PIN_REC_LED, LOW);
  for (int i = 0; i < NUM_BUTTONS; i++) {
    pinMode(buttons[i].pin, INPUT_PULLUP);
  }
  // 부팅 ID: 칩ID가 있으면 그것으로, 없으면 시간 기반
  gBootId = (uint32_t)(millis() ^ 0x9E3779B9u ^ (uint32_t)analogRead(A3));
  if (gBootId == 0) gBootId = 1;

  Serial.begin(115200);

  Wire.setSDA(PIN_SDA);
  Wire.setSCL(PIN_SCL);
  Wire.begin();
  oledOk = display.begin(SSD1306_SWITCHCAPVCC, OLED_ADDR);
  if (oledOk) {
    display.clearDisplay();
    display.setTextSize(2);
    display.setTextColor(SSD1306_WHITE);
    display.setCursor(6, 8);
    display.println("SHOOT 01");
    display.setTextSize(1);
    display.setCursor(6, 36);
    display.println("starting...");
    display.display();
  }

  char buf[96];
  snprintf(buf, sizeof(buf), "{\"type\":\"hello\",\"boot_id\":%lu,\"fw\":\"%s\"}",
           (unsigned long)gBootId, FW_VERSION);
  sendLine(buf);
}

void loop() {
  unsigned long now = millis();

  // 시리얼 수신 (줄 단위)
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n') {
      if (gRxLine.length() > 0) {
        handleStateLine(gRxLine);
        gRxLine = "";
      }
    } else if (c != '\r') {
      if (gRxLine.length() < 512) gRxLine += c;
    }
  }

  updateButtons(now);

  bool hostAlive = gState.hasState && (now - gState.lastUpdateMs <= STATE_STALE_MS);

  // REC LED: 호스트 동기화 상태일 때만 (버튼 로컬 토글 아님)
  digitalWrite(PIN_REC_LED, (hostAlive && gState.obsConnected && gState.recording) ? HIGH : LOW);
  // 온보드 LED 하트비트: 호스트 접속 시 1Hz, 아니면 느린 점멸
  unsigned long hbPeriod = hostAlive ? 1000 : 2000;
  digitalWrite(PIN_ONBOARD_LED, ((now / hbPeriod) % 2 == 0) ? HIGH : LOW);

  updateDisplay(now, hostAlive);

  // 하트비트 (2초): 호스트 재연결/상태 재요청 판단용
  if (now - gLastHeartbeatMs >= 2000) {
    gLastHeartbeatMs = now;
    char buf[96];
    snprintf(buf, sizeof(buf), "{\"type\":\"heartbeat\",\"boot_id\":%lu,\"seq\":%lu}",
             (unsigned long)gBootId, (unsigned long)gSeq);
    sendLine(buf);
  }
}
