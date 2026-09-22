@echo off
cd /d %~dp0

if not exist karaoke_env\Scripts\activate.bat (
    echo 仮想環境が見つかりません。先に以下を実行してください:
    echo   python -m venv karaoke_env
    echo   karaoke_env\Scripts\activate
    echo   pip install -r requirements.txt
    pause
    exit /b 1
)

call karaoke_env\Scripts\activate.bat

if not exist ffmpeg\ffmpeg.exe (
    python setup_ffmpeg.py
)

python build_karaoke.py %*
pause
