// 내 책상 건드리지 마 — Arduino Nano 33 BLE 진동 센서 스케치
// 15주차 Lab.4 Part C의 ble_imu.ino 구조(UUID, 20 byte 패킷 <H9h, PERIOD characteristic)를 따른다.
// 보드는 측정과 전송만 한다. '건드림' 판단은 Jetson(desk_agent/sensors.py ImuMonitor)이 한다.
// 바뀐 점: LED characteristic 제거(이 보드는 액추에이터로 쓰지 않음), 기본 주기 50 ms.
// 피크 유지(12-09): BLE 전송은 약 16 Hz라 순간 두드림(수 ms)을 놓쳤다. 보드는 IMU를 계속(약 100 Hz) 읽고,
//   전송 주기 동안 '정지 상태 |a|에서 가장 멀리 벗어난' 가속도 표본을 골라 보낸다. 패킷 형식은 그대로다.
//
// 설치: 보드 패키지 arduino:mbed_nano, 라이브러리 ArduinoBLE + (IMU_REV 1) Arduino_LSM9DS1
//                                                           또는 (IMU_REV 2) Arduino_BMI270_BMM150
// 컴파일: arduino-cli compile --fqbn arduino:mbed_nano:nano33ble arduino/desk_imu_ble
// 책상 아래 면에 양면테이프로 붙이고, 전원은 보조 배터리 또는 Jetson USB로 공급한다.

#define IMU_REV 2                 // 보드 뒷면 확인: 1 = LSM9DS1, 2 = BMI270+BMM150 (Lab.4 워크북 값)
#define DEVICE_NAME "N33-DESK"    // Jetson 실행 옵션 --imu 와 같은 이름

#include <ArduinoBLE.h>
#if IMU_REV == 2
  #include "Arduino_BMI270_BMM150.h"
#else
  #include <Arduino_LSM9DS1.h>
#endif

#define UUID_SERVICE "15a00000-b1e5-4c0d-8f3a-2026ab1e0000"
#define UUID_IMU     "15a00002-b1e5-4c0d-8f3a-2026ab1e0000"   // Read | Notify, 20 byte
#define UUID_PERIOD  "15a00003-b1e5-4c0d-8f3a-2026ab1e0000"   // Read | Write, uint16 [ms]

// seq(uint16) + ax ay az [0.001 g] + gx gy gz [0.1 dps] + mx my mz [0.1 uT] = 20 byte, little-endian
struct ImuPacket {
  uint16_t seq;
  int16_t v[9];
};

BLEService deskService(UUID_SERVICE);
BLECharacteristic imuChar(UUID_IMU, BLERead | BLENotify, sizeof(ImuPacket), true);
BLEUnsignedShortCharacteristic periodChar(UUID_PERIOD, BLERead | BLEWrite);

float ax, ay, az, gx, gy, gz, mx, my, mz;
uint16_t periodMs = 50;
uint16_t seq = 0;
unsigned long lastSend = 0;
float restMag = 1.0;              // 정지 상태 |a| (천천히 따라가는 평균)
float pax = 0, pay = 0, paz = 1;  // 이번 전송 주기에서 가장 크게 벗어난 표본
float peakDev = -1;

int16_t toInt16(float x) {
  long r = lroundf(x);
  return (int16_t)constrain(r, -32768L, 32767L);
}

void onPeriodWritten(BLEDevice central, BLECharacteristic characteristic) {
  periodMs = constrain(periodChar.value(), 10, 1000);
  periodChar.writeValue(periodMs);
}

void setup() {
  Serial.begin(115200);
  pinMode(LEDB, OUTPUT);
  digitalWrite(LEDB, HIGH);                // 내장 RGB 파랑: LOW일 때 켜짐 (연결 표시)
  if (!IMU.begin()) {
    while (true) { Serial.println("ERR IMU begin 실패 (IMU_REV 확인)"); delay(1000); }
  }
  if (!BLE.begin()) {
    while (true) { Serial.println("ERR BLE begin 실패"); delay(1000); }
  }
  BLE.setLocalName(DEVICE_NAME);
  BLE.setDeviceName(DEVICE_NAME);   // GAP 이름도 맞춘다 (기본값 "Arduino"면 재연결 때 이름으로 못 찾음)
  BLE.setAdvertisedService(deskService);
  deskService.addCharacteristic(imuChar);
  deskService.addCharacteristic(periodChar);
  BLE.addService(deskService);
  periodChar.writeValue(periodMs);
  periodChar.setEventHandler(BLEWritten, onPeriodWritten);
  BLE.advertise();
  Serial.println("READY " DEVICE_NAME);
}

void loop() {
  BLE.poll();
  digitalWrite(LEDB, BLE.connected() ? LOW : HIGH);

  if (IMU.accelerationAvailable()) {
    IMU.readAcceleration(ax, ay, az);
    float mag = sqrtf(ax * ax + ay * ay + az * az);
    float dev = fabsf(mag - restMag);
    if (dev < 0.02f) restMag += 0.01f * (mag - restMag);   // 조용할 때만 정지 기준을 갱신
    if (dev > peakDev) { peakDev = dev; pax = ax; pay = ay; paz = az; }
  }
  if (IMU.gyroscopeAvailable())     IMU.readGyroscope(gx, gy, gz);
  if (IMU.magneticFieldAvailable()) IMU.readMagneticField(mx, my, mz);

  if (imuChar.subscribed() && millis() - lastSend >= periodMs) {
    lastSend = millis();
    ImuPacket p;
    p.seq = seq++;
    if (peakDev < 0) { pax = ax; pay = ay; paz = az; }
    p.v[0] = toInt16(pax * 1000); p.v[1] = toInt16(pay * 1000); p.v[2] = toInt16(paz * 1000);
    peakDev = -1;                                              // 다음 주기 피크를 새로 찾는다
    p.v[3] = toInt16(gx * 10);   p.v[4] = toInt16(gy * 10);   p.v[5] = toInt16(gz * 10);
    p.v[6] = toInt16(mx * 10);   p.v[7] = toInt16(my * 10);   p.v[8] = toInt16(mz * 10);
    imuChar.writeValue((const uint8_t*)&p, sizeof(p));
  }
}
