@echo off
title Billa Smart Home - Remote Cloudflare Tunnel
cd /d "%~dp0"

where cloudflared >nul 2>&1
if errorlevel 1 (
  echo cloudflared is not installed yet.
  echo Install it once with: winget install Cloudflare.cloudflared
  pause
  exit /b 1
)

set BILLA_HOST=127.0.0.1
set BILLA_PORT=5055
set BILLA_SSL=0
echo Starting Billa local server (HTTP for Cloudflare Tunnel)...
start "Billa Local Server" cmd /c "python app.py"
timeout /t 2 /nobreak >nul
echo Starting Cloudflare HTTPS Tunnel...
echo Copy the https://*.trycloudflare.com link on your mobile!
cloudflared tunnel --url http://127.0.0.1:5055
pause
