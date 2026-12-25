@echo off
chcp 65001 >nul
rem Instala o Photoshop num computador novo: cria o ambiente do Python, instala as bibliotecas
rem e coloca o atalho na Área de Trabalho. Precisa do Python 3.12 (python.org) instalado.
cd /d "%~dp0"
echo.
echo === Photoshop: instalando ===
echo.
py -3.12 --version >nul 2>&1
if errorlevel 1 (
  echo Nao achei o Python 3.12. Instale em https://www.python.org/downloads/ ^(marque "Add to PATH"^) e rode de novo.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" py -3.12 -m venv .venv
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo Deu erro ao instalar as bibliotecas. Confira a internet e rode de novo.
  pause
  exit /b 1
)
powershell -NoProfile -Command "$w=New-Object -ComObject WScript.Shell; $d=[Environment]::GetFolderPath('Desktop'); $l=$w.CreateShortcut(\"$d\Photoshop.lnk\"); $l.TargetPath='%~dp0.venv\Scripts\pythonw.exe'; $l.Arguments='\"%~dp0remover_fundo_cores.py\"'; $l.WorkingDirectory='%~dp0'; $l.IconLocation='%~dp0icone.ico'; $l.Save()"
echo.
echo Pronto! Abra pelo atalho "Photoshop" na Area de Trabalho.
pause
