@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
title 大富翁 Monopoly - 公网联机版 Cloudflare Tunnel
cd /d "%~dp0"

echo ============================================================
echo   大富翁 Monopoly 一键公网联机（手机 / iPad 跨网直接玩）
echo ============================================================
echo.

rem 1. 检查或自动下载官方 cloudflared.exe（使用 goto 避免括号块解析冲突）
if exist "cloudflared.exe" goto :cf_ready
where cloudflared >nul 2>nul
if !errorlevel!==0 goto :cf_ready
if exist "C:\Program Files (x86)\cloudflared\cloudflared.exe" goto :cf_ready
if exist "C:\Program Files\cloudflared\cloudflared.exe" goto :cf_ready

echo [首次运行] 正在自动下载官方 Cloudflare Tunnel 工具 cloudflared.exe ...
echo 仅首次需要下载一次（约 35MB），请稍候...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri 'https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe' -OutFile 'cloudflared.exe' -UseBasicParsing; exit 0 } catch { Write-Host $_.Exception.Message; exit 1 }"
if not !errorlevel!==0 goto :cf_fail
if not exist "cloudflared.exe" goto :cf_fail
echo 下载完成！
echo.
goto :cf_ready

:cf_fail
echo.
echo [下载失败] 无法自动下载 cloudflared.exe（可能是网络或防火墙原因）。
echo 请手动下载以下文件，放到本文件夹内并重命名为 cloudflared.exe：
echo   https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe
echo.
echo 提示：你也可以先双击「启动大富翁_局域网联机.bat」在同 Wi-Fi 下游玩。
goto :end

:cf_ready
rem 2. 自动检测可用的 Python 3.9+（跳过微软商店空快捷方式）
set "PY_CMD="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if !errorlevel!==0 (
    set "PY_CMD=py -3"
    goto :run
)
for %%P in (python python3) do (
    %%P -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
    if !errorlevel!==0 (
        set "PY_CMD=%%P"
        goto :run
    )
)
for %%D in (
    "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python39\python.exe"
    "%USERPROFILE%\miniconda3\python.exe"
    "%USERPROFILE%\anaconda3\python.exe"
    "%LOCALAPPDATA%\miniconda3\python.exe"
    "%LOCALAPPDATA%\anaconda3\python.exe"
    "C:\ProgramData\miniconda3\python.exe"
    "C:\ProgramData\anaconda3\python.exe"
    "C:\Python313\python.exe"
    "C:\Python312\python.exe"
    "C:\Python311\python.exe"
    "C:\Python310\python.exe"
    "C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe"
) do (
    if exist %%~D (
        "%%~D" -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
        if !errorlevel!==0 (
            set "PY_CMD="%%~D""
            goto :run
        )
    )
)

echo [未找到可用的 Python 3.9+]
echo 如果你平时用 Conda，请在 Anaconda Prompt 中进入本文件夹运行：
echo   python server.py --lan --public
goto :end

:run
echo 已找到 Python: !PY_CMD!
echo 正在启动游戏服务与 Cloudflare 公网隧道...
echo 启动后大约 3~5 秒会打印公网链接，也可在网页右上角点「📡 联机」直接复制或扫码！
echo.
!PY_CMD! -u server.py --lan --public
if not !errorlevel!==0 (
    echo.
    echo [错误] 服务异常退出（退出码 !errorlevel!）。
)

:end
echo.
echo 服务已停止，按任意键关闭窗口...
pause >nul
