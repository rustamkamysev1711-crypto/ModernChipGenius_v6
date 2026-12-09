import ctypes
from ctypes import wintypes
import json
import os
import re
import ssl
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
import urllib.parse
import urllib.request
import webbrowser
import wmi

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass


def get_app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


DB_FILENAME = os.path.join(get_app_dir(), "usb_ids.json")
USB_IDS_URLS = [
    "https://githubusercontent.com",
    "https://gowdy.us",
    "http://linux-usb.org",
]

DEFAULT_DATABASE = {
    "vendors": {
        "058F": "Alcor Micro Corp.",
        "090C": "Silicon Motion, Inc. (SMI)",
        "13FE": "Phison Electronics Corp.",
        "0951": "Kingston Technology",
        "0781": "SanDisk Corp.",
        "048D": "Integrated Technology Express, Inc. (ITE)",
        "152D": "JMicron Technology Corp.",
        "0BDA": "Realtek Semiconductor Corp.",
        "174C": "ASMedia Technology Inc.",
        "1F75": "Innostor Technology Corporation",
        "1E3D": "Chipsbank Microelectronics Co., Ltd",
        "8564": "Transcend Information, Inc.",
        "0930": "Toshiba Corp.",
        "04E8": "Samsung Electronics Co., Ltd",
        "1005": "Apacer Technology, Inc.",
        "18A5": "Verbatim, Ltd",
        "1221": "FirstChip (FC1178/FC1179)",
        "FFFF": "Chipsbank / FirstChip Generic",
    },
    "controllers": {
        "13FE:5500": "Phison PS2251-07 / PS2251-09 (USB 3.0)",
        "13FE:6300": "Phison PS2251-17 / PS2317 (USB 3.2)",
        "13FE:6500": "Phison PS2251-19 / PS2319 (USB 3.2)",
        "13FE:4100": "Phison PS2251-67 / PS2251-68 (USB 2.0)",
        "090C:1000": "Silicon Motion SM3257 / SM3267 / SM3281",
        "090C:3000": "Silicon Motion SM3255AA / SM3257ENLT",
        "090C:2000": "Silicon Motion SM3268 / SM3282",
        "058F:6387": "Alcor AU6989SN / AU6998SN",
        "058F:1234": "Alcor Generic (Flash Mode / MaskROM)",
        "1F75:0903": "Innostor IS903 (USB 3.0)",
        "1F75:0917": "Innostor IS917 (USB 3.0)",
        "1E3D:198A": "Chipsbank CBM2098E / CBM2099E",
        "1E3D:2099": "Chipsbank CBM2099S / CBM2199",
        "048D:1176": "ITE IT1176 / IT1181",
        "0BDA:9210": "Realtek RTL9210 / RTL9210B (USB 3.2 to NVMe/SATA)",
        "152D:0583": "JMicron JMS583 (USB 3.1 Gen2 to NVMe)",
        "174C:2362": "ASMedia ASM2362 (USB 3.1 Gen2 to NVMe)",
    },
    "nand_vendors": {
        "98": "Kioxia (Toshiba)",
        "45": "SanDisk / Western Digital",
        "2C": "Micron Technology",
        "89": "Intel",
        "AD": "SK Hynix",
        "EC": "Samsung",
        "9B": "YMTC (Yangtze Memory)",
        "C8": "ESMT / Powerchip",
        "01": "Spansion / Cypress",
    },
    "nand_chips": {
        "98:3C:98:B3": "Kioxia 128Gb BiCS3 3D TLC (64-layer)",
        "98:3E:98:B3": "Kioxia 256Gb BiCS3 3D TLC (64-layer)",
        "98:48:98:B3": "Kioxia 512Gb BiCS4 3D TLC (96-layer)",
        "98:3E:99:B3": "Kioxia 256Gb BiCS5 3D TLC (112-layer)",
        "45:3C:98:B3": "SanDisk 128Gb BiCS3 3D TLC",
        "45:3E:98:B3": "SanDisk 256Gb BiCS3 3D TLC",
        "45:48:9A:B3": "SanDisk 512Gb BiCS5 3D TLC",
        "2C:A4:64:32": "Micron 256Gb B16A 3D TLC (64-layer)",
        "2C:C4:78:32": "Micron 512Gb B27A 3D TLC (96-layer)",
        "2C:C3:78:32": "Micron 512Gb B37R 3D TLC (128-layer)",
        "2C:D3:89:32": "Micron 1Tb N28A 3D QLC (96-layer)",
        "EC:1E:98:AF": "Samsung 256Gb V-NAND v4 3D TLC (64-layer)",
        "EC:3C:98:BF": "Samsung 128Gb V-NAND v5 3D TLC (92-layer)",
        "EC:5E:98:BF": "Samsung 256Gb V-NAND v6 3D TLC (128-layer)",
        "AD:5C:28:BA": "SK Hynix 256Gb 3D V4 TLC (72-layer)",
        "AD:7E:28:BA": "SK Hynix 512Gb 3D V5 TLC (96-layer)",
        "9B:C3:48:25": "YMTC 256Gb Xtacking 1.0 3D TLC (64-layer)",
        "9B:C4:28:49": "YMTC 512Gb Xtacking 2.0 3D TLC (128-layer)",
    },
}

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = -1
IOCTL_SCSI_PASS_THROUGH_DIRECT = 0x4D014
FSCTL_LOCK_VOLUME = 0x00090018
FSCTL_DISMOUNT_VOLUME = 0x00090020
SCSI_IOCTL_DATA_IN = 1


