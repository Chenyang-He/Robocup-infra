import unittest
from unittest.mock import patch
from pathlib import Path

import robot_audio_devices as audio


class AudioIdentityTests(unittest.TestCase):
    def resolve(self, cards, stale=False):
        # Deliberately renumber cards to ensure no dependency on card1/card2.
        aliases = {"speaker_control": "/dev/snd/controlC7",
                   "speaker_playback": "/dev/snd/pcmC7D0p",
                   "mic_control": "/dev/snd/controlC9",
                   "mic_capture": "/dev/snd/pcmC9D0c"}
        def props(args, **kwargs):
            return cards[args[-1].split("=", 1)[1]]
        with patch.object(audio.glob, "glob", return_value=list(cards)), \
             patch.object(audio.subprocess, "check_output", side_effect=props), \
             patch.object(Path, "is_symlink", return_value=not stale), \
             patch.object(Path, "resolve", lambda p: Path(aliases[p.name])), \
             patch.object(Path, "is_char_device", return_value=True), \
             patch.object(audio.os, "access", return_value=True):
            return audio.resolve_audio()

    def cards(self):
        return {"/dev/snd/controlC7": "ID_VENDOR_ID=0d8c\nID_MODEL_ID=0012\n",
                "/dev/snd/controlC9": "ID_VENDOR_ID=2207\nID_MODEL_ID=0001\nID_SERIAL_SHORT=1c00142575854692090\n"}

    def test_renumbered_cards(self):
        found = self.resolve(self.cards())
        self.assertEqual(found["SPEAKER_PLAYBACK"], "/dev/snd/pcmC7D0p")
        self.assertEqual(found["MIC_CAPTURE"], "/dev/snd/pcmC9D0c")

    def test_ambiguous_speaker_rejected(self):
        cards = self.cards()
        cards["/dev/snd/controlC8"] = cards["/dev/snd/controlC7"]
        with self.assertRaisesRegex(RuntimeError, "SPEAKER.*found 2"):
            self.resolve(cards)

    def test_wrong_mic_serial_rejected(self):
        cards = self.cards()
        cards["/dev/snd/controlC9"] = cards["/dev/snd/controlC9"].replace("1c00142575854692090", "bc00144082118722410")
        with self.assertRaisesRegex(RuntimeError, "MIC.*found 0"):
            self.resolve(cards)

    def test_missing_alias_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "stable audio alias"):
            self.resolve(self.cards(), stale=True)
