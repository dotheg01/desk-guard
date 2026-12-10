#!/usr/bin/env bash
# 우리 YOLO(desk_yolo11n) CPU · GPU(PyTorch) · TensorRT FP16 · TensorRT INT8 속도·정확도 비교 (Jetson)
# 준비: Jetson용 torch(cuda True), desk_yolo2/ 데이터 폴더(desk_yolo2.zip 풀기)
# 실행: bash scripts/yolo_gpu_bench.sh            결과: results/yolo_eval_*.json (모델별 중앙 추론시간 + 정확도)
set -e
cd "$(dirname "$0")/.."
DATA=${DATA:-desk_yolo2}
[ -f "$DATA/data.yaml" ] || { echo "$DATA/data.yaml 없음 (desk_yolo2.zip을 ~/desk-guard에 풀기)"; exit 1; }
sed -i "s#^path: .*#path: $(pwd)/$DATA#" "$DATA/data.yaml"
python3 -c "import torch; assert torch.cuda.is_available(), 'CUDA 안 됨'; print(torch.__version__, torch.cuda.get_device_name(0))"
command -v nvpmodel >/dev/null && (sudo -n nvpmodel -q 2>/dev/null || true)

if [ ! -f models/desk_yolo11n_fp16.engine ]; then
  python3 -c "from ultralytics import YOLO; YOLO('models/desk_yolo11n.pt').export(format='engine', half=True, imgsz=640, device=0)"
  mv models/desk_yolo11n.engine models/desk_yolo11n_fp16.engine
fi
if [ ! -f models/desk_yolo11n_int8.engine ]; then
  python3 -c "from ultralytics import YOLO; YOLO('models/desk_yolo11n.pt').export(format='engine', int8=True, data='$DATA/data.yaml', imgsz=640, device=0)"
  mv models/desk_yolo11n.engine models/desk_yolo11n_int8.engine
fi
python3 finetune/yolo_eval.py --data "$DATA" --device cpu --models models/desk_yolo11n.pt
python3 finetune/yolo_eval.py --data "$DATA" --device 0 --models models/desk_yolo11n.pt models/desk_yolo11n_fp16.engine models/desk_yolo11n_int8.engine
ls -lh models/
