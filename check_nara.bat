@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1] Python check
python --version
echo.
echo [2] requests check
python -c "import requests; print('requests OK')"
echo.
echo [3] nara_legal_bids.py check
python -c "exec('try:\n import nara_legal_bids as c; k=c.load_key(); print(\'settings OK / KEY:\', \'SET\' if k else \'EMPTY\')\nexcept SyntaxError as e:\n print(\'SYNTAX ERROR at line\', e.lineno, \'- key line broken or file not UTF-8\')\nexcept Exception as e:\n print(\'ERROR:\', type(e).__name__)')"
if errorlevel 1 goto end
echo.
echo [4] start program
python nara_app.pyw
:end
echo.
echo Capture this window and send it. The key is not shown.
pause
