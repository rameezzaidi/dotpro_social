@echo off
REM ProNet: Neon database me tables + demo data + admin banata hai. Ek baar chalayen.
cd /d "%~dp0"
if not exist venv ( python -m venv venv )
call venv\Scripts\activate
pip install -r requirements.txt
echo.
echo Neon ka DATABASE_URL paste karein (postgresql://... ?sslmode=require) aur Enter dabayen:
set /p DATABASE_URL=
echo.
python manage.py migrate
if errorlevel 1 ( echo MIGRATE FAIL - DATABASE_URL check karein & pause & exit /b 1 )
set /p DEMO=Demo users aur sample data banayen? (y/n): 
if /i "%DEMO%"=="y" python manage.py seed_demo
echo.
echo Ab apna admin account banayen (email aur password aap khud likhenge):
python manage.py createsuperuser
echo.
echo Mukammal. Ab Vercel site kholen.
pause
