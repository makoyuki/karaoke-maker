"""Demucsによるボーカル分離。インストゥルメンタル(ボーカル以外)ステムと
ボーカルのみのステムを両方キャッシュディレクトリに保存し、以後は再実行しない。

ボーカルのみのステムは transcribe.py がASR(書き起こし)の入力として使う
(伴奏が混ざった原音のままだと歌詞の聞き取り精度が落ちるため)。
インストゥルメンタルは build_karaoke.py が歌詞区間のボーカルダッキングに使う。

歌詞テキストの修正だけであれば build_karaoke.py を再実行してもこの重い処理は
スキップされる(音声抽出結果が変わらない限り再分離は不要なため)。

単独実行:
    python separate_vocals.py <video_or_wav>
"""
from __future__ import annotations

import sys
from pathlib import Path

import config


def _read_sample_rate(path) -> int:
    import soundfile as sf

    info = sf.info(str(path))
    return info.samplerate


def separate_stems(
    audio_wav_path,
    cache_dir,
    model_name: str = config.DEMUCS_MODEL,
    device: str | None = None,
) -> tuple[Path, Path]:
    """`audio_wav_path` をDemucsでボーカル/インストゥルメンタルに分離し、
    `cache_dir/instrumental.wav` と `cache_dir/vocals.wav` に保存して
    (instrumental_path, vocals_path) を返す。両方既にあれば再利用する。

    Demucsの公開APIの形(demucs.pretrained.get_model / demucs.apply.apply_model /
    demucs.audio.AudioFile)を利用している。Demucsのバージョンによりシグネチャが
    変わる可能性があるため、Windows機での初回実行時に動作確認すること。
    """
    cache_dir = Path(cache_dir)
    instrumental_path = cache_dir / "instrumental.wav"
    vocals_path = cache_dir / "vocals.wav"
    if instrumental_path.exists() and vocals_path.exists():
        print(f"キャッシュ済みのステムを使用: {instrumental_path}, {vocals_path}")
        return instrumental_path, vocals_path

    import ffmpeg_utils

    ffmpeg_utils.ensure_ffmpeg_on_path()  # DemucsのAudioFileが内部でbare名の"ffmpeg"を呼ぶため

    import torch
    import soundfile as sf
    from demucs.pretrained import get_model
    from demucs.apply import apply_model
    from demucs.audio import AudioFile

    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Demucsでボーカル分離中 (device={device}, model={model_name}) ...")
    if device == "cpu":
        print("警告: GPUが検出されませんでした。CPUでのDemucs実行はかなり時間がかかります。")

    model = get_model(model_name)
    model.to(device)
    model.eval()

    wav = AudioFile(str(audio_wav_path)).read(
        streams=0, samplerate=model.samplerate, channels=model.audio_channels
    )
    wav = torch.as_tensor(wav)
    ref = wav.mean(0)
    wav = (wav - ref.mean()) / ref.std()

    with torch.no_grad():
        sources = apply_model(model, wav[None], device=device, progress=True)[0]
    sources = sources * ref.std() + ref.mean()

    source_names = model.sources
    stems = {name: sources[i] for i, name in enumerate(source_names)}
    if "vocals" not in stems:
        raise RuntimeError(f"モデル {model_name} にvocalsステムがありません: {source_names}")

    vocals = stems["vocals"]
    instrumental = sum(tensor for name, tensor in stems.items() if name != "vocals")

    original_sr = _read_sample_rate(audio_wav_path)
    out_sr = model.samplerate

    def _to_numpy(tensor):
        arr = tensor.cpu().numpy().T  # (samples, channels)
        if original_sr != model.samplerate:
            from audio_mixer import resample_linear

            arr = resample_linear(arr, model.samplerate, original_sr)
        return arr

    instrumental_np = _to_numpy(instrumental)
    vocals_np = _to_numpy(vocals)
    if original_sr != model.samplerate:
        print(f"サンプルレートを {model.samplerate}Hz -> {original_sr}Hz にリサンプル中...")
        out_sr = original_sr

    cache_dir.mkdir(parents=True, exist_ok=True)
    sf.write(str(instrumental_path), instrumental_np, out_sr, subtype="PCM_24")
    sf.write(str(vocals_path), vocals_np, out_sr, subtype="PCM_24")
    print(f"インストゥルメンタルを保存: {instrumental_path}")
    print(f"ボーカルのみの音声を保存: {vocals_path}")
    return instrumental_path, vocals_path


def main() -> None:
    if len(sys.argv) != 2:
        print("使用法: python separate_vocals.py <video_or_wav>")
        sys.exit(1)

    input_path = Path(sys.argv[1])
    if not input_path.exists():
        print(f"ファイルが見つかりません: {input_path}")
        sys.exit(1)

    if input_path.suffix.lower() == ".wav":
        audio_wav_path = input_path
        cache_dir = input_path.parent / f"{input_path.stem}.karaoke_cache"
    else:
        import ffmpeg_utils

        paths = config.resolve_paths(input_path)
        paths.cache_dir.mkdir(parents=True, exist_ok=True)
        if not paths.audio_wav.exists():
            ffmpeg_utils.extract_audio(input_path, paths.audio_wav)
        audio_wav_path = paths.audio_wav
        cache_dir = paths.cache_dir

    separate_stems(audio_wav_path, cache_dir)


if __name__ == "__main__":
    main()
