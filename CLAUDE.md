# CLAUDE.md

このリポジトリで作業する際にClaude Codeへ向けたガイダンス。

## What this is

手持ちの音楽動画(MV)ファイルから自分専用のカラオケ動画を作るツール。
歌詞をAI(faster-whisper)で自動書き起こし → ユーザーがテキストのみを目視確認・修正 →
歌唱区間だけボーカルを下げ(Demucsで分離したインストゥルメンタルとクロスフェード合成)、
単語ごとに色が流れる(`\k`カラオケタグの)字幕を焼き込む、という2段階パイプライン。

英語の曲を中心に実機検証済み。日本語対応は次のフェーズとして着手中: 音声ミキシング・
ASS生成・歌詞ファイル形式はそもそも言語非依存の設計であり、日本語テキストのUTF-8
往復・ASSへの日本語埋め込みは(このLinux機での検証で)問題ないことを確認済み。
実行時に必要な変更は最小限で済む想定: (1) `transcribe.py --language ja` を明示的に
指定すること(既定は`en`のため、指定しないと日本語音声を英語として誤って
書き起こしてしまう)、(2) 字幕フォント — Arial等の英語圏フォントは日本語グリフを
持たないため、日英どちらでも描画できる`Yu Gothic`(Windows標準搭載)に
`ASS_FONT_NAME`を変更済み。

URL/YouTubeダウンロード機能は意図的に含めていない。

実際に日本語曲で実機テストしたところ、当初の懸念どおりfaster-whisperの単語レベル
タイムスタンプは日本語だと文字/モーラ単位の粒度になり、当時の`group_words_by_gap()`
(単語間の無音間隔700ms・グループ最大7単語)では「1行に1〜2文字」まで不自然に
細切れになった。日本語は単語間に空白がないため、単語間の無音間隔そのものが
行の区切りの手がかりとして機能しない(むしろ文字単位のタイムスタンプ推定の
ノイズで見かけ上ジッターが生じ、頻繁に閾値を超えてしまう)ことが原因と考えられる。

対策として、行のグループ化を「単語間の無音間隔ベースの自前ヒューリスティック」
から「**Whisper自身が判断したセグメント境界をそのまま使う**」方式に変更した
(`transcribe_words()`が`group_words_by_gap()`を呼ばず、セグメントごとに直接
`LyricsGroup`を組み立てて返すように再構成、`group_words_by_gap()`自体は削除)。
Whisperのセグメント分割は言語を問わず本来の発話の区切りに近いという前提に立った
設計変更で、日英どちらでも同じロジックで自然な行区切りが得られることを期待している
(英語側の回帰は`tests/test_transcribe.py`で確認済みだが、実機での見比べは
していない)。1セグメントが`MAX_WORDS_PER_GROUP`を超える場合は`_split_into_groups()`
が均等に分割する安全網は維持(7+1のような偏った分割を避け、8単語なら4+4のように
分割する)。

セグメント境界ベースに変更した後も、実機では日本語の粒度自体(文字/モーラ単位)は
大きくは変わらなかった。**これは意図的に「そのままでよい」と判断し、これ以上の
調整は行わないことにした**: 実際の商用カラオケも日本語では文字/モーラ単位で
色が変わる表示が一般的であり、英語のようなフレーズ単位の一括点灯よりもむしろ
歌いやすい・自然な見た目になるため。日本語の行区切りの粒度をこれ以上センテンス
単位に近づける対応(形態素解析による再分割等)は不要と結論づけている。

また、日本語曲で**前奏・間奏(楽器のみ)の区間にWhisperが実際には存在しない
文章をでっち上げる幻覚(hallucination)** も確認した。「作詞・作曲・編曲
初音ミク」という、Whisperの日本語書き起こしで頻発することがよく知られている
定型幻覚パターンがそのまま出現した。これは`WHISPER_NO_SPEECH_THRESHOLD`を
緩めた(前項参照)副作用でもある: 無音判定をしにくくした結果、本当に無音/楽器のみの
区間でも「何か言葉があるはず」とAIが判断しやすくなってしまった。

