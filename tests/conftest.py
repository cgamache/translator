import pytest
import numpy as np


@pytest.fixture
def silent_audio_16k():
    """1 second of silence at 16kHz as float32."""
    return np.zeros(16000, dtype=np.float32)


@pytest.fixture
def speech_audio_16k():
    """1 second of synthetic non-silent audio at 16kHz."""
    rng = np.random.default_rng(42)
    return rng.uniform(0.05, 0.15, 16000).astype(np.float32)
