"""Hand-computed EMA (SMA seed) and Wilder RSI."""

import numpy as np

from screener.indicators import ema, rsi_wilder, volume_median, volume_median_last


def test_ema_sma_seed_hand_values():
    # n = 3, alpha = 2 / 4 = 0.5
    # EMA[2] = mean(1, 2, 3) = 2
    # EMA[3] = 0.5 * 6 + 0.5 * 2 = 4
    # EMA[4] = 0.5 * 0 + 0.5 * 4 = 2
    series = np.array([1.0, 2.0, 3.0, 6.0, 0.0])
    got = ema(series, 3)
    assert np.isnan(got[0]) and np.isnan(got[1])
    assert got[2] == pytest_approx(2.0)
    assert got[3] == pytest_approx(4.0)
    assert got[4] == pytest_approx(2.0)


def test_rsi_wilder_hand_values():
    # closes: 10, 11, 12, 11, 13, 12
    # changes: +1, +1, -1, +2, -1
    # first 3 changes: gains 1, 1, 0 (avg 2/3); losses 0, 0, 1 (avg 1/3)
    # RSI at index 3: RS = 2, RSI = 100 - 100/3 = 200/3
    # next avg_gain = ((2/3)*2 + 2) / 3 = 10/9
    # next avg_loss = ((1/3)*2 + 0) / 3 = 2/9
    # RS = 5, RSI = 100 - 100/6 = 250/3
    # next avg_gain = ((10/9)*2 + 0) / 3 = 20/27
    # next avg_loss = ((2/9)*2 + 1) / 3 = 13/27
    # RS = 20/13, RSI = 100 - 100/(33/13) = 2000/33
    close = np.array([10.0, 11.0, 12.0, 11.0, 13.0, 12.0])
    got = rsi_wilder(close, 3)
    assert np.isnan(got[0]) and np.isnan(got[1]) and np.isnan(got[2])
    assert got[3] == pytest_approx(200.0 / 3.0)
    assert got[4] == pytest_approx(250.0 / 3.0)
    assert got[5] == pytest_approx(2000.0 / 33.0)


def test_rsi_flat_is_50_and_no_loss_is_100():
    flat = rsi_wilder(np.array([5.0, 5.0, 5.0, 5.0, 5.0]), 3)
    assert flat[3] == pytest_approx(50.0)
    rising = rsi_wilder(np.array([1.0, 2.0, 3.0, 4.0, 5.0]), 3)
    assert rising[3] == pytest_approx(100.0)


def test_volume_median_last_matches_full_series():
    volume = np.array([1.0, 3.0, 2.0, 8.0, 5.0, 1000.0])
    full = volume_median(volume, 4)
    assert volume_median_last(volume, 4) == pytest_approx(full[-1])
    # The 1000 is the current bar and must not enter the median.
    window = sorted([1.0, 3.0, 2.0, 8.0, 5.0])[-4:]
    # previous 4 before the last index: 3, 2, 8, 5
    assert full[-1] == pytest_approx(float(np.median(np.array([3.0, 2.0, 8.0, 5.0]))))
    assert 1000.0 not in (3.0, 2.0, 8.0, 5.0)
    assert window  # silence unused if the slice above is the check


def pytest_approx(value):
    import pytest

    return pytest.approx(value, abs=1e-9)
