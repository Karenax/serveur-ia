@echo off
setlocal
set "FRED_ROOT=%~dp0.."
set "FRED_CMAKE=%FRED_ROOT%\toolchain\cmake-3.31.8-windows-x86_64\bin\cmake.exe"
set "PATH=%FRED_ROOT%\toolchain\ninja-1.12.1;%PATH%"
rem Only the Silero VAD is needed to build; the French model is downloaded
rem by the client at runtime, so it is never fetched nor copied here.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Prepare-TinyASR.ps1"
if errorlevel 1 exit /b 1
call "%FRED_ROOT%\toolchain\msvc\setup_x64.bat"
if errorlevel 1 exit /b 1
"%FRED_CMAKE%" -S "%~dp0." -B "%FRED_ROOT%\toolchain\voice-build-windows" -G Ninja -DCMAKE_BUILD_TYPE=Release
if errorlevel 1 exit /b 1
"%FRED_CMAKE%" --build "%FRED_ROOT%\toolchain\voice-build-windows" --parallel 4
exit /b %errorlevel%
