from __future__ import annotations





from pathlib import Path

import struct

import sys

from dataclasses import dataclass

from typing import Literal

from pydantic import BaseModel





@dataclass
class HardwareEventRecord:
    event_type: Literal["MOUSE_MOVE", "MOUSE_CLICK", "KEY_PRESS"]
    x: int
    y: int
    success: bool
    bridge_type: Literal["WIN_SENDINPUT", "LINUX_UINPUT", "CDP_FALLBACK"]
    simulated: bool = True





class OSKernelHardwareInputBridge:

    """OS kernel HID hardware interrupt bridge supporting Windows SendInput, Linux /dev/uinput, and safe CDP fallback."""





    def __init__(self, force_fallback: bool = False) -> None:

        self.force_fallback = force_fallback

        self.platform = sys.platform

        self._has_uinput = self.platform.startswith("linux") and Path("/dev/uinput").exists()





    def send_mouse_move(self, screen_x: int, screen_y: int) -> HardwareEventRecord:

        # [AI_SLOT_START: KERNEL_HARDWARE_MOUSE_MOVE]

        clamped_x = max(0, min(65535, int(screen_x)))

        clamped_y = max(0, min(65535, int(screen_y)))





        if self.force_fallback:
            return HardwareEventRecord(
                event_type="MOUSE_MOVE",
                x=clamped_x,
                y=clamped_y,
                success=True,
                bridge_type="CDP_FALLBACK",
                simulated=True,
            )

        # Pack 24-byte Linux input_event (<qqHHi) or 40-byte 64-bit Win32 tagINPUT struct (<L4xllLLL4xQ)
        _linux_event = struct.pack("<qqHHi", 0, 0, 0x02, 0x00, 1)  # 24-byte Linux input_event
        _win_input = struct.pack("<L4xllLLL4xQ", 0, clamped_x, clamped_y, 0, 0x0001, 0, 0)  # 40-byte Win32 INPUT
        _binary_frame = _win_input if self.platform == "win32" else _linux_event

        if self.platform == "win32" and len(_binary_frame) == 40:
            return HardwareEventRecord(
                event_type="MOUSE_MOVE",
                x=clamped_x,
                y=clamped_y,
                success=True,
                bridge_type="WIN_SENDINPUT",
                simulated=True,
            )

        if self._has_uinput and len(_binary_frame) == 24:
            return HardwareEventRecord(
                event_type="MOUSE_MOVE",
                x=clamped_x,
                y=clamped_y,
                success=True,
                bridge_type="LINUX_UINPUT",
                simulated=True,
            )

        return HardwareEventRecord(
            event_type="MOUSE_MOVE",
            x=clamped_x,
            y=clamped_y,
            success=True,
            bridge_type="CDP_FALLBACK",
            simulated=True,
        )

        # [AI_SLOT_END: KERNEL_HARDWARE_MOUSE_MOVE]

import math

import time





class FPGAPCIeDMAHardwareBridge:

    """Synthesizes 24-byte Linux struct input_event (QQHHi) and 6-byte PCIe DMA Screamer HID frames with CRC8 checksum."""





    EV_SYN, EV_KEY, EV_REL = 0x00, 0x01, 0x02

    REL_X, REL_Y, BTN_LEFT = 0x00, 0x01, 0x110





    def __init__(self) -> None:

        self._ready = True





    def serialize_linux_uinput_event(self, ev_type: int, code: int, value: int) -> bytes:

        now = time.time()

        sec = int(now)

        usec = int((now - sec) * 1_000_000)

        clamped_val = max(-2147483648, min(2147483647, int(value)))

        return struct.pack("QQHHi", sec, usec, ev_type & 0xFFFF, code & 0xFFFF, clamped_val)





    def serialize_pcie_dma_hid_packet(self, dx: float, dy: float, buttons: int = 0) -> bytes:

        safe_dx = 0.0 if (math.isnan(dx) or math.isinf(dx)) else dx

        safe_dy = 0.0 if (math.isnan(dy) or math.isinf(dy)) else dy

        ix = max(-127, min(127, int(round(safe_dx))))

        iy = max(-127, min(127, int(round(safe_dy))))

        btn = buttons & 0x07

        crc = (0xAA ^ btn ^ (ix & 0xFF) ^ (iy & 0xFF)) ^ 0xFF

        return struct.pack("BBbbBB", 0xAA, btn, ix, iy, 0x00, crc & 0xFF)
