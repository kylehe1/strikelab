"""Shared look and plain wording for the local pages."""

from pathlib import Path

# Inlined into every page, so saved replays and frame pickers still open on their own.
STYLE = Path(__file__).with_name("style.css").read_text()
PICKER = STYLE+Path(__file__).with_name("picker.css").read_text()

PLAIN = {
    "Low localization score": "The ball was hard to recognize in this video.",
    "Competing stationary locations": "Another spot in the video also looked like a resting ball.",
    "Multiple compatible departures": "The ball seemed to start moving at more than one moment.",
    "No consistent patch translation": "Something changed at the ball's spot, but StrikeLab could "
                                       "not clearly follow the ball leaving it.",
    "No persistent departing ball found at 5 Hz": "It did not see a ball that stayed still and "
                                                  "then left its spot.",
    "Insufficient image margin around ball": "The ball is too close to the edge of the picture.",
    "No departure near selected placement": "It found a resting ball, but did not see it leave "
                                            "its spot at the expected time.",
    "No supported departure after a stable interval": "It found a resting ball, but did not see "
                                                      "it leave its spot.",
}


def plain(messages):
    """Explain the detector's messages. Unknown ones are left to the technical details."""
    return " ".join(PLAIN[m] for m in messages if m in PLAIN)
