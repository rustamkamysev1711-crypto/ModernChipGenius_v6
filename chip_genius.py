import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import subprocess
import threading
import json
import re
import ctypes
import webbrowser
from datetime import datetime


# =====================================================================
# РАСШИРЕННАЯ БАЗА КОНТРОЛЛЕРОВ И УТИЛИТ (FLASHFIX DATABASE v6.2)
# =====================================================================
CONTROLLER_DB = {
    # --- PHISON ---
    ("0951", "1666"): ("Phison PS2251-07 / PS2251-09 / PS2251-19", "Kingston DataTraveler (DT100 G3 / Exodia)", "Phison MPALL / Phison ST-TOOL / UPTOOL"),
    ("0951", "1643"): ("Phison PS2251-61 / PS2251-67", "Kingston DataTraveler G3", "Phison MPALL v3.72"),
    ("0951", "1624"): ("Phison PS2251-50 / PS2251-61", "Kingston DataTraveler G2", "Phison MPALL v3.29 / v3.63"),
    ("0951", "1689"): ("Phison PS2251-03 (PS2303)", "Kingston DataTraveler Ultimate 3.0", "Phison MPALL / UPTOOL v2.093"),
    ("13FE", "5500"): ("Phison PS2251-07 (PS2307)", "Phison USB 3.0 Reference", "Phison MPALL / UPTOOL"),
    ("13FE", "6300"): ("Phison PS2251-09 (PS2309)", "Phison USB 3.1 Gen1 Reference", "Phison ST-TOOL / MPALL"),
    ("13FE", "6500"): ("Phison PS2251-17 / PS2251-19", "Phison USB 3.2 Gen1 Reference", "Phison ST-TOOL v3.81+"),
    ("13FE", "5100"): ("Phison PS2251-03 (PS2303)", "Phison USB 3.0 Reference", "Phison MPALL v3.72 / UPTOOL"),
    ("13FE", "4100"): ("Phison PS2251-67", "Phison USB 2.0 Reference", "Phison MPALL v3.63"),
    ("13FE", "4200"): ("Phison PS2251-68", "Phison USB 2.0 Reference", "Phison UPTOOL v2.093"),
    ("13FE", "3E00"): ("Phison PS2251-60 / PS2251-61", "Phison USB 2.0 Reference", "Phison MPALL v3.63"),
    ("13FE", "3100"): ("Phison (Boot ROM / Test Mode)", "Phison Emergency Mode", "Замкните контакты NAND и шейте Phison MPALL / ST-TOOL"),
    ("13FE", "3600"): ("Phison (PRAM / ISP Boot Mode)", "Phison Recovery Mode", "Phison MPALL (выберите Burner + Firmware)"),

    # --- SILICON MOTION (SMI) ---
    ("090C", "1000"): ("Silicon Motion SM3257EN / SM3267 / SM3268 / SM3271 / SM3281", "SMI Reference / Transcend / A-Data / Lexar", "SMI MPTool (Dyna Mass Storage)"),
    ("090C", "3000"): ("Silicon Motion (ISP Recovery / Test Mode)", "SMI Bootloader Mode", "SMI MPTool (требуется восстановление ISP)"),
    ("090C", "3267"): ("Silicon Motion SM3267AE / SM3267AB", "SMI USB 3.0 Single-Channel", "SMI SM3267 MPTool"),
    ("090C", "3281"): ("Silicon Motion SM3281AB / SM3281BB", "SMI USB 3.1 Dual-Channel", "SMI SM3281 MPTool"),
    ("8564", "1000"): ("Silicon Motion SM3257 / SM3267 / SM3271", "Transcend JetFlash 700/790/810", "Transcend JetFlash Online Recovery / SMI MPTool"),
    ("125F", "DB8A"): ("Silicon Motion SM3267 / SM3281", "ADATA UV128 / UV150", "ADATA USB Flash Drive Online Recovery / SMI MPTool"),

    # --- ALCOR MICRO ---
    ("058F", "6387"): ("Alcor Micro AU6989SN / AU6989AN / AU6989GTC", "Alcor USB 2.0 Reference", "AlcorMP (Alcor Micro MPTool)"),
    ("058F", "1234"): ("Alcor Micro (Flash Not Detected / Test Mode)", "Alcor Boot Mode", "AlcorMP (проверьте пайку NAND или введите в Test Mode)"),
    ("058F", "9380"): ("Alcor Micro AU6980 / AU6982 / AU6984", "Alcor Legacy USB 2.0", "AlcorMP v10 / v12"),
    ("058F", "6366"): ("Alcor Micro AU6438 / AU6477", "Alcor Card Reader", "Alcor CardReader MPTool"),

    # --- FIRSTCHIP ---
    ("4857", "5050"): ("FirstChip FC1178BC / FC1179", "FirstChip OEM / No-Name USB", "FirstChip MpTools (FC1178/FC1179)"),
    ("4857", "5051"): ("FirstChip FC1179AB / FC1181", "FirstChip USB 2.0/3.0", "FirstChip MpTools v1.0.5+"),
    ("048D", "1234"): ("FirstChip FC1178 / ITE IT1176 (OEM)", "Generic USB Flash", "FirstChip MpTools / ITE MPTool"),

    # --- INNOSTOR ---
    ("1F75", "0902"): ("Innostor IS902 / IS902E", "Innostor USB 3.0 Dual-Channel", "Innostor IS902 MPTool"),
    ("1F75", "0903"): ("Innostor IS903", "Innostor High-Speed USB 3.0", "Innostor IS903 MPTool"),
    ("1F75", "0916"): ("Innostor IS916EN / IS9162", "Innostor USB 3.0 Single-Channel", "Innostor IS916 MPTool"),
    ("1F75", "0917"): ("Innostor IS917", "Innostor USB 3.0", "Innostor IS917 MPTool"),
    ("1F75", "0918"): ("Innostor IS918", "Innostor USB 3.1 Gen1", "Innostor IS918 MPTool"),

    # --- CHIPSBANK ---
    ("1E3D", "198A"): ("Chipsbank CBM2098 / CBM2099", "Chipsbank USB 2.0 Reference", "Chipsbank APTool / UMPTool"),
    ("1E3D", "2099"): ("Chipsbank CBM2099E / CBM2099S", "Chipsbank USB 2.0 Reference", "Chipsbank UMPTool v7200"),
    ("1E3D", "2199"): ("Chipsbank CBM2199 / CBM2199E", "Chipsbank USB 2.0/3.0", "Chipsbank UMPTool v7200+"),

    # --- ITE & SKYMEDI & USBEST ---
    ("048D", "1167"): ("ITE IT1167B", "Integrated Technology Express", "ITE U1167 MPTool"),
    ("048D", "1176"): ("ITE IT1176", "Integrated Technology Express", "ITE IT1176 MPTool"),
    ("1516", "1628"): ("Skymedi SK6211 / SK6215 / SK6221", "Skymedi USB Flash", "Skymedi PDT (Production Tool)"),
    ("1307", "0165"): ("USBest UT165 / ITE IT1165", "USBest / PQI / Apacer", "USBest UT165 MPTool"),

    # --- SANDISK / WD ---
    ("0781", "5567"): ("SanDisk Proprietary Controller", "SanDisk Cruzer Blade", "Аппаратный контроллер SanDisk (публичных MPTool нет)"),
    ("0781", "5581"): ("SanDisk USB 3.0 Controller", "SanDisk Ultra USB 3.0", "Аппаратный контроллер SanDisk (публичных MPTool нет)"),
    ("0781", "5583"): ("SanDisk Ultra Fit Controller", "SanDisk Ultra Fit USB 3.0/3.1", "Аппаратный контроллер SanDisk (публичных MPTool нет)"),
    ("0781", "5591"): ("SanDisk Ultra Flair Controller", "SanDisk Ultra Flair USB 3.0", "Аппаратный контроллер SanDisk (публичных MPTool нет)"),

    # --- ВНЕШНИЕ SSD-БОКСЫ, МОСТЫ NVMe/SATA И КАРДРИДЕРЫ ---
    ("04E8", "61F5"): ("Samsung UFS / eMMC Bridge (ASMedia/JMicron)", "Samsung Portable SSD T5 / T7", "Samsung Magician / Samsung Portable SSD Software"),
    ("174C", "55AA"): ("ASMedia ASM1153E / ASM1053E", "SATA to USB 3.0 Bridge", "ASMedia MPTool / Firmware Updater"),
    ("174C", "2362"): ("ASMedia ASM2362", "NVMe PCIe to USB 3.1 Gen2 Bridge", "ASMedia ASM2362 Firmware Update Tool"),
    ("174C", "2364"): ("ASMedia ASM2364", "NVMe PCIe to USB 3.2 Gen2x2 (20Gbps)", "ASMedia ASM2364 Firmware Update Tool"),
    ("152D", "0578"): ("JMicron JMS578", "SATA to USB 3.0 Bridge", "JMicron JMS578 FW Update Tool"),
    ("152D", "0583"): ("JMicron JMS583", "NVMe PCIe to USB 3.1 Gen2 Bridge", "JMicron JMS583 FW Update Tool"),
    ("0BDA", "9210"): ("Realtek RTL9210 / RTL9210B", "NVMe/SATA Dual-Protocol USB 3.1 Bridge", "Realtek UTHSB_MPtool"),
    ("0BDA", "9220"): ("Realtek RTL9220DP", "NVMe/SATA USB 3.2 Gen2x2 Bridge", "Realtek UTHSB_MPtool"),
    ("05E3", "0749"): ("Genesys Logic GL3224", "USB 3.0 SD/microSD Card Reader", "Genesys Logic FW Update Tool"),
    ("05E3", "0751"): ("Genesys Logic GL3232", "USB 3.1 Gen1 Card Reader", "Genesys Logic FW Update Tool"),
}