対策として当初`transcribe_words()`に2段構えの対処を追加した:
1. `hallucination_silence_threshold`(faster-whisper側の専用機能。
   `word_timestamps=True`使用時に幻覚が疑われる無音区間をスキップする)。
2. `WHISPER_HALLUCINATION_PHRASES`(config.py) — 既知の定型幻覚パターンの一覧。
   `_looks_like_hallucination()`がセグメントのテキストにこれらが含まれるか判定し、
   該当すればそのセグメントの単語を丸ごと除外し、コンソールに警告を出す。

**しかし1.は実機で処理がハングする重大な問題を引き起こしたため、その後撤回した**
(詳細は後述の「`hallucination_silence_threshold`によるハング」の項を参照)。
現在の幻覚対策は2.のテキストベースの事後チェックのみで行っている。これは
書き起こし完了後に文字列比較するだけの軽量な処理であり、ハングのリスクがない。

### 繰り返しの多い正当な歌詞(掛け声等)が幻覚と誤判定されて丸ごと消える問題

実機の日本語曲で、「ドイ、ドイドイ、ツクドイ、ドイドイ、ツクドイ...」のような
繰り返しの多い掛け声部分が、ボーカル分離(Demucs)自体は成功しているにもかかわらず、
書き起こし結果に一切現れない事象が確認された。単に聞き取りを間違えたのではなく、
そのセグメントが完全に欠落する(該当区間の`.lyrics.txt`に何も出力されない)という
症状だった。

当初、原因としてfaster-whisperの`compression_ratio_threshold`(既定2.4、デコード
結果のテキストが繰り返しの多い(gzip圧縮率が高い)場合に幻覚と判断してセグメントを
破棄する仕組み)を疑い、`WHISPER_COMPRESSION_RATIO_THRESHOLD`を4.0に緩めて
実機で再テストした。**結果、効果はなかった**: 緩めた結果その区間は
`WHISPER_HALLUCINATION_PHRASES`に既に登録済みの別の定型幻覚文言
("ご視聴ありがとうございました")に置き換わっただけで、正しい歌詞は依然として
得られなかった。これは`compression_ratio_threshold`の問題ではなく、**Whisperが
この独特な発声パターン自体を正しく認識できていない**(音声を正常に解釈できず、
最終的にありがちな定型文をでっち上げてしまう)ことを示していると判断し、
`WHISPER_COMPRESSION_RATIO_THRESHOLD`は既定値(2.4)に戻した。緩めることで得られる
利益がなく、他の箇所で本物の幻覚(無意味な繰り返し)を見逃すリスクだけが残るため。

このような、通常の発話・歌唱パターンと大きく異なる独特な発声(かけ声・チャント等)は
ASRモデル自体の限界であり、コード側のパラメータ調整では解決できないと判断している。
該当区間は幻覚除外により歌詞グループが存在しない状態になる(=`find_large_gaps()`の
警告に時間範囲として現れる)ため、ユーザーが実際の歌詞を`.lyrics.txt`に
手動で追記する運用でカバーする(既存の「検出漏れ」への対処法がそのまま使える)。

### `hallucination_silence_threshold`によるハング(実機で確認、撤回済み)

上記の`compression_ratio_threshold`を既定値(2.4)に戻した直後、実機で
「ボーカル分離は完走するが、その後の書き起こしでハルシネーション警告が出た後
応答が返らず`.lyrics.txt`が生成されない」というハング事象が発生した。

原因として`hallucination_silence_threshold`(前項参照、当時
`WHISPER_HALLUCINATION_SILENCE_THRESHOLD_SEC=2.0`として有効化していた)を
強く疑っている: `compression_ratio_threshold=4.0`(緩めた状態)の時はこの
かけ声の区間が内部的に幻覚と判定されず素通りしていたためハングしなかったが、
既定値(2.4)に戻したことで同じ区間が今度はfaster-whisper内部でも幻覚と
判定されるようになり、`hallucination_silence_threshold`が持つ「無音区間を
探して読み飛ばし、再試行する」という内部ロジックに入り込み、それが正常に
終了しない(ハングする)状態になったと考えられる。`vad_filter=False`にしている
ため、この内部ロジックが本来頼りにするはずのVAD由来の無音区間情報が
得られず、正しく終了できなかった可能性がある。**この因果関係自体は
GPU無しのこの開発機では検証できておらず、あくまで実機での症状変化の
タイミングから推測した仮説**。

