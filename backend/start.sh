set -e
alembic upgrade head
if [ "$DEMO_MODE" = "true" ]; then
  python -m app.seed
fi
# Source: https://www.uvicorn.org/deployment/#running-behind-nginx
exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --proxy-headers --forwarded-allow-ips "*"
