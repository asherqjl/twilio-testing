#!/usr/bin/env bash
# start.sh — Launch uvicorn + print the ngrok public URL
#
# Usage:
#   bash start.sh          # default port 8000
#   bash start.sh 8080     # custom port

PORT=${1:-8000}

echo "Starting uvicorn on port $PORT ..."
uvicorn main:app --reload --port "$PORT" &
UVICORN_PID=$!

# Give uvicorn a moment to bind
sleep 1

echo ""
echo "------------------------------------------------------"
echo "Uvicorn is running (PID $UVICORN_PID)"
echo ""
echo "Next: open a NEW terminal and run:"
echo "  ngrok http $PORT"
echo ""
echo "Then copy the Forwarding URL (https://xxxx.ngrok-free.app)"
echo "and paste it into Twilio Sandbox settings as:"
echo "  https://xxxx.ngrok-free.app/message"
echo "------------------------------------------------------"

wait $UVICORN_PID
