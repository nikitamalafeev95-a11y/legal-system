@echo off
chcp 65001 >nul
rem Сборка подсказчика на флешку. Запускать на своём компьютере.
cd /d "%~dp0"
python "%~dp0portable.py" build
pause
