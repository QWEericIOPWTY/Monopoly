@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
title 大富翁 Monopoly - 局域网联机版
cd /d "%~dp0"

echo ==================================================
echo   大富翁 Monopoly 一键启动（支持同 Wi-Fi 手机扫码）
echo ==================================================
echo.

set "PY_CMD="

rem 1. 优先检测 py -3 启动器（真正执行测试，避开微软商店假快捷方式）
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if !errorlevel!==0 (
    set "PY_CMD=py -3"
    goto :run
)

rem 2. 检测 PATH 中的 python / python3（真正执行测试，过滤 WindowsApps 假存根）
for %%P in (python python3) do (
    %%P -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
    if !errorlevel!==0 (
        set "PY_CMD=%%P"
        goto :run
    )
)

rem 3. 自动扫描常见 Windows Python / Conda / ArcGIS 安装目录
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
echo 提示：Windows 默认的 python 可能是微软商店空快捷方式，已被自动跳过。
echo 如果你平时用 Conda，请在 Anaconda Prompt 中进入本文件夹运行：
echo   python server.py --lan
echo 或者从 https://www.python.org/downloads/ 安装 Python 3（勾选 Add Python to PATH）。
goto :end

:run
echo 已找到 Python: !PY_CMD!
echo 正在启动服务并自动打开浏览器...
echo.
!PY_CMD! -u server.py --lan
if not !errorlevel!==0 (
    echo.
    echo [错误] 服务异常退出（退出码 !errorlevel!）。
)

:end
echo.
echo 服务已停止，按任意键关闭窗口...
pause >nul
