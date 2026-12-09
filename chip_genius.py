import ctypes
from ctypes import wintypes
import json
import os
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk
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
REMOTE_DB_URL = (
    "https://raw.githubusercontent.com/rustamkamyshev1711-crypto/"
    "ModernChipGenius_v6/main/controllers.json"
)
UPDATE_INTERVAL_DAYS = 7

# ---------- Рекомендации утилит прошивания ----------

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
    "AU6989SN": "AlcorMP: 140806.MD_6989SNL → 15.09.15 → 16.11.01.MD → 17.10.30.MD → AlcorU2MP 20.09.16.MD",
    "SC908SN": "AlcorMP: 140806.MD_6989SNL → 15.09.15 → 16.11.01.MD → 17.10.30.MD → AlcorU2MP 20.09.16.MD",
}

PID_TOOLS_DB = {
    "13FE:3200": "Phison UPTool v2.06x / MPALL v2.x (старая серия PS2231/PS2251)",
    "13FE:5200": "Phison MPALL v3.63.0C / UPtool v2.070",
    "13FE:5500": "Phison MPALL v3.72.0B / UPtool v2.092",
    "13FE:6300": "Phison ST-Tool v3.78+ / MPALL v5.03.0A",
    "090C:1000": "SMI MPTool V2.5.x",
    "090C:3000": "SMI MPTool V2.5.42+ (Boot Mode)",
    "058F:6387": "AlcorMP 17.x / 19.x",
    "058F:1234": "Alcor AU6989SN: пробуйте по порядку AlcorMP(140806.MD)_6989SNL, "
                 "затем AlcorMP 15.09.15 → 16.11.01.MD → 17.10.30.MD → AlcorU2MP 20.09.16.MD",
    "0951:1666": "Kingston DataTraveler 3.0: Phison MPALL v3.72.0B или ST-Tool",
    "0951:1600": "Kingston: MPALL / ST-Tool — смотрите тег контроллера в отчёте",
}

VID_TOOLS_DB = {
    "13FE": "Phison: MPALL / ST-Tool / UPTool — версию подбирайте по тегу контроллера",
    "0951": "Kingston: чаще Phison — MPALL / ST-Tool; иногда SMI — SM32xx MPTool",
    "090C": "SMI: MPTool (версия по чипу SM32xx)",
    "058F": "Alcor: версии подбирают по чип-коду — для 6989SN начинайте с AlcorMP(140806.MD)_6989SNL",
    "1F75": "Innostor: MPTool (903/916/917/918)",
    "1E3D": "Chipsbank: APTool / CBM209X UMPTool",
    "0BDA":
