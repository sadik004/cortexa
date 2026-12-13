# File: E:\Cortexa\tests\test_tab22_virtual_media_devices.py
from __future__ import annotations

import time
from pathlib import Path

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.stealth.coherent_profiles import CoherentProfileLoader
from cortexa.stealth.virtual_media_devices import VirtualMediaDeviceSynthesizer


def test_gate_a_three_media_devices_with_shared_audio_group() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_CHROME124_NVIDIA")
    d1 = VirtualMediaDeviceSynthesizer.synthesize_device_descriptors(profile, 42)
    d2 = VirtualMediaDeviceSynthesizer.synthesize_device_descriptors(profile, 42)
    assert d1 == d2
    assert [d["kind"] for d in d1] == ["audioinput", "videoinput", "audiooutput"]
    assert len(d1[1]["deviceId"]) == 64
    assert d1[0]["groupId"] == d1[2]["groupId"]


def test_gate_b_unpermissioned_labels_are_empty_strings() -> None:
    profile = CoherentProfileLoader.get_profile("MACOS_SONOMA_SAFARI17_M3")
    devs = VirtualMediaDeviceSynthesizer.synthesize_device_descriptors(profile, 99)
    assert all(d["label"] == "" for d in devs)


def test_gate_c_js_script_patches_enumeratedevices() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_CHROME124_NVIDIA")
    js = VirtualMediaDeviceSynthesizer.build_init_script(profile, 42)
    assert "enumerateDevices" in js
    assert "MediaDeviceInfo" in js


def test_gate_d_latency_budget() -> None:
    profile = CoherentProfileLoader.get_profile("WIN11_CHROME124_NVIDIA")
    t0 = time.perf_counter()
    VirtualMediaDeviceSynthesizer.synthesize_device_descriptors(profile, 42)
    assert (time.perf_counter() - t0) * 1000.0 < 2.0


def test_gate_e_ast_anti_gaming_gate() -> None:
    assert ArchitectureAndAntiGamingGate(Path("E:/Cortexa/src/cortexa")).audit_directory(check_stubs=True).passed is True

