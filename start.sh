#!/bin/bash
# Starts Semantic Mapper (:8000) and Access Control (:8001)
# The MCP server itself is launched by your MCP client application — this just starts the microservices.

ROOT="$(cd "$(dirname "$0")" && pwd)"

kill_port() {
  lsof -ti tcp:"$1" | xargs kill -9 2>/dev/null || true
}

echo "Clearing ports 8000 and 8001..."
kill_port 8000
kill_port 8001

echo "Starting Semantic Mapper on :8000..."
cd "$ROOT/semantic-mapper"
uv run uvicorn main:app --port 8000 --reload &
SM_PID=$!

echo "Starting Access Control on :8001..."
cd "$ROOT/access-control"
uv run uvicorn main:app --port 8001 --reload &
AC_PID=$!

echo ""
echo "Services started."
echo "  Semantic Mapper  PID $SM_PID  -> http://localhost:8000"
echo "  Access Control   PID $AC_PID  -> http://localhost:8001"
echo ""
echo "Press Ctrl+C to stop both."

wait $SM_PID $AC_PID
