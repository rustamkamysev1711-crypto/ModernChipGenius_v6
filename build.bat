@echo off
chcp 65001 >nul
echo [1/3] Установка библиотек Python...
python -m pip install --upgrade pip
pip install -r requirements.txt

echo [2/3] Сборка рабочего ModernChipGenius.exe...
pyinstaller --noconsole --onefile --uac-admin --hidden-import=win32timezone --name="ModernChipGenius" chip_genius.py

echo [3/3] Сборка завершена!
if exist dist\ModernChipGenius.exe (
    echo Успешно! Открываю папку dist...
    explorer dist
) else (
    echo Ошибка при сборке! Проверьте наличие Python.
)
pause