class SCSI_PASS_THROUGH_DIRECT(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.USHORT),
        ("ScsiStatus", ctypes.c_ubyte),
        ("PathId", ctypes.c_ubyte),
        ("TargetId", ctypes.c_ubyte),
        ("Lun", ctypes.c_ubyte),
        ("CdbLength", ctypes.c_ubyte),
        ("SenseInfoLength", ctypes.c_ubyte),
        ("DataIn", ctypes.c_ubyte),
        ("DataTransferLength", wintypes.ULONG),
        ("TimeOutValue", wintypes.ULONG),
        ("DataBuffer", ctypes.c_void_p),
        ("SenseInfoOffset", wintypes.ULONG),
        ("Cdb", ctypes.c_ubyte * 16),
    ]


class SCSI_PASS_THROUGH_DIRECT_WITH_BUFFER(ctypes.Structure):
    _fields_ = [
        ("spt", SCSI_PASS_THROUGH_DIRECT),
        ("Filler", wintypes.ULONG),
        ("ucSenseBuf", ctypes.c_ubyte * 32),
    ]


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False


def decode_nand_details(fid_bytes, nand_db, chips_db):
    if not fid_bytes or len(fid_bytes) < 2 or fid_bytes[0] in (0x00, 0xFF):
        return None
    maker_hex = f"{fid_bytes[0]:02X}"
    maker = nand_db.get(maker_hex, f"Неизвестный (0x{maker_hex})")

    cell_type = "Не определен"
    if len(fid_bytes) >= 3 and fid_bytes[2] not in (0x00, 0xFF):
        b2 = fid_bytes[2]
        bits = (b2 >> 2) & 0x03
        cell_map = {0: "SLC", 1: "MLC", 2: "TLC (3D/2D)", 3: "QLC"}
        cell_type = cell_map.get(bits, "TLC/MLC")

    fid_str = " ".join(f"{b:02X}" for b in fid_bytes[:6])
    sig4 = ":".join(f"{b:02X}" for b in fid_bytes[:4])
    exact_chip = chips_db.get(sig4, "Типовой чип (см. Flash ID)")

    return {
        "fid": fid_str,
        "maker": maker,
        "cell_type": cell_type,
        "chip_model": exact_chip,
    }


