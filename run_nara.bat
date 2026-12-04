@echo off
cd /d "%~dp0"
where pyw >nul 2>nul && (start "" pyw nara_app.pyw & exit /b)
where pythonw >nul 2>nul && (start "" pythonw nara_app.pyw & exit /b)
python nara_app.pyw
pause
