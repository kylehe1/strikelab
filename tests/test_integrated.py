from benchmarks.integrated import score, summary


def test_denominators_and_signed_pts_errors():
    video = {"pts": [2, 11, 23, 35, 44], "time_base": "1/1000"}
    rows = [score("sample", "auto", frame, status, video, 2) for frame, status in
            [(None, "miss"), (1, "uncertain"), (2, "confirmed"), (4, "confirmed")]]
    assert rows[1]["error_ms"] == -12
    assert rows[3]["error_ms"] == 21
    assert summary(rows) == dict(total=4, exact=1, within_one=2, within_two=3,
                                 early=0, late=1, misses=1, uncertain=1, mae_ms=11)
