# karaoke-maker

手持ちの音楽動画(MV)ファイルから、自分専用のカラオケ動画を作るツールです。
AIで歌詞を書き起こし → 目視で確認・修正 → 歌唱部分だけボーカルを下げつつ、
色が流れるカラオケ字幕を焼き込んだ動画を生成します。モニタに映して
自宅で歌う用途を想定しています。

現状は英語の曲のみ動作確認対象です。日本語対応は将来フェーズとして未実装です。
YouTube等のURLからのダウンロード機能はありません。ローカルの動画ファイルを用意してください。

## 必要環境

- Windows 11、16GB RAM程度、NVIDIA GPU(CUDA)搭載機を想定(GPUがなくてもCPUフォールバックで動作しますが、
  特にボーカル分離(Demucs)はCPUだとかなり低速です)
- Python 3.10〜3.11
- ffmpeg (`setup_ffmpeg.py` で自動セットアップ可能)

**注記**: このプロジェクトのコードは開発時、GPU/ffmpegのないLinux機で作成されており、
`requirements.txt` の依存バージョンは実際にWindows機でのインストールを通して
検証・調整することを前提とした叩き台です。詳細は `requirements.txt` 内のコメントと
`CLAUDE.md` の「Windows機での検証チェックリスト」を参照してください。

## セットアップ (Windows)

```bat
python -m venv karaoke_env
karaoke_env\Scripts\activate
pip install -r requirements.txt
python setup_ffmpeg.py
```

`run_transcribe.bat` / `run_build.bat` は上記venvを自動でactivateしてから実行する
ランチャーです。

## 使い方 (2段階フロー)

### 1. AIで歌詞を書き起こす

```bat
python transcribe.py "曲名.mp4"
```

`曲名.lyrics.txt` という編集用の歌詞ファイルが生成されます。中身はこのような形式です:

```
[00:12.340] Hello
[00:12.610] world

[00:13.050] how
[00:13.240] are
[00:13.410] you
```

- `[MM:SS.mmm]` の後ろの**テキスト部分だけ**を、実際の歌詞に合わせて修正してください。
  タイムスタンプ自体は基本的にそのままで構いません。
- 空行は歌詞の表示行(1フレーズ)の区切りです。

### 2. 動画を生成する

テキストの修正が終わったら:

```bat
python build_karaoke.py "曲名.mp4" "曲名.lyrics.txt"
```

`曲名.karaoke.mp4` が出力されます。歌詞区間のみボーカルが下がり(間奏等の
原音部分はそのまま)、単語ごとに色が流れるカラオケ字幕が焼き込まれます。

lyrics引数を省略すると `<動画名>.lyrics.txt` が自動的に使われます:

```bat
python build_karaoke.py "曲名.mp4"
```

### ボーカル分離のキャッシュについて

`build_karaoke.py` はDemucsによるボーカル分離結果を `<曲名>.karaoke_cache/instrumental.wav`
にキャッシュします。歌詞テキストだけを修正して再実行しても、このキャッシュがあれば
重いボーカル分離処理は再実行されません。

## 制限事項

- 英語の曲のみ動作確認対象(日本語は将来対応予定、未実装)
- URL/YouTubeダウンロード機能なし。ローカルファイルのみ対応
- 歌詞のタイムスタンプはAIの自動書き起こしに基づくため、単語単位で多少の
  ズレが生じる場合があります(通常のカラオケ用途では許容範囲を想定)
