"""MQTT 알림 (Lab.2 topic 구조 + 인증 broker).

topic (aiot-hs/<팀ID>/...)
  desk/state  Jetson → 앱  마지막 판정 JSON        retain
  desk/alert  Jetson → 앱  {level, message, time}
  desk/cmd    앱 → Jetson  한국어 명령 (LLM 입력)
  status      Jetson → 앱  online / offline          retain, LWT
"""
import json
import time


class MqttNotifier:
    def __init__(self, cfg, on_command=None):
        import paho.mqtt.client as mqtt
        self.cfg = cfg
        self.on_command = on_command
        try:  # paho-mqtt 2.x
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"desk-guard-{cfg.team_id}")
        except AttributeError:  # paho-mqtt 1.x
            self.client = mqtt.Client(client_id=f"desk-guard-{cfg.team_id}")
        if cfg.username:
            self.client.username_pw_set(cfg.username, cfg.password)
        self.client.will_set(cfg.topic("status"), "offline", qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.client.connect(cfg.host, cfg.port, keepalive=30)
        self.client.loop_start()

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        client.publish(self.cfg.topic("status"), "online", qos=1, retain=True)
        client.subscribe(self.cfg.topic("desk/cmd"), qos=1)

    def _on_message(self, client, userdata, msg):
        text = msg.payload.decode(errors="ignore").strip()
        if text and self.on_command:
            self.on_command(text[:200])  # 너무 긴 입력은 자른다

    def alert(self, level, message):
        payload = json.dumps({"level": level, "message": message, "time": time.strftime("%H:%M:%S")},
                             ensure_ascii=False)
        info = self.client.publish(self.cfg.topic("desk/alert"), payload, qos=1)
        return {"ok": info.rc == 0, "topic": self.cfg.topic("desk/alert")}

    def state(self, result):
        self.client.publish(self.cfg.topic("desk/state"), json.dumps(result, ensure_ascii=False), qos=1, retain=True)

    def close(self):
        self.client.publish(self.cfg.topic("status"), "offline", qos=1, retain=True)
        self.client.loop_stop()
        self.client.disconnect()


class FakeNotifier:
    def __init__(self, cfg=None, on_command=None, verbose=True):
        self.sent = []
        self.verbose = verbose
        self.on_command = on_command

    def alert(self, level, message):
        self.sent.append({"level": level, "message": message})
        if self.verbose:
            print(f"      (가짜 MQTT) alert [{level}] {message}")
        return {"ok": True, "topic": "fake/desk/alert"}

    def state(self, result):
        pass

    def close(self):
        pass
