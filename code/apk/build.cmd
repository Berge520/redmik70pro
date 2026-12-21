@echo off
rem ============================================================
rem  Build minimal APK by hand (no Gradle).
rem  Requires: JDK 11+ and Android SDK (aapt2 / d8 / apksigner).
rem  Default SDK: D:\Android\Sdk  -  override: build.cmd D:\path\to\Sdk
rem ============================================================
setlocal EnableDelayedExpansion

if "%~1"=="" (set SDK=D:\Android\Sdk) else (set SDK=%~1)

rem 取「版本号首段最大」的 build-tools / platform。
rem 不能用 dir /o-n 的字典序：它会把 9.0.0 排在 36.0.0 前面、把 android-9
rem 排在 android-36 前面，装了旧 SDK 的机器就会选到过旧的版本而编译失败。
rem 预发布目录（如 android-Baklava）首段不是数字，直接跳过。
set "BT="
set "BT_MAJOR=0"
for /f "delims=" %%D in ('dir /b /ad "%SDK%\build-tools" 2^>nul') do (
  set "MAJOR="
  for /f "tokens=1 delims=." %%M in ("%%D") do set "MAJOR=%%M"
  set "ISNUM=1"
  for /f "delims=0123456789." %%X in ("%%D") do set "ISNUM=0"
  if "!ISNUM!"=="1" if !MAJOR! gtr !BT_MAJOR! if exist "%SDK%\build-tools\%%D\aapt2.exe" (
    set "BT_MAJOR=!MAJOR!"
    set "BT=%SDK%\build-tools\%%D"
  )
)
set "PLATFORM="
set "API_MAJOR=0"
for /f "delims=" %%D in ('dir /b /ad "%SDK%\platforms" 2^>nul') do (
  set "MAJOR="
  for /f "tokens=2 delims=-." %%M in ("%%D") do set "MAJOR=%%M"
  set "ISNUM=1"
  for /f "delims=0123456789" %%X in ("!MAJOR!") do set "ISNUM=0"
  if "!ISNUM!"=="1" if !MAJOR! gtr !API_MAJOR! if exist "%SDK%\platforms\%%D\android.jar" (
    set "API_MAJOR=!MAJOR!"
    set "PLATFORM=%SDK%\platforms\%%D\android.jar"
  )
)
set PROJ=%~dp0
set SRC=%PROJ%src\main
set OUT=%PROJ%build
set DIST=%PROJ%dist

set PKG=com.redmik70pro.zygiskfix
set APK=%DIST%\ZygiskFix.apk
set ALIGNED=%OUT%\aligned.apk

rem 把实际选中的 SDK 组件打出来：多版本共存时能一眼看出用的是哪一套
if defined BT echo using build-tools: %BT%
if defined PLATFORM echo using platform: %PLATFORM%
if not defined PLATFORM goto :no_platform
if not defined BT goto :no_bt
if not exist "%PLATFORM%" goto :no_platform
if not exist "%BT%\aapt2.exe" goto :no_bt

if exist "%OUT%" rmdir /s /q "%OUT%"
if not exist "%DIST%" mkdir "%DIST%"
mkdir "%OUT%\res" 2>nul
mkdir "%OUT%\gen" 2>nul
mkdir "%OUT%\classes" 2>nul
mkdir "%OUT%\dex" 2>nul

echo [1/6] aapt2 compile resources...
"%BT%\aapt2.exe" compile --dir "%SRC%\res" -o "%OUT%\res.zip"
if errorlevel 1 goto :fail

echo [2/6] aapt2 link...
"%BT%\aapt2.exe" link -o "%OUT%\base.apk" -I "%PLATFORM%" ^
  --manifest "%SRC%\AndroidManifest.xml" ^
  -A "%SRC%\assets" ^
  --java "%OUT%\gen" ^
  "%OUT%\res.zip"
if errorlevel 1 goto :fail

echo [3/6] javac...
rem Accumulate the source list with delayed expansion (call set would eat %F).
set FILES=
for /f "delims=" %%F in ('dir /b /s "%OUT%\gen\*.java"') do set FILES=!FILES! "%%F"
for /f "delims=" %%F in ('dir /b /s "%SRC%\java\*.java"') do set FILES=!FILES! "%%F"
javac -encoding UTF-8 -source 8 -target 8 -bootclasspath "%PLATFORM%" ^
  -d "%OUT%\classes" !FILES! > "%OUT%\javac.log" 2>&1
if errorlevel 1 goto :javac_fail

echo [4/6] d8...
rem Call d8.jar via java directly: d8.bat mis-parses multi-file arguments here.
set D8JAR=%BT%\lib\d8.jar
if not exist "!D8JAR!" goto :no_d8jar
set CLASSES=
for /f "delims=" %%F in ('dir /b /s "%OUT%\classes\*.class"') do set CLASSES=!CLASSES! "%%F"
java -cp "!D8JAR!" com.android.tools.r8.D8 --min-api 26 --lib "%PLATFORM%" ^
  --output "%OUT%\dex" !CLASSES!
if errorlevel 1 goto :fail
if not exist "%OUT%\dex\classes.dex" goto :no_dex

echo [5/6] add classes.dex into apk...
pushd "%OUT%\dex"
"%BT%\aapt.exe" add "%OUT%\base.apk" classes.dex
if errorlevel 1 (popd & goto :fail)
popd

echo [6/6] zipalign + sign...
"%BT%\zipalign.exe" -f -p 4 "%OUT%\base.apk" "%ALIGNED%"
if errorlevel 1 goto :fail

set KS=%PROJ%debug.keystore
if not exist "%KS%" (
  echo    generating debug keystore...
  keytool -genkeypair -keystore "%KS%" -storepass android -keypass android ^
    -alias debugkey -keyalg RSA -keysize 2048 -validity 10950 ^
    -dname "CN=RedmiK70Pro,OU=mod,O=mod,L=CN,S=CN,C=CN" >nul 2>&1
  if not exist "%KS%" goto :fail
)

"%BT%\apksigner.bat" sign --ks "%KS%" --ks-pass pass:android --key-pass pass:android ^
  --out "%APK%" "%ALIGNED%"
if errorlevel 1 goto :fail
"%BT%\apksigner.bat" verify "%APK%"
if errorlevel 1 goto :fail

echo.
echo ============================================
echo  BUILD OK: %APK%
for %%F in ("%APK%") do echo  size: %%~zF bytes
echo ============================================
echo install: adb install -r "%APK%"
exit /b 0

:no_platform
echo [ERROR] android.jar not found under %SDK%\platforms
echo         pass SDK path as first argument: build.cmd D:\Android\Sdk
exit /b 1
:no_bt
echo [ERROR] no usable build-tools (aapt2.exe) under %SDK%\build-tools
exit /b 1
:no_dex
echo [ERROR] classes.dex not generated
exit /b 1
:no_d8jar
echo [ERROR] d8.jar not found: %BT%\lib\d8.jar
exit /b 1
:javac_fail
echo [ERROR] javac failed:
type "%OUT%\javac.log"
exit /b 1
:fail
echo.
echo [FAILED] build aborted, see messages above.
exit /b 1