対策として`hallucination_silence_threshold`の使用を完全に撤回した
(`transcribe_words()`の`model.transcribe()`呼び出しから該当引数を削除、
`config.WHISPER_HALLUCINATION_SILENCE_THRESHOLD_SEC`も削除)。幻覚対策は
`WHISPER_HALLUCINATION_PHRASES`によるテキストベースの事後チェック
(`_looks_like_hallucination()`)のみで行う。この方式は書き起こし完了後に
文字列比較するだけの軽量な処理であり、faster-whisper内部の複雑な再試行
ロジックを経由しないためハングのリスクがない。

### 方言・日英混在への対応方針

方言や、日本語の歌詞中に英語が混在するケース(J-POPでは頻出)は、ASRモデル自体の
限界に近い問題であり、コード側での完全な解決は難しいと判断している。このツールは
そもそも「AIの書き起こしをテキストだけ手で修正する」という運用を前提にしているため、
この種の誤りは想定内の動作として、ユーザーの手動修正でカバーする(追加の自動対策は
現時点では実装しない)。

## 実行環境についての重要な前提

このコード自体はGPU/ffmpegのないLinux開発機で書かれており、**実行はWindows 11・
16GB RAM・GPU搭載機で行う**想定。このリポジトリの実処理(ASR/Demucs/ffmpeg)は
開発時に一切実機検証できていない。テスト可能だったのは `tests/` 配下の純Pythonロジック
(歌詞フォーマットのパース、ASS生成、音声ミキシングのゲイン計算)のみ。

### Windows機での検証チェックリスト(初回セットアップ時に必ず確認)

1. `pip install -r requirements.txt` が通ること。実際に解決された torch/ctranslate2/demucs
   のバージョンを確認し、必要なら `requirements.txt` をピン止めし直す。
2. `python -c "import torch; print(torch.cuda.is_available())"` でGPU認識確認。
3. faster-whisperの `large-v3` モデルロードでcuDNN/cuBLAS関連のDLLエラーが出ないか。
   **実機で2種類のDLLエラーが順番に発生することを確認済み**:
   `Could not locate cudnn_ops_infer64_8.dll`(cuDNN8系)→対処後→
   `Library cublas64_12.dll is not found`(cuBLAS12系)。ctranslate2
   (faster-whisperのバックエンド)はこれらのDLLを自前で同梱しておらず、torchの
   CUDAホイールとも別物のため、torch/Demucsが動いていてもこれだけ失敗する。
   このctranslate2ビルドは「cuDNN8系 + cuBLAS12系」という一見不整合な組み合わせを
   実際に要求することを確認済み。対処として `requirements.txt` に
   `nvidia-cudnn-cu11` と `nvidia-cublas-cu12` を追加し、`transcribe.py` の
   `_add_nvidia_dll_dirs_to_path()` で `nvidia` 名前空間パッケージ配下の
   `*/bin` を全て走査してPATHに追加するようにした(個別パッケージ名に依存しない
   実装のため、今後さらに別のDLLが必要と分かった場合もrequirements.txtに
   該当のnvidia-*パッケージを追加するだけで対応できる)。
4. `python setup_ffmpeg.py` 後 `ffmpeg\ffmpeg.exe -version` が通ること。
5. 短い(30秒程度の)クリップで `transcribe.py` を実行し、`.lyrics.txt` のタイミングが
   実際の音声とだいたい合っているか耳で確認。
6. 歌詞テキストを数単語わざと修正してから `build_karaoke.py` が問題なく動くこと。
7. `separate_vocals.py` のキャッシュが効き、歌詞テキストだけ直した再実行でDemucsが
   再実行されないこと。
8. `audio_mixer.build_mixed_audio` 内のサンプルレート一致 `assert` が発火しないこと
   (Demucsが44.1kHz固定で出力し、原音と異なる場合の既知リスク。発火したら
   `separate_vocals.py` のリサンプル処理を確認)。
