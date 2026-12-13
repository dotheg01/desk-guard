# 배선

Lab.1 배선(스위치 D6, 조도센서 A0, 서보 D9)을 그대로 두고 RGB LED만 추가한다.
핀 번호는 `arduino/desk_uno/desk_uno.ino` 맨 위 상수와 같아야 한다. 2026-12-12 실물 확인으로 확정.

## Arduino Uno

| 부품 | Uno 핀 | 비고 |
| --- | --- | --- |
| RGB LED R | D3 | 330 Ω 직렬 |
| RGB LED G | D5 | 330 Ω 직렬 |
| RGB LED B | D11 | 330 Ω 직렬 |
| RGB LED 공통 | GND (공통 캐소드, 12-12 확인) | 애노드 제품이면 5V에 꽂고 스케치 `COMMON_ANODE 1` |
| 택트 스위치 | D6 | 10 kΩ 풀업 (Lab.1 Part B), 누르면 LOW |
| 조도센서 CdS | A0 | 10 kΩ 전압 분배 (Lab.1 Part C), 밝을수록 값 증가 |
| 서보 SG90 신호 | D9 | 주황선. 빨강 5V, 갈색 GND. 깃발 올림 10° · 내림 100° (혼 장착 방향에 맞춰 12-12 코드에서 보정) |

- 서보 라이브러리가 D9·D10의 PWM 타이머를 쓰므로 RGB는 D3·D5·D11에 둔다 (색은 켜기/끄기만 쓰므로 디지털 출력이어도 무방).
- 서보가 움직일 때 Uno가 리셋되면 서보 전원을 외부 5V로 분리하고 GND를 공통으로 묶는다.
  12-10에 서보·카메라를 꽂는 순간 Jetson이 재부팅된 적이 있다 → USB 장치는 하나씩 꽂고, 서보 신호는 움직인 뒤 0.7초 후 끊는다(떨림·전류 감소).

## Arduino Nano 33 BLE

- 배선 없음 (IMU·BLE 내장). 책상 상판 아래 면에 양면테이프로 고정한다.
- 전원: 보조 배터리 또는 Jetson USB. 3.3 V 보드이므로 5 V 신호를 핀에 연결하지 않는다.
- 스케치의 `IMU_REV`(1 또는 2)와 `DEVICE_NAME`(기본 N33-DESK)을 보드에 맞게 고친다.

## 카메라

- USB 카메라(Logitech C270)를 Jetson USB에 연결. 시연은 책상 앞쪽 낮은 위치에서 옆으로 비스듬히 고정(두드리는 책상과 분리). 책상 전체가 들어오도록 위에서 비스듬히 고정하고, 화면을 가로 3등분한 경계에
  책상 위 테이프로 구역 표시를 한다 (화면 경계 1/3, 2/3 = `VisionConfig.zone_bounds`).
- 수령 후 확인: `v4l2-ctl --list-devices`, `python3 -c "import cv2; print(cv2.VideoCapture(0).read()[0])"`

## 결선도

(사진·Fritzing 그림을 `docs/img/`에 넣고 여기 연결한다)
