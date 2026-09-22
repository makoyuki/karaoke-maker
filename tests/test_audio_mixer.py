import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from audio_mixer import (
    compute_gain_envelope,
    merge_windows,
    resample_linear,
    _align_lengths,
    _ensure_same_channels,
)


def test_merge_windows_merges_close_windows():
    merged = merge_windows([(0, 100), (150, 200)], min_gap_ms=100)
    assert merged == [(0, 200)]


def test_merge_windows_keeps_far_windows_separate():
    merged = merge_windows([(0, 100), (500, 600)], min_gap_ms=100)
    assert merged == [(0, 100), (500, 600)]


def test_merge_windows_handles_unsorted_input():
    merged = merge_windows([(500, 600), (0, 100)], min_gap_ms=100)
    assert merged == [(0, 100), (500, 600)]


def test_compute_gain_envelope_shape_and_zero_outside_windows():
    sr = 1000  # 1サンプル=1msになるようにして検証しやすくする
    n = 3000
    gain = compute_gain_envelope(n, sr, windows_ms=[(1000, 1500)], crossfade_ms=100)
    assert gain.shape == (n,)
    assert gain[0] == 0.0
    assert gain[2999] == 0.0


def test_compute_gain_envelope_full_gain_inside_window():
    sr = 1000
    n = 3000
    gain = compute_gain_envelope(n, sr, windows_ms=[(1000, 1500)], crossfade_ms=100)
    assert gain[1250] == 1.0


def test_compute_gain_envelope_ramps_at_boundaries():
    sr = 1000
    n = 3000
    gain = compute_gain_envelope(n, sr, windows_ms=[(1000, 1500)], crossfade_ms=100)
    ramp_in = gain[900:1000]
    assert np.all(np.diff(ramp_in) >= 0)
    assert 0.0 < gain[950] < 1.0
    ramp_out = gain[1500:1600]
    assert np.all(np.diff(ramp_out) <= 0)
    assert 0.0 < gain[1550] < 1.0


def test_compute_gain_envelope_empty_windows_is_all_zero():
    gain = compute_gain_envelope(1000, 1000, windows_ms=[])
    assert np.all(gain == 0.0)


def test_resample_linear_identity_when_same_rate():
    data = np.random.rand(100, 2).astype(np.float32)
    out = resample_linear(data, 44100, 44100)
    assert np.array_equal(out, data)


def test_resample_linear_changes_length():
    data = np.zeros((44100, 1), dtype=np.float32)
    out = resample_linear(data, 44100, 22050)
    assert abs(out.shape[0] - 22050) <= 1


def test_align_lengths_trims_to_shorter():
    a = np.zeros((100, 2), dtype=np.float32)
    b = np.zeros((80, 2), dtype=np.float32)
    a2, b2 = _align_lengths(a, b)
    assert a2.shape[0] == 80
    assert b2.shape[0] == 80


def test_ensure_same_channels_expands_mono():
    a = np.zeros((100, 1), dtype=np.float32)
    b = np.zeros((100, 2), dtype=np.float32)
    a2, b2 = _ensure_same_channels(a, b)
    assert a2.shape[1] == 2
    assert b2.shape[1] == 2


def _run_all() -> None:
    import traceback

    tests = [(name, fn) for name, fn in sorted(globals().items()) if name.startswith("test_") and callable(fn)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"OK   {name}")
        except Exception:
            failed += 1
            print(f"FAIL {name}")
            traceback.print_exc()
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    _run_all()
