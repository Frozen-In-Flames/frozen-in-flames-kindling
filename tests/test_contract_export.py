"""Tests for the fif-smf-1 contract bundle export path.

Covers contract proposal D2 (no melodic part on drum channel index 9 in
the bundle export, drums keep index 9), the contract sidecar manifest
fields (contract section 3), and the ears_report field degrading to
null when fif-ears cannot run. The default MIDI writer is asserted
unchanged: D2 applies to the contract export path only.
"""

import json
import os

import numpy as np

from kindling.mix import export_all
from kindling.scene import midi as midi_io
from kindling.scene.model import make_scene

NOTE = {"pitch": 60, "start_beats": 0.0, "duration_beats": 1.0,
        "velocity": 0.8}


def _contract_scene(n_melodic=12):
    scene = make_scene()
    scene["timeline"]["tempo"] = [{"bar": 1, "bpm": 120.0},
                                  {"bar": 3, "bpm": 100.0}]
    scene["timeline"]["meter"] = [{"bar": 1, "sig": "4/4"}]
    parts = []
    for i in range(n_melodic):
        parts.append({"id": f"melodic_{i}", "role": "keys",
                      "notes": [dict(NOTE, pitch=60 + (i % 12))]})
    parts.append({"id": "kit", "role": "drums",
                  "notes": [dict(NOTE, pitch=36)]})
    scene["parts"] = parts
    scene["lyrics"] = {"lines": [{"text": "hello", "start_s": 0.0}]}
    return scene


def _audio(rate=8000):
    t = np.arange(rate) / rate
    mix = np.stack([np.sin(2 * np.pi * 220 * t) * 0.3] * 2)
    stems = {"keys": mix.copy(), "bass": mix.copy()}
    return mix, stems


def _export(tmp_path):
    scene = _contract_scene()
    mix, stems = _audio()
    out = str(tmp_path / "bundle")
    manifest = export_all(mix, stems, scene, out, rate=8000,
                          bit_depth=16, target_rate=8000,
                          provenance={"tool": "kindling-test"})
    return scene, out, manifest


def test_contract_bundle_channels_skip_drum_channel(tmp_path):
    _, out, manifest = _export(tmp_path)
    parsed = midi_io.read_midi_file(manifest["midi"])
    # Contract shape: format 1, PPQ 480, dedicated conductor named Tempo.
    assert parsed["format"] == 1
    assert parsed["ticks_per_quarter"] == 480
    conductor = parsed["tracks"][0]
    assert conductor["name"] == "Tempo"
    # Full tempo map in the conductor: bar 1 at tick 0, bar 3 at tick
    # 3840 (2 bars of 4/4 at 480 PPQ).
    assert conductor["tempo_changes"] == [(0, 120.0), (3840, 100.0)]
    assert conductor["sig_changes"] == [(0, (4, 4))]
    # Every track is named.
    assert all(t["name"] for t in parsed["tracks"])
    channels = {}
    for track in parsed["tracks"][1:]:
        chans = {n["channel"] for n in track["notes"]}
        assert len(chans) == 1
        channels[track["name"]] = chans.pop()
    # D2: no melodic part on channel 9, drums on channel 9.
    for i in range(12):
        assert channels[f"melodic_{i}"] != 9, f"melodic_{i} on drum channel"
    assert channels["kit"] == 9
    # 12 melodic parts get 12 distinct melodic channels.
    melodic = [channels[f"melodic_{i}"] for i in range(12)]
    assert len(set(melodic)) == 12


def test_contract_sidecar_manifest_fields(tmp_path):
    scene, out, manifest = _export(tmp_path)
    with open(manifest["sidecar"]) as f:
        sidecar = json.load(f)
    # Existing scene payload stays alongside the manifest fields.
    assert sidecar["scene"]["id"] == scene["id"]
    assert sidecar["render_settings"]["sample_rate"] == 8000
    # fif-smf-1 manifest fields.
    assert sidecar["contract"] == "fif-smf-1"
    assert sidecar["midi"] == "score.mid"
    assert sidecar["tempo_bpm"] == 120.0
    assert sidecar["tempo_map"] == [{"tick": 0, "bpm": 120.0},
                                    {"tick": 3840, "bpm": 100.0}]
    assert sidecar["meter"] == "4/4"
    assert sorted(sidecar["stems"]) == ["stems/stem-bass.wav",
                                        "stems/stem-keys.wav"]
    for rel in sidecar["stems"]:
        assert os.path.exists(os.path.join(out, rel))
    assert sidecar["lyrics"] == "lyrics.lrc"
    assert sidecar["provenance"] == {"tool": "kindling-test"}


def test_contract_sidecar_ears_report_field_either_way(tmp_path):
    _, out, manifest = _export(tmp_path)
    with open(manifest["sidecar"]) as f:
        sidecar = json.load(f)
    assert "ears_report" in sidecar
    if sidecar["ears_report"] is None:
        # Degraded: a reason is recorded in the export manifest.
        assert manifest["ears_report"] is None
        assert manifest["ears_note"]
    else:
        assert sidecar["ears_report"] == os.path.join("ears", "report.json")
        assert os.path.exists(os.path.join(out, sidecar["ears_report"]))
        assert manifest["ears_note"] is None


def test_default_writer_unchanged_by_d2(tmp_path):
    # The default writer keeps index % 16 assignment: the melodic part
    # at index 9 still lands on channel 9 outside the contract path.
    scene = _contract_scene(n_melodic=11)
    path = str(tmp_path / "default.mid")
    midi_io.scene_to_midi(scene, path)
    parsed = midi_io.read_midi_file(path)
    # The default writer names only its first track, so tracks are
    # matched by position: track 9 is the tenth melodic part.
    tenth = parsed["tracks"][9]
    assert tenth["notes"], "expected notes on the tenth melodic track"
    assert {n["channel"] for n in tenth["notes"]} == {9}
