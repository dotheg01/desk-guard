#!/bin/bash
# llama-server(LLM 서버) 켜기/끄기 — bgloh/ai_iot FunctionCalling/start_server.sh(13·14주차)를 고쳐 썼다.
# 바뀐 점: 파인튜닝 GGUF 파일 이름을 두 번째 인자로 받는다 (팀원별 모델 비교용).
#
#   ./scripts/start_server.sh qwen3-1.7b | qwen3-0.6b | functiongemma        원본 모델
#   ./scripts/start_server.sh ft-qwen3-0.6b  q06desk_s1234.gguf             파인튜닝 Qwen3 (~/models/에 있는 파일)
#   ./scripts/start_server.sh ft-functiongemma fgdesk_s1234.gguf            파인튜닝 FunctionGemma
#   ./scripts/start_server.sh stop
# 로그: docker logs -f fc_llm

IMAGE=ghcr.io/nvidia-ai-iot/llama_cpp:r36.4-tegra-aarch64-cu126-22.04
NO_THINK="--reasoning-budget 0"
CTX=${CTX:-4096}

case "$1" in
  qwen3-1.7b)        ARGS="-hf Qwen/Qwen3-1.7B-GGUF:Q8_0 $NO_THINK" ;;
  qwen3-0.6b)        ARGS="-hf Qwen/Qwen3-0.6B-GGUF:Q8_0 $NO_THINK" ;;
  functiongemma)     ARGS="-hf unsloth/functiongemma-270m-it-GGUF:Q8_0" ;;
  ft-qwen3-0.6b)     FT_FILE="${2:-qwen3-0.6b-desk-Q8_0.gguf}";     ARGS="-m /models/$FT_FILE $NO_THINK" ;;
  ft-functiongemma)  FT_FILE="${2:-functiongemma-desk-Q8_0.gguf}";  ARGS="-m /models/$FT_FILE" ;;
  stop)              docker rm -f fc_llm > /dev/null 2>&1; echo "서버를 껐습니다."; exit 0 ;;
  *) echo "사용법: $0 qwen3-1.7b | qwen3-0.6b | functiongemma | ft-qwen3-0.6b [파일] | ft-functiongemma [파일] | stop"; exit 1 ;;
esac

if [ -n "$FT_FILE" ] && [ ! -f "$HOME/models/$FT_FILE" ]; then
  echo "~/models/$FT_FILE 파일이 없습니다. Colab에서 받은 GGUF를 scp로 올리세요."; exit 1
fi

docker rm -f fc_llm > /dev/null 2>&1
mkdir -p "$HOME/.cache/huggingface" "$HOME/models"
docker run -d --name fc_llm --runtime=nvidia --network host \
  -v "$HOME/.cache/huggingface:/data/models/huggingface" -v "$HOME/models:/models" \
  "$IMAGE" llama-server $ARGS --jinja -c "$CTX" -ngl 99 --port 8080 > /dev/null || exit 1

echo "서버 시작: $1 ${FT_FILE}"
for i in $(seq 1 120); do
  if curl -s localhost:8080/health | grep -q '"ok"'; then
    echo; docker logs fc_llm 2>&1 | grep -E "offloaded"; echo "준비 완료 → http://localhost:8080"; exit 0
  fi
  if [ -z "$(docker ps -q -f name=fc_llm)" ]; then
    echo; echo "서버가 시작 중에 종료되었습니다:"; docker logs fc_llm 2>&1 | tail -20; exit 1
  fi
  sleep 3; printf "."
done
echo; echo "6분 안에 준비되지 않았습니다. docker logs fc_llm 확인"; exit 1
