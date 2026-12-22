@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Всё в одной строке: при обновлении этот файл заменяется, пока он выполняется.
python "%~dp0update.py" & pause & exit /b
