import ctypes
from ctypes import wintypes
import json
import os
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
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


DB_FILENAME = os.path.join(get_app_dir(), "usb_ids_v6.json")
USB_IDS_URL = "http://linux-usb.org"

DEFAULT_DATABASE = {
    "vendors": {
        "058F": "Alcor Micro Corp.",
        "090C": "Silicon Motion, Inc. (SMI)",
        "13FE": "Phison Electronics Corp.",
        "0951": "Kingston Technology",
        "0781": "SanDisk Corp. (Western Digital)",
        "048D": "Integrated Technology Express, Inc. (ITE)",
        "152D": "JMicron Technology Corp.",
        "0BDA": "Realtek Semiconductor Corp.",
        "174C": "ASMedia Technology Inc.",
        "1F75": "Innostor Technology Corporation",
        "1E3D": "Chipsbank Microelectronics Co., Ltd",
        "4857": "FirstChip Microelectronics",
        "8564": "Transcend Information, Inc.",
        "125F": "ADATA Technology Co., Ltd.",
        "1516": "Skymedi Corp.",
        "1307": "USBest Technology Inc.",
        "04E8": "Samsung Electronics",
        "05E3": "Genesys Logic, Inc.",
    },
    "controllers": {
        # --- PHISON ---
        "0951:1666": "Phison PS2251-07 / PS2251-09 / PS2251-19 (Kingston DT100 G3 / Exodia) | Утилита: Phison MPALL / ST-TOOL / UPTOOL",
        "0951:1643": "Phison PS2251-61 / PS2251-67 (Kingston DataTraveler G3) | Утилита: Phison MPALL v3.72",
        "0951:1624": "Phison PS2251-50 / PS2251-61 (Kingston DataTraveler G2) | Утилита: Phison MPALL v3.29 / v3.63",
        "0951:1689": "Phison PS2251-03 / PS2303 (Kingston DT Ultimate 3.0) | Утилита: Phison MPALL / UPTOOL",
        "13FE:5500": "Phison PS2251-07 / PS2307 (USB 3.0) | Утилита: Phison MPALL / UPTOOL",
        "13FE:6300": "Phison PS2251-09 / PS2309 (USB 3.1 Gen1) | Утилита: Phison ST-TOOL / MPALL",
        "13FE:6500": "Phison PS2251-17 / PS2251-19 (USB 3.2 Gen1) | Утилита: Phison ST-TOOL v3.81+",
        "13FE:5100": "Phison PS2251-03 / PS2303 (USB 3.0) | Утилита: Phison MPALL v3.72",
        "13FE:4100": "Phison PS2251-67 (USB 2.0) | Утилита: Phison MPALL v3.63",
        "13FE:4200": "Phison PS2251-68 (USB 2.0) | Утилита: Phison UPTOOL v2.093",
        "13FE:3E00": "Phison PS2251-60 / PS2251-61 (USB 2.0) | Утилита: Phison MPALL v3.63",
        "13FE:3100": "Phison Boot ROM / Test Mode | Утилита: Phison MPALL / ST-TOOL (аварийный режим)",
        "13FE:3600": "Phison PRAM / ISP Recovery Mode | Утилита: Phison MPALL (Burner + FW)",
        # --- SILICON MOTION (SMI) ---
        "090C:1000": "Silicon Motion SM3257EN / SM3267 / SM3268 / SM3271 / SM3281 | Утилита: SMI MPTool (Dyna Mass Storage)",
        "090C:3000": "Silicon Motion SM3255AA / SM3257ENLT (ISP / Test Mode) | Утилита: SMI MPTool",
        "090C:3267": "Silicon Motion SM3267AE / SM3267AB (USB 3.0) | Утилита: SMI SM3267 MPTool",
        "090C:3281": "Silicon Motion SM3281AB / SM3281BB (USB 3.1) | Утилита: SMI SM3281 MPTool",
        "8564:1000": "Silicon Motion SM3257 / SM3267 / SM3271 (Transcend JetFlash) | Утилита: Transcend Online Recovery / SMI MPTool",
        "125F:DB8A": "Silicon Motion SM3267 / SM3281 (ADATA UV128 / UV150) | Утилита: ADATA Online Recovery / SMI MPTool",
        # --- ALCOR MICRO ---
        "058F:6387": "Alcor Micro AU6989SN / AU6989AN / AU6998SN | Утилита: AlcorMP (Alcor Micro MPTool)",
        "058F:1234": "Alcor Micro Boot / Test Mode (NAND не обнаружена) | Утилита: AlcorMP",
        "058F:9380": "Alcor Micro AU6980 / AU6982 / AU6984 | Утилита: AlcorMP v10 / v12",
        "058F:6366": "Alcor Micro AU6438 / AU6477 (Card Reader) | Утилита: Alcor CardReader MPTool",
        # --- FIRSTCHIP ---
        "4857:5050": "FirstChip FC1178BC / FC1179 | Утилита: FirstChip MpTools",
        "4857:5051": "FirstChip FC1179AB / FC1181 | Утилита: FirstChip MpTools v1.0.5+",
        "048D:1234": "FirstChip FC1178 / ITE IT1176 (OEM) | Утилита: FirstChip MpTools / ITE MPTool",
        # --- INNOSTOR ---
        "1F75:0902": "Innostor IS902 / IS902E (USB 3.0) | Утилита: Innostor IS902 MPTool",
        "1F75:0903": "Innostor IS903 (USB 3.0) | Утилита: Innostor IS903 MPTool",
        "1F75:0916": "Innostor IS916EN / IS9162 (USB 3.0) | Утилита: Innostor IS916 MPTool",
        "1F75:0917": "Innostor IS917 (USB 3.0) | Утилита: Innostor IS917 MPTool",
        "1F75:0918": "Innostor IS918 (USB 3.1) | Утилита: Innostor IS918 MPTool",
        # --- CHIPSBANK ---
        "1E3D:198A": "Chipsbank CBM2098 / CBM2099 | Утилита: Chipsbank APTool / UMPTool",
        "1E3D:2099": "Chipsbank CBM2099E / CBM2099S | Утилита: Chipsbank UMPTool v7200",
        "1E3D:2199": "Chipsbank CBM2199 / CBM2199E | Утилита: Chipsbank UMPTool v7200+",
        # --- ITE / SKYMEDI / USBEST / SANDISK ---
        "048D:1167": "ITE IT1167B | Утилита: ITE U1167 MPTool",
        "048D:1176": "ITE IT1176 | Утилита: ITE IT1176 MPTool",
        "1516:1628": "Skymedi SK6211 / SK6215 / SK6221 | Утилита: Skymedi PDT",
        "1307:0165": "USBest UT165 / ITE IT1165 | Утилита: USBest UT165 MPTool",
        "0781:5567": "SanDisk Proprietary Controller (Cruzer Blade) | Публичных MPTool нет",
        "0781:5581": "SanDisk USB 3.0 Controller (SanDisk Ultra) | Публичных MPTool нет",
        "0781:5583": "SanDisk Ultra Fit Controller | Публичных MPTool нет",
        "0781:5591": "SanDisk Ultra Flair Controller | Публичных MPTool нет",
        # --- МОСТЫ NVMe/SATA И КАРДРИДЕРЫ ---
        "04E8:61F5": "Samsung Portable SSD T5 / T7 Bridge | Утилита: Samsung Magician",
        "0BDA:9210": "Realtek RTL9210 / RTL9210B (USB 3.2 to NVMe/SATA Bridge) | Утилита: Realtek UTHSB_MPtool",
        "0BDA:9220": "Realtek RTL9220DP (USB 3.2 Gen2x2 NVMe/SATA Bridge) | Утилита: Realtek UTHSB_MPtool",
        "152D:0578": "JMicron JMS578 (USB 3.0 to SATA Bridge) | Утилита: JMicron JMS578 FW Tool",
        "152D:0583": "JMicron JMS583 (USB 3.1 Gen2 to NVMe Bridge) | Утилита: JMicron JMS583 FW Tool",
        "174C:55AA": "ASMedia ASM1153E / ASM1053E (USB 3.0 to SATA Bridge) | Утилита: ASMedia MPTool",
        "174C:2362": "ASMedia ASM2362 (USB 3.1 Gen2 to NVMe Bridge) | Утилита: ASMedia ASM2362 FW Tool",
        "174C:2364": "ASMedia ASM2364 (USB 3.2 Gen2x2 20Gbps Bridge) | Утилита: ASMedia ASM2364 FW Tool",
        "05E3:0749": "Genesys Logic GL3224 (USB 3.0 Card Reader) | Утилита: Genesys FW Tool",
        "05E3:0751": "Genesys Logic GL3232 (USB 3.1 Card Reader) | Утилита: Genesys FW Tool",
    },
    "nand_vendors": {
        "98": "Kioxia (Toshiba Memory)",
        "45": "SanDisk / Western Digital",
        "2C": "Micron Technology",
        "89": "Intel Corp.",
        "AD": "SK Hynix",
        "EC": "Samsung Electronics",
        "9B": "YMTC (Yangtze Memory)",
        "C8": "ESMT / GigaDevice",
        "01": "Spansion / Cypress",
    },
    "nand_chips": {
        "983C98B3": "Kioxia/Toshiba 64GB (512Gbit) BiCS4 3D TLC (Toggle 3.0)",
        "983E98B3": "Kioxia/Toshiba 128GB (1Tbit) BiCS4 3D TLC (Toggle 3.0)",
        "984898B3": "Kioxia/Toshiba 256GB (2Tbit) BiCS4 3D TLC",
        "983C99B3": "Kioxia/Toshiba 64GB BiCS5 3D TLC",
        "983E99B3": "Kioxia/Toshiba 128GB BiCS5 3D TLC",
        "453C98B3": "SanDisk 64GB BiCS4 3D TLC",
        "453E98B3": "SanDisk 128GB BiCS4 3D TLC",
        "EC1E983F": "Samsung 32GB (256Gbit) 3D V-NAND TLC (Toggle 2.0)",
        "EC3A983F": "Samsung 64GB (512Gbit) 3D V-NAND TLC (Toggle 3.0)",
        "EC3C983F": "Samsung 128GB (1Tbit) 3D V-NAND TLC",
        "2CA46432": "Micron 32GB (256Gbit) 3D TLC B16A / B17A (ONFI 4.0)",
        "2CC40832": "Micron 64GB (512Gbit) 3D TLC B27B (ONFI 4.0)",
        "2CD40C32": "Micron 128GB (1Tbit) 3D TLC B27B / B47R",
        "2CE40E32": "Micron 256GB (2Tbit) 3D QLC N28A / N38A",
        "AD3A18A3": "SK Hynix 64GB (512Gbit) 3D V4/V5 TLC",
        "AD5C282A": "SK Hynix 32GB (256Gbit) 3D V4 TLC",
        "9BC32825": "YMTC 64GB (512Gbit) Xtacking 2.0 3D TLC",
        "9BC42849": "YMTC 128GB (1Tbit) Xtacking 3.0 3D TLC",
    },
}

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = -1
IOCTL_SCSI_PASS_THROUGH_DIRECT = 0x4D014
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
