import ctypes
from ctypes import wintypes
import json
import os
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
import urllib.request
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
USB_IDS_URL = "https://usb-ids.gowdy.us/usb.ids"
# Файл с базой контроллеров лежит в вашем репозитории.
# Запушили новую версию файла — у всех пользователей база обновилась.
REMOTE_DB_URL = (
    "https://raw.githubusercontent.com/rustamkamyshev1711-crypto/"
    "ModernChipGenius_v6/main/controllers.json"
)
UPDATE_INTERVAL_DAYS = 7

# ---------- Рекомендации утилит прошивания ----------

# Точная привязка: модель контроллера -> конкретная утилита
CHIP_TOOLS_DB = {
    "PS2251-07": "Phison MPALL v3.72.0B или MPALL_F1 7E_DD 5.03.0A (сборка по тегу контроллера)",
    "PS2251-09": "Phison ST-Tool v3.80+ / UPtool v2.093",
    "PS2251-67": "Phison MPALL v3.63.0C / UPtool v2.070",
    "PS2251-68": "Phison MPALL v3.72.0B / UPtool v2.092",
    "PS2251-70": "Phison ST-Tool v3.78+ / Phison Format & Restore v3.21",
    "PS2251-61": "Phison MPALL v3.72.0B",
    "PS2231": "Phison UPTool v2.06x / MPALL v2.x (старая серия PS2231)",
    "PS2233": "Phison UPTool v2.093",
    "PS2307": "Phison ST-Tool v3.71 / Phison MPALL v5.03.0A",
    "PS2309": "Phison ST-Tool v3.81+ / Phison Format & Restore",
    "SM3255": "SMI MPTool V2.03.58 / V2.5.27",
    "SM3257": "SMI MPTool V2.5.42 / V2.5.54 (Star_SM3257ENAA/ENLT)",
    "SM3267": "SMI MPTool V2.5.62+ / Dyna MPTool",
    "SM3268": "SMI MPTool Q0118 / S0418+",
    "SM3281": "SMI MPTool U0518 / V1227+",
}

# Запасная привязка: VID:PID -> утилита (когда чип не опознан по CDB)
PID_TOOLS_DB = {
    "13FE:3200": "Phison UPTool v2.06x / MPALL v2.x (старая серия PS2231/PS2251)",
    "13FE:5200": "Phison MPALL v3.63.0C / UPtool v2.070",
    "13FE:5500": "Phison MPALL v3.72.0B / UPtool v2.092",
    "13FE:6300": "Phison ST-Tool v3.78+ / MPALL v5.03.0A",
    "090C:1000": "SMI MPTool V2.5.x",
    "090C:3000": "SMI MPTool V2.5.42+ (Boot Mode)",
    "058F:6387": "AlcorMP 17.x / 19.x",
    "0951:1666": "Kingston DataTraveler 3.0: Phison MPALL v3.72.0B или ST-Tool",
    "0951:1600": "Kingston: MPALL / ST-Tool — смотрите тег контроллера в отчёте",
}

VID_TOOLS_DB = {
    "13FE": "Phison: MPALL / ST-Tool / UPTool — версию подбирайте по тегу контроллера",
    "0951": "Kingston: чаще Phison — MPALL / ST-Tool; иногда SMI — SM32xx MPTool",
    "090C": "SMI: MPTool (версия по чипу SM32xx)",
    "058F": "Alcor: AlcorMP 14.x/17.x/19.x или AlcorDSMP",
    "1F75": "Innostor: MPTool (903/916/917/918)",
    "1E3D": "Chipsbank: APTool / CBM209X UMPTool",
    "0BDA": "Realtek: UMPtool / RTL9210 Firmware Updater",
    "152D": "JMicron: JMS583/JMS578 FW Update Tool",
    "174C": "ASMedia: ASM2362/ASM2364 MPTool",
}

SEARCH_HINT = "Где взять: usbdev.ru (раздел «Файлы»), flashboot.ru — поиск по VID/PID или тегу контроллера"


def recommend_mptool(vid, chip_str, pid=None):
    """Возвращает (утилита, источник). Сначала чип, потом PID, потом VID."""
    chip = (chip_str or "").upper()
    if chip:
        m = re.search(r"PS(2251-[0-9A-Z]{2}|230[0-9]|22[23][13])", chip)
        if m:
            full = "PS" + m.group(1)
            if full in CHIP_TOOLS_DB:
                return CHIP_TOOLS_DB[full], SEARCH_HINT
        for k, v in CHIP_TOOLS_DB.items():
            if k in chip:
                return v, SEARCH_HINT
    if pid:
        rec = PID_TOOLS_DB.get(f"{vid}:{pid}")
        if rec:
            return rec, SEARCH_HINT
    rec = VID_TOOLS_DB.get(vid)
    if rec:
        return rec, SEARCH_HINT
    return "Утилита не определена — ищите по VID/PID", SEARCH_HINT


# ---------- База по умолчанию ----------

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
    },
    "controllers": {
        "13FE:3200": "Phison PS2231 / PS2251 (старая серия, USB 2.0)",
        "13FE:5200": "Phison PS2251-67 / PS2251-68 / PS2251-07",
        "13FE:5500": "Phison PS2251-07 / PS2251-09 (USB 3.0)",
        "13FE:6300": "Phison PS2251-17 / PS2317 (USB 3.2)",
        "13FE:3E00": "Phison PS2251-61 / PS2251-67",
        "13FE:4100": "Phison
