@echo off
chcp 65001 >nul
cd /d %~dp0

if not exist karaoke_env\Scripts\activate.bat (
    echo 仮想環境が見つからないため作成します...
    python -m venv karaoke_env
    if errorlevel 1 (
        echo venvの作成に失敗しました。Pythonがインストールされているか確認してください。
        pause
        exit /b 1
    )
)

call karaoke_env\Scripts\activate.bat

echo 依存パッケージを確認中です(インストール済みならすぐ終わります。requirements.txtに
echo 変更があった場合や前回インストールが失敗している場合は、ここで再インストールします)...
pip install -r requirements.txt
if errorlevel 1 (
    echo 依存パッケージのインストールに失敗しました。requirements.txt を確認してください。
    pause
    exit /b 1
)

if not exist ffmpeg\ffmpeg.exe (
    echo ffmpegをセットアップ中です...
    python setup_ffmpeg.py
)

python build_karaoke.py %*
pause