9. クロスフェード境界でクリック音がないか耳で確認。あれば `audio_mixer` の
   `curve` を `"equal_power"` に切り替えて再確認。
10. 間奏など歌詞のない区間が原音のまま(ボーカル除去されていない)ことの確認。
11. `\k`カラオケ色送りが実際に単語ごとに流れて見える(静止字幕になっていない)こと。
12. 3分超の動画で終端まで音ズレがないか確認。
13. ドライブレターのコロン＋スペースを含むパス(例: `D:\My Videos\song.mp4`)での
    エンドツーエンド動作確認(下記のffmpegの既知の落とし穴に関連)。

### 日本語版Windows(cp932ロケール)での既知の落とし穴

実際にWindows機(日本語ロケール)で`run_transcribe.bat`を実行した際に発生した問題:

- **`requirements.txt`に非ASCII文字を入れてはいけない**。pipの requirements
  ファイルパーサはBOMが無いとOSのロケールでファイルをデコードしようとする。
  日本語版Windowsのロケールはcp932(Shift-JIS)であり、UTF-8で書かれた日本語コメントを
  含んでいると `UnicodeDecodeError: 'cp932' codec can't decode byte ...` で
  `pip install` 全体が失敗する。日本語の説明は`README.md`/`CLAUDE.md`側に書き、
  `requirements.txt`自体は常にASCIIのみに保つこと。
- **`.bat`ファイル内の日本語`echo`が文字化けする**。`.bat`ファイルはUTF-8で保存しているが、
  cmd.exeの既定コンソールコードページは日本語版Windowsではcp932のため、UTF-8のマルチバイト
  文字が正しく表示されない。`run_transcribe.bat`/`run_build.bat`の先頭で`chcp 65001 >nul`を
  実行してコンソールをUTF-8に切り替えることで対処している。
- **`subprocess.run(..., text=True)`にも同じロケール依存の罠がある**。`encoding`を
  明示しないと`text=True`はOSロケール(cp932)でデコードしようとし、ffmpeg/ffprobeの
  出力にUTF-8由来の非ASCII文字が混ざる(例: 日本語のファイル名を処理した場合)と同種の
  `UnicodeDecodeError`で落ちる可能性がある。`ffmpeg_utils.py`の全ての`subprocess.run`
  呼び出しは`encoding="utf-8", errors="replace"`を明示することでこれを回避している。
  新たに`subprocess.run(..., text=True)`を追加する場合は必ず同様に`encoding`を明示すること。
- 一方、Pythonの`.py`ソースファイル自体はPython 3の仕様でUTF-8前提として読み込まれるため
  問題なし。`lyrics_format.py`等のファイルI/Oも`encoding="utf-8"`を明示済み。
- **「セットアップ済みかどうか」の判定を軽量なマーカーファイルの有無だけで行うのは
  事故のもとであることが実機で2回判明した**。最初は`karaoke_env\Scripts\activate.bat`の
  有無だけで判定していたが、`python -m venv`はvenv自体を作った後に`pip install`が
  requirements.txtのcp932エラーで失敗してもvenvフォルダ自体は残るため、次回実行時に
  「セットアップ済み」と誤判定され`pip install`が二度と走らず
  `ModuleNotFoundError: No module named 'faster_whisper'`で落ちた。次に成功時だけ書く
  マーカーファイル(`karaoke_env\.setup_complete`)方式に変えたが、これも
  requirements.txtへの追記(下記のnvidia-cudnn-cu11/nvidia-cublas-cu11追加)を
  ユーザーの手元に反映するには結局マーカーファイルを手動削除する必要があり、同種の
  「変更したのに反映されない」事故を再発させる設計だった。最終的に**マーカー判定を
  やめ、両batファイルは毎回`pip install -r requirements.txt`を実行する**方式にした
  (既に全て入っていればpipは数秒で「Requirement already satisfied」を返すだけなので、
  実行時間への影響は小さい。requirements.txtの変更やインストール失敗からの再実行を
  自動的に正しく扱えることの方を優先した)。

### Demucsが内部でffmpegをPATH解決に頼って呼び出す問題