VENDOR_DB = {
    "0951": "Kingston Technology",
    "13FE": "Phison Electronics Corp.",
    "090C": "Silicon Motion, Inc.",
    "8564": "Transcend Information, Inc.",
    "125F": "ADATA Technology Co., Ltd.",
    "058F": "Alcor Micro Corp.",
    "4857": "FirstChip Microelectronics",
    "1F75": "Innostor Technology Corp.",
    "1E3D": "Chipsbank Microelectronics",
    "048D": "Integrated Technology Express (ITE)",
    "1516": "Skymedi Corp.",
    "1307": "USBest Technology Inc.",
    "0781": "SanDisk Corp. (Western Digital)",
    "154B": "PNY Technologies",
    "04E8": "Samsung Electronics",
    "174C": "ASMedia Technology Inc.",
    "152D": "JMicron Technology Corp.",
    "0BDA": "Realtek Semiconductor Corp.",
    "05E3": "Genesys Logic, Inc.",
    "05AC": "Apple Inc.",
    "046D": "Logitech Inc.",
    "8087": "Intel Corp.",
    "045E": "Microsoft Corp.",
}

NAND_MAKER_DB = {
    "EC": "Samsung Electronics (K9 / V-NAND)",
    "98": "Kioxia / Toshiba Memory (TC58 / TH58 / BiCS)",
    "45": "SanDisk / Western Digital (SDTN / BiCS)",
    "2C": "Micron Technology (MT29F / 3D NAND)",
    "89": "Intel Corp. (29F / 3D NAND)",
    "AD": "SK Hynix (H27 / 3D V-NAND)",
    "9B": "YMTC (Yangtze Memory / Xtacking 3D NAND)",
    "C8": "ESMT / GigaDevice",
    "01": "Spansion / Cypress",
    "92": "Etron / Powerchip",
}

NAND_KNOWN_CHIPS = {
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
}


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def format_bytes(size_bytes):
    if not size_bytes or size_bytes <= 0:
        return "0 Б (Нет носителя / 0 MB)"
    gb = size_bytes / (1024 ** 3)
    gib = size_bytes / (1000 ** 3)
    return f"{gb:.2f} ГиБ ({gib:.1f} ГБ / {size_bytes:,} байт)"


def run_ps_json(ps_script):
    full_cmd = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        + ps_script
        + " | ConvertTo-Json -Depth 3 -Compress"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", full_cmd],
        capture_output=True,

 
