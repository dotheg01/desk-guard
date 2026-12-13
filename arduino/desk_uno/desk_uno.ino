// 내 책상 건드리지 마 — Arduino Uno 스케치
// 강의 저장소 bgloh/ai_iot의 Arduino/led_serial/led_serial.ino(Lab.1 Part A~E)를 바탕으로 고쳐 썼다.
// 바뀐 점: 단색 LED → RGB LED, 명령마다 요청 번호(rid)를 붙여 ACK로 짝을 확인, 115200 bps.
//
// Jetson → Uno 명령 (줄바꿈으로 끝남)
//   LED <rid> <green|red|blue|yellow|off>   → ACK <rid> LED <color>     / ERR <rid> <명령>
//   SERVO <rid> <0~180>                     → ACK <rid> SERVO <deg>     / ERR <rid> <명령>
//   LIGHT                                   → LIGHT <0~1023>
// Uno → Jetson 이벤트
//   READY                부팅 완료
//   BTN PRESSED / BTN RELEASED   스위치 (디바운싱 후 1회)
//
// 배선 (Lab.1 배선 유지 + RGB LED)
//   스위치 D6 (외부 10kΩ 풀업, 누르면 LOW) · 조도센서 A0 (10kΩ 전압 분배) · 서보 D9
//   RGB LED R=D3, G=D5, B=D11 (각 330Ω). 공통 애노드 모듈이면 COMMON_ANODE를 1로.
//   서보 라이브러리는 D9·D10의 PWM을 쓰므로 RGB는 다른 핀에 둔다.

#include <Servo.h>

#define COMMON_ANODE 0

const int PIN_R = 3, PIN_G = 5, PIN_B = 11;
const int BUTTON_PIN = 6;
const int LIGHT_PIN = A0;
const int SERVO_PIN = 9;
const int FLAG_DOWN_DEG = 100;           // Python config.ActuatorConfig와 같은 값
const unsigned long DEBOUNCE_MS = 30;
const unsigned long SERVO_HOLD_MS = 700;  // 움직인 뒤 이 시간이 지나면 신호를 끊어 떨림을 막는다

Servo servo;
int lastReading = HIGH;
int buttonState = HIGH;
unsigned long lastChangeMs = 0;
unsigned long servoMovedMs = 0;

void moveServo(int deg) {
  if (!servo.attached()) servo.attach(SERVO_PIN);
  servo.write(deg);
  servoMovedMs = millis();
}

void writeChannel(int pin, bool on) {
  digitalWrite(pin, (on ^ COMMON_ANODE) ? HIGH : LOW);
}

// 색 이름 → R,G,B. 노랑은 빨강+초록. 모르는 색이면 false.
bool setColor(const String& color) {
  bool r, g, b;
  if (color == "green")       { r = 0; g = 1; b = 0; }
  else if (color == "red")    { r = 1; g = 0; b = 0; }
  else if (color == "blue")   { r = 0; g = 0; b = 1; }
  else if (color == "yellow") { r = 1; g = 1; b = 0; }
  else if (color == "off")    { r = 0; g = 0; b = 0; }
  else return false;
  writeChannel(PIN_R, r);       // 기존 색을 끄고 요청 색을 켠다 (세 채널을 모두 다시 쓴다)
  writeChannel(PIN_G, g);
  writeChannel(PIN_B, b);
  return true;
}

void setup() {
  pinMode(PIN_R, OUTPUT);
  pinMode(PIN_G, OUTPUT);
  pinMode(PIN_B, OUTPUT);
  setColor("off");
  pinMode(BUTTON_PIN, INPUT);        // 외부 풀업. 저항이 없으면 INPUT_PULLUP
  moveServo(FLAG_DOWN_DEG);
  Serial.begin(115200);
  Serial.println("READY");
}

void reply(const String& rid, const String& body) {
  Serial.print("ACK "); Serial.print(rid); Serial.print(' '); Serial.println(body);
}

void error(const String& rid, const String& cmd) {
  Serial.print("ERR "); Serial.print(rid); Serial.print(' '); Serial.println(cmd);
}

void handleCommand() {
  if (Serial.available() <= 0) return;
  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  if (cmd.length() == 0) return;

  if (cmd == "LIGHT") {
    Serial.print("LIGHT ");
    Serial.println(analogRead(LIGHT_PIN));
    return;
  }

  // "<KIND> <rid> <value>" 형식
  int s1 = cmd.indexOf(' ');
  int s2 = cmd.indexOf(' ', s1 + 1);
  if (s1 < 0 || s2 < 0) { error("-", cmd); return; }
  String kind = cmd.substring(0, s1);
  String rid = cmd.substring(s1 + 1, s2);
  String value = cmd.substring(s2 + 1);

  if (kind == "LED") {
    if (setColor(value)) reply(rid, "LED " + value);
    else error(rid, cmd);
  } else if (kind == "SERVO") {
    int deg = value.toInt();
    bool numeric = value.length() > 0 && (isDigit(value[0]));
    if (numeric && deg >= 0 && deg <= 180) {   // Python도 검사하지만 장치에서 한 번 더 막는다
      moveServo(deg);
      reply(rid, "SERVO " + String(deg));
    } else {
      error(rid, cmd);
    }
  } else {
    error(rid, cmd);
  }
}

void checkButton() {
  int reading = digitalRead(BUTTON_PIN);
  if (reading != lastReading) {
    lastChangeMs = millis();
    lastReading = reading;
  }
  if (millis() - lastChangeMs > DEBOUNCE_MS && reading != buttonState) {
    buttonState = reading;
    Serial.println(buttonState == LOW ? "BTN PRESSED" : "BTN RELEASED");
  }
}

void loop() {
  handleCommand();
  checkButton();
  if (servo.attached() && millis() - servoMovedMs > SERVO_HOLD_MS) servo.detach();  // 깃발은 마찰로 제자리 유지
}