実機で `demucs.audio.AudioFile` の内部処理が `subprocess` 経由でbare名の
`"ffmpeg"` を呼び出し、`FileNotFoundError: [WinError 2]` で失敗することを確認した。
このプロジェクト自身のffmpeg呼び出し(`ffmpeg_utils.run_ffmpeg()`等)は
`find_ffmpeg()` が返す相対パス(`ffmpeg\ffmpeg.exe`)を直接使うためPATHに依存しないが、
Demucsはそうなっていない。また `setup_ffmpeg.py` が行うPATH追加(`os.environ["PATH"]`)は
その`python setup_ffmpeg.py`という単発プロセス内だけの変更であり、後続の
`python transcribe.py`という別プロセスには伝わらない(バッチファイルでプロセスが
分かれているため)。対処として `ffmpeg_utils.ensure_ffmpeg_on_path()` を追加し、
`separate_vocals.separate_stems()` がDemucsを使う直前に呼んで、同一プロセス内で
`./ffmpeg` フォルダを明示的にPATHへ追加するようにした。

## Architecture

- **`config.py`** — モデル名・クロスフェード長・ASSの見た目などの定数と、
  動画パスから中間/出力ファイルパス一式を導出する `resolve_paths()`。
  2つのエントリスクリプト(`transcribe.py`/`build_karaoke.py`)双方が参照するため独立モジュールにした。
- **`lyrics_format.py`** — 編集可能な歌詞タイミングファイル(`[MM:SS.mmm] word` 形式、
  空行でグループ区切り)のパーサ/ライタ。`assign_end_times()` が各単語の終了時刻を
  埋める(グループ内は次単語の開始時刻、グループ末尾/ファイル末尾は
  `LAST_WORD_HOLD_MS` でホールドしつつ次グループ開始/動画終端でクランプ)。
  `group_time_range()` がボーカルダッキング用の時間窓(pre/post-rollパディング込み)を返す。
  numpy等の重い依存なし、このLinux機でも `python3 tests/test_lyrics_format.py` で全件検証済み。
- **`ass_builder.py`** — 歌詞グループ(要 `assign_end_times` 済み)から `\k` カラオケタグ付き
  ASSテキストを生成。PrimaryColour=歌唱済み色、SecondaryColour=未歌唱色という
  libassの標準的な割り当てに従う。行の実際の歌唱開始より `ASS_LEAD_IN_MS` 早く
  表示されるよう、先頭に空の `\k` セグメントを挿入するひと工夫あり。
  こちらも重い依存なし、`tests/test_ass_builder.py` で検証済み。
- **`audio_mixer.py`** — `compute_gain_envelope()` が歌詞区間の時間窓群から
  instrumental_gain配列(0=原音, 1=インストゥルメンタル)を計算する純numpy関数
  (近接窓は `merge_windows()` でマージしてランプ衝突を防止)。`build_mixed_audio()` が
  実際に原音/インストゥルメンタルWAVを読み込んでこのゲインでクロスフェード合成する
  (soundfileはこの関数内でのみ遅延import)。線形クロスフェードを既定とし、
  クリックが気になる場合は `curve="equal_power"` に切替可能。Demucsのサンプルレートが
  原音と異なる場合に備えた `resample_linear()`(簡易線形補間)も持つ。
  ゲイン計算部分は `tests/test_audio_mixer.py` で検証済み(要numpy)。
- **`ffmpeg_utils.py`** — `escape_ffmpeg_filter_path()`(後述の既知の落とし穴の回避)、
  `run_ffmpeg()`、`probe_duration_ms()`/`probe_video_size()`(ffprobe経由)、
  `extract_audio()`。ffmpegバイナリは `./ffmpeg/ffmpeg(.exe)` を優先しPATH上のものに
  フォールバックする(`setup_ffmpeg.py` の出力先と対応)。
- **`setup_ffmpeg.py`** — `video_translator/setup_ffmpeg.py` から移植。BtbNのWindows静的ビルドを
  `./ffmpeg/` に展開する。Windows専用。
