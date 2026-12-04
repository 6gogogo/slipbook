@echo off
setlocal
set "ROOT=%~dp0"
set "PYW=%ROOT%.venv\Scripts\pythonw.exe"
if not exist "%PYW%" set "PYW=F:\work\anaconda\envs\attyn\pythonw.exe"
set "MODE="
if /I "%~1"=="book" set "MODE=--book"
if /I "%~1"=="todos" set "MODE=--todos"

if exist "%PYW%" (
    start "Slipbook" /D "%ROOT%" "%PYW%" -m slipbook %MODE%
    exit /b
)

pushd "%ROOT%"
python -m slipbook %MODE%
if errorlevel 1 pause
popd
