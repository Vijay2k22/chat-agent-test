#!/usr/bin/env bash
set -euo pipefail
umask 077

dnf install -y docker
systemctl enable --now docker
docker network inspect aws-agent-net >/dev/null 2>&1 || docker network create aws-agent-net
if docker container inspect ollama >/dev/null 2>&1; then
  docker start ollama
else
  docker run -d --name ollama --restart unless-stopped --network aws-agent-net \
    -e OLLAMA_NO_CLOUD=1 -v ollama-models:/root/.ollama ollama/ollama
fi
for attempt in {1..30}; do
  if docker exec ollama ollama list >/dev/null 2>&1; then
    break
  fi
  sleep 2
done
docker exec ollama ollama pull qwen2.5:1.5b
docker build -t ai-agent-support-aws-services .

install -d -m 700 /opt/ai-agent-support
password=$(aws ssm get-parameter --region us-east-1 --name "$5" \
  --with-decryption --query Parameter.Value --output text)
{
  printf 'APP_USERNAME=6fadmin\nAPP_PASSWORD=%s\n' "$password"
  printf 'WEB1_ID=%s\nWEB2_ID=%s\nTARGET_GROUP_ARN=%s\nWEB_SERVICE_DOCUMENT=%s\n' "$1" "$2" "$3" "$4"
  printf 'AUDIT_LOG_REGION=%s\nAUDIT_LOG_GROUP=%s\n' "$6" "$7"
  printf '%s\n' WEB1_SERVICE=httpd WEB2_SERVICE=httpd LLM_PROVIDER=ollama \
    OLLAMA_BASE_URL=http://ollama:11434 OLLAMA_MODEL=qwen2.5:1.5b
} > /opt/ai-agent-support/.env
unset password

if docker container inspect aws-support >/dev/null 2>&1; then
  docker rm -f aws-support
fi
docker run -d --name aws-support --restart unless-stopped \
  --network aws-agent-net --env-file /opt/ai-agent-support/.env \
  -p 8501:8501 ai-agent-support-aws-services
for attempt in {1..30}; do
  if curl -fsS http://127.0.0.1:8501/_stcore/health >/dev/null 2>&1; then
    exit 0
  fi
  sleep 2
done
docker logs --tail 40 aws-support >&2
exit 1