- **`subtitle_burner.py`** — `burn_subtitles()` でASSを `ass=` フィルタ経由で焼き込み
  (音声はこの時点ではまだ元のまま)、`mux_audio()` で焼き込み済み動画にダッキング後の
  音声を差し替えて結合する2段階構成。
- **`transcribe.py`** — フェーズ1。音声抽出 → **ボーカル分離(separate_vocals.separate_stems)** →
  分離済みボーカルのみをASR入力に使う、という順序になっている(理由は下記
  「ASR精度についての実機知見」参照)。`transcribe_words()` がfaster-whisperで単語レベル
  タイムスタンプ付き書き起こしを行い、**Whisper自身のセグメント境界を歌詞の表示行
  (グループ)として直接使う**(単語間の無音間隔から自前で行を推定するのではない。
  日本語での実機テストで無音間隔ベースの推定が破綻したための設計変更、詳細は
  「What this is」の日本語対応の項を参照)。`_split_into_groups()` が
  `MAX_WORDS_PER_GROUP`を超えるセグメントを均等に分割する安全網。
  `_looks_like_hallucination()` が既知の定型幻覚パターンを含むセグメントを除外する。
  ASR実装(faster-whisper呼び出し)は`transcribe_words()`の中に隠蔽してあり、
  将来whisperx等に差し替える場合もここだけの変更で完結する設計(他モジュールは
  `lyrics_format.LyricsGroup`/`Word` だけを見る)。
- **`separate_vocals.py`** — Demucs (`htdemucs_ft`)でボーカル/インストゥルメンタルの両方に
  分離し、`separate_stems()` が `<動画名>.karaoke_cache/instrumental.wav` と
  `vocals.wav` の両方をキャッシュして `(instrumental_path, vocals_path)` を返す。
  インストゥルメンタルは `build_karaoke.py` のダッキング用、ボーカルのみは
  `transcribe.py` のASR入力用に使う(1回のDemucs実行で両方が手に入るため分離処理自体は
  一度だけ)。両ファイルとも既にあれば即座に返す。単独実行も可能。
- **`build_karaoke.py`** — フェーズ2のオーケストレーター。動画長取得 → 歌詞パース・
  終了時刻計算 → 音声抽出(未抽出時) → ボーカル分離(キャッシュ利用、transcribe.pyが既に
  実行していれば再利用される) → ダッキング音声合成 → ASS生成・焼き込み → 音声差し替え、
  の順に上記モジュールを呼び出す。

### 字幕が画面からはみ出す問題(実機で確認)

実機で、字幕が画面の上端からはみ出す事象を確認した。原因は`transcribe.py`の
`group_words_by_gap()`が無音間隔だけで歌詞の表示行(グループ)を区切っており、
単語数に上限がなかったこと。元の歌詞で2行に分かれている部分が、間を詰めて
続けて歌われた(行間の無音が`gap_threshold_ms`未満だった)場合、14単語もの
長い1グループになり、`ass_builder`が生成する1つのDialogue行が折り返されて
画面の上端を超えてしまっていた(Alignment=2の下端アンカーだと、折り返し行は
上方向に積み上がるため)。

対策として`config.MAX_WORDS_PER_GROUP`(既定7)を追加し、無音間隔が閾値未満でも
1グループの単語数がこれを超えたら強制的に分割するようにした
(`group_words_by_gap()`)。分割位置は単語数だけで決まる機械的なものなので、
元の歌詞の行区切りと完全に一致するとは限らない(境界が1単語ずれる程度)。
既存の歌詞ドラフトファイルにはこの修正は反映されないため、既に生成済みの
ファイルで長い行が残っている場合はユーザーが手動で空行を挿入する必要がある
(音声分離・AI書き起こしのやり直しは不要)。

### 単独で長く伸ばして歌われる単語で原音のボーカルが残る問題(実機で確認)

歌詞テキスト自体は正しく検出できているにもかかわらず、その区間だけ原音のボーカルが
残る事象を実機で確認した(前項の「検出漏れ」とは別の問題)。原因はタイミングの
ズレではなく、`assign_end_times()`の終了時刻推定ロジックの限界:

- グループ内の単語は「次の単語の開始時刻」を終了時刻とみなす。
- **グループ最後の単語**は「開始 + `LAST_WORD_HOLD_MS`(固定値)」を終了時刻とみなす。

