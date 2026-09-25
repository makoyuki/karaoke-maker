@echo off
chcp 65001 >nul
cd /d %~dp0

if not exist karaoke_env\Scripts\activate.bat (
    echo 仮想環境が見つからないため、初回セットアップを行います...
    python -m venv karaoke_env
    if errorlevel 1 (
        echo venvの作成に失敗しました。Pythonがインストールされているか確認してください。
        pause
        exit /b 1
    )
    call karaoke_env\Scripts\activate.bat
    echo 依存パッケージをインストール中です。初回は数分〜数十分かかる場合があります...
    pip install -r requirements.txt
    if errorlevel 1 (
        echo 依存パッケージのインストールに失敗しました。requirements.txt を確認してください。
        pause
        exit /b 1
    )
) else (
    call karaoke_env\Scripts\activate.bat
)

if not exist ffmpeg\ffmpeg.exe (
    echo ffmpegをセットアップ中です...
    python setup_ffmpeg.py
)

python build_karaoke.py %*
pause
