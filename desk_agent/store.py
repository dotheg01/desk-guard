"""기준 상태·허용 정책·마지막 검사 결과를 로컬 JSON 하나에 저장한다.

갱신할 때는 임시 파일에 쓴 뒤 os.replace로 바꿔, 저장 도중 꺼져도 파일이 깨지지 않게 한다.
"""
import json
import os
import tempfile

EMPTY = {"baseline": None, "baseline_saved_at": None, "permissions": {}, "last_inspection": None,
         "mode": "present", "away_since": None, "returned_at": None}


class StateStore:
    def __init__(self, path):
        self.path = path
        self.data = dict(EMPTY)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.data.update(json.load(f))

    def save(self):
        folder = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value
        self.save()