faster-whisperが計測した各単語の実際の終了時刻(`w.end`)はこれまで一切使わず
捨てていた。単独で長く伸ばして歌われる単語(特にグループ最後の単語。楽器が
一瞬止まってロングトーンで歌う構成の曲で起きやすい)は、実際には
`LAST_WORD_HOLD_MS`より大幅に長く伸ばされていることがあり、その分だけ
ボーカルダッキングが早く終了し原音のボーカルが残っていた。

対策:
1. `LAST_WORD_HOLD_MS`の既定値を500ms→1200msに拡大(`config.py`)。副作用は
   小さい(次グループ開始時刻でのクランプは維持されるため、次の歌詞行に
   食い込むことはなく、間奏区間への影響もダッキングが数百ms長く続くだけ)。
   なお`build_karaoke.py`はこれまで`assign_end_times()`呼び出し時に
   `last_word_hold_ms`を渡していなかったため、config側の値を変えても
   関数のデフォルト値(500)がそのまま使われ反映されないバグがあった。
   `config.LAST_WORD_HOLD_MS`を明示的に渡すよう修正済み。
2. `lyrics_format.py`の歌詞ファイル形式に、単語ごとの終了時刻を明示指定できる
   任意の範囲記法 `[開始-終了] word` を追加(既存の`[開始] word`形式との
   後方互換は維持)。`assign_end_times()`は既に`end_ms`が設定済みの単語を
   上書きしないよう変更した(ただし次グループ開始時刻でのクランプは
   明示値にも適用される)。1.の拡大だけでは足りない曲(それ以上長く伸ばす曲)
   向けの手動エスケープハッチ。

現状の設計はfaster-whisperが計測した`w.end`をそもそも取り込んでいない
(`transcribe.py`の`transcribe_words()`は`w.start`のみ使用)。将来的には
`w.end`も歌詞ドラフトファイル生成時に`[開始-終了]`形式として書き出す
選択肢もあるが、ドラフトファイルの見た目が煩雑になり「テキストだけ修正する」
という当初の編集体験を損なうため、現時点では意図的に見送っている
(ユーザーが実際に問題が起きた箇所だけ手動で範囲指定する運用としている)。

### 曲終盤等で歌声がまるごと検出されない問題(実機で確認)

上記のVAD/ボーカル分離の対策後も、実機で「曲の一部(特に終盤)で歌声が検出されず、
その区間だけ原音のボーカルがカラオケ動画に残る」という事象が確認された。歌詞が
検出されなかった区間には歌詞グループが存在せず、`build_karaoke.py`の
`windows_ms`(ダッキング対象区間)にもその区間が含まれないため、音声ミキシングが
その区間を「歌詞のない区間」と同様に扱い原音のまま通してしまう。タイミングの
オフセット(`--offset-ms`)では解決しない、別種の問題であることに注意。

考えられる原因: 曲終盤はボーカルがフェードアウトして小さくなることが多く、
faster-whisperの`no_speech_threshold`(既定0.6)による「無音/非音声」判定に
引っかかり、その区間の書き起こし自体がスキップされていた可能性が高い。対策として
`no_speech_threshold`を`config.WHISPER_NO_SPEECH_THRESHOLD`(0.9)に緩めた。

加えて、この対策だけでは今後も別の曲で同様の検出漏れが起きる可能性があるため、
`transcribe.py`の`find_large_gaps()`が単語間の間隔が`GAP_WARNING_THRESHOLD_MS`
(既定4秒)以上ある箇所を検出し、コンソール警告と歌詞ドラフトファイルの先頭コメントに
時間範囲を明記するようにした。間奏など実際に歌詞がない区間との自動判別はできない
(ASRの検出結果だけでは判定不能)ため、あくまでユーザーが目視確認する際の
手がかりとして提供している。該当区間に実際に歌詞がある場合は、ユーザーが
歌詞ファイルにその区間の行を手動で追加する必要がある(ボーカルダッキングは
グループ単位+前後パディングで計算されるため、大まかな開始行を1つ追加するだけで
その区間のボーカルも下がるようになる)。

