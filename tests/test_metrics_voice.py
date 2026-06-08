from iseval.metrics import compute_voice_counts


class _VoiceAdapter:
    product = "x"

    def __init__(self, counts):
        self._counts = counts

    def flags_for_sentence(self, text):
        return []

    def voice_checks(self, texts):
        # Ignore input; return canned per-check counts for the test.
        return dict(self._counts)


def test_voice_counts_total_and_block():
    adapter = _VoiceAdapter({"monotonous_openings": 0, "hedging": 2,
                             "missing_icelandic_chars": 0, "overformal_register": 1})
    block = compute_voice_counts(adapter, ["a", "b", "c"])
    assert block["family"] == "voice"
    assert block["tier"] == "A"
    assert block["n_goldens"] == 3
    assert block["checks"]["hedging"] == 2
    assert block["total_flagged"] == 3


def test_voice_counts_clean_is_zero():
    adapter = _VoiceAdapter({"monotonous_openings": 0, "hedging": 0,
                             "missing_icelandic_chars": 0, "overformal_register": 0})
    block = compute_voice_counts(adapter, ["a"])
    assert block["total_flagged"] == 0
