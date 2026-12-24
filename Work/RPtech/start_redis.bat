@echo off
echo Starting Redis Server...
cd services\redis
redis-server.exe redis.windows.conf
pause
