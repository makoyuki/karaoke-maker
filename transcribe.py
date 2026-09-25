"""フェーズ1 CLI: 動画から音声を抽出し、AIで歌詞を単語レベルタイムスタンプ付きで
書き起こして、目視確認・修正用のテキストファイルを出力する。

使い方:
    python transcribe.py <video>

生成された "<video>.lyrics.txt" をテキストエディタで開き、聞き取りが
間違っている単語だけを修正してから build_karaoke.py に渡す。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import config
import ffmpeg_utils
import lyrics_format
import separate_vocals


def _add_nvidia_dll_dirs_to_path() -> None:
    """Windows限定: faster-whisperのバックエンドであるctranslate2は、動作に
    cuDNN/cuBLASのDLLを必要とするが、これを自前で同梱していない。torchのCUDAホイールとは
    別物であり、torch/Demucsが動いていてもctranslate2は見つけられない
    ("Could not locate cudnn_ops_infer64_8.dll" や
    "Library cublas64_12.dll is not found" で失敗する)。

    実機で確認した限り、このctranslate2のビルドはcuDNN8系のDLLを使う一方で
    cuBLASだけはバージョン12(cublas64_12.dll)を要求するという組み合わせだった
    (cuDNN8=CUDA11相当、cuBLAS12=CUDA12相当、という一見不整合な組み合わせだが、
    実際にそう動作したのでそのまま対応している)。そのためrequirements.txtでは
    nvidia-cudnn-cu11 と nvidia-cublas-cu12 を両方インストールしている。

    どのnvidia-*パッケージが実際にインストールされているかにこの関数が依存しないよう、
    `nvidia` 名前空間パッケージ配下にある `*/bin` フォルダを全て走査してPATHに追加する
    (個別のサブパッケージ名をハードコードしない汎用的な実装)。
    """
    if os.name != "nt":
        return
    try:
        import nvidia
    except ImportError:
        # 未インストールならここでは何もしない(WhisperModelのロードでDLLエラーが出た場合は
        # requirements.txtのnvidia-cudnn-cu11/nvidia-cublas-cu12が入っているか確認する)。
        return
    for base in nvidia.__path__:
        for bin_dir in Path(base).glob("*/bin"):
            if bin_dir.is_dir():
                os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


def transcribe_words(
    audio_path,
    language: str = "en",
    model_size: str | None = None,
    device: str | None = None,
    compute_type: str | None = None,
    max_words_per_group: int = config.MAX_WORDS_PER_GROUP,
) -> list[lyrics_format.LyricsGroup]:
    """faster-whisperで単語レベルタイムスタンプ付き書き起こしを行い、歌詞の
    表示行(グループ)ごとに分けて返す。

    グループの区切りはWhisper自身が判断したセグメント境界をそのまま使う
    (単語間の無音間隔だけを見る自前のヒューリスティックではない)。日本語のように
    単語間に空白がなく、単語レベルタイムスタンプが文字/モーラ単位まで細かくなる
    言語では、単語間の無音間隔だけで行を判断すると実機で「1行に1〜2文字」まで
    不自然に細切れになることが確認された。Whisper自身のセグメント分割は
    (言語を問わず)本来の発話の区切りに近いという前提で、これを利用する。
    1セグメントが max_words_per_group を超える場合は、それでも強制的に分割する
    (前奏・間奏の直後などで極端に長いセグメントになるケースの安全網)。

    `audio_path` にはボーカルのみに分離済みの音声(separate_vocals.separate_stems()の
    vocals_path)を渡すことを想定している。伴奏が混ざった原音のまま渡すと、楽器の音に
    紛れて明らかな聞き間違い("in your arms"を"in your arse"と誤認識する等)が
    実機で多発したため、この関数自体は音声パスを受け取るだけの単純な形にしてある
    (どの音声を渡すかはmain()側の責務)。

    ASRの実装はこの関数の裏に隠蔽してある。将来whisperx等に差し替える場合も
    ここだけの変更で済み、lyrics_format/ass_builder/audio_mixer 側は影響を受けない。
    """
    _add_nvidia_dll_dirs_to_path()
    from faster_whisper import WhisperModel
    import torch

    model_size = model_size or config.WHISPER_MODEL_SIZE
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"
    if compute_type is None:
        compute_type = "float16" if device == "cuda" else "int8"

    print(f"faster-whisperロード中 (model={model_size}, device={device}, compute_type={compute_type}) ...")
    model = WhisperModel(model_size, device=device, compute_type=compute_type)

    segments, _info = model.transcribe(
        str(audio_path),
        language=language,
        word_timestamps=True,
        # VAD(無音/非音声判定)は歌声+伴奏を「非音声」と誤判定して歌詞区間を
        # 丸ごと読み飛ばすことが実機で確認されたため無効化している。
        vad_filter=False,
        # 長い無音/インストゥルメンタル区間で直前の文を繰り返す幻覚(hallucination)を
        # 抑えるため、前のセグメントのテキストを次のデコードの条件に使わない。
        condition_on_previous_text=False,
        # 既定値(0.6)だと曲終盤のフェードアウト等で小さくなったボーカルを
        # 「無音」と誤判定して読み飛ばすことが実機で確認されたため緩めている。
        no_speech_threshold=config.WHISPER_NO_SPEECH_THRESHOLD,
        # no_speech_thresholdを緩めた副作用による幻覚(前奏・間奏で存在しない
        # 文章をでっち上げる)を抑えるための、faster-whisper側の専用対策。
        hallucination_silence_threshold=config.WHISPER_HALLUCINATION_SILENCE_THRESHOLD_SEC,
        # 既定値(2.4)だと、繰り返しの多い正当な掛け声・フレーズが幻覚と誤判定され
        # 丸ごと破棄されることが実機で確認されたため緩めている。
        compression_ratio_threshold=config.WHISPER_COMPRESSION_RATIO_THRESHOLD,
    )

    groups: list[lyrics_format.LyricsGroup] = []
    for segment in segments:
        if not segment.words:
            continue
        if _looks_like_hallucination(segment.text):
            print(
                f"警告: 幻覚(hallucination)の可能性がある区間を除外しました "
                f"({_format_mmss(int(round(segment.start * 1000)))} - "
                f"{_format_mmss(int(round(segment.end * 1000)))}): {segment.text!r}"
            )
            continue
        seg_words: list[lyrics_format.Word] = []
        for w in segment.words:
            text = w.word.strip()
            if not text:
                continue
            seg_words.append(lyrics_format.Word(text=text, start_ms=int(round(w.start * 1000))))
        groups.extend(_split_into_groups(seg_words, max_words_per_group))
    return groups


def _looks_like_hallucination(text: str) -> bool:
    """既知のWhisper定型幻覚パターンを含むかどうかを判定する(config.py参照)。"""
    return any(phrase in text for phrase in config.WHISPER_HALLUCINATION_PHRASES)


def _split_into_groups(
    words: list[lyrics_format.Word],
    max_words_per_group: int,
) -> list[lyrics_format.LyricsGroup]:
    """words を max_words_per_group を超えないよう、なるべく均等な連続チャンクに分割する。
    (7+1のような偏った分割にならないよう、チャンク数からチャンクサイズを逆算する)"""
    if not words:
        return []
    if len(words) <= max_words_per_group:
        return [lyrics_format.LyricsGroup(words=words)]
    num_chunks = -(-len(words) // max_words_per_group)  # ceil division
    chunk_size = -(-len(words) // num_chunks)
    return [
        lyrics_format.LyricsGroup(words=words[i:i + chunk_size])
        for i in range(0, len(words), chunk_size)
    ]


def find_large_gaps(
    groups: list[lyrics_format.LyricsGroup],
    threshold_ms: int = config.GAP_WARNING_THRESHOLD_MS,
) -> list[tuple[int, int]]:
    """歌詞グループ間で threshold_ms 以上、単語が検出されていない区間を検出する。

    間奏など実際に歌声がない区間との区別はできない(ASRの検出結果だけからは
    判定不能)ため、あくまで「ASRが歌声を読み飛ばした可能性がある場所」として
    ユーザーが目視確認する際の手がかりを提供するのが目的。"""
    gaps: list[tuple[int, int]] = []
    for prev_group, group in zip(groups, groups[1:]):
        if not prev_group.words or not group.words:
            continue
        gap_start = prev_group.words[-1].start_ms
        gap_end = group.words[0].start_ms
        if gap_end - gap_start >= threshold_ms:
            gaps.append((gap_start, gap_end))
    return gaps


def _format_mmss(ms: int) -> str:
    total_seconds, millis = divmod(ms, 1000)
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes:02d}:{seconds:02d}.{millis:03d}"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="動画から音声を抽出し、AIで歌詞を書き起こして編集用ファイルを出力します"
    )
    parser.add_argument("video", help="動画ファイル")
    parser.add_argument(
        "--language", default="en",
        help="言語コード (例: en, ja。省略時は en。日本語曲を処理する場合は必ず ja を指定すること)",
    )
    parser.add_argument(
        "--model", default=None,
        help=f"faster-whisperモデルサイズ (既定: {config.WHISPER_MODEL_SIZE})",
    )
    args = parser.parse_args()

    video_path = Path(args.video)
    if not video_path.exists():
        print(f"動画ファイルが見つかりません: {video_path}")
        sys.exit(1)

    paths = config.resolve_paths(video_path)
    paths.cache_dir.mkdir(parents=True, exist_ok=True)

    print("=== 1/4: 音声を抽出 ===")
    if not paths.audio_wav.exists():
        ffmpeg_utils.extract_audio(video_path, paths.audio_wav)
    else:
        print(f"既存の音声ファイルを使用: {paths.audio_wav}")

    print("=== 2/4: ボーカルを分離 (書き起こし精度向上のため。キャッシュ済みならスキップ) ===")
    _instrumental_path, vocals_path = separate_vocals.separate_stems(paths.audio_wav, paths.cache_dir)

    print("=== 3/4: AIで書き起こし (単語レベルタイムスタンプ、分離済みボーカルを使用) ===")
    groups = transcribe_words(vocals_path, language=args.language, model_size=args.model)
    if not groups:
        print("書き起こし結果が空でした。音声に歌声が含まれているか確認してください。")
        sys.exit(1)

    gaps = find_large_gaps(groups)
    if gaps:
        print(f"警告: {len(gaps)}箇所、歌声が検出されなかった可能性のある区間があります"
              "(間奏等で実際に歌詞がないだけの場合もあります):")
        for gap_start, gap_end in gaps:
            print(f"  - {_format_mmss(gap_start)} - {_format_mmss(gap_end)}"
                  f" (約{(gap_end - gap_start) / 1000:.1f}秒)")

    print("=== 4/4: 編集用歌詞ファイルを書き出し ===")
    header_lines = [
        "karaoke-maker が自動生成した歌詞ドラフトです。",
        f"元動画: {video_path.name}",
        "各行の [MM:SS.mmm] の後ろのテキスト部分だけを、実際の歌詞に合わせて修正してください。",
        "タイムスタンプ自体は基本的に触らなくて構いません。",
        "空行は歌詞の表示行(グループ)の区切りです。行の追加・削除も可能ですが、",
        "単語を追加/削除するとタイミングが多少ずれる場合があります。",
        "修正が終わったら次のコマンドで動画を生成してください:",
        f"  python build_karaoke.py \"{video_path.name}\" \"{paths.lyrics_draft.name}\"",
    ]
    if gaps:
        header_lines.append("")
        header_lines.append(
            "警告: 以下の区間は歌声が検出できませんでした。間奏など実際に歌詞が"
        )
        header_lines.append(
            "ない区間であれば無視して構いませんが、歌詞がある場合はファイル内の該当する"
        )
        header_lines.append(
            "タイムスタンプ付近に手動で行を追加してください(このツールのボーカルダッキングは"
        )
        header_lines.append(
            "行単位に前後の余裕を持たせて計算されるため、大まかな開始行を1つ追加するだけで"
        )
        header_lines.append("十分です。追加しないと、この区間だけ原音のボーカルが残ります):")
        for gap_start, gap_end in gaps:
            header_lines.append(
                f"  - {_format_mmss(gap_start)} - {_format_mmss(gap_end)}"
                f" (約{(gap_end - gap_start) / 1000:.1f}秒)"
            )
    header = "\n".join(header_lines)
    lyrics_format.write_lyrics_file(paths.lyrics_draft, groups, header_comment=header)
    print(f"歌詞ドラフトを書き出しました: {paths.lyrics_draft}")
    print("テキストエディタで歌詞を確認・修正してから build_karaoke.py を実行してください。")


if __name__ == "__main__":
    main()