def send_raw_cdb(handle, cdb_bytes, transfer_len=512, timeout=5):
    kernel32 = ctypes.windll.kernel32
    data_buffer = ctypes.create_string_buffer(transfer_len)

    sptwb = SCSI_PASS_THROUGH_DIRECT_WITH_BUFFER()
    sptwb.spt.Length = ctypes.sizeof(SCSI_PASS_THROUGH_DIRECT)
    sptwb.spt.CdbLength = len(cdb_bytes)
    sptwb.spt.SenseInfoLength = 32
    sptwb.spt.DataIn = SCSI_IOCTL_DATA_IN
    sptwb.spt.DataTransferLength = transfer_len
    sptwb.spt.TimeOutValue = timeout
    sptwb.spt.DataBuffer = ctypes.addressof(data_buffer)
    sptwb.spt.SenseInfoOffset = (
        SCSI_PASS_THROUGH_DIRECT_WITH_BUFFER.ucSenseBuf.offset
    )

    for i, b in enumerate(cdb_bytes[:16]):
        sptwb.spt.Cdb[i] = b

    bytes_returned = wintypes.DWORD(0)
    status = kernel32.DeviceIoControl(
        handle,
        IOCTL_SCSI_PASS_THROUGH_DIRECT,
        ctypes.byref(sptwb),
        ctypes.sizeof(sptwb),
        ctypes.byref(sptwb),
        ctypes.sizeof(sptwb),
        ctypes.byref(bytes_returned),
        None,
    )

    if not status or sptwb.spt.ScsiStatus != 0:
        return None
    return data_buffer.raw


def open_physical_drive(path, require_write=False):
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = wintypes.HANDLE

    modes = (GENERIC_READ | GENERIC_WRITE,) if require_write else (GENERIC_READ | GENERIC_WRITE, GENERIC_READ)
    for access in modes:
        handle = kernel32.CreateFileW(
            path,
            access,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            0,
            None,
        )
        if handle not in (INVALID_HANDLE_VALUE, 0xFFFFFFFFFFFFFFFF, 0):
            return handle
    return None


def probe_phison(handle, nand_db, chips_db):
    raw = send_raw_cdb(
        handle, [0x06, 0x05, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], 512
    )
    if not raw:
        raw = send_raw_cdb(
            handle, [0x06, 0xB1, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], 512
        )
    if not raw:
        return None

    ctrl_code = (raw[0x90] << 8) | raw[0x91] if len(raw) > 0x91 else 0
    phison_models = {
        0x2251: "Phison PS2251",
        0x2307: "Phison PS2251-07 (PS2307)",
        0x2309: "Phison PS2251-09 (PS2309)",
        0x2317: "Phison PS2251-17 (PS2317)",
        0x2319: "Phison PS2251-19 (PS2319)",
        0x2267: "Phison PS2251-67",
        0x2268: "Phison PS2251-68",
    }
    ctrl_name = phison_models.get(
        ctrl_code, f"Phison (Код: {ctrl_code:04X})" if ctrl_code else "Phison"
    )
    fw_ver = (
        f"{raw[0x94]:02X}.{raw[0x95]:02X}.{raw[0x96]:02X}"
        if len(raw) > 0x96
        else "N/A"
    )
    nand_info = decode_nand_details(raw[0:8], nand_db, chips_db)

    return {
        "protocol": "Phison Vendor-Specific (CDB 0x06)",
        "detected_controller": ctrl_name,
        "internal_fw": fw_ver,
        "nand": nand_info,
        "raw_dump": " ".join(f"{b:02X}" for b in raw[:32]),
    }


def probe_smi(handle, nand_db, chips_db):
    raw = send_raw_cdb(
        handle,
        [0xF0, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01],
        512,
    )
    if not raw:
        raw = send_raw_cdb(
            handle,
            [0xF0, 0x02, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01],
            512,
        )
    if not raw:
        return None

    ascii_dump = "".join(chr(b) if 32 <= b <= 126 else " " for b in raw)
    sm_match = re.search(r"(SM\d{4}[A-Z0-9]*)", ascii_dump)
    ctrl_name = sm_match.group(1) if sm_match else "Silicon Motion (SM32xx)"
    nand_info = decode_nand_details(raw[0:8], nand_db, chips_db)

    return {
        "protocol": "Silicon Motion Vendor-Specific (CDB 0xF0)",
        "detected_controller": ctrl_name,
