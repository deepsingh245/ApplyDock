@echo off
cd /d "%~dp0"
rem One terminal for development: helper + Vite (5173) + ngrok. Use "dev.cmd --no-ngrok" to skip the tunnel.
py -3 scripts\dev_all.py %*
