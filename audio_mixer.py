"""歌詞区間のみボーカルを下げる(原音とインストゥルメンタルを区間ごとに
クロスフェード合成する)ための音声ミキシング処理。"""
from __future__ import annotations

from pathlib import Path

import numpy as np

import config


def merge_windows(windows_ms: list[tuple[int, int]], min_gap_ms: int) -> list[tuple[int, int]]:
    """近接する時間窓(ギャップが min_gap_ms 未満)を1つにマージする。
    クロスフェードのランプ同士が衝突しないようにするために使う。"""
    if not windows_ms:
        return []
    sorted_w = sorted(windows_ms)
    merged = [list(sorted_w[0])]
    for start, end in sorted_w[1:]:
        last = merged[-1]
        if start - last[1] < min_gap_ms:
            last[1] = max(last[1], end)
        else:
            merged.append([start, end])
    return [(w[0], w[1]) for w in merged]


def compute_gain_envelope(
    n_samples: int,
    sr: int,
    windows_ms: list[tuple[int, int]],
    crossfade_ms: int = config.CROSSFADE_MS,
    curve: str = "linear",
) -> np.ndarray:
    """instrumental_gain配列(0=原音のみ, 1=インストゥルメンタルのみ)を返す。
    区間の前後 crossfade_ms でランプイン/ランプアウトする。"""
    gain = np.zeros(n_samples, dtype=np.float32)
    if not windows_ms or n_samples <= 0:
        return gain

    merged = merge_windows(windows_ms, min_gap_ms=2 * crossfade_ms)

    for start_ms, end_ms in merged:
        start = int(round(start_ms / 1000 * sr))
        end = int(round(end_ms / 1000 * sr))
        start = max(0, min(start, n_samples))
        end = max(0, min(end, n_samples))
        if end <= start:
            continue

        fade = int(round(crossfade_ms / 1000 * sr))
        fade = max(1, min(fade, max(1, (end - start) // 2)))

        ramp_in_start = max(0, start - fade)
        ramp_out_end = min(n_samples, end + fade)

        if start > ramp_in_start:
            ramp = np.linspace(0.0, 1.0, start - ramp_in_start, dtype=np.float32)
            if curve == "equal_power":
                ramp = np.sqrt(ramp)
            gain[ramp_in_start:start] = np.maximum(gain[ramp_in_start:start], ramp)

        gain[start:end] = 1.0

        if ramp_out_end > end:
            ramp = np.linspace(1.0, 0.0, ramp_out_end - end, dtype=np.float32)
            if curve == "equal_power":
                ramp = np.sqrt(ramp)
            gain[end:ramp_out_end] = np.maximum(gain[end:ramp_out_end], ramp)

    return gain


def resample_linear(data: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    """簡易な線形補間リサンプル。Demucs出力のサンプルレートが原音と異なる場合の
    フォールバック用。音質を重視する場合はWindows側でscipy等への置き換えを検討する。"""
    if orig_sr == target_sr:
        return data
    n_in = data.shape[0]
    duration = n_in / orig_sr
    n_out = int(round(duration * target_sr))
    x_old = np.linspace(0, duration, n_in, endpoint=False)
    x_new = np.linspace(0, duration, n_out, endpoint=False)
    if data.ndim == 1:
        return np.interp(x_new, x_old, data).astype(np.float32)
    out = np.empty((n_out, data.shape[1]), dtype=np.float32)
    for ch in range(data.shape[1]):
        out[:, ch] = np.interp(x_new, x_old, data[:, ch])
    return out


def _align_lengths(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    n = min(a.shape[0], b.shape[0])
    diff = abs(a.shape[0] - b.shape[0])
    if diff > 0:
        print(f"警告: 原音とインストゥルメンタルの長さが {diff} サンプル異なります。短い方に揃えます。")
    return a[:n], b[:n]


def _ensure_same_channels(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if a.shape[1] == b.shape[1]:
        return a, b
    if a.shape[1] == 1:
        a = np.repeat(a, b.shape[1], axis=1)
    elif b.shape[1] == 1:
        b = np.repeat(b, a.shape[1], axis=1)
    else:
        raise ValueError(f"チャンネル数が一致しません: {a.shape[1]} vs {b.shape[1]}")
    return a, b


def build_mixed_audio(
    original_path,
    instrumental_path,
    windows_ms: list[tuple[int, int]],
    out_path,
    crossfade_ms: int = config.CROSSFADE_MS,
    curve: str = "linear",
) -> Path:
    """原音とインストゥルメンタルを、歌詞区間(windows_ms)だけインストゥルメンタルに
    寄せる形でクロスフェード合成し、out_path にWAVとして書き出す。"""
    import soundfile as sf  # 実音声I/Oが必要な箇所でのみ読み込む
    # (このモジュールの純粋関数はsoundfileなしでもテストできるようにするため)

    orig, sr1 = sf.read(str(original_path), dtype="float32", always_2d=True)
    inst, sr2 = sf.read(str(instrumental_path), dtype="float32", always_2d=True)

    assert sr1 == sr2, (
        f"サンプルレート不一致: 原音={sr1}Hz, インストゥルメンタル={sr2}Hz。"
        " separate_vocals.py側でのリサンプル処理を確認してください。"
    )

    orig, inst = _align_lengths(orig, inst)
    orig, inst = _ensure_same_channels(orig, inst)

    gain = compute_gain_envelope(orig.shape[0], sr1, windows_ms, crossfade_ms=crossfade_ms, curve=curve)
    gain = gain[:, None]

    mixed = orig * (1.0 - gain) + inst * gain
    np.clip(mixed, -1.0, 1.0, out=mixed)

    out_path = Path(out_path)
    sf.write(str(out_path), mixed, sr1, subtype="PCM_24")
    return out_path