### ASR精度についての実機知見(2026年に実機のWindows機で確認)

英語曲での初回実機テストで、歌詞の書き起こしが著しく不正確だった(例:
"In your arms, I'm quietly breathing" が "your arse... I'm... quietly breathing"に、
歌詞のある区間が20秒近くまるごと欠落する、等)。原因は2つ複合していたと判断した:

1. **VAD(`vad_filter=True`)が歌声+伴奏を非音声と誤判定し、歌詞区間を丸ごと
   読み飛ばしていた**。Silero VADは通常の会話音声向けに調整されており、楽器音に
   埋もれた歌声を検出できないことがある。`vad_filter=False`に変更。
2. **伴奏が混ざった原音のままASRに渡していたため、楽器音に歌声が埋もれて
   明らかな聞き間違いが多発していた**。この対策として、ASRに渡す音声を
   「Demucsで分離したボーカルのみの音声(`vocals.wav`)」に変更した
   (`transcribe.py`のパイプライン順序をASRの前にボーカル分離を行う形に変更)。

合わせて、長い無音/インストゥルメンタル区間で直前の文を繰り返す幻覚
(hallucination)を抑えるため `condition_on_previous_text=False` も設定した。

この変更はこのLinux機ではGPU/ASRが動かせないため実機での効果検証はできていない。
まだ精度が不十分な場合に次に試す価値がある案:
- `--model`をより大きい/小さいサイズに変えて比較する
- Demucsのモデルを`htdemucs_ft`から`htdemucs`(通常版)や`mdx_extra`等に変えてみる
  (ファインチューン版が必ずしも全曲で最良とは限らない)
- `initial_prompt`引数でWhisperにジャンル/曲名のヒントを与える

### なぜ2段階(transcribe → 手動編集 → build)か

AIの書き起こしは完璧ではないため、ユーザーが実際の歌詞と照らし合わせてテキストだけ
修正する工程を挟む。タイムスタンプの手修正は前提にしていない
(音声側のダッキング窓は単語レベルではなくグループ単位+パディングで計算するため、
数百ms程度の単語タイミング誤差は音質に影響しない設計になっている)。

### なぜfaster-whisperでwhisperxではないか

ダッキング窓がグループ単位+pre/post-rollパディングである以上、単語タイミングの
精度差は見た目のカラオケ色送りにしか影響しない。whisperxはpyannote-audio等の
重くバージョン敏感な依存を追加するが、このLinux開発機ではそれを検証する手段がない。
将来の日本語対応でもfaster-whisperの単語タイムスタンプは言語非依存に動作する
(whisperxの強制アライメントモデルは言語ごとの整備状況にばらつきがある)。

## 既知のWindows/ffmpegの落とし穴

`video_translator/subtitle_adder.py` で見つかった既知の問題を
`ffmpeg_utils.escape_ffmpeg_filter_path()` に移植・集約している: ffmpegの
`ass=`/`subtitles=` フィルタは独自の `:` 区切りパーサーを持ち、ドライブレターの
コロンをバックスラッシュ1つ(`\:`)ではエスケープできず、バックスラッシュ2つ
(`\\:`)でのみ正しく1文字のコロンとして扱われる(実機のffmpegで確認済み)。
このプロジェクトでは `subtitle_burner.py` の `ass=` フィルタ構築箇所でのみこの
問題に該当するため、必ず `ffmpeg_utils.escape_ffmpeg_filter_path()` 経由でパスを
組み立てること。

## テスト

```bash
python3 tests/test_lyrics_format.py
python3 tests/test_ass_builder.py
python3 tests/test_audio_mixer.py   # numpyが必要
```

pytestが入っていればそのまま `pytest tests/` でも動く(各テストファイルは
`test_*` 関数を素の `assert` で書いており、pytestにもスタンドアロン実行にも対応)。
GPU/ffmpeg/Demucs/faster-whisperが絡む実処理は、このリポジトリでは検証できないため
Windows機での手動確認が必須(上記チェックリスト参照)。

このリポジトリのユーザー向け文言・コメント・コンソール出力はすべて日本語。
