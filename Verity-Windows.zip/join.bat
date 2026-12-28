@echo off
chcp 65001 >nul
cd /d "%~dp0"
for %%i in (1 2 3 4 5 6) do if not exist "Verity-part%%i.bin" (echo Нет файла Verity-part%%i.bin - скачай его в эту же папку. & pause & exit /b 1)
copy /b Verity-part1.bin+Verity-part2.bin+Verity-part3.bin+Verity-part4.bin+Verity-part5.bin+Verity-part6.bin Verity-Windows.zip >nul
for %%F in (Verity-Windows.zip) do if not "%%~zF"=="168435077" (echo Один из файлов скачался не полностью. Скачай части заново. & pause & exit /b 1)
echo Готово: Verity-Windows.zip
pause
