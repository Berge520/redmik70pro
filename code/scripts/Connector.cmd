@echo off
chcp 65001 >nul
setlocal

rem 优先使用仓库自带的 adb（code\tools\adb.exe），找不到再退回 PATH。
set "ADB=%~dp0..\tools\adb.exe"
if not exist "%ADB%" set "ADB=adb"

echo.
echo 无线调试配对向导（Android 11 及以上）
echo ------------------------------------------------
echo 前提：手机与电脑在同一 Wi-Fi，且已打开「开发者选项 - 无线调试」。
echo 需要填写两组端口：
echo   · 连接端口：无线调试主页面「IP 地址和端口」中的端口
echo   · 配对端口：点「使用配对码配对设备」后弹窗里的 IP:端口 中的端口
echo.

set "IP="
set "CONN_PORT="
set "PAIR_PORT="
set "CODE="
set /p "IP=手机 IP 地址（如 192.168.1.23）: "
set /p "CONN_PORT=连接端口（主页面显示）: "
set /p "PAIR_PORT=配对端口（配对弹窗显示）: "
set /p "CODE=六位配对码: "

if "%IP%"=="" goto :missing
if "%CONN_PORT%"=="" goto :missing
if "%PAIR_PORT%"=="" goto :missing
if "%CODE%"=="" goto :missing

echo.
echo [1/3] 配对 %IP%:%PAIR_PORT% ...
"%ADB%" pair %IP%:%PAIR_PORT% %CODE%
if errorlevel 1 goto :pairfail

echo.
echo [2/3] 连接 %IP%:%CONN_PORT% ...
"%ADB%" connect %IP%:%CONN_PORT%

echo.
echo [3/3] 当前设备列表：
"%ADB%" devices
echo.
echo 列表中 %IP%:%CONN_PORT% 状态为 device 即表示连接成功。
goto :end

:missing
echo [错误] IP、连接端口、配对端口、配对码都不能为空。
goto :end

:pairfail
echo [失败] 配对未成功。请确认：
echo   · 配对弹窗仍处于打开状态（超时会自动关闭，需要重新点开）
echo   · 配对端口与配对码来自同一个弹窗
echo   · 手机与电脑处于同一网段，且防火墙未拦截 adb
goto :end

:end
echo.
pause
endlocal
