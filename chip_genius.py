import ctypes
from ctypes import wintypes
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk
import urllib.request
import base64
import hashlib
import wmi

try:
    import pythoncom
except Exception:
    pythoncom = None

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass


def disk_gb_label(disk):
    """Человеческая подпись объёма: контроллер не всегда сообщает Size
    (носитель не предъявлен — как у флешки с слетевшей прошивкой)."""
    try:
        gb = float((disk or {}).get("gb") or 0)
    except Exception:
        gb = 0.0
    if gb <= 0:
        return "объём не сообщён"
    return f"{gb:.2f} GB"


def get_app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


DB_FILENAME = os.path.join(get_app_dir(), "usb_ids.json")
LOG_FILENAME = os.path.join(get_app_dir(), "chipgenius_log.txt")
USB_IDS_URL = "https://usb-ids.gowdy.us/usb.ids"
REMOTE_DB_URL = (
    "https://raw.githubusercontent.com/rustamkamyshev1711-crypto/"
    "ModernChipGenius_v6/main/controllers.json"
)
UPDATE_INTERVAL_DAYS = 7
HANDOFF_UPLOAD_URL = "https://0x0.st"
BESTFREE_REPAIR_URL = "https://www.bestfree.ru/article/device/flash-repair.php"
REMOTE_PATCH_URL = (
    "https://raw.githubusercontent.com/rustamkamyshev1711-crypto/"
    "ModernChipGenius_v6/main/patch.json"
)
APP_VERSION = "8.45"
MARKING_IMAGE_URL = "https://www.bestfree.ru/article/device/FlashRepair_11_small.png"
MARKING_IMAGE_PATH = os.path.join(get_app_dir(), "markings", "flash_repair.png")
PATCH_FORMAT = 1


def log_file(msg):
    try:
        with open(LOG_FILENAME, "a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + msg + "\n")
    except Exception:
        pass


# ---------- Рекомендации утилит прошивания ----------

CHIP_TOOLS_DB = {
    "PS2251-01": "Phison MPALL v3.72.0B",
    "PS2251-02": "Phison MPALL v3.72.0B",
    "PS2251-03": "Phison MPALL v3.63.0C",
    "PS2251-05": "Phison MPALL v3.72.0B / UPtool v2.092",
    "PS2251-06": "Phison MPALL v3.63.0C",
    "PS2251-07": "Phison MPALL v3.72.0B или MPALL_F1 7E_DD 5.03.0A (сборка по тегу контроллера)",
    "PS2251-09": "Phison ST-Tool v3.80+ / UPtool v2.093",
    "PS2251-11": "Phison MPALL v5.03.0A (12-bit ECC)",
    "PS2251-13": "Phison MPALL v5.03.0A",
    "PS2251-17": "Phison ST-Tool v3.80+ (серия PS2317, USB 3.2)",
    "PS2251-33": "Phison MPALL v3.72.0B",
    "PS2251-37": "Phison MPALL (Rel)-9000-3.63.0C — сначала Update, затем Start; "
                 "при ошибке проверьте Flash ID в Setting",
    "PS2251-61": "Phison MPALL v3.72.0B",
    "PS2251-67": "Phison MPALL v3.63.0C / UPtool v2.070",
    "PS2251-68": "Phison MPALL v3.72.0B / UPtool v2.092",
    "PS2251-70": "Phison ST-Tool v3.78+ / Phison Format & Restore v3.21",
    "PS2231": "Phison UPTool v2.06x / MPALL v2.x (старая серия PS2231)",
    "PS2233": "Phison UPTool v2.093",
    "PS2303": "Phison MPALL v5.03.0A",
    "PS2307": "Phison ST-Tool v3.71 / Phison MPALL v5.03.0A",
    "PS2309": "Phison ST-Tool v3.81+ / Phison Format & Restore",
    "PS2317": "Phison ST-Tool v3.80+ (USB 3.2)",
    "SM3252": "SMI MPTool V2.5.27",
    "SM3255": "SMI MPTool V2.03.58 / V2.5.27",
    "SM3257": "SMI MPTool V2.5.42 / V2.5.54 (Star_SM3257ENAA/ENLT)",
    "SM3259": "SMI MPTool V2.5.42+",
    "SM3261": "SMI MPTool V2.5.54+",
    "SM3267": "SMI MPTool V2.5.62+ / Dyna MPTool",
    "SM3268": "SMI MPTool Q0118 / S0418+",
    "SM3271": "SMI MPTool V2.5.62+ / UMPTool",
    "SM3280": "SMI MPTool V2.5.62+",
    "SM3281": "SMI MPTool: Star_SM3281series_W1116 (MP 23.10.12.21, FW W1116V3) — "
              "подтверждено; альтернатива U0518 / V1227+",
    "SM3305": "SMI MPTool V2.5.62+",
    "AU6989SN": "AlcorMP_AU698x_11.12.26.00 → ALCOR_MP_v14.11.18.00 → ALCOR_MP_v14.08.12.00 → ALCOR_MP_v14.01.24.00 (рабочая)",
    "AU6989SNL": "AlcorMP_AU698x_11.12.26.00 (стартовая для серии 6989; далее v14.11.18.00 → v14.08.12.00 → v14.01.24.00)",
    "AU6998SN": "AlcorMP (серия 6989/6998, версия по чип-коду)",
    "AU6999SN": "AlcorU2MP 20.09.16.MD и новее",
    "AU9330": "AlcorMP (картридеры Alcor)",
    "SC908SN": "AlcorMP_AU698x_11.12.26.00 → ALCOR_MP_v14.11.18.00 → ALCOR_MP_v14.08.12.00 → ALCOR_MP_v14.01.24.00 (рабочая)",
    "CBM2090": "APTool / CBM209X UMPTool (серия 2090)",
    "CBM2091": "APTool / CBM209X UMPTool (серия 2090)",
    "CBM2092": "APTool / CBM209X UMPTool",
    "CBM2093": "APTool / CBM209X UMPTool",
    "CBM2098": "CBM2098 UMPTool / MPTool",
    "CBM2099": "CBM2099 UMPTool / APTool",
    "CBM2198": "CBM2198A UMPTool / MPTool",
    "CBM2199": "CBM2199A UMPTool / MPTool",
    "IS902": "Innostor MPTool v1.5x (USB 2.0)",
    "IS903": "Innostor MPTool v1.4.x / v1.5.x (USB 3.0)",
    "IS916": "Innostor MPTool (серия 916)",
    "IS917": "Innostor MPTool (серия 917)",
    "IS918": "Innostor MPTool (серия 918)",
    "IS919": "Innostor MPTool (серия 919)",
    "UT161": "USBest UT161 ProdTool",
    "UT165": "USBest UT165 MPTool v1.65.x",
    "UT166": "USBest UT166 ProdTool",
    "SK6211": "Skymedi SK6211 MPTool",
    "SK6281": "Skymedi SK6281 MPTool",
    "MAS0902": "Maxio MPTool (USB-MP)",
    "MAS1102": "Maxio MPTool (USB-MP)",
    "FC1178": "FirstChip U3 MpTool v3.31+ (настройте Flash ID и режим, затем Format)",
    "FC1179": "FirstChip U3 MpTool v3.31.24+ (сборка по тегу конфигурации вида FC3379)",
    "FC3379": "FirstChip U3 MpTool (готовая конфигурация)",
    "RTL9210": "Realtek MPTool / RTL9210B Firmware Updater (бридж NVMe/SATA)",
    "RTS5116": "Realtek MPTool (картридеры/флеш)",
    "JMS539": "JMicron FW Update Tool",
    "JMS566": "JMicron FW Update Tool",
    "JMS578": "JMicron JMS578 FW Update Tool",
    "JMS583": "JMicron JMS583 FW Update Tool",
    "ASM1051": "ASMedia MPTool / FW Update (бридж SATA)",
    "ASM1053": "ASMedia MPTool / FW Update (бридж SATA)",
    "ASM1153": "ASMedia MPTool (USB 3.0 to SATA)",
    "ASM2335": "ASMedia MPTool",
    "ASM2351": "ASMedia MPTool (USB to NVMe)",
    "ASM2362": "ASMedia MPTool (USB 3.1 Gen2 to NVMe)",
    "ASM2364": "ASMedia MPTool (USB 3.2 to NVMe)",
    "CH370": "WCH CH3xx: перепрошивание не требуется (готовый контроллер)",
    "PL2507": "Prolific PL25xx MPTool (картридеры/бриджи)",
}

PID_TOOLS_DB = {
    "13FE:3200": "Phison MPALL (Rel)-9000-3.63.0C (PS2251-37 подтверждено MPALL)",
    "13FE:3E00": "Phison MPALL v3.72.0B (PS2251-61/67)",
    "13FE:4100": "Phison MPALL v3.72.0B (PS2251-67/68)",
    "13FE:5200": "Phison MPALL v3.63.0C / UPtool v2.070",
    "13FE:5500": "Phison MPALL v3.72.0B / UPtool v2.092",
    "13FE:6300": "Phison ST-Tool v3.78+ / MPALL v5.03.0A",
    "13FE:1D00": "Phison MPALL (контроллер в MP-режиме)",
    "090C:1000": "SMI MPTool V2.5.x",
    "090C:2000": "SMI MPTool V2.5.x (PID 2000 generic; точную сборку выбирайте по тегу SM32xx после «Реанимации»)",
    "090C:3000": "SMI MPTool V2.5.42+ (Boot Mode)",
    "058F:6387": "AlcorMP 17.x / 19.x",
    "058F:6335": "AlcorMP (AU6989/AU6998)",
    "058F:6362": "Alcor Boot Mode: AlcorMP / вход Pad-Hole",
    "058F:6391": "AlcorMP 17.x+ (AU6999)",
    "058F:1234": "Alcor AU6989SN: сборки из вашего набора (папка «64 Gb OltrоMax»): "
                 "AlcorMP_AU698x_11.12.26.00 → v14.11.18.00 → v14.08.12.00 → v14.01.24.00 (рабочая). "
                 "Чип-код из отчёта (E512, E419...) должен числиться в Setting сборки — "
                 "иначе сборка не примет флешку на Start",
    "0951:1666": "Kingston DataTraveler 3.0: Phison MPALL v3.72.0B или ST-Tool",
    "0951:1600": "Kingston: MPALL / ST-Tool — смотрите тег контроллера в отчёте",
    "0781:5567": "SanDisk Cruzer Blade (SMI SM3257ENLT): SMI MPTool",
    "0781:5581": "SanDisk Ultra/Extreme (Phison): MPALL / ST-Tool",
    "8564:1000": "Transcend JetFlash: внутри Phison/SMI — смотрите тег чипа",
    "05DC:A800": "Lexar: чаще Phison — MPALL по тегу контроллера",
    "346D:5678": "FirstChip U3 MpTool v3.31+ (FC1178/FC1179): настройте Flash ID и режим, "
                 "затем Format — тег конфигурации вида FC3379 указывает на готовую сборку",
    "0C76:0000": "MP-утилита JMTek / пробуйте SMI MPTool — у сборных с JMTek внутри часто SMI",
    "1A86:0100": "Утилита не требуется (CH37x — готовый контроллер, перепрошивается WCH-утилитой)",
    "067B:2301": "Prolific: PL25xx MPTool (картридеры)",
    "1908:0225": "Сборная флешка: смотрите маркировку чипов кнопкой «Маркировка чипов»",
    "03EB:0000": "Atmel: USB-MSC микроконтроллер — перепрошиванию MP-утилитой не подлежит",
    "1221:0000": "Сборная флешка: по маркировке чипов определяйте контроллер",
    "C0F4:02E0": "Составное устройство — MP-утилита флешек не нужна; ищите отдельный том накопителя в списке",
}

VID_TOOLS_DB = {
    "13FE": "Phison: MPALL / ST-Tool / UPTool — версию подбирайте по тегу контроллера",
    "0951": "Kingston: чаще Phison — MPALL / ST-Tool; иногда SMI — SM32xx MPTool",
    "090C": "SMI: MPTool (версия по чипу SM32xx)",
    "058F": "Alcor: версии по чип-коду — для 6989SN начинайте с AlcorMP_AU698x_11.12.26.00 (из вашего набора)",
    "1F75": "Innostor: MPTool (903/916/917/918)",
    "1E3D": "Chipsbank: APTool / CBM209X UMPTool",
    "1287": "Chipsbank (второй VID): APTool / CBM209X UMPTool",
    "0BDA": "Realtek: UMPtool / RTL9210 Firmware Updater",
    "152D": "JMicron: JMS583/JMS578 FW Update Tool",
    "174C": "ASMedia: ASM2362/ASM2364 MPTool",
    "1307": "USBest/OTi: UT165 MPTool / UT166 ProdTool",
    "0D49": "Skymedi: SK6211/SK6281 MPTool",
    "05DC": "Lexar: чаще Phison/SMI — по тегу чипа",
    "8564": "Transcend: Phison/SMI/Chipsbank — по тегу чипа",
    "0DD8": "Netac: фирменные утилиты Netac / Maxio MPTool",
    "3538": "Sony: Phison/SMI — по тегу чипа",
    "1005": "Apacer: Phison/SMI — по тегу чипа",
    "0781": "SanDisk: SMI/Phison — по тегу чипа",
    "0930": "Toshiba TransMemory: чаще SMI/Phison",
    "2109": "VIA Labs: VL71x FW Update Tool (хабы и бриджи)",
    "0BC2": "Seagate: бридж ASMedia/JMicron — обновление прошивки бокса",
    "1058": "Western Digital: готовый диск — перепрошиванию утилитами не подлежит",
    "346D": "FirstChip/Yisheng: U3 MpTool (FC1178/FC1179, YS-серия) — сборка по тегу конфигурации",
    "0C76": "JMTek/K&E: сборные флешки — внутри часто SMI или Alcor, смотрите маркировку",
    "1A86": "QinHeng (WCH): CH37x — готовый контроллер, перепрошиванию не подлежит",
    "067B": "Prolific: PL25xx MPTool (картридеры/бриджи)",
    "1221": "Kingmore: сборные флешки — по маркировке чипов",
    "03EB": "Atmel: USB-MSC микроконтроллеры",
    "0FCE": "Sony Ericsson/Sony OEM",
    "1908": "Gemalto/кардридеры сборные",
    "1622": "Weme: кардридеры/сборные флешки",
    "0D7D": "Apex One: сборные флешки",
    "0BF8": "OKI: сборные устройства",
    "066F": "SIGMATEL: сборные MP3/флеш",
}

SEARCH_HINT = ("Где взять: usbdev.ru (раздел «Файлы»), flashboot.ru — поиск по VID/PID "
               "или тегу контроллера, bestfree.ru — база VID:PID с карточками утилит: "
               + BESTFREE_REPAIR_URL)


def recommend_mptool(vid, chip_str, pid=None):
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


# ---------- Ссылки на страницы прошивок ----------

FIRMWARE_LINKS_DB = {
    "Phison": [
        ("usbdev.ru — файлы Phison", "https://www.usbdev.ru/files/phison/"),
        ("flashboot.ru — файлы Phison", "https://flashboot.ru/files/phison/"),
    ],
    "Alcor Micro": [
        ("usbdev.ru — AlcorMP (все сборки)", "https://www.usbdev.ru/files/alcor/alcormp/"),
        ("usbdev.ru — AlcorMP (в т.ч. 6989SNL)", "https://www.usbdev.ru/files/alcor/alcormpmd/"),
        ("usbdev.ru — все утилиты Alcor", "https://www.usbdev.ru/files/alcor/"),
    ],
    "Silicon Motion (SMI)": [("usbdev.ru — файлы SMI", "https://www.usbdev.ru/files/smi/")],
    "Chipsbank": [("usbdev.ru — файлы Chipsbank", "https://www.usbdev.ru/files/chipsbank/")],
    "Innostor": [("usbdev.ru — файлы Innostor", "https://www.usbdev.ru/files/innostor/")],
    "FirstChip / Yisheng": [
        ("usbdev.ru — поиск по FirstChip", "https://www.usbdev.ru/?s=firstchip"),
        ("usbdev.ru — поиск по FC1178", "https://www.usbdev.ru/?s=FC1178"),
    ],
    "USBest/OTi (UT165)": [("usbdev.ru — поиск по UT165", "https://www.usbdev.ru/?s=UT165")],
    "Skymedi": [("usbdev.ru — поиск по Skymedi", "https://www.usbdev.ru/?s=skymedi")],
    "Kingston": [("usbdev.ru — поиск по Kingston", "https://www.usbdev.ru/?s=kingston")],
    "SanDisk": [("usbdev.ru — поиск по SanDisk", "https://www.usbdev.ru/?s=sandisk")],
    "Transcend": [("usbdev.ru — поиск по Transcend", "https://www.usbdev.ru/?s=transcend")],
    "Lexar": [("usbdev.ru — поиск по Lexar", "https://www.usbdev.ru/?s=lexar")],
    "Netac": [("usbdev.ru — поиск по Netac", "https://www.usbdev.ru/?s=netac")],
    "JMTek": [("usbdev.ru — поиск по JMTek", "https://www.usbdev.ru/?s=jmtek")],
    "QinHeng (WCH)": [("WCH — официальные драйверы и утилиты", "https://www.wch-ic.com/")],
    "Prolific": [("usbdev.ru — поиск по Prolific", "https://www.usbdev.ru/?s=prolific")],
}
FIRMWARE_LINKS_FALLBACK = [
    ("usbdev.ru — поиск по VID/PID", "https://www.usbdev.ru/"),
    ("flashboot.ru — база флешек и утилит", "https://flashboot.ru/"),
    ("bestfree.ru — база VID:PID с карточками утилит", BESTFREE_REPAIR_URL),
]


def get_firmware_links(family):
    links = list(FIRMWARE_LINKS_DB.get(family, []))
    if not links:
        links = list(FIRMWARE_LINKS_FALLBACK)
    return links


# ---------- Проверка VID ----------

VID_FAMILIES = {
    "13FE": "Phison", "058F": "Alcor Micro", "090C": "Silicon Motion (SMI)",
    "1F75": "Innostor", "1E3D": "Chipsbank", "1287": "Chipsbank (второй VID)",
    "0BDA": "Realtek", "152D": "JMicron", "174C": "ASMedia", "0951": "Kingston",
    "0781": "SanDisk", "048D": "ITE", "1307": "USBest/OTi (UT165)",
    "0D49": "Skymedi", "05DC": "Lexar", "8564": "Transcend",
    "0DD8": "Netac", "3538": "Sony", "1005": "Apacer",
    "2109": "VIA Labs (хабы/бриджи)", "0BC2": "Seagate (бридж)",
    "1058": "Western Digital", "0930": "Toshiba",
    "346D": "FirstChip / Yisheng (FC1178/FC1179, YS-серия)",
    "0C76": "JMTek / K&E (дешёвые сборные флешки)",
    "1A86": "QinHeng (WCH) — CH37x/CH34x",
    "03EB": "Atmel (USB-MSC микроконтроллеры)",
    "0FCE": "Sony Ericsson / Sony (OEM)",
    "1221": "Kingmore (сборные флешки)",
    "1908": "Gemalto / сборные кардридеры",
    "1D6B": "USB-IF (стандартный хаб — не флешка)",
    "A0BC": "Extreme Speed (сборные флешки)",
    "067B": "Prolific (PL25xx картридеры/бриджи)",
    "066F": "SIGMATEL (сборные MP3/флеш)",
    "1A79": "Basilisk / сборные устройства",
    "1622": "Weme (сборные кардридеры)",
    "0BF8": "OKI (сборные устройства)",
    "0D7D": "Apex One (сборные флешки)",
    "2870": "Паразитный VID сборных флешек (часто рисуют)",
    "0001": "Формально неверный VID — почти всегда подделка",
}
GENERIC_STRINGS = ("GENERIC", "MASS STORAGE", "USB FLASH", "FLASH DISK", "USB DISK")


def assess_vid(vid, pid, name, controllers_db):
    if vid in ("0000", "FFFF"):
        return ("VID нулевой: прошивка слетела (Boot-режим) или контроллер не отдал дескрипторы. "
                "Запускайте родную MP-утилиту"), "Boot-режим"
    if vid == "0001":
        return ("VID 0001 формально не выдавался USB-IF ни одному производителю. "
                "Практически всегда это подделка или сборная флешка с нарисованным VID. "
                "Опознавайте по маркировке чипов (кнопка «Маркировка чипов»)."), None
    if vid == "1D6B":
        return ("VID 1D6B — стандартный Linux-хаб: это не флешка, а хаб или эмулятор. "
                "Проверьте, что опрашиваете накопитель."), None
    if vid == "2870":
        return ("VID 2870 — паразитный: часто рисуют на дешёвых сборных флешках. "
                "Полагаться на него нельзя — смотрите маркировку чипов."), None
    fam = VID_FAMILIES.get(vid)
    known_pair = f"{vid}:{pid}" in controllers_db
    name_up = (name or "").upper()
    generic = any(s in name_up for s in GENERIC_STRINGS)
    if fam and known_pair:
        return (f"VID {vid} относится к {fam}; пара VID:PID есть в базе USB-IDS — "
                f"идентификация чистая"), fam
    if fam and not known_pair:
        verdict = (f"VID {vid} принадлежит {fam}, но пара VID:PID в базе не зарегистрирована. "
                   f"Типично для сборных флешек с перерисованным PID или фирменной прошивкой OEM.")
        if generic:
            verdict += " Строки дескриптора — generic («Generic USB Flash Disk»), что усиливает подозрение на сборку."
        return verdict, fam
    if not fam and known_pair:
        return ("Пара VID:PID есть в базе USB-IDS, но VID не относится к производителям контроллеров — "
                "вероятно, обычный накопитель (карта памяти, HDD-бокс)."), None
    return (f"VID {vid} не найден в таблицах производителей контроллеров. "
            f"У сборных китайских флешек VID нередко рисуют чужой — доверять ему нельзя, "
            f"опознавайте по маркировке чипов (кнопка «Маркировка чипов»)."), None


# ---------- Инструкция по маркировке чипов ----------

MARKING_GUIDE = {
    "Phison": {
        "controller": "Чёрный прямоугольный чип рядом с разъёмом. Ищите маркировку вида "
                      "PS2251-07, PS2251-67, PS2251-09, PS2251-37, PS2307 (самая длинная строка, "
                      "начинается с PS). Kingston ставит SC-кодировку: SCxxxx.",
        "nand": "Крупный чип с маркировкой TH58TExx (Kioxia), K9Axxx (Samsung), H27Uxxx (Hynix), "
                "29Fxxx (Intel/Spectek), FGBxxx (YMTC), H25QFT (XMC/YMTC).",
        "action": "Введите парт-номер кнопкой «Запомнить устройство». Утилита — MPALL или ST-Tool; "
                  "конкретная сборка подбирается по тегу контроллера.",
    },
    "Alcor Micro": {
        "controller": "Маркировка вида AU6989SN, AU6998SN, SC908SN, AU6999. Рядом или после неё — "
                      "чип-код (E512, E419, 6987): он определяет нужную сборку AlcorMP.",
        "nand": "Intel/Spectek 29F..., Hynix H27U..., Kioxia TH58..., Micron MT29F...",
        "action": "Утилита — AlcorMP; версия по чип-коду (см. рекомендацию в отчёте). "
                  "Если F/W показывает FF00 — контроллер в Boot Mode: нужна прошивка с замыканием "
                  "ножек NAND (ISP) или вход через Pad-Hole утилитой.",
    },
    "Silicon Motion (SMI)": {
        "controller": "Маркировка вида SM3257ENLT, SM3267AB, SM3281AB (начинается с SM32/SM32xx).",
        "nand": "Hynix H27U..., Samsung K9..., Kioxia TH58..., Micron MT29F...",
        "action": "Утилита — SMI MPTool; версия по точной маркировке (ENLT/ENAA и т.п.).",
    },
    "FirstChip / Yisheng": {
        "controller": "Маркировка FC1178, FC1179, YS9083 (начинается с FC11 или YS90). Утилита — "
                      "U3 MpTool: подключите флешку, порт покажет тег конфигурации вида FC3379 — "
                      "по нему подбирается прошивка.",
        "nand": "Часто XMC/YMTC: H25QFT..., H25QEZ...; также H27U..., TH58..., MT29F...",
        "action": "Утилита — FirstChip U3 MpTool v3.31+: в Setting укажите Flash ID памяти и режим, "
                  "затем Format. Если не принимает — ищите сборку по тегу конфигурации.",
    },
    "Chipsbank": {
        "controller": "Маркировка вида CBM2099, CBM209X, CTxxxx (начинается с CBM или CT).",
        "nand": "Так же: H27U..., TH58..., MT29F...",
        "action": "Утилита — APTool / CBM209X UMPTool (версия по маркировке).",
    },
    "Innostor": {
        "controller": "Маркировка вида IS916, IS918, IS903 (начинается с IS).",
        "nand": "H27U..., TH58..., MT29F...",
        "action": "Утилита — Innostor MPTool для вашей серии (903/916/917/918).",
    },
    "USBest/OTi (UT165)": {
        "controller": "Маркировка UT161/UT165/UT166 (мелкий чип, часто под наклейкой).",
        "nand": "H27U..., TH58..., K9..., MT29F...",
        "action": "Утилита — USBest UT165 MPTool / UT166 ProdTool (версия по маркировке).",
    },
    "Skymedi": {
        "controller": "Маркировка SK6211, SK6281 (начинается с SK62/SK63).",
        "nand": "H27U..., TH58..., K9..., MT29F...",
        "action": "Утилита — Skymedi MPTool соответствующего семейства.",
    },
    "Netac": {
        "controller": "У фирменных Netac часто свой контроллер (маркировка NT...) или Maxio MAS0902/MAS1102.",
        "nand": "H27U..., TH58..., MT29F..., YMTC FGB...",
        "action": "Утилита — Netac MPTool или Maxio MPTool (по маркировке контроллера).",
    },
    "JMTek": {
        "controller": "Маркировка вида JMT-xxx или мелкий чип без явной маркировки. "
                      "Внутри часто стоит SMI или Alcor — ищите SM32/AU/SC коды.",
        "nand": "H27U..., TH58..., MT29F...",
        "action": "Если нашли SM32xx — утилита SMI MPTool; AU69xx — AlcorMP. "
                  "Иначе пробуйте универсальный сбор MP-утилиты по VID:PID на flashboot.ru.",
    },
    "QinHeng (WCH)": {
        "controller": "Маркировка CH370/CH372/CH375 — готовый USB-MSC контроллер с встроенной прошивкой.",
        "nand": "Часто SPI NOR (W25Qxx) рядом — это только конфигурация, не память данных.",
        "action": "Перепрошиванию MP-утилитами флешек не подлежит: CH37x не умеет работать "
                  "с NAND напрямую.",
    },
    "Prolific": {
        "controller": "Маркировка PL2507, PL2515, PL2571 (кардридеры и бриджи).",
        "nand": "Память в кардридере — карта SD/microSD, не чип.",
        "action": "Утилита — Prolific PL25xx MPTool (если это бридж). Для флешек Prolific не используется.",
    },
    "Неизвестно": {
        "controller": "Сфотографируйте плату и самую крупную маркировку на чипах — по ней опознают "
                      "на usbdev.ru (раздел «Определение контроллера»).",
        "nand": "То же: крупный чип с самой длинной маркировкой — это память.",
        "action": "Внесите данные кнопкой «Запомнить устройство» — они сохранятся в отчёте.",
    },
}

# ---------- Базы контроллеров и Flash ID ----------

CHIP_INFO_DB = {
    "058F:1234": {
        "controller_vendor": "Alcor Micro",
        "controller_part": "SC908SN/AU6989SN [E512]",
        "fw": "FF00",
        "flash_id": "8984643C",
        "flash_line": "8984643C - Intel PF29F64B08NCFM - 4CE/Single Channel "
                      "[MLC] -> Total Capacity = 64GB (AlcorMP: Cap 65536.0M)",
    },
    "058F:6387": {"controller_vendor": "Alcor Micro",
                  "controller_part": "AU6989SN / AU6998SN (сборные флешки)", "fw": "Alcor"},
    "058F:6335": {"controller_vendor": "Alcor Micro",
                  "controller_part": "AU6989 / AU6998 (перезаливка VID)", "fw": "Alcor"},
    "058F:6362": {"controller_vendor": "Alcor Micro",
                  "controller_part": "AU6989 [Boot Mode] — контроллер ждёт прошивку", "fw": "Boot"},
    "058F:6391": {"controller_vendor": "Alcor Micro",
                  "controller_part": "AU6999 (новая серия)", "fw": "Alcor"},
    "13FE:3200": {
        "controller_vendor": "Phison Electronics",
        "controller_part": "PS2251-37 [PMAP] (IC: 2251-37 подтверждено MPALL)",
        "fw": "PMAP",
        "flash_id": "D7943E84",
        "flash_line": "D7 94 3E 84 - INTEL [MLC] - Flash Die Size 4096 "
                      "-> Total Capacity = 7.45GB (подтверждено MPALL)",
    },
    "13FE:1D00": {"controller_vendor": "Phison Electronics",
                  "controller_part": "Phison [MP Mode] — контроллер в режиме прошивания", "fw": "MP"},
    "13FE:3E00": {"controller_vendor": "Phison Electronics",
                  "controller_part": "PS2251-61 / PS2251-67 [PMAP]", "fw": "PMAP"},
    "13FE:4100": {"controller_vendor": "Phison Electronics",
                  "controller_part": "PS2251-67 / PS2251-68 [PMAP]", "fw": "PMAP"},
    "13FE:5200": {"controller_vendor": "Phison Electronics",
                  "controller_part": "PS2251-67 / PS2251-68 / PS2251-07 [PMAP]", "fw": "PMAP"},
    "13FE:5500": {"controller_vendor": "Phison Electronics",
                  "controller_part": "PS2251-07 / PS2251-09 [PMAP] (USB 3.0)", "fw": "PMAP"},
    "13FE:6300": {"controller_vendor": "Phison Electronics",
                  "controller_part": "PS2251-17 / PS2317 [PMAP] (USB 3.2)", "fw": "PMAP"},
    "090C:1000": {"controller_vendor": "Silicon Motion (SMI)",
                  "controller_part": "SM3257 / SM3267 / SM3281 [SMI]", "fw": "SMI"},
    "090C:2000": {"controller_vendor": "Silicon Motion (SMI)",
                  "controller_part": "SM3281 (подтверждено MPTool: FW W1116V3; на этом VID:PID "
                                     "встречаются и другие SM32xx — точный чип по Flash ID "
                                     "из «Полного опроса»)", "fw": "W1116V3"},
    "090C:3000": {"controller_vendor": "Silicon Motion (SMI)",
                  "controller_part": "SM3255AA / SM3257ENLT [ISP/Boot Mode]", "fw": "Boot"},
    "346D:5678": {
        "controller_vendor": "FirstChip / Yisheng",
        "controller_part": "FC1178/FC1179 (U3-серия) — тег чипа памяти см. в U3 MpTool",
        "fw": "FC",
        "flash_id": "AD5E2822",
        "flash_line": "AD5E2822 - XMC (YMTC) H25QFT8A1A - CE-1/Single Channel "
                      "[2W, 1.8V] -> Total Capacity = 64GB",
    },
    "0000:0002": {
        "controller_vendor": "(сбой дескриптора)",
        "controller_part": "Контроллер в аварийном/Boot-режиме — VID:PID не читаются. "
                           "Запустите родную MP-утилиту (она видит контроллер напрямую) "
                           "или проверьте маркировку чипов",
        "fw": "Boot",
    },
    "C0F4:02E0": {
        "controller_vendor": "Composite device (не флешка)",
        "controller_part": "Составное USB-устройство: несколько интерфейсов в одном корпусе "
                           "(например, картридер + хаб). Flash ID у него нет — для перепрошивания "
                           "не используется. Проверьте маркировку чипов, если внутри реально флешка",
        "fw": "Composite",
    },
    "0951:1600": {"controller_vendor": "Kingston (OEM)",
                  "controller_part": "Phison PS2251 (сер. DataTraveler) — точный тег см. в MPALL", "fw": "PMAP"},
    "0951:1666": {"controller_vendor": "Kingston (OEM)",
                  "controller_part": "Phison PS2251 (DataTraveler 3.0)", "fw": "PMAP"},
    "0781:5567": {"controller_vendor": "SanDisk (OEM)",
                  "controller_part": "SMI SM3257ENLT (Cruzer Blade)", "fw": "SMI"},
    "0781:5581": {"controller_vendor": "SanDisk (OEM)",
                  "controller_part": "Phison PS2251 (Ultra/Extreme)", "fw": "PMAP"},
    "8564:1000": {"controller_vendor": "Transcend (OEM)",
                  "controller_part": "Phison/SMI (JetFlash) — точный тег по вендорной команде", "fw": "OEM"},
    "05DC:A800": {"controller_vendor": "Lexar (OEM)",
                  "controller_part": "Phison PS2251 (чаще) — тег по MPALL", "fw": "PMAP"},
    "3538:0901": {"controller_vendor": "Sony (OEM)",
                  "controller_part": "Phison/SMI (MicroVault)", "fw": "OEM"},
    "1307:1169": {"controller_vendor": "USBest/OTi",
                  "controller_part": "UT165 (старые дешёвые флешки)", "fw": "UT165"},
    "0D49:8211": {"controller_vendor": "Skymedi",
                  "controller_part": "SK6211 / SK6281 (сборные флешки)", "fw": "SKY"},
    "1E3D:2091": {"controller_vendor": "Chipsbank", "controller_part": "CBM2090/CBM2091", "fw": "CBM"},
    "1287:0201": {"controller_vendor": "Chipsbank (второй VID)",
                  "controller_part": "CBM2099/CBM2198/CBM2199", "fw": "CBM"},
    "1F75:0621": {"controller_vendor": "Innostor", "controller_part": "IS902/IS903", "fw": "IS"},
    "1F75:0917": {"controller_vendor": "Innostor",
                  "controller_part": "IS917 (USB 3.0, часто в коробках-переходниках)", "fw": "IS"},
    "0DD8:0522": {"controller_vendor": "Netac (OEM)",
                  "controller_part": "Netac NT / Maxio MAS0902/MAS1102", "fw": "NT"},
    "0BDA:9210": {"controller_vendor": "Realtek",
                  "controller_part": "RTL9210 / RTL9210B (USB 3.2 to NVMe/SATA)", "fw": "RTK"},
    "152D:0583": {"controller_vendor": "JMicron", "controller_part": "JMS583 (USB 3.1 Gen2 to NVMe)", "fw": "JMS"},
    "152D:0578": {"controller_vendor": "JMicron", "controller_part": "JMS578 (USB 3.1 to SATA)", "fw": "JMS"},
    "174C:2362": {"controller_vendor": "ASMedia", "controller_part": "ASM2362 (USB 3.1 Gen2 to NVMe)", "fw": "ASM"},
    "174C:55AA": {"controller_vendor": "ASMedia", "controller_part": "ASM2351 / ASM2335 (бриджи)", "fw": "ASM"},
    "2109:0711": {"controller_vendor": "VIA Labs", "controller_part": "VL711 / VL715 (USB-бридж)", "fw": "VL"},
    "0C76:0000": {"controller_vendor": "JMTek",
                  "controller_part": "JMTek USBflash (сборные флешки, внутри часто SMI или Alcor)", "fw": "JMT"},
    "1A86:0100": {"controller_vendor": "QinHeng (WCH)",
                  "controller_part": "CH37x USB-MSC (готовый контроллер)", "fw": "CH37"},
    "1622:2100": {"controller_vendor": "Weme", "controller_part": "Картридер/сборная флешка", "fw": "WEM"},
    "A0BC:0000": {"controller_vendor": "Extreme Speed (сборные)",
                  "controller_part": "Сборная флешка, контроллер не определён", "fw": "—"},
}

FLASH_ID_DB = {
    "8984643C": {
        "maker": "Intel", "part": "PF29F32B08MCMFS / PF29F64B08NCFM1/2/3",
        "cell": "MLC",
        "layout": "Single Channel (AlcorMP: ID 89,89,64,3C,A5,00)",
        "capacity": "48GB при 3 CE / 64GB при 4 CE (подтверждено AlcorMP)",
        "die_gb": 16,
        "ce_count": 4,
    },
    "AD5E2822": {
        "maker": "XMC (YMTC)", "part": "H25QFT8A1A", "cell": "TLC",
        "layout": "CE-1/Single Channel [2W, 1.8V]", "capacity": "64GB", "die_gb": 64, "ce_count": 1,
    },
    "D7943E84": {
        "maker": "Intel", "part": "", "cell": "MLC",
        "layout": "Single Channel, die 4096 Мбит (виден в MPALL как D7 94 3E 84)",
        "capacity": "7.45GB (подтверждено MPALL на PS2251-37)", "die_gbit": 4096, "ce_count": 1,
    },
    "2CD31C32": {
        "maker": "Micron", "part": "MT29F4T088BCAG-ESA (1CE, DDR, 1w4p/Bin0)",
        "cell": "TLC (3D)",
        "layout": "1CE/Single Channel [DDR]",
        "capacity": "128GB (131040 MB, подтверждено SMI MPTool Star_SM3281series_W1116, "
                    "MP 23.10.12.21, FW W1116V3)",
        "die_gb": 128,
        "ce_count": 1,
    },
}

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
        "1287": "Chipsbank Microelectronics (второй VID)",
        "1307": "Integrated Circuit Solution / USBest (UT165)",
        "0D49": "Skymedi Corporation",
        "05DC": "Lexar Media",
        "8564": "Transcend Information, Inc.",
        "0DD8": "Netac Technology Co., Ltd",
        "3538": "Sony Corporation",
        "1005": "Apacer Technology Inc.",
        "2109": "VIA Labs, Inc.",
        "0BC2": "Seagate Technology LLC",
        "1058": "Western Digital Technologies",
        "0930": "Toshiba Corporation",
        "346D": "FirstChip / Yisheng (сборные флешки)",
        "0C76": "JMTek, LLC.",
        "1A86": "QinHeng Electronics (WCH)",
        "03EB": "Atmel Corporation",
        "0FCE": "Sony Ericsson Mobile Communications",
        "1221": "Kingmore (сборные флешки)",
        "1908": "Gemalto / сборные кардридеры",
        "1D6B": "Linux Foundation (стандартные хабы)",
        "A0BC": "Extreme Speed (сборные флешки)",
        "067B": "Prolific Technology, Inc.",
        "066F": "Sigmatel Inc.",
        "1622": "Weme (кардридеры)",
        "0BF8": "OKI Electric Industry",
        "0D7D": "Apex One",
    },
    "controllers": {
        "13FE:3200": "Phison PS2251-37 (подтверждено MPALL: IC 2251-37)",
        "13FE:1D00": "Phison (MP-режим контроллера)",
        "13FE:3E00": "Phison PS2251-61 / PS2251-67",
        "13FE:4100": "Phison PS2251-67 / PS2251-68",
        "13FE:5200": "Phison PS2251-67 / PS2251-68 / PS2251-07",
        "13FE:5500": "Phison PS2251-07 / PS2251-09 (USB 3.0)",
        "13FE:6300": "Phison PS2251-17 / PS2317 (USB 3.2)",
        "0951:1600": "Kingston DataTraveler (контроллер смотрите в низкоуровневом отчёте)",
        "0951:1666": "Kingston DataTraveler 3.0 (часто Phison PS2251)",
        "090C:1000": "Silicon Motion SM3257 / SM3267 / SM3281",
        "090C:2000": "Silicon Motion SM325x/SM32xx (generic PID, точный чип по вендорной команде)",
        "090C:3000": "Silicon Motion SM3255AA / SM3257ENLT (ISP/Boot Mode)",
        "058F:6387": "Alcor AU6989SN / AU6998SN",
        "058F:6335": "Alcor AU6989 / AU6998 (перезаливка)",
        "058F:6362": "Alcor Boot Mode (AU6989)",
        "058F:6391": "Alcor AU6999",
        "058F:1234": "Alcor SC908SN / AU6989SN (Generic USB Flash Disk, сборные флешки)",
        "346D:5678": "FirstChip FC1178/FC1179 и YS-серия (VendorC ProductCode, сборные флешки)",
        "0000:0002": "Сбой запроса дескриптора: прошивка слетела, контроллер в Boot-режиме",
        "C0F4:02E0": "Составное USB-устройство (несколько интерфейсов) — не флешка",
        "1307:1169": "USBest UT165 (старые дешёвые флешки)",
        "0D49:8211": "Skymedi SK6211 / SK6281 (сборные флешки)",
        "0781:5567": "SanDisk Cruzer Blade (SMI SM3257ENLT)",
        "0781:5581": "SanDisk Ultra (Phison PS2251)",
        "8564:1000": "Transcend JetFlash (внутри Phison/SMI/Chipsbank)",
        "0DD8:0522": "Netac (фирменный контроллер или Maxio)",
        "0BDA:9210": "Realtek RTL9210 / RTL9210B (USB 3.2 to NVMe/SATA Bridge)",
        "152D:0583": "JMicron JMS583 (USB 3.1 Gen2 to NVMe Bridge)",
        "174C:2362": "ASMedia ASM2362 (USB 3.1 Gen2 to NVMe Bridge)",
        "174C:55AA": "ASMedia ASM2351 / ASM2335 (бриджи)",
        "2109:0711": "VIA Labs VL711 / VL715 (USB-бридж)",
        "0C76:0000": "JMTek USBflash (сборные флешки, внутри часто SMI/Alcor)",
        "1A86:0100": "QinHeng CH37x (готовый USB-MSC контроллер)",
        "1622:2100": "Weme картридер/сборная флешка",
        "A0BC:0000": "Extreme Speed (сборная флешка, контроллер не определён)",
    },
    "nand_vendors": {
        "98": "Kioxia (Toshiba)",
        "AD": "SK Hynix / XMC (YMTC, совместимые ID H25Q...)",
        "EC": "Samsung",
        "45": "SanDisk / Western Digital",
        "2C": "Micron Technology",
        "89": "Intel",
        "C2": "Macronix",
        "01": "AMD / Spansion",
        "EF": "Winbond / Sanyo (SPI NOR)",
        "92": "Fujitsu",
        "04": "Fujitsu",
        "86": "ST Microelectronics",
        "07": "Renesas (Hitachi)",
        "20": "ST Microelectronics (нов. прошивки)",
        "9B": "YMTC (Yangtze Memory)",
        "57": "XMC (Wuhan Xinxin)",
        "E5": "GigaDevice",
        "A1": "Nanya Technology",
        "B3": "Doosan / Winbond (совм.)",
        "F0": "Winbond",
        "CE": "Fusion Specialties",
        "EA": "Elite Semiconductor (ESMT)",
        "3D": "Nexcom / OEM-перепрошивки",
        "19": "Spectek (дочерн. Micron)",
        "8F": "Toshiba (стар. маркировка TC58)",
        "F1": "Toshiba/Spectek (перезаливка)",
        "DA": "Winbond Electronics",
        "CA": "ESMT / GigaDevice (SPI)",
        "BF": "SST (SPI, картридеры)",
        "1F": "Atmel / Adesto (SPI, мелкая электроника)",
    },
    "vendor_cdb": {},
    "firmware_links": {},
    "learned": {},
    "history": {},
    "updated_at": 0,
}
# ---------- Расшифровка и вычисление Flash ID ----------

ONFI_DENSITY_LO = {
    0x0: None, 0x1: 1, 0x2: 2, 0x3: 4, 0x4: 8, 0x5: 16,
    0x6: 32, 0x7: 64, 0x8: 128, 0x9: 256, 0xA: 512,
    0xB: 1024, 0xC: 2048, 0xD: 4096,
}
ONFI_DENSITY_HI = {
    0x0: None, 0x1: 128, 0x2: 256, 0x3: 512, 0x4: 1024,
    0x5: 2048, 0x6: 4096, 0x7: 8192,
}
CELL_PLANES = {0: 1, 1: 2, 2: 2, 3: 4}


def compute_capacity_str(die_gbit, ce_count, planes=1):
    if not die_gbit or not ce_count:
        return None
    total_gbit = die_gbit * ce_count * max(1, planes)
    gb = total_gbit / 8.0
    return f"{gb:.0f}GB (расчёт: {die_gbit} Гбит × {ce_count} CE × {max(1, planes)} план.)"


def decode_flash_id(fid_bytes, nand_db):
    if not fid_bytes or all(b == 0x00 or b == 0xFF for b in fid_bytes[:4]):
        return None
    maker_hex = f"{fid_bytes[0]:02X}"
    if maker_hex == "E5":
        return None  # E5 — префикс чип-кода Alcor, а не байт производителя NAND
    if all(fid_bytes[i] == 0x00 for i in range(1, min(4, len(fid_bytes)))):
        return None  # мусор: нулевые байты устройства — не Flash ID (напр. 20000000)
    if maker_hex not in nand_db:
        return None
    maker_name = nand_db[maker_hex]
    fid_hex = " ".join(f"{b:02X}" for b in fid_bytes[:6])
    fid_key = "".join(f"{b:02X}" for b in fid_bytes[:4])

    known = FLASH_ID_DB.get(fid_key)
    if known:
        part = known.get("part", "")
        part_str = f" - {part}" if part else ""
        line = (f"{fid_key} - {known['maker']}{part_str} - {known['layout']} "
                f"[{known['cell']}] -> Total Capacity = {known['capacity']}")
        calc = None
        if known.get("die_gbit"):
            calc = compute_capacity_str(known["die_gbit"], known.get("ce_count", 1))
        elif known.get("die_gb"):
            calc = (f"{known['die_gb'] * known.get('ce_count', 1)}GB "
                    f"(расчёт: кристалл × {known.get('ce_count', 1)} CE)")
        if calc:
            line += f" | {calc}"
        return {"from_db": True, "fid_hex": fid_hex, "maker": known["maker"],
                "cell_type": known["cell"], "density": known["capacity"],
                "fl_line": line}

    cell_byte = fid_bytes[2] if len(fid_bytes) > 2 else 0
    cell_bits = (cell_byte >> 2) & 0x03
    cell_str = {0: "SLC", 1: "MLC", 2: "TLC", 3: "QLC/3D"}.get(cell_bits, "NAND")
    planes = CELL_PLANES.get(cell_bits, 1)
    page_kb = ((cell_byte >> 4) & 0x0F) * 2 or 2
    blocks_per_unit = 1 << ((fid_bytes[3] >> 4) & 0x0F) if len(fid_bytes) > 3 else 0
    dens_gbit = ONFI_DENSITY_LO.get(fid_bytes[3] & 0x0F) if len(fid_bytes) > 3 else None
    if dens_gbit is None and len(fid_bytes) > 4:
        dens_gbit = ONFI_DENSITY_HI.get((fid_bytes[4] >> 4) & 0x0F)
    geo = f"стр. {page_kb} КБ"
    if blocks_per_unit:
        geo += f", блоков/кристалл {blocks_per_unit}"
    calc_str = compute_capacity_str(dens_gbit, 1, planes) if dens_gbit else None
    if calc_str:
        geo += f" -> {calc_str}"
    fl = f"{fid_key} - {maker_name} [{cell_str}] ({geo})"
    return {"from_db": False, "fid_hex": fid_hex, "maker": maker_name,
            "cell_type": cell_str,
            "density": f"{dens_gbit} Гбит/кристалл" if dens_gbit else "не определён",
            "fl_line": fl}


def decode_onfi_page(raw):
    """Разбирает ONFI-страницу параметров (256 байт): производитель,
    модель, геометрия, ёмкость. Возвращает (line, info) или None."""
    if not raw or len(raw) < 96 or raw[:4] != b"ONFI":
        return None
    mfr = raw[32:44].decode("ascii", errors="replace").strip()
    model = raw[44:64].decode("ascii", errors="replace").strip()
    jedec = raw[64]
    bytes_per_page = int.from_bytes(raw[80:84], "little")
    pages_per_block = int.from_bytes(raw[84:88], "little")
    blocks_per_lun = int.from_bytes(raw[88:92], "little")
    luns_per_ce = raw[92] or 1
    ce_count = raw[93] or 1
    bits = (raw[95] >> 1) & 0x07
    cell = {0: "SLC", 1: "MLC", 2: "TLC", 3: "QLC"}.get(bits, "NAND")
    total = bytes_per_page * pages_per_block * blocks_per_lun * luns_per_ce * ce_count
    gb = total / (1024**3)
    line = (f"ONFI: {mfr or '—'} {model or ''} [JEDEC 0x{jedec:02X}] [{cell}] "
            f"стр. {bytes_per_page} Б, блок {pages_per_block} стр., "
            f"блоков/LUN {blocks_per_lun}, CE {ce_count} "
            f"-> Total Capacity = {gb:.1f}GB")
    info = {"maker": mfr or f"JEDEC 0x{jedec:02X}", "cell": cell,
            "capacity": f"{gb:.1f}GB", "fid_hex": f"ONFI-{jedec:02X}"}
    return line, info


def detect_alcor_chipcode(raw):
    """Ответ Alcor на вендорную команду — это таблица чип-кода контроллера,
    а не Flash ID памяти: маркер E5 xx — код (E512, E419...). Маркер бывает
    не в нулевом байте (например, смещение 4), поэтому сканируем первые
    8 байт; перед маркером допустимы только пустые байты. Возвращает
    строку кода или None."""
    if not raw or len(raw) < 32:
        return None
    for i in range(min(8, len(raw) - 2)):
        if raw[i] == 0xE5:
            if all(b in (0x00, 0xFF) for b in raw[:i]):
                return f"{raw[i]:02X}{raw[i+1]:02X}"
            return None
    return None


def looks_like_alcor_config(raw):
    """Лесенка A1..AB с нулевыми разделителями — конфигурационная таблица
    контроллера Alcor (chip-code E512 и т. п.). Из неё Flash ID извлекать
    нельзя: совпадения (как 074000E5 со смещения 1) — случайные байты
    префикса, а не память."""
    if not raw or len(raw) < 24:
        return False
    pos = 0
    for code in range(0xA1, 0xAC):
        found = -1
        for j in range(pos, min(pos + 8, len(raw))):
            if raw[j] == code:
                found = j
                break
        if found < 0:
            return False
        pos = found + 1
    return True


def find_flash_in_dump(raw, nand_db):
    if not raw:
        return None, None
    if looks_like_alcor_config(raw):
        return None, None
    for off in range(0, min(len(raw) - 8, 256)):
        f = decode_flash_id(raw[off:off + 8], nand_db)
        if f and f.get("from_db"):
            return f, off
    for off in range(0, min(len(raw) - 8, 256)):
        f = decode_flash_id(raw[off:off + 8], nand_db)
        if f:
            return f, off
    return None, None


def flash_mismatch_note_line(flash_line, real_gb):
    """Сверка расшифрованной ёмкости из строки Flash ID с реальным объёмом."""
    if not flash_line or not real_gb or real_gb <= 0:
        return None
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*[MG]B", flash_line)
    if not m:
        return None
    try:
        val = float(m.group(1))
    except ValueError:
        return None
    dec_gb = val / 1024.0 if "MB" in flash_line[m.start():m.end()] else val
    if dec_gb <= 0:
        return None
    ratio = max(dec_gb / real_gb, real_gb / dec_gb)
    if ratio > 2.5:
        return (f"ID НЕ ПОДТВЕРЖДЁН: расшифровка даёт ~{dec_gb:.1f} GB при реальном "
                f"{real_gb:.2f} GB — вероятно, в ответе служебные данные, а не Flash ID")
    return None


def flash_extra_blocks(fid_key):
    known = FLASH_ID_DB.get(fid_key)
    if not known:
        return []
    blocks = []
    possible = known.get("possible")
    if possible:
        blocks.append("Possible Flash Part-Number:")
        for name, layout in possible:
            blocks.append(f"  {name:<30} {layout}")
    mapping = known.get("mapping")
    if mapping:
        blocks.append("Flash ID mapping table:")
        for ch0, ch1 in mapping:
            blocks.append(f"  {ch0:<18} {ch1}")
    return blocks


# ---------- Маркеры производителей в INQUIRY ----------

INQ_MARKERS = [
    (b"PMAP", "Phison"),
    (b"USBEST", "USBest"),
    (b"UT165", "USBest"),
    (b"SM325", "Silicon Motion (SMI)"),
    (b"SM326", "Silicon Motion (SMI)"),
    (b"SM328", "Silicon Motion (SMI)"),
    (b"ALCOR", "Alcor Micro"),
    (b"AU68", "Alcor Micro"),
    (b"CHIPSBNK", "Chipsbank"),
    (b"CBM2", "Chipsbank"),
    (b"IS90", "Innostor"),
    (b"IS91", "Innostor"),
    (b"YS90", "FirstChip / Yisheng"),
    (b"FC11", "FirstChip / Yisheng"),
    (b"SK62", "Skymedi"),
    (b"CH37", "QinHeng (WCH)"),
    (b"JMT", "JMTek"),
    (b"PL25", "Prolific"),
]


def detect_family_by_inquiry(inq):
    if not inq:
        return None
    blob = inq[8:96].upper()
    for marker, fam in INQ_MARKERS:
        if marker in blob:
            return fam
    return None


# ---------- Низкоуровневый доступ ----------

RAW_PATH_PREFIX = "\\\\.\\"

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = -1
FILE_BEGIN = 0
IOCTL_SCSI_PASS_THROUGH_DIRECT = 0x4D014
SCSI_IOCTL_DATA_IN = 1
SCSI_IOCTL_DATA_OUT = 0
IOCTL_DISK_GET_LENGTH_INFO = 0x0007405C
IOCTL_DISK_UPDATE_PROPERTIES = 0x00070140

CM_DRP_ADDRESS = 0x19
GUID_DEVINTERFACE_USB_HUB = "f18a0e88-c30c-11d0-8815-00a0c906bed8"
IOCTL_USB_GET_DESCRIPTOR_FROM_NODE_CONNECTION = 0x00220410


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


class GET_LENGTH_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("Length", ctypes.c_longlong),
        ("Information", wintypes.ULONG),
    ]


class GUID(ctypes.Structure):
    _fields_ = [("data1", wintypes.DWORD),
                ("data2", wintypes.WORD),
                ("data3", wintypes.WORD),
                ("data4", ctypes.c_ubyte * 8)]


class DEVPROPKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]


DIGCF_PRESENT = 0x00000002
DIGCF_DEVICEINTERFACE = 0x00000010


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD),
                ("InterfaceClassGuid", GUID),
                ("Flags", wintypes.DWORD),
                ("Reserved", ctypes.c_size_t)]


class SP_DEVICE_INTERFACE_DETAIL_DATA_W(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("cbSize", wintypes.DWORD),
                ("DevicePath", ctypes.c_wchar * 1)]


def _make_guid(s):
    h = s.replace("-", "")
    g = GUID()
    g.data1 = int(h[0:8], 16)
    g.data2 = int(h[8:12], 16)
    g.data3 = int(h[12:16], 16)
    for i in range(8):
        g.data4[i] = int(h[16 + i * 2:18 + i * 2], 16)
    return g


def enumerate_hub_interfaces(log_cb=None):
    """Перечисляет пути интерфейсов ВСЕХ USB-хабов через SetupAPI.
    Работает всегда, в отличие от CM_Get_Device_Interface_List,
    который на некоторых системах отдаёт пустой список (CM=0)."""
    if log_cb is None:
        log_cb = log_file
    setupapi = ctypes.windll.setupapi
    # 64-битные хэндлы не влезают в 32-битный int без явных argtypes
    # (OverflowError: int too long to convert — доказано диагностика usb_diag)
    setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    setupapi.SetupDiGetClassDevsW.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
    setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        wintypes.DWORD, ctypes.c_void_p]
    setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]
    setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    g = _make_guid(GUID_DEVINTERFACE_USB_HUB)
    hdev = setupapi.SetupDiGetClassDevsW(
        ctypes.byref(g), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if not hdev or hdev == 0xFFFFFFFFFFFFFFFF:
        log_cb("USB-инфо: SetupDiGetClassDevs не открыл список хабов")
        return []
    paths = []
    try:
        idx = 0
        while True:
            di = SP_DEVICE_INTERFACE_DATA()
            di.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
            if not setupapi.SetupDiEnumDeviceInterfaces(
                    hdev, None, ctypes.byref(g), idx, ctypes.byref(di)):
                break
            need = wintypes.DWORD(0)
            setupapi.SetupDiGetDeviceInterfaceDetailW(
                hdev, ctypes.byref(di), None, 0, ctypes.byref(need), None)
            if not need.value:
                idx += 1
                continue
            buf = ctypes.create_string_buffer(need.value)
            cb = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            ctypes.memmove(buf, ctypes.byref(wintypes.DWORD(cb)), 4)
            ok = setupapi.SetupDiGetDeviceInterfaceDetailW(
                hdev, ctypes.byref(di), buf, need.value,
                ctypes.byref(need), None)
            if ok:
                # путь ищем в сырых байтах по префиксу \\?\ — тогда никакое
                # смещение не испортит начало (лечит ERROR_INVALID_NAME=123)
                path = ""
                try:
                    raw_b = buf.raw[:need.value]
                    pat = "\\\\?\\".encode("utf-16-le")
                    i0 = raw_b.find(pat)
                    if i0 >= 0 and i0 % 2 == 0:
                        path = raw_b[i0:].decode(
                            "utf-16-le", errors="ignore").split("\x00")[0]
                except Exception:
                    path = ""
                if path.startswith("\\\\?\\"):
                    paths.append(path)
                elif path:
                    log_cb(f"USB-инфо: странный путь хаба: {path[:60]!r}")
            idx += 1
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hdev)
    if paths:
        log_cb(f"USB-инфо: найдено интерфейсов хабов: {len(paths)}")
    else:
        log_cb("USB-инфо: интерфейсы хабов SetupAPI не нашёл")
    return paths


# ---------- Подсказки к кнопкам ----------

class ToolTip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip = None
        widget.bind("<Enter>", self._show)
        widget.bind("<Leave>", self._hide)

    def _show(self, event=None):
        if self.tip:
            return
        x = self.widget.winfo_rootx() + 8
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.attributes("-topmost", True)
        tw.wm_geometry(f"+{x}+{y}")
        lbl = tk.Label(tw, text=self.text, justify=tk.LEFT, bg="#ffffe0",
                       relief="solid", borderwidth=1, font=("Segoe UI", 8),
                       wraplength=340)
        lbl.pack(ipadx=4, ipady=2)

    def _hide(self, event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


TOOLTIPS = {
    "Полный опрос": "Перебирает ~176 вендорных команд по опкодам 0xB0–0xFF — попытка вытащить "
                    "Flash ID с контроллера, чьё семейство неизвестно. Безвредно: данные не "
                    "трогаются. Если ответов нет — контроллер отдаёт Flash ID только в MP-режиме.",
    "Сканировать": "Пересканирует USB: находит устройства, привязывает к ним диски. Полные данные "
                   "(контроллер, Flash ID, скорость) приходят в фоне через несколько секунд.",
    "Копировать отчёт": "Копирует отчёт в буфер обмена И предлагает сохранить его в файл .txt — "
                        "папку выберете в диалоге.",
    "Сохранить JSON": "Сохраняет все данные сканирования в файл .json (папку выберете в диалоге), "
                      "после сохранения покажет путь.",
    "Тест поверхности": "Читает весь диск по 1 МБ. Данные НЕ трогает. Считает сбойные секторы, "
                        "процент живой памяти и показывает зоны сбоев. «Стоп» сохраняет результат "
                        "по пройденной части.",
    "Тест записи": "ПЕРЕЗАПИСЫВАЕТ 128 МБ нулями (начало + середина). Показывает реальную скорость "
                   "записи. Не запускать, если данные нужны.",
    "Извлечь накопитель": "Безопасное извлечение как через «зелёный треугольник»: Windows сбрасывает "
                          "кэш на флешку и отключает устройство. После нажатия флешку можно вынимать.",
    "Проверка здоровья": "Быстрый тест памяти: 16 точек по 2 МБ равномерно по объёму, 1–3 минуты. "
                         "Показывает процент живой памяти, скорость и даёт вердикт: перепрошивать "
                         "или память уже доживает.",
    "Стоп всех процессов": "Одним нажатием останавливает ВСЁ: тесты, спасение файлов, формат, "
                           "реанимацию и захват команд.",
    "Стоп": "Прерывает текущую операцию: тесты, спасение, захват, формат. Захват команд после "
            "«Стоп» предложит сохранить найденное.",
    "Проверить и подключить": "После починки MBR: проверяет таблицу разделов и загрузочник, "
                              "согласует размер раздела с длиной тома, выполняет diskpart rescan "
                              "и назначает букву диска. Данные НЕ трогаются.",
    "Починить загрузочник": "Восстанавливает загрузчик БЕЗ потери данных: если MBR цел — чинит "
                            "загрузочник тома из его копии (база+6 / база+12); если MBR стёрт или "
                            "содержит мусорную запись — ищет живой загрузочник (LBA 2048 и др.) и "
                            "пересоздаёт MBR. Бэкап перед любой записью — в boot_backup_*.bin.",
    "Вернуть из бэкапа": "Откатывает секторы 0–15 к состоянию ДО последней починки (из "
                         "boot_backup_*.bin). Если после починки стало хуже — это отмена.",
    "Восстановить том": "diskpart: чистит таблицу разделов, создаёт раздел, быстрый формат exFAT, "
                        "назначает букву. ДАННЫЕ НЕЛЬЗЯ вернуть после clean — сначала спасение файлов.",
    "Спасение файлов": "Вытаскивает фото, PDF, архивы и mp3 прямо с чипа по сигнатурам — работает "
                       "даже при мёртвой файловой системе. Имена будут вида jpg_0007.jpg. Сохраняйте "
                       "НА ДРУГОЙ диск.",
    "Реанимация": "Пересбрасывает USB-порт без выдёргивания, «раскачивает» контроллер командами "
                  "INQUIRY и опрашивает вендорные команды — вытащить модель контроллера и Flash ID. "
                  "Помогает, когда флешка отваливается или видна криво. Данные НЕ удаляет.",
    "Низкоуровн. формат": "FORMAT UNIT + запись нулей по всему объёму. ВСЕ ДАННЫЕ УНИЧТОЖАЮТСЯ. "
                          "Чинит фантомную разметку и готовит флешку к MP-утилите.",
    "Захват команд": "Записывает вендорные команды, которые MP-утилита шлёт флешке (нужен USBPcap). "
                     "Потом эти команды программа сможет слать сама.",
    "Flash ID": "Быстрый опрос вендорных команд с приоритетом по VID вашего контроллера: "
                "достаёт Flash ID памяти, если контроллер его отдаёт. Данные не трогаются. "
                "Быстрее «Полного опроса».",
    "Запомнить устройство": "Сохраняет контроллер, Flash ID и данные флешки в базу (usb_ids.json) — "
                            "при следующем подключении подставятся автоматически.",
    "Забыть устройство": "Удаляет сохранённую запись о флешке из базы.",
    "История устройства": "Показывает все снимки флешки: что менялось по контроллеру, объёму и "
                          "скорости между операциями.",
    "Маркировка чипов": "Инструкция, как вскрыть флешку и по маркировке чипов определить контроллер "
                        "и память — когда данные с USB не читаются. Даёт ссылку на базу bestfree.ru "
                        "с карточками VID:PID и утилитами.",
    "Открыть прошивку": "Открывает браузер на странице с MP-утилитами для вашей семьи контроллера.",
    "Диагн. отчёт": "Сохраняет ВСЁ в diagnostic_report.txt рядом с программой: отчёты по устройствам, "
                    "диагноз тома и журнал. Файл можно прислать для разбора.",
    "Обновить базу": "Скачивает свежие базы VID/PID и контроллеров из интернета (usb-ids + репозиторий).",
    "Выгрузить досье": "Сохраняет досье в один файл handoff.json и выгружает его в интернет "
                       "(0x0.st, при недоступности — tmpfiles.org), затем скачивает файл обновления "
                       "из репозитория и применяет сам.",
    "Загрузить обновление": "Открывает файл патча (JSON): базы обновляются сразу, правки кода "
                            "применяются к chip_genius.py с автоматическим бэкапом и проверкой "
                            "синтаксиса. Если правка не подходит — она пропускается, исходник не ломается.",
}


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def fetch_url_text(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": f"ModernChipGenius/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def http_post_file(url, filepath):
    """Загружает файл на публичный обменник и возвращает прямую ссылку."""
    boundary = "----MCG" + time.strftime("%Y%m%d%H%M%S")
    with open(filepath, "rb") as f:
        data = f.read()
    fname = os.path.basename(filepath)
    body = ((f"--{boundary}\r\n"
             f"Content-Disposition: form-data; name=\"file\"; filename=\"{fname}\"\r\n"
             f"Content-Type: application/json\r\n\r\n").encode("utf-8")
            + data
            + f"\r\n--{boundary}--\r\n".encode("utf-8"))
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                 "User-Agent": f"ModernChipGenius/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace").strip()


def http_post_file_tmpfiles(filepath):
    """Резервная выгрузка на tmpfiles.org, если 0x0.st недоступен."""
    boundary = "----MCG" + time.strftime("%Y%m%d%H%M%S")
    with open(filepath, "rb") as f:
        data = f.read()
    fname = os.path.basename(filepath)
    body = ((f"--{boundary}\r\n"
             f"Content-Disposition: form-data; name=\"file\"; filename=\"{fname}\"\r\n"
             f"Content-Type: application/octet-stream\r\n\r\n").encode("utf-8")
            + data
            + f"\r\n--{boundary}--\r\n".encode("utf-8"))
    req = urllib.request.Request(
        "https://tmpfiles.org/api/v1/upload", data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                 "User-Agent": f"ModernChipGenius/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        answer = json.loads(resp.read().decode("utf-8", errors="replace"))
    url = (answer.get("data") or {}).get("url")
    if not url:
        raise Exception("tmpfiles.org не вернул ссылку")
    return url.replace("tmpfiles.org/", "tmpfiles.org/dl/")


def http_post_file_any(filepath):
    try:
        return http_post_file("https://0x0.st", filepath)
    except Exception as e1:
        try:
            return http_post_file_tmpfiles(filepath)
        except Exception as e2:
            raise Exception(f"0x0.st: {e1}; tmpfiles.org: {e2}")


def open_device(drive_path):
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = wintypes.HANDLE
    handle = kernel32.CreateFileW(
        drive_path, GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None,
    )
    if handle in (INVALID_HANDLE_VALUE, 0xFFFFFFFFFFFFFFFF):
        return None, ctypes.GetLastError()
    return handle, 0

_LAST_SCSI_ERR = {"sense": None, "os": None}


def explain_sense(sense=None, os_err=None):
    """Расшифровка последнего отказа SCSI/ОС для вердиктов. Возвращает
    текст-причину или пустую строку, если причин нет."""
    if sense is None and os_err is None:
        st = _LAST_SCSI_ERR or {}
        sense, os_err = st.get("sense"), st.get("os")
    notes = []
    if os_err is not None:
        m = {19: "WRITE PROTECT — том защищён от записи (снимите WP в MP-утилите)",
             5: "отказ доступа — запустите от Администратора, закройте MP-утилиты и антивирус",
             21: "устройство не готово (NOT READY)",
             23: "сбой CRC при обмене с устройством",
             1117: "сбой ввода-вывода (I/O device error)"}
        notes.append(m.get(os_err, f"код ошибки Windows {os_err}"))
    if sense:
        b = bytes(sense)
        hx = " ".join(f"{x:02X}" for x in b[:18])
        if b[0] in (0x70, 0x71):
            key = (b[2] & 0x0F) if len(b) > 2 else 0
            asc = b[12] if len(b) > 12 else 0
            ascq = b[13] if len(b) > 13 else 0
            if (key == 7 or asc == 0x27):
                notes.append(f"WRITE PROTECT — запись запрещена контроллером (sense {hx})")
            elif key == 2 and asc == 0x04:
                notes.append(f"NOT READY — носитель не готов (sense {hx})")
            elif key == 3 and asc == 0x11:
                notes.append(f"MEDIUM ERROR — сбой носителя при записи (sense {hx})")
            elif key == 5 and asc == 0x20:
                notes.append(f"ILLEGAL REQUEST — команда не поддерживается в этом режиме (sense {hx})")
            elif key == 6 and asc == 0x28:
                notes.append(f"UNIT ATTENTION — устройство сменило состояние, повторите (sense {hx})")
            elif key == 4 and asc == 0x44:
                notes.append(f"внутренний сбой контроллера (sense {hx})")
            else:
                notes.append(f"контроллер отклонил команду без пояснений (sense {hx}, "
                             "статус CHECK CONDITION) — типично для Phison с Write Protect "
                             "после MP-утилиты")
        elif b[0] in (0x72, 0x73):
            key = (b[1] & 0x0F) if len(b) > 1 else 0
            notes.append(f"дескрипторный sense, ключ 0x{key:02X} (sense {hx})")
        else:
            notes.append(f"неформатный sense ({hx})")
    return "; ".join(notes)


def send_raw_cdb(handle, cdb_bytes, transfer_len=512,
                 timeout=10, retries=2, retry_delay=0.3, data_out=None):
    kernel32 = ctypes.windll.kernel32
    global _LAST_SCSI_ERR
    _LAST_SCSI_ERR = {"sense": None, "os": None}
    for attempt in range(max(1, retries)):
        if data_out is not None:
            data_buffer = ctypes.create_string_buffer(bytes(data_out), len(data_out))
            transfer_len = len(data_out)
        else:
            data_buffer = ctypes.create_string_buffer(transfer_len)
        sptwb = SCSI_PASS_THROUGH_DIRECT_WITH_BUFFER()
        sptwb.spt.Length = ctypes.sizeof(SCSI_PASS_THROUGH_DIRECT)
        sptwb.spt.CdbLength = len(cdb_bytes)
        sptwb.spt.SenseInfoLength = 32
        sptwb.spt.DataIn = SCSI_IOCTL_DATA_OUT if data_out is not None else SCSI_IOCTL_DATA_IN
        sptwb.spt.DataTransferLength = transfer_len
        sptwb.spt.TimeOutValue = timeout
        sptwb.spt.DataBuffer = ctypes.addressof(data_buffer)
        sptwb.spt.SenseInfoOffset = SCSI_PASS_THROUGH_DIRECT_WITH_BUFFER.ucSenseBuf.offset
        for i, b in enumerate(cdb_bytes[:16]):
            sptwb.spt.Cdb[i] = b
        bytes_returned = wintypes.DWORD(0)
        status = kernel32.DeviceIoControl(
            handle, IOCTL_SCSI_PASS_THROUGH_DIRECT,
            ctypes.byref(sptwb), ctypes.sizeof(sptwb),
            ctypes.byref(sptwb), ctypes.sizeof(sptwb),
            ctypes.byref(bytes_returned), None,
        )
        if not status:
            _LAST_SCSI_ERR = {"sense": None, "os": kernel32.GetLastError()}
        elif sptwb.spt.ScsiStatus != 0:
            _LAST_SCSI_ERR = {
                "sense": bytes(bytearray(sptwb.ucSenseBuf))[:sptwb.spt.SenseInfoLength],
                "os": None}
        if status and sptwb.spt.ScsiStatus == 0:
            if data_out is not None:
                return True
            raw = data_buffer.raw
            if any(b != 0x00 for b in raw) or any(b != 0xFF for b in raw):
                return raw
        if attempt < max(1, retries) - 1:
            time.sleep(retry_delay)
    return None


def read_capacity(handle):
    raw = send_raw_cdb(handle, [0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0], 8,
                       timeout=10, retries=2)
    if not raw or len(raw) < 8:
        return None
    last_lba = int.from_bytes(raw[0:4], "big")
    block_size = int.from_bytes(raw[4:8], "big")
    if block_size == 0 or last_lba == 0:
        return None
    return last_lba, block_size



# ---------- Проверка на поделку: реальный объём (методика H2testw/ValiDrive) ----------

FAKE_MAGIC = b"MCGFAKE1"


def _fake_marker(lba, n_sectors=8):
    # Детерминированный маркер: в голове магия + LBA-источник.
    # Если маркер перезаписан зеркальной записью, по голове видно, откуда он.
    size = n_sectors * 512
    head = FAKE_MAGIC + lba.to_bytes(8, "little")
    buf = bytearray(size)
    buf[0:len(head)] = head
    h = hashlib.sha256(head).digest()
    pos = len(head)
    while pos < size:
        buf[pos:pos + 32] = h
        pos += 32
    return bytes(buf)


def _fake_extract_lba(data):
    if not data or len(data) < 16 or data[0:8] != FAKE_MAGIC:
        return None
    return int.from_bytes(data[8:16], "little")


def _fake_scsi_write(handle, lba, count, data):
    cdb = [0x2A, 0,
           (lba >> 24) & 0xFF, (lba >> 16) & 0xFF,
           (lba >> 8) & 0xFF, lba & 0xFF,
           0, (count >> 8) & 0xFF, count & 0xFF, 0]
    return send_raw_cdb(handle, cdb, count * 512, data_out=data) is True


def _fake_scsi_read(handle, lba, count):
    cdb = [0x28, 0,
           (lba >> 24) & 0xFF, (lba >> 16) & 0xFF,
           (lba >> 8) & 0xFF, lba & 0xFF,
           0, (count >> 8) & 0xFF, count & 0xFF, 0]
    return send_raw_cdb(handle, cdb, count * 512)


def _fake_pow2_divisor(diff):
    # Реальные объёмы у обманок почти всегда степени двойки:
    # diff = k * R, берём наибольшую степень двойки, делящую diff.
    if not diff or diff <= 0:
        return None
    p = 1
    while diff % (p * 2) == 0 and p * 2 <= diff:
        p *= 2
    return p


def _fake_refine(handle, lo_lba, hi_lba, chunk_sec, cancel):
    # Читающий бинарный поиск границы живой памяти:
    # ниже границы маркер цел, выше — пусто или чужой маркер.
    lo, hi = lo_lba, hi_lba
    while hi - lo > 1:
        if cancel is not None and cancel.is_set():
            break
        mid = (lo + hi) // 2
        data = _fake_scsi_read(handle, mid, chunk_sec)
        if data is not None and _fake_extract_lba(data) == mid:
            lo = mid
        else:
            hi = mid
    return lo


def _fake_wrap_probe(handle, claimed_bytes, chunk_sec, cancel):
    # Активная проба заворота: для степеней двойки R пишем маркер в R/2,
    # затем в R/2 + R; если R/2 затёрт — реальный объём равен R.
    for exp in range(0, 40):
        r_bytes = (256 * 1024) << exp
        if r_bytes >= claimed_bytes // 2:
            return None
        if cancel is not None and cancel.is_set():
            return None
        lba = r_bytes // 2 // 512
        if not _fake_scsi_write(handle, lba, chunk_sec, _fake_marker(lba, chunk_sec)):
            return None
        lba2 = (r_bytes // 2 + r_bytes) // 512
        if not _fake_scsi_write(handle, lba2, chunk_sec, _fake_marker(lba2, chunk_sec)):
            return None
        data = _fake_scsi_read(handle, lba, chunk_sec)
        if data is None or _fake_extract_lba(data) != lba:
            return r_bytes
    return None


def fake_capacity_test(handle, total_bytes, full=False, progress_cb=None,
                       log_cb=None, cancel=None):
    # Реальный объём: маркеры с адресом внутри пишутся через SCSI WRITE(10)
    # и сверяются чтением SCSI READ(10) мимо кэша Windows.
    def prog(p, t):
        if progress_cb:
            try:
                progress_cb(p, t)
            except Exception:
                pass

    sec = 512
    res = {"claimed_gb": round(total_bytes / 1024**3, 1)}
    chunk_sec = 2048 if full else 8
    chunk_lba = max(1, chunk_sec // sec)
    total_lba = total_bytes // sec
    n_chunks = max(1, total_lba // chunk_lba)

    if full:
        points = list(range(n_chunks))
        res["mode"] = "полный (запись всего объёма)"
    else:
        idx = sorted(set(int(i * (n_chunks - 1) / 27) for i in range(28)))
        points = idx
        res["mode"] = "быстрый (28 проб по объёму)"
    res["points"] = len(points)

    # --- фаза 1: запись маркеров (с замером скорости по сегментам)
    t0 = time.time()
    seg_t0, seg_bytes, speeds = time.time(), 0, []
    for i, c in enumerate(points):
        if cancel is not None and cancel.is_set():
            res["verdict"] = "остановлено пользователем"
            return res
        lba = c * chunk_lba
        if not _fake_scsi_write(handle, lba, chunk_sec, _fake_marker(lba, chunk_sec)):
            _r = explain_sense()
            res["verdict"] = ("запись не принимается — контроллер отклонил WRITE" +
                              (f": {_r}" if _r else ""))
            return res
        seg_bytes += chunk_sec
        if full:
            dt = time.time() - seg_t0
            if dt >= 2.0 and seg_bytes > 0:
                mbps = seg_bytes / 512.0 / 1024.0 / dt
                speeds.append((round(lba * 512 / 1024**3, 1), round(mbps, 2)))
                seg_t0, seg_bytes = time.time(), 0
        if i % max(1, len(points) // 20) == 0:
            prog(5 + 40 * i / max(1, len(points)),
                 f"Запись маркеров: {i + 1}/{len(points)}")
    res["write_mbps"] = round((len(points) * chunk_sec / 512.0 / 1024.0) /
                              max(0.001, time.time() - t0), 2)
    res["speed_curve"] = speeds[:24]

    # --- фаза 2: сверка всех точек (проходим весь список, не останавливаясь)
    last_good = None
    first_dead = None
    first_foreign = None
    n = len(points)
    for i, c in enumerate(points):
        if cancel is not None and cancel.is_set():
            res["verdict"] = "остановлено пользователем"
            return res
        lba = c * chunk_lba
        data = _fake_scsi_read(handle, lba, chunk_sec)
        if data is None:
            if first_dead is None:
                first_dead = lba
        elif _fake_extract_lba(data) != lba:
            src_lba = _fake_extract_lba(data)
            if src_lba is not None:
                if first_foreign is None:
                    first_foreign = (lba, src_lba)
            elif first_dead is None:
                first_dead = lba
        else:
            last_good = lba
        if i % max(1, n // 20) == 0:
            prog(45 + 50 * i / max(1, n), f"Сверка чтением: {i + 1}/{n}")

    details = []
    if first_foreign is None and first_dead is None:
        if full:
            res["real_gb"] = res["claimed_gb"]
            res["verdict"] = "ОБЪЁМ ПОДТВЕРЖДЁН — весь объём записан и сверён, потерь нет"
            return res
        r = _fake_wrap_probe(handle, total_bytes, chunk_sec, cancel)
        if r:
            real_gb = round(r / 1024**3, 2)
            res["real_gb"] = real_gb
            res["verdict"] = (f"ПОДДЕЛКА: заворот адреса — заявлено {res['claimed_gb']} GB, "
                              f"реально ~{real_gb} GB (проба записи на R/2 и R/2+R)")
            return res
        res["verdict"] = ("объём подтверждён пробами и проверкой заворота (быстрый режим); "
                          "окончательную гарантию даёт только полный режим")
        return res

    if first_foreign:
        lba_bad, src_bad = first_foreign
        diff = src_bad - lba_bad
        r = _fake_pow2_divisor(diff) if diff > 0 else None
        if r and r * 512 >= 1024**3:
            real_gb = round(r * 512 / 1024**3, 2)
            res["real_gb"] = real_gb
            res["verdict"] = (f"ПОДДЕЛКА: заворот адреса — заявлено {res['claimed_gb']} GB, "
                              f"реально ~{real_gb} GB")
            details.append(f"маркер с адреса {src_bad * 512 // 1024**2} МБ найден по адресу "
                           f"{lba_bad * 512 // 1024**2} МБ (сдвиг кратен {real_gb} GB)")
        else:
            res["verdict"] = (f"ПОДДЕЛКА: заворот адреса — маркер с {round(src_bad * 512 / 1024**2)} МБ "
                              f"прочитан по адресу {round(lba_bad * 512 / 1024**2)} МБ; "
                              "реальный объём меньше заявленного")
        return res

    if first_dead is not None and last_good is not None:
        lba = _fake_refine(handle, last_good, first_dead, chunk_sec, cancel)
        real_gb = round((lba + 1) * sec / 1024**3, 2)
        res["real_gb"] = real_gb
        res["verdict"] = (f"ОБЪЁМ УРЕЗАН: реальная память кончается на ~{real_gb} GB из "
                          f"{res['claimed_gb']} GB — за границей данные не сохраняются")
        if not full:
            details.append("граница уточнена бинарным поиском чтения; "
                           "для проверки зеркалирования запустите полный режим")
        return res

    res["verdict"] = ("носитель не принимает и не отдаёт данные — проверьте прошивку "
                      "(MP-режим) и повторите проверку")
    return res


# ---------- USB-порт и Declared Power через SetupAPI ----------

def get_usb_info(vid, pid, did=None, log_cb=None):
    """Скорость шины и максимальный ток: перечисляем все хабы через SetupAPI
    и на каждом опрашиваем порты 1–32, пока не найдём устройство с нашим VID:PID."""
    if log_cb is None:
        log_cb = log_file
    result = {"speed": None, "max_current": None, "port": None}
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.DeviceIoControl.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
        ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]
    vid_i, pid_i = int(vid, 16), int(pid, 16)

    def open_hub(path):
        # доступ 0 открывает хаб всегда, не зависит от прав (как USBView)
        for access in (0, GENERIC_READ, GENERIC_READ | GENERIC_WRITE):
            h = kernel32.CreateFileW(path, access,
                                     FILE_SHARE_READ | FILE_SHARE_WRITE, None,
                                     OPEN_EXISTING, 0, None)
            if h not in (INVALID_HANDLE_VALUE, 0xFFFFFFFFFFFFFFFF):
                return h
        return None

    def get_desc(hub, portn, wvalue, length):
        req = ctypes.create_string_buffer(12 + length)
        ctypes.memmove(req, ctypes.byref(wintypes.DWORD(portn)), 4)
        setup = bytes([0x80, 0x06, wvalue & 0xFF, (wvalue >> 8) & 0xFF,
                       0x00, 0x00, length & 0xFF, (length >> 8) & 0xFF])
        ctypes.memmove(ctypes.byref(req, 4), setup, 8)
        ret = wintypes.DWORD(0)
        if not kernel32.DeviceIoControl(
                hub, IOCTL_USB_GET_DESCRIPTOR_FROM_NODE_CONNECTION,
                req, 12 + length, req, 12 + length, ctypes.byref(ret), None):
            return None
        return req.raw[12:12 + ret.value]

    for hub_path in enumerate_hub_interfaces(log_cb):
        hub = open_hub(hub_path)
        if hub is None:
            log_cb(f"USB-инфо: хаб {hub_path[:16]!r}…{hub_path[-48:]} не открылся (Код {ctypes.GetLastError()})")
            continue
        try:
            for p in range(1, 33):
                d = get_desc(hub, p, 0x0100, 18)
                if d and len(d) >= 12:
                    if (d[8] | (d[9] << 8)) == vid_i and (d[10] | (d[11] << 8)) == pid_i:
                        result["port"] = p
                        cfg = get_desc(hub, p, 0x0200, 64)
                        bcd_usb = d[2] | (d[3] << 8)
                        result["bcd_usb"] = bcd_usb
                        if bcd_usb >= 0x0320:
                            result["speed"] = "USB 3.2 (SuperSpeed+, до 20 Гбит/с)"
                        elif bcd_usb >= 0x0310:
                            result["speed"] = "USB 3.1 (SuperSpeed+, до 10 Гбит/с)"
                        elif bcd_usb >= 0x0300:
                            result["speed"] = "USB 3.0 (SuperSpeed, до 5 Гбит/с)"
                        else:
                            result["speed"] = "USB 2.0 (High-Speed, до 480 Мбит/с)"
                        # Реальная скорость согласования — как Current Speed
                        # в оригинальном ChipGenius (поле Speed структуры
                        # USB_NODE_CONNECTION_INFORMATION_EX, 0x00220448)
                        try:
                            conn = ctypes.create_string_buffer(512)
                            ctypes.memmove(conn, ctypes.byref(wintypes.DWORD(p)), 4)
                            ret_n = wintypes.DWORD(0)
                            if kernel32.DeviceIoControl(
                                    hub, 0x00220448, conn, 512, conn, 512,
                                    ctypes.byref(ret_n), None) and ret_n.value > 28:
                                # Скорость — байт 23 структуры
                                # USB_NODE_CONNECTION_INFORMATION_EX
                                # (4 б. ConnectionIndex + 18 б. дескриптора
                                # + 1 б. конфигурации). Значения: 0=Full,
                                # 1=Low, 2=High, 3=SuperSpeed.
                                sp = conn.raw[23] if ret_n.value > 23 else None
                                sp_name = {
                                    0: "Full-Speed (12 Мбит/с)",
                                    1: "Low-Speed (1.5 Мбит/с)",
                                    2: "High-Speed (480 Мбит/с)",
                                    3: "SuperSpeed (5 Гбит/с)",
                                    4: "SuperSpeed+ (10 Гбит/с)"}.get(sp)
                                if sp_name:
                                    result["speed"] = sp_name
                        except Exception:
                            pass
                        if cfg and len(cfg) >= 9:
                            mult = 8 if bcd_usb >= 0x0300 else 2
                            result["max_current"] = cfg[8] * mult
                        log_cb(f"USB-инфо: устройство найдено на хабе …{hub_path[-48:]}, порт {p}")
                        return result
        finally:
            kernel32.CloseHandle(hub)
    log_cb(f"USB-инфо: устройство {vid}:{pid} не найдено ни на одном хабе (порты 1–32)")
    return result


# ---------- Имя от контроллера и тома ----------

BUS_REPORTED_FMTID = "540b947e-8b40-45bc-a8a2-6a0b894cbda2"


def get_bus_reported_desc(did):
    """Имя, которое устройство сообщает само о себе (BusReportedDeviceDesc).
    Часто показывает, как контроллер назвал себя ДО перерисовки VID —
    прямой признак OEM-сборки."""
    cfg = ctypes.windll.cfgmgr32
    devinst = ctypes.c_ulong(0)
    if cfg.CM_Locate_DevNodeW(ctypes.byref(devinst), did or "", 0) != 0:
        return None
    key = DEVPROPKEY(_make_guid(BUS_REPORTED_FMTID), 4)
    size = wintypes.DWORD(0)
    ptype = wintypes.DWORD(0)
    ret = cfg.CM_Get_DevNode_PropertyW(devinst, ctypes.byref(key),
                                       ctypes.byref(ptype), None,
                                       ctypes.byref(size), 0)
    if ret != 34 or size.value == 0:  # 34 = CR_BUFFER_SMALL
        return None
    buf = ctypes.create_string_buffer(size.value)
    if cfg.CM_Get_DevNode_PropertyW(devinst, ctypes.byref(key),
                                    ctypes.byref(ptype), buf,
                                    ctypes.byref(size), 0) != 0:
        return None
    return ctypes.wstring_at(buf, size.value // 2).rstrip("\x00")


def get_volume_details(drive_letters):
    """Файловая система, метка и серийный номер тома по буквам дисков."""
    out = []
    kernel32 = ctypes.windll.kernel32
    for dl in drive_letters:
        vol_name = ctypes.create_unicode_buffer(260)
        fs_name = ctypes.create_unicode_buffer(64)
        serial = wintypes.DWORD(0)
        if kernel32.GetVolumeInformationW(dl + "\\", vol_name, 260,
                                          ctypes.byref(serial), None, None,
                                          fs_name, 64):
            out.append({"drive": dl, "label": vol_name.value,
                        "fs": fs_name.value,
                        "serial": f"{serial.value:08X}"})
    return out


# ---------- Пул вендорных команд (ChipGenius-стиль) ----------

VENDOR_CDB_POOL = [
    # Phison: 0xEC — GetInfo (F/W, модель, Flash ID) — публично известная команда,
    # тот же класс, что использует оригинальный ChipGenius.
    ("Phison EC-Info", [0xEC, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x01],
     (0, 0x0E, 0x10, 0x14, 0x1C, 0x20)),
    ("Phison EC-Flash", [0xEC, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x03],
     (0, 0x0E, 0x10, 0x14, 0x1C, 0x20)),
    ("Phison #1", [0x06, 0x05, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0, 0x10)),
    ("Phison #2", [0x06, 0x05, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x02], (0, 0x10)),
    ("Phison #3", [0x06, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0, 0x10)),
    # SMI: семейство 0xF0 с подкомандами.
    ("SMI #1", [0xF0, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("SMI #2", [0xF0, 0x21, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("SMI #3", [0xF0, 0x25, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    # Alcor: 0x06 с подкомандами 00/02/03.
    ("Alcor #1", [0x06, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00], (0,)),
    ("Alcor #2", [0x06, 0x03, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00], (0,)),
    ("Alcor #3", [0x06, 0x02, 0x21, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00], (0,)),
    # Chipsbank / Innostor / прочие: опкоды-кандидаты, неподдерживаемые
    # контроллер просто отклоняет — опрос безвреден.
    ("Alcor #4", [0x06, 0x02, 0x22, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Alcor #5", [0x06, 0x02, 0x23, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Alcor #6", [0x06, 0x04, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Alcor #7", [0x06, 0x05, 0x02, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Alcor #8", [0x9A, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (16, 0x0E, 0x10)),
    ("Alcor #9", [0x9A, 0x02, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (16, 0x0E, 0x10)),
    # MP-пробы: подкоманды 0x9A, отдающие регистры/состояние (только чтение).
    # Формат как у #8/#9 — CDB 9 байт, ответ 512 байт, скоринг смотрит
    # смещения 16/0x0E/0x10. Контроллер без MP-режима отвечает конфиг-таблицей,
    # но одна из проб может отдать и состояние памяти.
    ("Alcor MP-проба #1", [0x9A, 0x03, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (16, 0x0E, 0x10)),
    ("Alcor MP-проба #2", [0x9A, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (16, 0x0E, 0x10)),
    ("Alcor MP-проба #3", [0x9A, 0x05, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (16, 0x0E, 0x10)),
    ("Alcor MP-проба #4", [0x9A, 0x08, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (16, 0x0E, 0x10)),
    ("Alcor MP-проба #5", [0x9A, 0x0B, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (16, 0x0E, 0x10)),
    ("Alcor MP-проба #6", [0x9A, 0x0E, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (16, 0x0E, 0x10)),
    ("Alcor MP-проба #7", [0x9A, 0x0F, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (16, 0x0E, 0x10)),
    ("Alcor MP-проба #8", [0x9A, 0x1A, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (16, 0x0E, 0x10)),
    ("Chipsbank #1", [0xCB, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00], (0,)),
    ("Innostor EC-Info", [0xEC, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Innostor #2", [0x9A, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Innostor #3", [0xE0, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Innostor #4", [0xF8, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("USBest #1", [0x13, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00], (0,)),
    ("Skymedi #1", [0x0D, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00], (0,)),
    ("FirstChip #1", [0xCF, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00], (0,)),
]

CHIP_NAME_PATTERNS = [
    rb"(PS2251-[0-9A-Z]{2}|PS230[0-9]|PS22[23][13])",
    rb"(AU[0-9]{4}[A-Z]{0,2}|SC90[0-9][A-Z]{0,2})",
    rb"(SM32[0-9A-Z]{2,6})",
    rb"(CBM2[0-9A-Z]{2,4})",
    rb"(IS9[0-9A-Z]{3})",
    rb"(UT16[0-9])",
    rb"(SK62[0-9]{2})",
    rb"(MAS[01][0-9]{3})",
    rb"(FC11[0-9]{2}[A-Z]{0,2}|FC33[0-9]{2})",
    rb"(CH37[0-9A-Z]{1,3})",
    rb"(PL25[0-9]{2})",
]


def score_response(raw, nand_db, offsets):
    if not raw:
        return 0, None, None, None
    if all(b == 0x00 for b in raw) or all(b == 0xFF for b in raw):
        return 0, None, None, None
    score = 1
    chip = None
    for pat in CHIP_NAME_PATTERNS:
        m = re.search(pat, raw)
        if m:
            chip = m.group(1).decode("ascii")
            score += 5
            break
    flash = None
    alcor_cc = detect_alcor_chipcode(raw)
    if alcor_cc:
        # Это конфигурационная таблица Alcor: чип-код E5 xx — контроллер,
        # а не память. Flash ID в таблице не ищем — там его нет.
        if not chip:
            chip = f"Alcor [чип-код {alcor_cc}]"
        score += 4
    else:
        for off in offsets:
            f = decode_flash_id(raw[off:off + 8], nand_db)
            if f:
                flash = f
                score += 5
                break
    if not flash and not alcor_cc:
        flash, _ = find_flash_in_dump(raw, nand_db)
        if flash:
            score += 3
    printable = sum(1 for b in raw[:64] if 32 <= b <= 126)
    if printable > 16:
        score += 2
    onfi = decode_onfi_page(raw)
    if onfi:
        line, info = onfi
        flash = {"fid_hex": info["fid_hex"], "maker": info["maker"],
                 "cell_type": info["cell"], "density": info["capacity"],
                 "fl_line": line}
        return score + 10, chip, flash, raw
    return score, chip, flash, raw


def probe_vendor_commands(handle, nand_db, prefer_vid=None,
                          timeout=10, retries=2, retry_delay=0.3, progress_cb=None):
    best = (0, None, None, None, None)
    order = list(VENDOR_CDB_POOL)
    if prefer_vid in ("13FE", "0951"):
        order.sort(key=lambda x: 0 if x[0].startswith("Phison") else 1)
    elif prefer_vid == "090C":
        order.sort(key=lambda x: 0 if x[0].startswith("SMI") else 1)
    elif prefer_vid == "058F":
        order.sort(key=lambda x: 0 if x[0].startswith("Alcor") else 1)
    elif prefer_vid in ("1E3D", "1287"):
        order.sort(key=lambda x: 0 if x[0].startswith("Chipsbank") else 1)
    elif prefer_vid == "1F75":
        order.sort(key=lambda x: 0 if x[0].startswith("Innostor") else 1)
    elif prefer_vid == "1307":
        order.sort(key=lambda x: 0 if x[0].startswith("USBest") else 1)
    elif prefer_vid == "0D49":
        order.sort(key=lambda x: 0 if x[0].startswith("Skymedi") else 1)
    elif prefer_vid == "346D":
        order.sort(key=lambda x: 0 if x[0].startswith(("FirstChip", "Захват")) else 1)
    order.sort(key=lambda x: 0 if x[0].startswith("Захват") else 1)
    total_cmds = len(order)
    for ci, (name, cdb, offsets) in enumerate(order):
        if progress_cb:
            progress_cb(ci * 50 / total_cmds,
                        f"Реанимация: команда {ci + 1} из {total_cmds}")
        raw = send_raw_cdb(handle, cdb, 512, timeout=timeout,
                           retries=retries, retry_delay=retry_delay)
        score, chip, flash, ok_raw = score_response(raw, nand_db, offsets)
        if score > best[0]:
            best = (score, chip, flash, ok_raw, name)
        if flash and chip:
            break
    return best


# ---------- Полный опрос (поиск Flash ID brute-force) ----------

FULL_SWEEP_OPCODES = [0x06, 0x0D, 0x13, 0x9A, 0xCF, 0xCB, 0xEC, 0xF0, 0xF8, 0xE0]
FULL_SWEEP_OPCODES += [op for op in range(0xB0, 0x100) if op not in FULL_SWEEP_OPCODES]


def probe_full_sweep(handle, nand_db, cancel_event=None, progress_cb=None, log_cb=None):
    """Широкий опрос: перебирает вендорные опкоды 0xB0–0xFF и ключевые
    опкоды известных семейств с подкомандами 0x00/0x20. Каждый запрос
    безвреден — неподдерживаемый опкод контроллер отклоняет.
    Останавливается досрочно, если найдены и контроллер, и Flash ID."""
    subs_default = (0x00, 0x20)
    # Для Alcor-семейства перебираем и малые подкоманды — там живут
    # регистры состояния и ответы MP-режима.
    subs_alcor = (0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x20)
    total_cmds = sum(len(subs_alcor) if op in (0x06, 0x9A) else len(subs_default)
                     for op in FULL_SWEEP_OPCODES)
    done = 0
    best = {"score": 0, "chip": None, "flash": None, "raw": None, "src": None}
    for op in FULL_SWEEP_OPCODES:
        if cancel_event is not None and cancel_event.is_set():
            break
        for sub in (subs_alcor if op in (0x06, 0x9A) else subs_default):
            done += 1
            if progress_cb:
                progress_cb(done * 100 / total_cmds,
                            f"Полный опрос: {done} из {total_cmds} команд")
            cdb = [op, sub] + [0] * 9 + [0x01]
            raw = send_raw_cdb(handle, cdb, 512, timeout=3, retries=1)
            if not raw:
                continue
            sc, chip, flash, ok_raw = score_response(
                raw, nand_db, (0, 0x0E, 0x10, 0x14, 0x1C, 0x20))
            if sc > best["score"]:
                best = {"score": sc, "chip": chip, "flash": flash, "raw": ok_raw,
                        "src": f"опкод 0x{op:02X}, подкоманда 0x{sub:02X}"}
                if log_cb:
                    log_cb(f"Полный опрос: ответ на 0x{op:02X}/0x{sub:02X} (score {sc})")
                if chip and flash:
                    log_cb("Полный опрос: контроллер и Flash ID найдены — досрочно завершаю")
                    return best
    return best


# ---------- Захват вендорных команд через USBPcap ----------

STANDARD_OPS = {0x00, 0x03, 0x08, 0x12, 0x1A, 0x1B, 0x1D, 0x1E, 0x23, 0x25,
                0x28, 0x2A, 0x2C, 0x35, 0x43, 0x4A, 0x4D, 0x55, 0x5A, 0x5E,
                0xA0, 0xA1, 0xA5, 0xBD, 0xBE}


def find_usbpcap_devices():
    found = []
    for i in range(8):
        path = f"\\\\.\\USBPcap{i}"
        h, err = open_device(path)
        if h is not None:
            ctypes.windll.kernel32.CloseHandle(h)
            found.append(path)
    return found


def parse_usbpcap_buffer(buf, cdb_dict):
    pos = 0
    found = 0
    while len(buf) - pos >= 27:
        dlen = int.from_bytes(buf[pos + 26:pos + 30], "little")
        transfer = buf[pos + 25]
        endpoint = buf[pos + 24]
        total = 27 + dlen
        if len(buf) - pos < total:
            break
        if transfer == 0:
            pos += total
            continue
        payload = buf[pos + 27:pos + total]
        if (transfer == 3 and not (endpoint & 0x80)
                and len(payload) >= 31 and payload[:4] == b"USBC"):
            cdb_len = payload[14]
            if 1 <= cdb_len <= 16:
                cdb = tuple(payload[16:16 + cdb_len])
                if cdb[0] not in STANDARD_OPS:
                    entry = cdb_dict.get(cdb)
                    if entry:
                        entry["count"] += 1
                    else:
                        cdb_dict[cdb] = {"count": 1,
                                         "first": time.strftime("%H:%M:%S")}
                        found += 1
        pos += total
    return buf[pos:], found


def capture_worker(pipe_path, cdb_dict, cancel_event, log_cb):
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = wintypes.HANDLE
    h = kernel32.CreateFileW(pipe_path, GENERIC_READ,
                             FILE_SHARE_READ | FILE_SHARE_WRITE,
                             None, OPEN_EXISTING, 0, None)
    if h in (INVALID_HANDLE_VALUE, 0xFFFFFFFFFFFFFFFF):
        log_cb(f"Захват: канал {pipe_path} не открылся (Код {ctypes.GetLastError()})")
        return
    try:
        buf = b""
        while not cancel_event.is_set():
            chunk = ctypes.create_string_buffer(65536)
            got = wintypes.DWORD(0)
            ok = kernel32.ReadFile(h, chunk, 65536, ctypes.byref(got), None)
            if not ok or got.value == 0:
                time.sleep(0.05)
                continue
            buf += chunk.raw[:got.value]
            if len(buf) > 4 * 1024 * 1024:
                buf = buf[-65536:]
            _rest, found = parse_usbpcap_buffer(buf, cdb_dict)
            buf = _rest
            if found:
                log_cb(f"Захват: найдено новых вендорных команд: {found}")
    finally:
        kernel32.CloseHandle(h)


# ---------- Проверка реальной ёмкости ----------

def get_disk_size(handle):
    kernel32 = ctypes.windll.kernel32
    info = GET_LENGTH_INFORMATION()
    ret = wintypes.DWORD(0)
    ok = kernel32.DeviceIoControl(handle, IOCTL_DISK_GET_LENGTH_INFO,
                                  None, 0, ctypes.byref(info),
                                  ctypes.sizeof(info), ctypes.byref(ret), None)
    return info.Length if ok else None


def read_sector(handle, offset):
    kernel32 = ctypes.windll.kernel32
    high = wintypes.LONG(offset >> 32)
    kernel32.SetFilePointer(handle, wintypes.DWORD(offset & 0xFFFFFFFF),
                            ctypes.byref(high), FILE_BEGIN)
    buf = ctypes.create_string_buffer(512)
    read = wintypes.DWORD(0)
    ok = kernel32.ReadFile(handle, buf, 512, ctypes.byref(read), None)
    if not ok or read.value != 512:
        return None
    return buf.raw


def check_real_capacity(handle, probe_pct=(10, 50, 90)):
    total = get_disk_size(handle)
    if not total or total <= 0:
        return {"verdict": "размер не определён"}
    results = []
    errors = 0
    blank = 0
    for pct in probe_pct:
        offset = int(total * pct / 100)
        offset -= offset % 512
        data = read_sector(handle, offset)
        if data is None:
            results.append(f"{pct}%: ОШИБКА чтения")
            errors += 1
        elif all(b in (0x00, 0xFF) for b in data):
            results.append(f"{pct}%: пусто (0x00/0xFF)")
            blank += 1
        else:
            results.append(f"{pct}%: OK")
    if errors == len(probe_pct):
        verdict = "флешка не отдаёт данные — канал данных мёртв или контроллер висит"
    elif blank == len(probe_pct):
        verdict = ("диск пуст: читается без ошибок, но залит нулями/FF — "
                   "данных нет; «Восстановить том» вернёт флешку в строй")
    elif errors:
        verdict = "вероятен фейковый объём: часть объёма не читается"
    elif blank:
        verdict = (f"диск частично пуст: {blank} из {len(probe_pct)} точек — "
                   "нули/FF без ошибок чтения")
    else:
        verdict = "секторы по всему объёму читаются с данными"
    return {"verdict": verdict, "details": results,
            "claimed_gb": round(total / (1024**3), 2)}


# ---------- Разбор MBR: скрытые зоны и фантомные разделы ----------

PART_TYPES = {
    0x01: "FAT12", 0x04: "FAT16", 0x05: "Extended", 0x06: "FAT16 (big)",
    0x07: "NTFS/exFAT", 0x0B: "FAT32", 0x0C: "FAT32 (LBA)",
    0x0E: "FAT16 (LBA)", 0xEE: "GPT (защитная MBR)", 0xEF: "EFI System",
    0x83: "Linux", 0x0F: "Extended (LBA)",
}


def check_partitions(handle):
    """Читает MBR (сектор 0) и показывает скрытые зоны: суммарный объём
    разделов против полного размера диска. Расхождение — признак фантомной
    разметки от фейковой прошивки или остатков старого MP-форматирования."""
    sector = read_sector(handle, 0)
    if not sector:
        return {"verdict": "сектор 0 не читается"}
    if sector[510:512] != b"\x55\xAA":
        return {"verdict": "сигнатуры MBR нет (чистый диск или GPT-накопитель)"}
    parts = []
    for i in range(4):
        e = sector[446 + i * 16:446 + (i + 1) * 16]
        ptype = e[4]
        if ptype == 0:
            continue
        lba = int.from_bytes(e[8:12], "little")
        size = int.from_bytes(e[12:16], "little")
        parts.append((ptype, lba, size))
    if not parts:
        return {"verdict": "MBR есть, но записей разделов нет — разметка сбита"}
    entries = []
    covered = 0
    garbage = False
    total = get_disk_size(handle)
    for ptype, lba, size in parts:
        name = PART_TYPES.get(ptype, f"неизвестный тип 0x{ptype:02X}")
        gb = size * 512 / (1024**3)
        line = f"  тип {name}: начало LBA {lba}, размер {gb:.2f} GB"
        if total and (lba + size) > total // 512 + 16:
            line += " ← МУСОРНАЯ запись: выходит за пределы диска"
            garbage = True
        entries.append(line)
        end = lba + size
        if end > covered:
            covered = end
    verdict = f"разделов: {len(parts)}"
    if garbage:
        verdict += "; таблица разделов битая (записи за пределами диска) — «Восстановить том»"
    if total and covered:
        total_sec = total // 512
        if covered < total_sec * 0.9:
            hidden_sec = total_sec - covered
            hidden_gb = hidden_sec * 512 / (1024**3)
            verdict += (f"; скрытая зона {hidden_gb:.2f} GB — объём не принадлежит "
                        f"ни одному разделу (фантомная разметка или фейк)")
        else:
            verdict += "; разделы покрывают весь диск"
    return {"verdict": verdict, "details": entries}


# ---------- Полный тест поверхности (только чтение) ----------

SURFACE_CHUNK = 1024 * 1024


def surface_scan(handle, cancel_event=None, progress_cb=None, log_cb=None):
    """Проходит весь диск чтением по 1 МБ. Считает сбойные секторы,
    процент живой памяти и карту сбойных зон. Данные НЕ трогает."""
    total = get_disk_size(handle)
    if not total or total <= 0:
        return {"verdict": "размер не определён"}
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(SURFACE_CHUNK)
    got = wintypes.DWORD(0)
    pos = 0
    ok_bytes = 0.0
    bad_bytes = 0.0
    cur_bad_start = None
    ranges = []
    t0 = time.perf_counter()
    while pos < total:
        if cancel_event is not None and cancel_event.is_set():
            break
        high = wintypes.LONG(pos >> 32)
        kernel32.SetFilePointer(handle, wintypes.DWORD(pos & 0xFFFFFFFF),
                                ctypes.byref(high), FILE_BEGIN)
        chunk_bad = True
        if kernel32.ReadFile(handle, buf, SURFACE_CHUNK, ctypes.byref(got), None) \
                and got.value == SURFACE_CHUNK:
            chunk_bad = False
        if chunk_bad:
            bad_bytes += SURFACE_CHUNK
            if cur_bad_start is None:
                cur_bad_start = pos
                if log_cb:
                    log_cb(f"Тест поверхности: сбойная зона начинается на "
                           f"{pos * 100 / total:.1f}% объёма")
        else:
            ok_bytes += got.value
            if cur_bad_start is not None:
                ranges.append((round(cur_bad_start * 100 / total, 1),
                               round(pos * 100 / total, 1)))
                cur_bad_start = None
        pos += SURFACE_CHUNK
        if progress_cb:
            progress_cb(pos * 100 / total,
                        f"Тест поверхности: {pos * 100 / total:.0f}%, "
                        f"живых: {ok_bytes / (1024**3):.1f} GB, "
                        f"сбойных: {bad_bytes / (1024**3):.2f} GB")
    if cur_bad_start is not None:
        ranges.append((round(cur_bad_start * 100 / total, 1),
                       round(min(pos, total) * 100 / total, 1)))
    dt = time.perf_counter() - t0
    scanned = ok_bytes + bad_bytes
    health_pct = round(ok_bytes * 100 / scanned, 2) if scanned else None
    bad_sectors = int(bad_bytes // 512)
    res = {
        "ok_gb": round(ok_bytes / (1024**3), 2),
        "err_gb": round(bad_bytes / (1024**3), 2),
        "bad_sectors": bad_sectors,
        "health_pct": health_pct,
        "speed": round((ok_bytes / (1024**2)) / dt, 1) if dt > 0 and ok_bytes else None,
        "scanned_pct": round(scanned * 100 / total, 1),
        "bad_ranges": ranges[:10],
        "stopped": bool(cancel_event is not None and cancel_event.is_set()),
    }
    if bad_bytes == 0 and not res["stopped"]:
        res["verdict"] = "весь объём читается без ошибок — память живая"
    elif bad_bytes == 0:
        res["verdict"] = (f"пройдено {res['scanned_pct']}% объёма — сбоев не найдено; "
                          "память на этой части живая")
    elif health_pct >= 99:
        res["verdict"] = ("память почти живая: единичные сбои, флешка рабочая, "
                          "но деградация уже началась")
    elif health_pct >= 95:
        res["verdict"] = "память деградирует: до 5% объёма сбойное — важное копируйте"
    elif health_pct >= 80:
        res["verdict"] = "память заметно изношена — флешке не доверять важные данные"
    else:
        res["verdict"] = "память в тяжёлом состоянии — флешка на грани отказа"
    if res["stopped"]:
        res["verdict"] += " (тест прерван пользователем)"
    if log_cb and ranges:
        log_cb("Тест поверхности: сбойные зоны: " +
               "; ".join(f"{a}–{b}%" for a, b in ranges))
    return res


# ---------- Быстрая проверка здоровья флеш-памяти ----------

def quick_health_check(handle, cancel_event=None, progress_cb=None, log_cb=None):
    """Экспресс-тест: 16 чтений по 2 МБ равномерно по всему объёму."""
    total = get_disk_size(handle)
    if not total or total <= 0:
        return {"verdict": "размер не определён"}
    kernel32 = ctypes.windll.kernel32
    CHUNK = 2 * 1024 * 1024
    SAMPLES = 16
    buf = ctypes.create_string_buffer(CHUNK)
    got = wintypes.DWORD(0)
    ok_samples = 0
    bad_samples = 0
    speeds = []
    bad_pcts = []
    t0 = time.perf_counter()
    for s in range(SAMPLES):
        if cancel_event is not None and cancel_event.is_set():
            break
        pct = (s + 1) * 100.0 / (SAMPLES + 1)
        offset = int(total * pct / 100)
        offset -= offset % 512
        high = wintypes.LONG(offset >> 32)
        kernel32.SetFilePointer(handle, wintypes.DWORD(offset & 0xFFFFFFFF),
                                ctypes.byref(high), FILE_BEGIN)
        st = time.perf_counter()
        ok = (kernel32.ReadFile(handle, buf, CHUNK, ctypes.byref(got), None)
              and got.value == CHUNK)
        dt = time.perf_counter() - st
        if ok:
            ok_samples += 1
            if dt > 0:
                speeds.append(CHUNK / (1024 * 1024) / dt)
        else:
            bad_samples += 1
            bad_pcts.append(round(pct, 1))
        if progress_cb:
            progress_cb((s + 1) * 100 / SAMPLES,
                        f"Проверка здоровья: точка {s + 1} из {SAMPLES}")
    dt_all = time.perf_counter() - t0
    done = ok_samples + bad_samples
    if not done:
        return {"verdict": "остановлено до первой точки"}
    res = {
        "samples": done,
        "ok_samples": ok_samples,
        "bad_samples": bad_samples,
        "health_pct": round(ok_samples * 100 / done, 1),
        "speed": round(sum(speeds) / len(speeds), 2) if speeds else 0.0,
        "bad_pcts": bad_pcts,
        "stopped": bool(cancel_event is not None and cancel_event.is_set()),
        "duration_s": round(dt_all, 1),
    }
    return res


# ---------- Замер скорости чтения (64 КБ: реальные МБ/с) ----------

def benchmark_read(handle, block_size=65536, blocks=256):
    """Замер скорости чтения блоками по 64 КБ: мелкие блоки на USB занижают
    скорость в десятки раз, поэтому раньше выходило «0,3 МБ/с»."""
    total = get_disk_size(handle)
    if not total:
        return None
    results = []
    for offset in (0, total // 2):
        high = wintypes.LONG(offset >> 32)
        ctypes.windll.kernel32.SetFilePointer(handle, wintypes.DWORD(offset & 0xFFFFFFFF),
                                              ctypes.byref(high), FILE_BEGIN)
        buf = ctypes.create_string_buffer(block_size)
        got = wintypes.DWORD(0)
        t0 = time.perf_counter()
        ok_count = 0
        for _ in range(blocks):
            if not ctypes.windll.kernel32.ReadFile(handle, buf, block_size,
                                                   ctypes.byref(got), None):
                break
            ok_count += 1
        dt = time.perf_counter() - t0
        if dt > 0 and ok_count:
            results.append(ok_count * block_size / (1024 * 1024) / dt)
        else:
            results.append(None)
    return tuple(results)


# ---------- Замер скорости записи (SCSI WRITE(10)) ----------

def benchmark_write(handle, blocks=64):
    """Замер скорости записи через SCSI WRITE(10): 64 МБ нулей в начале
    и в середине диска. ДАННЫЕ НА ЭТИХ УЧАСТКАХ ПЕРЕЗАПИСЫВАЮТСЯ —
    вызывать только с подтверждением."""
    rc = read_capacity(handle)
    if not rc:
        return None
    last_lba, bs = rc
    total_blocks = last_lba + 1
    chunk_blocks = max(1, (1024 * 1024) // bs)
    payload = b"\x00" * (chunk_blocks * bs)
    results = []
    for lba0 in (0, total_blocks // 2):
        t0 = time.perf_counter()
        ok_count = 0
        for i in range(blocks):
            lba = lba0 + i * chunk_blocks
            if lba + chunk_blocks > total_blocks:
                break
            cdb = [0x2A, 0x00,
                   (lba >> 24) & 0xFF, (lba >> 16) & 0xFF,
                   (lba >> 8) & 0xFF, lba & 0xFF,
                   0x00,
                   (chunk_blocks >> 8) & 0xFF, chunk_blocks & 0xFF,
                   0x00]
            if not send_raw_cdb(handle, cdb, timeout=30, retries=1, data_out=payload):
                break
            ok_count += 1
        dt = time.perf_counter() - t0
        if dt > 0 and ok_count:
            results.append(round(ok_count * chunk_blocks * bs / (1024 * 1024) / dt, 2))
        else:
            results.append(None)
    return tuple(results)


# ---------- Низкоуровневое форматирование ----------

WRITE_CHUNK_BLOCKS = 2048


def lowlevel_format(drive_path, log_cb, cancel_event=None, progress_cb=None):
    steps = []
    if not is_admin():
        return [("Права", "нужен Администратор — процедура прервана")]
    handle, err = open_device(drive_path)
    if handle is None:
        return [("Открытие диска", f"нет доступа (Код {err})")]
    try:
        rc = read_capacity(handle)
        if not rc:
            return [("READ CAPACITY", "контроллер не ответил — форматировать нечем")]
        last_lba, block_size = rc
        total_blocks = last_lba + 1
        total_gb = total_blocks * block_size / (1024**3)
        steps.append(("Объём", f"{total_gb:.2f} GB, {total_blocks} блоков по {block_size} байт"))
        log_cb(f"Формат: объём {total_gb:.2f} GB ({total_blocks} блоков)")

        log_cb("Формат: команда FORMAT UNIT...")
        fraw = send_raw_cdb(handle, [0x04, 0x00, 0, 0, 0, 0, 0, 0, 0, 0],
                            transfer_len=0, timeout=60, retries=1)
        if fraw:
            steps.append(("FORMAT UNIT", "принят контроллером"))
            log_cb("  → FORMAT UNIT принят")
        else:
            steps.append(("FORMAT UNIT", "контроллер отклонил команду (не критично — продолжаем обнуление)"))
            log_cb("  → FORMAT UNIT отклонён; продолжаем обнулением")

        zero_chunk = b"\x00" * (WRITE_CHUNK_BLOCKS * block_size)
        total_chunks = (total_blocks + WRITE_CHUNK_BLOCKS - 1) // WRITE_CHUNK_BLOCKS
        done = 0
        errors = 0
        next_report = 0.0
        log_cb("Формат: запись нулей по всему объёму (данные уничтожаются)...")
        for chunk_idx in range(total_chunks):
            if cancel_event is not None and cancel_event.is_set():
                steps.append(("Отмена", f"остановлено на {done / total_chunks:.0%} объёма"))
                log_cb("Формат: отменено пользователем")
                return steps
            lba = chunk_idx * WRITE_CHUNK_BLOCKS
            blocks = min(WRITE_CHUNK_BLOCKS, total_blocks - lba)
            payload = zero_chunk if blocks * block_size == len(zero_chunk) else b"\x00" * (blocks * block_size)
            cdb = [0x2A, 0x00,
                   (lba >> 24) & 0xFF, (lba >> 16) & 0xFF,
                   (lba >> 8) & 0xFF, lba & 0xFF,
                   0x00,
                   (blocks >> 8) & 0xFF, blocks & 0xFF,
                   0x00]
            ok = send_raw_cdb(handle, cdb, timeout=30, retries=2, data_out=payload)
            if not ok:
                errors += 1
                if errors <= 5:
                    log_cb(f"  → ошибка записи на LBA {lba} (сектор-плохиш или защита)")
            done += 1
            progress = done / total_chunks
            if progress_cb:
                progress_cb(progress * 100, f"Запись нулей: {progress * 100:.0f}%")
            if progress >= next_report:
                log_cb(f"  → записано {progress * 100:.0f}% объёма")
                next_report += 0.05
        if errors == 0:
            steps.append(("Запись нулей", f"{total_chunks} чанков записано без ошибок"))
        elif errors < total_chunks:
            steps.append(("Запись нулей", f"{errors} из {total_chunks} чанков не записались — часть объёма не пишется"))
        else:
            steps.append(("Запись нулей", "все записи отклонены — контроллер не принимает WRITE"))
        log_cb(f"Формат: готово. Ошибок записи: {errors}/{total_chunks}")

        ret = wintypes.DWORD(0)
        ctypes.windll.kernel32.DeviceIoControl(
            handle, IOCTL_DISK_UPDATE_PROPERTIES, None, 0, None, 0,
            ctypes.byref(ret), None)
        steps.append(("Разделы", "таблица разделов перечитана — флешка появится в проводнике "
                                 "после быстрого форматирования в Windows"))
        log_cb("Формат: таблица разделов обновлена; сделайте обычное быстрое форматирование в проводнике")
        return steps
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


# ---------- Восстановление тома (diskpart) ----------

def recover_volume(disk_index, log_cb, cancel_event=None, progress_cb=None):
    """Восстановление тома через diskpart: очистка, раздел, быстрый формат, буква.
    ВНИМАНИЕ: очищает таблицу разделов — не запускать, если данные нужны."""
    steps = []
    if not is_admin():
        return [("Права", "нужен Администратор — процедура прервана")]
    if disk_index is None:
        return [("Ошибка", "не удалось определить номер диска — пересканируйте")]
    fs = "exFAT"
    script = (
        "select disk {}\r\n"
        "attributes disk clear readonly\r\n"
        "clean\r\n"
        "create partition primary\r\n"
        "format quick fs={} label=USB\r\n"
        "assign\r\n"
    ).format(disk_index, fs)
    path = os.path.join(get_app_dir(), "recover_dp.txt")
    with open(path, "w", encoding="ascii") as f:
        f.write(script)
    steps.append(("Скрипт", f"select disk {disk_index}; clean; create partition primary; format quick fs={fs}; assign"))
    log_cb("Восстановление: запуск diskpart (может занять до минуты)...")
    if progress_cb:
        progress_cb(20, "Восстановление: diskpart работает...")
    try:
        proc = subprocess.run(["diskpart", "/s", path],
                              capture_output=True, text=True, timeout=180,
                              encoding="cp866", errors="replace")
        out = (proc.stdout or "") + (proc.stderr or "")
        for line in out.splitlines():
            line = line.strip()
            if line:
                log_cb(f"  diskpart: {line}")
        if proc.returncode == 0:
            steps.append(("diskpart", "выполнен успешно — том создан, буква назначена"))
        else:
            steps.append(("diskpart", f"ошибка (код {proc.returncode}) — смотрите журнал"))
    except Exception as e:
        steps.append(("diskpart", f"не удалось запустить: {e}"))
    finally:
        try:
            os.remove(path)
        except Exception:
            pass
    return steps


# ---------- Восстановление загрузчика (БЕЗ потери данных, с учётом MBR) ----------

VBR_CANDIDATE_LBAS = [2048, 8192, 4096, 63, 128, 1, 16, 32, 256, 1024]


def vbr_kind(sector):
    """Определяет тип файловой системы по загрузочному сектору тома."""
    if not sector or sector[510:512] != b"\x55\xAA":
        return None
    if sector[82:88] == b"FAT32  ":
        return "FAT32"
    if sector[54:58] == b"FAT16":
        return "FAT16"
    if sector[3:8] == b"EXFAT":
        return "exFAT"
    return None


def build_mbr(base, total_sectors, ptype):
    """Готовый MBR с одним разделом: от LBA base до конца диска."""
    mbr = bytearray(512)
    entry = bytearray(16)
    entry[0] = 0x80                      # активный
    entry[1:4] = b"\xFE\xFF\xFF"         # CHS-начало (допустимая заглушка)
    entry[4] = ptype                     # 0x0C FAT32 LBA / 0x07 exFAT-NTFS
    entry[5:8] = b"\xFE\xFF\xFF"         # CHS-конец
    entry[8:12] = base.to_bytes(4, "little")
    entry[12:16] = (total_sectors - base).to_bytes(4, "little")
    mbr[446:462] = entry
    mbr[510:512] = b"\x55\xAA"
    return bytes(mbr)


def write_sector(handle, lba, data):
    cdb = [0x2A, 0x00,
           (lba >> 24) & 0xFF, (lba >> 16) & 0xFF,
           (lba >> 8) & 0xFF, lba & 0xFF,
           0x00, 0x00, 0x01, 0x00]
    return send_raw_cdb(handle, cdb, timeout=30, retries=2, data_out=data)


def fix_fat_boot_sector(drive_path, log_cb):
    """Восстановление загрузчика БЕЗ удаления данных.
    1) MBR жив — чинит загрузочник тома из его резервной копии (база+6 / база+12).
    2) MBR стёрт или содержит мусорную запись (LBA за пределами диска) —
       ищет живой загрузочник тома на типовых LBA (2048 и др.)
       и пересоздаёт MBR так, чтобы раздел указывал на него.
    Файлы на чипе не трогаются."""
    steps = []
    if not is_admin():
        return [("Права", "нужен Администратор")]
    handle, err = open_device(drive_path)
    if handle is None:
        return [("Открытие", f"нет доступа (Код {err})")]
    try:
        bs = read_sector(handle, 0)
        if not bs:
            return [("Чтение", "сектор 0 не читается")]
        backup_path = os.path.join(get_app_dir(),
                                   time.strftime("boot_backup_%Y%m%d_%H%M%S.bin"))
        with open(backup_path, "wb") as f:
            for i in range(16):
                s = read_sector(handle, i * 512)
                f.write(s if s else b"\x00" * 512)
        steps.append(("Бэкап", f"первые 16 секторов → {backup_path}"))
        log_cb(f"Починка: бэкап сохранён в {backup_path}")

        total = get_disk_size(handle)
        total_sectors = (total // 512) if total else 0

        mbr_alive = False
        base = 0
        if bs[510:512] == b"\x55\xAA":
            parts = []
            for i in range(4):
                e = bs[446 + i * 16:446 + (i + 1) * 16]
                ptype = e[4]
                if ptype:
                    lba = int.from_bytes(e[8:12], "little")
                    size = int.from_bytes(e[12:16], "little")
                    if lba > 0 and size > 0:
                        parts.append((ptype, lba, size))
            if parts:
                base = parts[0][1]
                if base >= 0xFFFFFFFE or (total_sectors and base >= total_sectors):
                    steps.append(("Диагноз", f"в MBR мусорная запись (LBA {base} за пределами "
                                             f"диска) — разметка битая, ищу живой загрузочник"))
                    log_cb(f"Починка: мусорная запись MBR (LBA {base}) — ищу загрузочник")
                    mbr_alive = False
                else:
                    mbr_alive = True
                    steps.append(("Структура", f"MBR, раздел начинается с LBA {base}"))
                    log_cb(f"Починка: MBR жив, раздел с LBA {base}")

        if mbr_alive:
            vbr = read_sector(handle, base * 512)
            if not vbr:
                return steps + [("Чтение", "загрузочный сектор тома не читается")]
            if vbr_kind(vbr):
                steps.append(("Диагноз", "загрузочный сектор тома цел — повреждены FAT/каталог; "
                                         "файлы на месте, используйте «Спасение файлов»"))
                log_cb("Починка: загрузочный сектор тома корректен")
                return steps
            copy = None
            label = None
            cand = read_sector(handle, (base + 6) * 512)
            if vbr_kind(cand) == "FAT32":
                copy, label = cand, "FAT32 (база+6)"
            if not copy:
                cand = read_sector(handle, (base + 12) * 512)
                if vbr_kind(cand) == "exFAT":
                    copy, label = cand, "exFAT (база+12)"
            if copy:
                if write_sector(handle, base * 512, copy):
                    steps.append(("Починка", f"сектор {base} перезаписан копией {label} — "
                                             "переподключите флешку и проверьте в проводнике"))
                    log_cb(f"Починка: копия ({label}) записана в сектор {base}")
                else:
                    steps.append(("Починка", "запись отклонена контроллером — «Реанимация», потом повтор"))
            else:
                steps.append(("Починка", "резервной копии не найдено — «Спасение файлов»"))
            return steps

        k0 = vbr_kind(bs)
        if k0:
            steps.append(("Диагноз", f"загрузочный сектор цел ({k0}, superfloppy без MBR) — "
                                     "повреждены FAT/каталог; используйте «Спасение файлов»"))
            return steps
        found = None
        for lba in VBR_CANDIDATE_LBAS:
            if total_sectors and lba >= total_sectors:
                continue
            kind = vbr_kind(read_sector(handle, lba * 512))
            if kind:
                found = (lba, kind)
                break
        if found:
            lba, kind = found
            ptype = 0x0C if kind in ("FAT32", "FAT16") else 0x07
            if write_sector(handle, 0, build_mbr(lba, total_sectors, ptype)):
                ret = wintypes.DWORD(0)
                ctypes.windll.kernel32.DeviceIoControl(
                    handle, IOCTL_DISK_UPDATE_PROPERTIES, None, 0, None, 0,
                    ctypes.byref(ret), None)
                steps.append(("Починка", f"MBR восстановлен: раздел с LBA {lba} "
                                         f"(найден живой загрузочник {kind}) — "
                                         "переподключите флешку и проверьте в проводнике"))
                log_cb(f"Починка: MBR пересоздан, раздел указывает на LBA {lba} ({kind})")
            else:
                steps.append(("Починка", "запись MBR отклонена контроллером — "
                                         "«Реанимация», потом повтор"))
            return steps
        steps.append(("Починка", "ни MBR, ни загрузочника на типовых LBA не найдено — "
                                 "используйте «Спасение файлов»"))
        return steps
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def restore_boot_backup(drive_path, log_cb):
    """Отмена починки: возвращает секторы 0–15 из последнего boot_backup_*.bin."""
    steps = []
    if not is_admin():
        return [("Права", "нужен Администратор")]
    cands = sorted(
        (f for f in os.listdir(get_app_dir())
         if f.startswith("boot_backup_") and f.endswith(".bin")),
        reverse=True)
    if not cands:
        return [("Бэкап", "файлов boot_backup_*.bin не найдено")]
    path = os.path.join(get_app_dir(), cands[0])
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 512:
        return [("Бэкап", "файл короче сектора — не годится")]
    handle, err = open_device(drive_path)
    if handle is None:
        return [("Открытие", f"нет доступа (Код {err})")]
    try:
        n = min(16, len(data) // 512)
        ok = 0
        for i in range(n):
            if write_sector(handle, i * 512, data[i * 512:(i + 1) * 512]):
                ok += 1
        steps.append(("Восстановление", f"записано {ok}/{n} секторов из {cands[0]} — "
                                        "переподключите флешку и проверьте"))
        log_cb(f"Возврат из бэкапа: записано {ok}/{n} секторов из {cands[0]}")
        return steps
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


# ---------- Подключение тома после починки ----------

def rescan_and_attach(disk_index, drive_path, log_cb):
    """После починки MBR: перечитывает таблицу разделов, согласует размер
    раздела с длиной тома из загрузочника и просит Windows переподключить
    том с назначением буквы. Данные не трогает."""
    steps = []
    if not is_admin():
        return [("Права", "нужен Администратор")]
    handle, err = open_device(drive_path)
    if handle is None:
        return [("Открытие", f"нет доступа (Код {err})")]
    try:
        s0 = read_sector(handle, 0)
        if not s0 or s0[510:512] != b"\x55\xAA":
            steps.append(("MBR", "сигнатуры нет — починка не применилась; повторите «Починить загрузочник»"))
            s0 = None
        else:
            base = size = ptype = None
            for i in range(4):
                e = s0[446 + i * 16:446 + (i + 1) * 16]
                if e[4]:
                    base = int.from_bytes(e[8:12], "little")
                    size = int.from_bytes(e[12:16], "little")
                    ptype = e[4]
                    break
            if base is None:
                steps.append(("MBR", "сигнатура есть, но записей разделов нет"))
            else:
                steps.append(("MBR", f"раздел с LBA {base}, {size * 512 / (1024**3):.2f} GB, тип 0x{ptype:02X}"))
                vbr = read_sector(handle, base * 512)
                kind = vbr_kind(vbr)
                if not kind:
                    steps.append(("Загрузочник", "не опознан на LBA раздела — повторите «Починить загрузочник»"))
                else:
                    steps.append(("Загрузочник", f"{kind} на месте"))
                    fs_sectors = None
                    if kind == "exFAT" and len(vbr) >= 80:
                        fs_sectors = int.from_bytes(vbr[72:80], "little")
                    elif kind == "FAT32" and len(vbr) >= 40:
                        fs_sectors = int.from_bytes(vbr[32:36], "little")
                    if fs_sectors:
                        if size and fs_sectors > size:
                            steps.append(("Сверка", f"том длиннее раздела "
                                          f"({fs_sectors * 512 / (1024**3):.2f} GB) — согласую MBR"))
                            new_pt = 0x07 if kind == "exFAT" else 0x0C
                            if write_sector(handle, 0, build_mbr(base, base + fs_sectors, new_pt)):
                                steps.append(("MBR", "переписан под длину тома"))
                            else:
                                steps.append(("MBR", "запись не прошла — «Реанимация», потом повтор"))
                        else:
                            steps.append(("Сверка", f"длина тома {fs_sectors * 512 / (1024**3):.2f} GB — "
                                          "раздел её накрывает, порядок"))
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)

    script = "rescan\r\n"
    if disk_index is not None:
        script += (f"select disk {disk_index}\r\n"
                   "select partition 1\r\n"
                   "assign\r\n")
    path = os.path.join(get_app_dir(), "attach_dp.txt")
    with open(path, "w", encoding="ascii") as f:
        f.write(script)
    try:
        proc = subprocess.run(["diskpart", "/s", path],
                              capture_output=True, text=True, timeout=120,
                              encoding="cp866", errors="replace")
        out = (proc.stdout or "") + (proc.stderr or "")
        for line in out.splitlines():
            line = line.strip()
            if line:
                log_cb(f"  diskpart: {line}")
        steps.append(("diskpart", "rescan выполнен" +
                      (", разделу назначена буква" if disk_index is not None else "")))
    except Exception as e:
        steps.append(("diskpart", f"не удалось: {e}"))
    finally:
        try:
            os.remove(path)
        except Exception:
            pass
    steps.append(("Дальше", "нажмите «Сканировать» и посмотрите строку «Том»; если проводник всё "
                            "ещё просит формат — данные на месте, используйте «Спасение файлов»"))
    return steps


# ---------- Извлечение накопителя ----------

IOCTL_STORAGE_EJECT_MEDIA = 0x002D4808


def eject_volumes(drive_letters):
    """Безопасное извлечение томов: Windows сбрасывает кэш и отцепляет тома."""
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = wintypes.HANDLE
    done = []
    for dl in drive_letters:
        h = kernel32.CreateFileW(f"\\\\.\\{dl}:", GENERIC_READ | GENERIC_WRITE,
                                 FILE_SHARE_READ | FILE_SHARE_WRITE, None,
                                 OPEN_EXISTING, 0, None)
        if h in (INVALID_HANDLE_VALUE, 0xFFFFFFFFFFFFFFFF):
            continue
        ret = wintypes.DWORD(0)
        if kernel32.DeviceIoControl(h, IOCTL_STORAGE_EJECT_MEDIA, None, 0,
                                    None, 0, ctypes.byref(ret), None):
            done.append(dl)
        kernel32.CloseHandle(h)
    return done


def eject_usb_device(did):
    """Отцепляет само USB-устройство (лампочки гаснут, флешку можно вынять)."""
    cfg = ctypes.windll.cfgmgr32
    devinst = ctypes.c_ulong(0)
    if cfg.CM_Locate_DevNodeW(ctypes.byref(devinst), did or "", 0) != 0:
        return None, "устройство не найдено в дереве"
    veto = ctypes.create_unicode_buffer(260)
    vtype = wintypes.DWORD(0)
    ret = cfg.CM_Request_Device_EjectW(devinst, ctypes.byref(vtype),
                                       veto, 260, 0)
    if ret == 0:
        return True, "OK: устройство отключено — можно вынимать"
    if ret == 0x19:  # CR_REMOVE_ABORTED
        return False, f"Windows не дала извлечь (кто-то держит файл): {veto.value}"
    return False, f"ошибка CR={ret}"


# ---------- Диагноз тома ----------

def diagnose_volume(drive_path):
    """Диагноз: MBR цел? загрузочник тома цел? уцелели ли данные?"""
    info = {"mbr": "не читается", "fs": None, "verdict": None}
    if not is_admin():
        return {"error": "нужен Администратор"}
    handle, err = open_device(drive_path)
    if handle is None:
        info["mbr"] = f"нет доступа (Код {err})"
        return info
    try:
        total = get_disk_size(handle)
        s0 = read_sector(handle, 0)
        if not s0:
            return info
        if s0[510:512] == b"\x55\xAA":
            for i in range(4):
                e = s0[446 + i * 16:446 + (i + 1) * 16]
                t = e[4]
                if t:
                    lba = int.from_bytes(e[8:12], "little")
                    size = int.from_bytes(e[12:16], "little")
                    if lba and size:
                        info["mbr"] = f"MBR есть, раздел тип 0x{t:02X} с LBA {lba}"
                        vbr = read_sector(handle, lba * 512)
                        if not vbr:
                            info["verdict"] = "загрузочный сектор тома не читается — «Починить загрузочник»"
                            return info
                        kind = vbr_kind(vbr)
                        if kind:
                            info["fs"] = kind
                            info["verdict"] = (f"загрузочник {kind} цел; если проводник не открывает том — "
                                               "повреждена FAT/каталог, данные вытащит «Спасение файлов»")
                        else:
                            info["verdict"] = "загрузочный сектор тома повреждён — «Починить загрузочник» (данные не трогает)"
                        return info
            info["verdict"] = "MBR есть, но живых записей разделов нет — «Починить загрузочник» пересоздаст разметку"
            return info
        info["mbr"] = "сигнатуры MBR нет — таблица разделов пуста"
        for lba in VBR_CANDIDATE_LBAS:
            kind = vbr_kind(read_sector(handle, lba * 512))
            if kind:
                info["verdict"] = (f"MBR стёрт, но загрузочник {kind} жив на LBA {lba} — "
                                   "«Починить загрузочник» вернёт том БЕЗ потери данных")
                return info
        zeros = 0
        for pct in (5, 50, 95):
            off = int((total or 0) * pct / 100)
            off -= off % 512
            d = read_sector(handle, off)
            if d is not None and all(b in (0x00, 0xFF) for b in d):
                zeros += 1
        if zeros >= 2:
            info["verdict"] = ("диск залит нулями (низкоуровневый формат прошёл) — данных нет; "
                               "«Восстановить том» вернёт флешку в строй, но не файлы")
        else:
            info["verdict"] = ("ни MBR, ни загрузочника не найдено, но на диске есть данные — "
                               "«Спасение файлов» вытащит их с чипа")
        return info
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


# ---------- Спасение файлов (carving, работает при мёртвой FAT) ----------

CARVE_SIGNATURES = [
    (b"\xFF\xD8\xFF", "jpg", b"\xFF\xD9"),
    (b"\x89PNG\r\n\x1A\n", "png", b"IEND\xAE\x42\x60\x82"),
    (b"%PDF", "pdf", b"%%EOF"),
    (b"PK\x03\x04", "zip", b"PK\x05\x06"),
    (b"Rar!\x1A\x07\x00", "rar", None),
    (b"ID3", "mp3", None),
]
CARVE_MAX_FILE = 200 * 1024 * 1024


def carve_files(handle, output_dir, limit_bytes, cancel_event=None,
                progress_cb=None, log_cb=None):
    total = get_disk_size(handle)
    if not total or total <= 0:
        return None
    scan_end = min(total, limit_bytes) if limit_bytes else total
    os.makedirs(output_dir, exist_ok=True)
    kernel32 = ctypes.windll.kernel32
    CHUNK = 4 * 1024 * 1024
    buf = ctypes.create_string_buffer(CHUNK)
    got = wintypes.DWORD(0)
    counters = {}
    saved = 0
    pos = 0
    pending = b""
    open_ext = None
    t0 = time.perf_counter()

    def save_file(data, ext, partial=False):
        nonlocal saved
        counters[ext] = counters.get(ext, 0) + 1
        name = f"{ext}_{counters[ext]:04d}{'_partial' if partial else ''}.{ext}"
        try:
            with open(os.path.join(output_dir, name), "wb") as f:
                f.write(data)
            saved += 1
            if log_cb:
                log_cb(f"Спасение: {name} ({len(data) // 1024} КБ)")
        except Exception:
            pass

    while pos < scan_end:
        if cancel_event is not None and cancel_event.is_set():
            if pending:
                save_file(pending, open_ext, partial=True)
            return {"saved": saved, "stopped": True}
        high = wintypes.LONG(pos >> 32)
        kernel32.SetFilePointer(handle, wintypes.DWORD(pos & 0xFFFFFFFF),
                                ctypes.byref(high), FILE_BEGIN)
        ok = kernel32.ReadFile(handle, buf, CHUNK, ctypes.byref(got), None)
        if not ok or got.value == 0:
            break
        data = pending + buf.raw[:got.value]
        pending = b""
        while data:
            if open_ext is None:
                best = None
                for sig, ext, end in CARVE_SIGNATURES:
                    i = data.find(sig)
                    if i != -1 and (best is None or i < best[0]):
                        best = (i, ext, end)
                if best is None:
                    data = data[-1024:]
                    break
                i, open_ext, open_end = best
                pending = data[i:]
                data = b""
            else:
                if open_end:
                    idx = data.find(open_end)
                    if idx != -1:
                        pending += data[:idx + len(open_end)]
                        save_file(pending, open_ext)
                        data = data[idx + len(open_end):]
                        pending = b""
                        open_ext = None
                        continue
                pending += data
                data = b""
                if len(pending) >= CARVE_MAX_FILE:
                    save_file(pending, open_ext, partial=True)
                    pending = b""
                    open_ext = None
        pos += got.value
        if progress_cb:
            progress_cb(pos * 100 / scan_end,
                        f"Спасение: {pos * 100 / scan_end:.0f}%, файлов: {saved}")
    if pending:
        save_file(pending, open_ext, partial=(len(pending) > 1024))
    dt = time.perf_counter() - t0
    return {"saved": saved, "output": output_dir,
            "speed": round((scan_end / (1024**2)) / dt, 1) if dt > 0 else None}


# ---------- Пересброс USB-порта (реанимация) ----------

def reset_usb_port(pnp_device_id):
    try:
        cfg = ctypes.windll.cfgmgr32
        devinst = ctypes.c_ulong(0)
        pid = pnp_device_id or ""
        ret = cfg.CM_Locate_DevNodeW(ctypes.byref(devinst), pid, 0)
        if ret != 0:
            return f"устройство не найдено (CR={ret})"
        ret = cfg.CM_Disable_DevNode(devinst, None, None, 0)
        if ret != 0:
            return f"не удалось отключить (CR={ret})"
        time.sleep(2.0)
        ret = cfg.CM_Enable_DevNode(devinst, 0)
        if ret != 0:
            return f"отключено, но не включено (CR={ret}) — перетыкните флешку вручную"
        return "OK: USB-устройство перезапущено"
    except Exception as e:
        return f"ошибка: {e}"


def rescue_probe(drive_path, usb_pnpid, vid, nand_db, log_cb,
                 cancel_event=None, progress_cb=None):
    steps = []
    log_cb("Реанимация: пересброс USB-устройства...")
    r = reset_usb_port(usb_pnpid)
    steps.append(("Пересброс USB", r))
    log_cb(f"  → {r}")
    time.sleep(2.0)
    handle, err = open_device(drive_path)
    if handle is None:
        steps.append(("Открытие диска", f"нет доступа (Код {err}); переподключите флешку и повторите"))
        return steps, None, None, None
    try:
        log_cb("Реанимация: раскачка контроллера...")
        for i in range(3):
            if cancel_event is not None and cancel_event.is_set():
                steps.append(("Отмена", "остановлено на раскачке"))
                return steps, None, None, None
            send_raw_cdb(handle, [0x12, 0x00, 0x00, 0x00, 96, 0x00], 96,
                         timeout=30, retries=1)
            time.sleep(0.5)
        steps.append(("Раскачка", "3 команды INQUIRY отправлены"))
        if progress_cb:
            progress_cb(25, "Реанимация: раскачка готова")
        log_cb("Реанимация: опрос вендорных команд (быстрый режим)...")
        score, chip, flash, raw, src = probe_vendor_commands(
            handle, nand_db, vid, timeout=8, retries=2, retry_delay=0.3,
            progress_cb=progress_cb)
        steps.append(("Опрос пула", f"лучший ответ: «{src}» (score {score})" if src else "ответов нет"))
        if src:
            log_cb(f"  → ответ получен на команду «{src}», score {score}")
        if progress_cb:
            progress_cb(60, "Реанимация: пул опрошен")
        if cancel_event is not None and cancel_event.is_set():
            steps.append(("Отмена", "остановлено перед проверкой ёмкости"))
            return steps, chip, flash, raw
        log_cb("Реанимация: проверка секторов по всему объёму...")
        cap = check_real_capacity(handle, probe_pct=(5, 50, 95))
        steps.append(("Проверка ёмкости", f"заявлено {cap['claimed_gb']} GB — {cap['verdict']}"))
        for det in cap.get("details", []):
            log_cb(f"  → {det}")
        if progress_cb:
            progress_cb(100, "Реанимация: готово")
        return steps, chip, flash, raw
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def query_lowlevel(drive_path, vid, nand_db, claimed_gb=None):
    if not drive_path:
        return {"error": "Диск не привязан."}
    if not is_admin():
        return {"error": "Запустите программу от имени Администратора для чтения Flash ID и памяти NAND."}
    handle, err = open_device(drive_path)
    if handle is None:
        return {"error": f"Нет доступа к {drive_path} (Код: {err})."}
    try:
        inq = send_raw_cdb(handle, [0x12, 0x00, 0x00, 0x00, 96, 0x00], 96)
        if not inq:
            return {"error": "Устройство не ответило на SCSI INQUIRY."}
        v_id = inq[8:16].decode("ascii", errors="replace").strip()
        p_id = inq[16:32].decode("ascii", errors="replace").strip()
        p_rev = inq[32:36].decode("ascii", errors="replace").strip()
        vs_bytes = inq[36:56]
        fam_marker = detect_family_by_inquiry(inq)
        res = {
            "scsi_vendor": v_id, "scsi_product": p_id, "scsi_rev": p_rev,
            "vs_ascii": "".join(chr(b) if 32 <= b <= 126 else "." for b in vs_bytes),
            "chip": None, "flash": None, "fw": None, "dump": None,
            "probe": None, "capacity": None, "real_gb": None,
            "speed": None, "partitions": None,
            "inq_family": fam_marker,
        }

        def fam_rank(cmd_name):
            for fam, prefix in (("Phison", "Phison"), ("Silicon Motion (SMI)", "SMI"),
                                ("Alcor Micro", "Alcor"), ("Chipsbank", "Chipsbank"),
                                ("Innostor", "Innostor"), ("USBest", "USBest"),
                                ("Skymedi", "Skymedi"),
                                ("FirstChip / Yisheng", "FirstChip")):
                if fam_marker == fam and cmd_name.startswith(prefix):
                    return 0
            return 1

        order = list(VENDOR_CDB_POOL)
        order.sort(key=lambda x: fam_rank(x[0]))
        if vid in ("13FE", "0951", "05DC"):
            order.sort(key=lambda x: 0 if x[0].startswith("Phison") else 1)
        elif vid == "090C":
            order.sort(key=lambda x: 0 if x[0].startswith("SMI") else 1)
        elif vid == "058F":
            order.sort(key=lambda x: 0 if x[0].startswith("Alcor") else 1)
        elif vid in ("1E3D", "1287"):
            order.sort(key=lambda x: 0 if x[0].startswith("Chipsbank") else 1)
        elif vid == "1F75":
            order.sort(key=lambda x: 0 if x[0].startswith("Innostor") else 1)
        elif vid == "1307":
            order.sort(key=lambda x: 0 if x[0].startswith("USBest") else 1)
        elif vid == "0D49":
            order.sort(key=lambda x: 0 if x[0].startswith("Skymedi") else 1)
        elif vid == "346D":
            order.sort(key=lambda x: 0 if x[0].startswith(("FirstChip", "Захват")) else 1)
        order.sort(key=lambda x: 0 if x[0].startswith("Захват") else 1)

        best_score = 0
        for name, cdb, offsets in order:
            raw = send_raw_cdb(handle, cdb, 512, timeout=10, retries=3)
            if not raw:
                continue
            sc, chip, flash, _ = score_response(raw, nand_db, offsets)
            if sc <= best_score:
                continue
            best_score = sc
            res["dump"] = " ".join(f"{b:02X}" for b in raw[:128])
            res["probe"] = f"ответ получен на команду «{name}» (score {sc})"
            if chip:
                res["chip"] = chip
            if flash:
                res["flash"] = flash
            if not res["flash"] and name.startswith("Phison EC"):
                # Ответ Phison на 0xEC: Flash ID в типовых позициях —
                # перебираем смещения, как это делает ChipGenius.
                for off in (0x0E, 0x10, 0x14, 0x1C, 0x20, 0x2A, 0x30):
                    if len(raw) < off + 4:
                        continue
                    f = decode_flash_id(raw[off:off + 8], nand_db)
                    if f:
                        res["flash"] = f
                        res["flash"]["fl_line"] += (f" (Phison EC, смещение 0x{off:02X})")
                        break
            if (vid == "058F" or fam_marker == "Alcor Micro"):
                alcor_code = detect_alcor_chipcode(raw)
                if alcor_code:
                    if not res["chip"]:
                        res["chip"] = f"Alcor [чип-код {alcor_code}]"
                    if (res["flash"] and res["flash"].get("maker") == "GigaDevice"
                            and res["flash"].get("fid_hex", "").startswith("E5")):
                        res["flash"] = None  # это код контроллера, а не Flash ID памяти
            if name.startswith("Phison") and len(raw) > 0x96:
                res["fw"] = f"{raw[0x94]:02X}.{raw[0x95]:02X}.{raw[0x96]:02X}"
                if len(raw) > 0xA0 and raw[0xA0] in (0x01, 0xA5):
                    res["chip"] = f"{res['chip'] or 'Phison'} [Boot Mode]"
            if res["chip"] and res["flash"]:
                break

        if res["probe"] and not res["flash"]:
            res["probe"] += " — Flash ID контроллер в этом режиме не отдаёт; нужен MP-режим"

        try:
            r1, r2 = benchmark_read(handle)
            res["speed"] = (f"чтение: {r1:.1f} МБ/с (начало) / {r2:.1f} МБ/с (середина)"
                            if r1 and r2 else "чтение не замерить")
        except Exception:
            pass

        rc = read_capacity(handle)
        if rc:
            last_lba, block_size = rc
            real_bytes = (last_lba + 1) * block_size
            res["real_gb"] = round(real_bytes / (1024**3), 2)
            if claimed_gb and claimed_gb > 0:
                ratio = real_bytes / (claimed_gb * (1024**3))
                res["capacity_note"] = (
                    f"контроллер сообщает {res['real_gb']} GB против заявленных {claimed_gb} GB"
                    + (" — расхождение в разы, вероятен фейковый объём" if ratio < 0.8 else ""))

        if claimed_gb and claimed_gb > 0:
            res["capacity"] = check_real_capacity(handle)
        try:
            res["partitions"] = check_partitions(handle)
        except Exception:
            pass

        return res
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


# ---------- Парсеры ----------

def parse_usb_ids(text):
    vendors = {}
    ctrls = {}
    cur_vid = None
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        if not line.startswith("\t"):
            mv = re.match(r"^([0-9a-fA-F]{4})\s+(.+)$", line)
            if mv:
                cur_vid = mv.group(1).upper()
                vendors[cur_vid] = mv.group(2).strip()
        elif not line.startswith("\t\t") and cur_vid:
            md = re.match(r"^\t([0-9a-fA-F]{4})\s+(.+)$", line)
            if md:
                ctrls[f"{cur_vid}:{md.group(1).upper()}"] = md.group(2).strip()
    return vendors, ctrls


def parse_chipgenius_text(text):
    out = {}
    ctrl = re.search(
        r"Controller Part-Number[:\s]*([A-Za-z0-9/+\-.\[\]() ]+?)\s*-\s*F/W\s*([0-9A-Fa-f]+)",
        text)
    if ctrl:
        out["controller_part"] = ctrl.group(1).strip()
        out["fw"] = ctrl.group(2).strip()
    flash = re.search(
        r"Flash ID code[:\s]*([0-9A-F?]{4,})\s*-\s*(.+?)\s*-\s*"
        r"([0-9]+CE/[^\[\]]+)\s*\[([^\]]+)\]\s*->?\s*Total Capacity\s*=\s*([0-9.]+\s*[MG]B)",
        text)
    if flash:
        out["flash_id"] = flash.group(1).replace(" ", "").upper()
        out["flash_maker"] = flash.group(2).strip()
        out["flash_layout"] = flash.group(3).strip()
        out["flash_cell"] = flash.group(4).strip()
        out["flash_capacity"] = flash.group(5).strip()
        out["flash_line"] = (f"{flash.group(1)} - {flash.group(2).strip()} - "
                             f"{flash.group(3).strip()} [{flash.group(4).strip()}] "
                             f"-> Total Capacity = {flash.group(5).strip()}")
    return out


# ---------- Фоновый наблюдатель USB-шины ----------

class UsbWatcher(threading.Thread):
    def __init__(self, event_q):
        super().__init__(daemon=True)
        self.event_q = event_q
        self.stop_flag = threading.Event()
        self.seen = {}

    def run(self):
        if pythoncom:
            pythoncom.CoInitialize()
        c = None
        while not self.stop_flag.is_set():
            try:
                if c is None:
                    c = wmi.WMI()
                devs = c.Win32_PnPEntity(PNPClass="USB")
                current = {}
                for dev in devs:
                    did = dev.DeviceID or ""
                    mv = re.search(r"VID_([0-9A-Fa-f]{4})", did)
                    mp = re.search(r"PID_([0-9A-Fa-f]{4})", did)
                    if not mv or not mp:
                        continue
                    key = f"{mv.group(1).upper()}:{mp.group(1).upper()}"
                    current[key] = (dev.Name or "USB Device", did)
                for key, (name, did) in current.items():
                    if key not in self.seen:
                        self.seen[key] = time.time()
                        self.event_q.put(("подключено", key, name, did))
                    else:
                        self.seen[key] = time.time()
                for key in list(self.seen):
                    if key not in current:
                        self.event_q.put(("отвалилось", key, "", ""))
                        del self.seen[key]
            except Exception:
                c = None
            time.sleep(2.0)


# ---------- Досье для передачи на доработку ----------

def export_handoff_data(app):
    """Собирает всё нужное для удалённой доработки в один JSON."""
    try:
        report_all = "\n".join(app.format_report(d) for d in app.devices) \
                     if app.devices else "устройств нет"
    except Exception as e:
        report_all = f"ошибка отчёта: {e}"
    try:
        journal = app.journal.get("1.0", tk.END).strip().splitlines()[-200:]
    except Exception:
        journal = []
    db = app.db or {}
    return {
        "kind": "modern_chipgenius_handoff",
        "format": PATCH_FORMAT,
        "version": APP_VERSION,
        "admin": is_admin(),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "frozen": bool(getattr(sys, "frozen", False)),
        "python": sys.version.split()[0],
        "os": f"{os.name}/{sys.platform}",
        "devices_count": len(app.devices),
        "report": report_all,
        "journal_tail": journal,
        "db_summary": {
            "learned": db.get("learned", {}),
            "vendor_cdb": {k: len(v) for k, v in (db.get("vendor_cdb") or {}).items()},
            "controllers_count": len(db.get("controllers", {})),
            "updated_at": db.get("updated_at", 0),
        },
    }


def apply_patch_file(app, path):
    """Применяет файл обновления: базы — сразу, код — к исходнику с бэкапом."""
    report = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            patch = json.load(f)
        with open(path, "rb") as f:
            file_sha = hashlib.sha256(f.read()).hexdigest()
    except Exception as e:
        return [f"файл не читается: {e}"]
    report.append(f"SHA-256 файла обновления: {file_sha}")
    _want = (patch.get("sha256") or "").strip().lower()
    if _want and _want != file_sha:
        return [f"SHA-256 не совпал: ожидалось {_want}, фактически {file_sha} — "
                "файл повреждён или подменён, применение отменено"]
    if patch.get("kind") != "modern_chipgenius_patch":
        return ["это не файл обновления Modern ChipGenius (нет kind=modern_chipgenius_patch)"]
    if patch.get("format", 0) > PATCH_FORMAT:
        return [f"формат патча {patch.get('format')} новее поддерживаемого ({PATCH_FORMAT}) — "
                "сначала обновите программу"]
    report.append(f"патч для версии: {patch.get('target_version', 'любая')}, "
                  f"описание: {patch.get('description', '—')}")

    merges = patch.get("db") or {}
    if merges:
        merged = 0
        for section, items in merges.items():
            if not isinstance(items, dict):
                continue
            local = app.db.setdefault(section, {})
            for k, v in items.items():
                if local.get(k) != v:
                    local[k] = v
                    merged += 1
        if merged:
            app.save_db(app.db)
        report.append(f"базы: изменено записей {merged}")

    for name, target in (("chip_tools", CHIP_TOOLS_DB),
                         ("flash_ids", FLASH_ID_DB),
                         ("chip_info", CHIP_INFO_DB)):
        items = patch.get(name)
        if isinstance(items, dict):
            added = 0
            for k, v in items.items():
                if target.get(k) != v:
                    target[k] = v
                    added += 1
            if added:
                report.append(f"{name}: обновлено {added}")

    code_patches = patch.get("code_patches") or []
    if not code_patches:
        return report
    if getattr(sys, "frozen", False):
        report.append("кодовые правки пропущены: программа запущена из exe — "
                      "запустите chip_genius.py из исходников и повторите «Загрузить обновление»")
        return report
    src = os.path.join(get_app_dir(), "chip_genius.py")
    if not os.path.exists(src):
        return report + [f"исходник не найден: {src}"]
    with open(src, "r", encoding="utf-8") as f:
        code = f.read()
    backup = os.path.join(get_app_dir(),
                          time.strftime("chip_genius_backup_%Y%m%d_%H%M%S.py"))
    with open(backup, "w", encoding="utf-8") as f:
        f.write(code)
    report.append(f"бэкап исходника: {backup}")
    applied = 0
    for i, p in enumerate(code_patches, 1):
        find, replace = p.get("find"), p.get("replace")
        if not find or replace is None:
            report.append(f"правка {i}: пропуск (нет find/replace)")
            continue
        if find not in code:
            report.append(f"правка {i}: пропуск — фрагмент не найден "
                          "(возможно, уже применён или версия другая)")
            continue
        if code.count(find) > 1:
            report.append(f"правка {i}: пропуск — фрагмент встречается {code.count(find)} раз, "
                          "нужна однозначность")
            continue
        code = code.replace(find, replace)
        applied += 1
        report.append(f"правка {i}: применена — {p.get('note', '')}")
    if applied:
        with open(src, "w", encoding="utf-8") as f:
            f.write(code)
        try:
            compile(code, src, "exec")
            report.append(f"применено правок: {applied}; синтаксис проверен — OK. "
                          "Перезапустите программу (или пересоберите exe).")
        except SyntaxError as e:
            with open(backup, "r", encoding="utf-8") as bf:
                with open(src, "w", encoding="utf-8") as f:
                    f.write(bf.read())
            report.append(f"синтаксическая ошибка после правок: {e} — "
                          f"исходник ОТКАЧЕН из {backup}")
    else:
        report.append("кодовых правок применено: 0")
    return report
# ---------- Приложение ----------

class ModernChipGenius:
    def __init__(self, root):
        self.root = root
        badge = "[Администратор]" if is_admin() else "[Обычный режим]"
        self.root.title(f"Modern ChipGenius v{APP_VERSION} {badge}")
        self.root.geometry("1200x900")
        self.root.minsize(1000, 700)
        self.db = self.load_db()
        self.devices = []
        self.watch_queue = queue.Queue()
        self.scanning = False
        self.cancel_event = threading.Event()
        self.capturing = False
        self.cdb_dict = {}
        self.capture_thread = None
        self.btn_map = {}
        self.probe_gen = 0
        self.live_feed_count = 0
        self._last_progress_text = None
        self._last_scan_time = 0.0
        self._scan_pending = False
        self.build_ui()
        self.load_captured_cdb()
        self.watcher = UsbWatcher(self.watch_queue)
        self.watcher.start()
        self.poll_watch_queue()
        self.safe_scan()
        self.safe_auto_updates()

    # ---------- База ----------

    def load_db(self):
        if not os.path.exists(DB_FILENAME):
            self.save_db(DEFAULT_DATABASE)
            return dict(DEFAULT_DATABASE)
        try:
            with open(DB_FILENAME, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return dict(DEFAULT_DATABASE)
        for k, v in DEFAULT_DATABASE.items():
            data.setdefault(k, v)
        return data

    def save_db(self, db, touch=False):
        if touch:
            db["updated_at"] = int(time.time())
        try:
            with open(DB_FILENAME, "w", encoding="utf-8") as f:
                json.dump(db, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
        try:
            self.root.after(0, self.refresh_db_status)
        except Exception:
            pass

    def db_age_days(self):
        ts = self.db.get("updated_at", 0)
        return (time.time() - ts) / 86400 if ts else None

    def refresh_db_status(self):
        days = self.db_age_days()
        txt = "База: не обновлялась" if days is None else f"База: {int(days)} дн. назад"
        if hasattr(self, "lbl_status"):
            self.lbl_status.config(text=txt)

    def load_captured_cdb(self):
        cap = self.db.get("vendor_cdb", {})
        for key, lst in cap.items():
            if not isinstance(lst, list):
                continue
            for i, c in enumerate(lst):
                cdb = c.get("cdb")
                if isinstance(cdb, list) and cdb:
                    VENDOR_CDB_POOL.append((f"Захват {key} #{i + 1}", cdb, (0,)))
        if cap:
            self.journal_write(f"Захваченные команды загружены из базы: {len(cap)} привязок")

    # ---------- Защищённый старт ----------

    def safe_scan(self):
        try:
            self.scan()
        except Exception as e:
            self.journal_write(f"Ошибка первичного сканирования: {e}")

    def safe_auto_updates(self):
        try:
            self.auto_check_updates()
        except Exception as e:
            self.journal_write(f"Автопроверка базы пропущена: {e}")

    # ---------- Обновление базы ----------

    def auto_check_updates(self):
        days = self.db_age_days()
        if days is None or days >= UPDATE_INTERVAL_DAYS:
            self.update_db_online(silent=True)

    def update_db_online(self, silent=False):
        if hasattr(self, "btn_upd"):
            self.btn_upd.config(state=tk.DISABLED, text="Загрузка...")
        threading.Thread(target=self._download_worker, args=(silent,), daemon=True).start()

    def _download_worker(self, silent):
        report = []
        try:
            text = fetch_url_text(USB_IDS_URL)
            vendors, ctrls = parse_usb_ids(text)
            self.db["vendors"].update(vendors)
            merged = 0
            for k, v in ctrls.items():
                if k not in self.db["controllers"]:
                    self.db["controllers"][k] = v
                    merged += 1
            report.append(f"USB VID/PID: +{merged}")
        except Exception as e:
            if not silent:
                report.append(f"usb-ids: ошибка ({e})")
        try:
            remote = json.loads(fetch_url_text(REMOTE_DB_URL))
            for section in ("controllers", "nand_vendors", "chip_info", "firmware_links"):
                remote_section = remote.get(section)
                if not remote_section:
                    continue
                local = self.db.setdefault(section, {})
                added = 0
                for k, v in remote_section.items():
                    if local.get(k) != v:
                        if k not in local:
                            added += 1
                        local[k] = v
                report.append(f"{section}: +{added}")
            remote_flash = remote.get("flash_ids")
            if isinstance(remote_flash, dict):
                added = 0
                for k, v in remote_flash.items():
                    if FLASH_ID_DB.get(k) != v:
                        if k not in FLASH_ID_DB:
                            added += 1
                        FLASH_ID_DB[k] = v
                if added:
                    report.append(f"flash_ids: +{added}")
            remote_tools = remote.get("chip_tools")
            if isinstance(remote_tools, dict):
                added = 0
                for k, v in remote_tools.items():
                    if CHIP_TOOLS_DB.get(k) != v:
                        if k not in CHIP_TOOLS_DB:
                            added += 1
                        CHIP_TOOLS_DB[k] = v
                if added:
                    report.append(f"chip_tools: +{added}")
        except Exception:
            pass
        self.save_db(self.db, touch=True)
        self.root.after(0, lambda: self._update_done(report, silent))

    def _update_done(self, report, silent):
        if hasattr(self, "btn_upd"):
            self.btn_upd.config(state=tk.NORMAL, text="Обновить базу")
        self.refresh_db_status()
        self.safe_scan()
        if silent:
            if report:
                self.journal_write("База обновлена: " + "; ".join(report))
        else:
            msg = "\n".join(report) if report else "Не удалось получить данные."
            messagebox.showinfo("Обновление базы", msg)

    # ---------- Прогресс ----------

    def set_progress(self, pct, text=""):
        def upd():
            try:
                self.progress["value"] = max(0, min(100, pct))
                if text:
                    self.progress_lbl.config(text=text)
                    if text != self._last_progress_text:
                        self._last_progress_text = text
                        self.journal_write(text)
            except Exception:
                pass
        self.root.after(0, upd)

    def reset_progress(self):
        self.root.after(0, lambda: (self.progress.config(value=0),
                                    self.progress_lbl.config(text="")))

    # ---------- Журнал + живой поток в чёрное окно ----------

    def journal_write(self, line):
        ts = time.strftime("%H:%M:%S")
        txt_line = f"[{ts}] {line}"
        try:
            self.journal.insert(tk.END, txt_line + "\n")
            self.journal.see(tk.END)
        except Exception:
            pass
        # Живой дублирующий поток в чёрное окно: видно всё в реальном времени
        try:
            self.txt.insert(tk.END, txt_line + "\n")
            self.txt.see(tk.END)
            self.live_feed_count += 1
            if self.live_feed_count >= 400:
                self.txt.delete("1.0", tk.END)
                self.live_feed_count = 0
        except Exception:
            pass
        log_file(line)

    def poll_watch_queue(self):
        need_scan = False
        try:
            while True:
                kind, key, name, did = self.watch_queue.get_nowait()
                self.journal_write(f"{kind}: {key} — {name or 'устройство ушло'}")
                if kind == "подключено":
                    hist = self.db.setdefault("watch_history", {})
                    hist[key] = {"name": name, "last_seen": time.strftime("%Y-%m-%d %H:%M:%S")}
                    need_scan = True
        except queue.Empty:
            pass
        if need_scan and not self.scanning:
            now = time.time()
            if now - self._last_scan_time < 10:
                # Мигающие флешки переподключаются каждые 10–30 секунд:
                # без паузы каждый цикл запускает полный скан и подвешивает систему.
                self._scan_pending = True
            else:
                self._last_scan_time = now
                self._scan_pending = False
                self.save_db(self.db)
                self.safe_scan()
        elif self._scan_pending and not self.scanning:
            if time.time() - self._last_scan_time >= 10:
                self._last_scan_time = time.time()
                self._scan_pending = False
                self.save_db(self.db)
                self.safe_scan()
        self.root.after(300, self.poll_watch_queue)

    # ---------- Кнопки с подсветкой и подсказками ----------

    def _mkbtn(self, parent, text, cmd):
        b = tk.Button(parent, text=text, font=("Segoe UI", 9), relief="raised",
                      padx=8, pady=3, bg="#f0f0f0", activebackground="#f0f0f0",
                      command=lambda: self._press(text, cmd))
        b.pack(side=tk.LEFT, padx=3)
        self.btn_map[text] = b
        tip = TOOLTIPS.get(text)
        if tip:
            ToolTip(b, tip)
        return b

    def _press(self, text, cmd):
        for t, b in self.btn_map.items():
            b.config(bg="#f0f0f0", activebackground="#f0f0f0")
        self.btn_map[text].config(bg="#ffd77a", activebackground="#ffd77a")
        cmd()

    # ---------- Захват вендорных команд ----------

    def capture_commands(self):
        if self.capturing:
            messagebox.showinfo("Уже идёт", "Захват запущен — нажмите «Стоп всех процессов» для завершения.")
            return
        pipes = find_usbpcap_devices()
        if not pipes:
            messagebox.showwarning(
                "USBPcap не найден",
                "Установите USBPcap (идёт с Wireshark) и перезапустите программу.\n\n"
                "Как пользоваться:\n1. Подключите флешку.\n2. Нажмите «Захват команд».\n"
                "3. Запустите MP-утилиту и нажмите в ней Scan.\n"
                "4. «Стоп всех процессов» — программа покажет вендорные команды.")
            return
        self.cancel_event.clear()
        self.cdb_dict = {}
        self.capturing = True
        self.capture_thread = threading.Thread(
            target=capture_worker, args=(pipes[0], self.cdb_dict,
                                         self.cancel_event, self.journal_write),
            daemon=True)
        self.capture_thread.start()
        self.journal_write(f"Захват запущен на {pipes[0]} — запустите MP-утилиту и нажмите в ней Scan")

    def finish_capture(self):
        self.capturing = False
        items = sorted(self.cdb_dict.items(), key=lambda kv: -kv[1]["count"])
        if not items:
            messagebox.showinfo(
                "Захват команд",
                "Вендорных команд не найдено.\n\nПроверьте: запускалась ли MP-утилита и её Scan;\n"
                "тот ли USBPcap-канал (другой USB-порт + повторный захват).")
            return
        listing = "\n".join(
            f"{i + 1}. {' '.join(f'{b:02X}' for b in cdb)}  ×{info['count']} (перв.: {info['first']})"
            for i, (cdb, info) in enumerate(items[:12]))
        choice = simpledialog.askstring(
            "Захват команд",
            f"Найдены вендорные команды:\n{listing}\n\n"
            "Введите номера для сохранения (например: 1,3). Отмена — не сохранять:",
            parent=self.root)
        if not choice:
            return
        key = simpledialog.askstring(
            "Привязка команд",
            "VID:PID для этих команд (Enter — общий пул):",
            parent=self.root) or "общий"
        lst = self.db.setdefault("vendor_cdb", {}).setdefault(key, [])
        saved = 0
        for n in re.split(r"[,\s]+", choice.strip()):
            if not n.isdigit():
                continue
            idx = int(n) - 1
            if 0 <= idx < len(items):
                cdb = list(items[idx][0])
                lst.append({"cdb": cdb, "added": time.strftime("%Y-%m-%d %H:%M:%S")})
                VENDOR_CDB_POOL.append((f"Захват {key} #{len(lst)}", cdb, (0,)))
                saved += 1
        self.save_db(self.db)
        self.journal_write(f"Сохранено вендорных команд для {key}: {saved}")

    def stop_all(self):
        if self.capturing:
            self.cancel_event.set()
            if self.capture_thread:
                self.capture_thread.join(timeout=3.0)
            self.finish_capture()
            return
        self.cancel_event.set()
        self.journal_write("Стоп: запрос отмены активных процедур...")

    def stop_everything(self):
        if self.capturing:
            self.stop_all()
            return
        self.cancel_event.set()
        self.journal_write("Стоп всех процессов: отмена активных операций запрошена.")
        self.set_statusbar("Все операции остановлены")

    # ---------- История устройства ----------

    def save_snapshot(self, dev, source="авто"):
        serial = dev.get("serial", "")
        if not serial or serial in ("Нет", "Системный ID", ""):
            return
        ll = dev.get("ll") or {}
        learned = dev.get("learned") or {}
        snap = {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "source": source,
            "controller": (learned.get("controller_part") or ll.get("chip") or dev.get("chip") or "—"),
            "flash_id": (learned.get("flash_id")
                         or (ll.get("flash") or {}).get("fid_hex", "").replace(" ", "") or "—"),
            "real_gb": ll.get("real_gb"),
            "speed": ll.get("speed"),
            "capacity": (ll.get("capacity") or {}).get("verdict"),
        }
        hist = self.db.setdefault("history", {}).setdefault(serial, [])
        if hist and all(hist[-1].get(k) == v for k, v in snap.items() if k != "time"):
            return
        hist.append(snap)
        if len(hist) > 50:
            del hist[:len(hist) - 50]
        self.save_db(self.db)

    def show_history(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        serial = dev.get("serial", "")
        hist = self.db.get("history", {}).get(serial, [])
        if not hist:
            messagebox.showinfo(
                "История устройства",
                f"Для серийника «{serial}» истории пока нет.\n\n"
                "Снимки сохраняются автоматически при завершении операций. "
                "Каждая запись фиксирует контроллер, Flash ID, объём и скорость — "
                "так видно, что изменилось после перепрошивания.")
            return
        lines = [f"История флешки «{serial}» — {len(hist)} записей:", ""]
        for h in reversed(hist):
            lines.append(f"[{h['time']}] ({h['source']})")
            lines.append(f"  Контроллер : {h.get('controller', '—')}")
            lines.append(f"  Flash ID   : {h.get('flash_id', '—')}")
            if h.get("real_gb"):
                lines.append(f"  Объём      : {h['real_gb']} GB")
            if h.get("speed"):
                lines.append(f"  Скорость   : {h['speed']}")
            if h.get("capacity"):
                lines.append(f"  Ёмкость    : {h['capacity']}")
            lines.append("")
        messagebox.showinfo("История устройства", "\n".join(lines))
        self.journal_write(f"История устройства «{serial}»: {len(hist)} записей")

    # ---------- Тест поверхности ----------

    def surface_test_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска", "Устройство не привязано к диску — тестировать нечего.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор",
                                   "Тест поверхности требует прав Администратора.")
            return
        if not messagebox.askyesno(
                "Полный тест поверхности",
                f"Диск: {disk['model']} ({disk_gb_label(disk)})\n\n"
                "Тест только читает диск — данные НЕ трогаются.\n"
                "Считает сбойные секторы, процент живой памяти и зоны сбоев.\n\n"
                "Запустить? (на медленной флешке может идти часами; «Стоп всех процессов» прерывает)"):
            return
        self.cancel_event.clear()
        self.reset_progress()

        def work():
            handle, err = open_device(disk["id"])
            if handle is None:
                self.journal_write(f"Тест поверхности: нет доступа (Код {err})")
                self.root.after(0, self.reset_progress)
                return
            try:
                res = surface_scan(handle, cancel_event=self.cancel_event,
                                   progress_cb=self.set_progress, log_cb=self.journal_write)
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
            if dev.get("ll") is None:
                dev["ll"] = {}
            dev["ll"]["surface"] = res
            self.save_snapshot(dev, "тест поверхности")

            def done():
                self.journal_write(f"Тест поверхности завершён: {res.get('verdict', '—')}")
                self.reset_progress()
                self.on_select()
            self.root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    # ---------- Быстрая проверка здоровья ----------

    def quick_check_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска", "Устройство не привязано к диску — проверять нечего.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор",
                                   "Проверка здоровья требует прав Администратора.")
            return
        if not messagebox.askyesno(
                "Проверка здоровья памяти",
                f"Диск: {disk['model']} ({disk_gb_label(disk)})\n\n"
                "Быстрый тест: 16 точек по 2 МБ по всему объёму.\n"
                "Только чтение — данные НЕ трогаются.\n"
                "Займёт 1–3 минуты (полный тест поверхности — часы).\n\n"
                "Запустить?"):
            return
        self.cancel_event.clear()
        self.reset_progress()

        def work():
            handle, err = open_device(disk["id"])
            if handle is None:
                self.journal_write(f"Проверка здоровья: нет доступа (Код {err})")
                self.root.after(0, self.reset_progress)
                return
            try:
                res = quick_health_check(handle, cancel_event=self.cancel_event,
                                         progress_cb=self.set_progress,
                                         log_cb=self.journal_write)
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
            tool, _ = recommend_mptool(dev["vid"], dev.get("chip", ""), dev["pid"])
            h = res.get("health_pct", 0)
            sp = res.get("speed", 0)
            if "samples" not in res or not res.get("samples"):
                rec = ("тест не выполнен — объём не определён: флешка в Boot Mode "
                       "(нужна прошивка MP-утилитой) или диск не отвечает")
            elif res.get("stopped"):
                rec = "тест прерван — запустите снова для полного вердикта"
            elif h >= 99.5 and res["bad_samples"] == 0:
                rec = "память живая — перепрошивать НЕ нужно, флешка не доживает"
                if sp and sp < 5:
                    rec += (f"; но скорость {sp} МБ/с ниже нормы для USB 2.0 (5–30 МБ/с) — "
                            f"перепрошивка в {tool} может вернуть скорость, "
                            "если у памяти ещё есть запас")
            elif h >= 95:
                rec = (f"ПЕРЕПРОШИВАТЬ стоит: найдено сбойных точек {res['bad_samples']} из "
                       f"{res['samples']}. Утилита {tool} переметит плохие блоки — "
                       "после прошивки флешка прослужит ещё долго")
            elif h >= 80:
                rec = (f"перепрошивка в {tool} может помочь частично: деградация памяти заметна "
                       f"({100 - h}% точек сбойные). После прошивки повторите проверку — "
                       "если сбойные блоки растут, флешка доживает")
            else:
                rec = (f"перепрошивка вряд ли поможет: {100 - h}% проверенных точек сбойные. "
                       "Память доживает — скопируйте данные и готовьте флешку к списанию")
            res["recommendation"] = rec
            res["tool_hint"] = tool
            if dev.get("ll") is None:
                dev["ll"] = {}
            dev["ll"]["quick"] = res
            self.save_snapshot(dev, "проверка здоровья")

            def done():
                self.journal_write(f"Проверка здоровья: {res.get('health_pct', '—')}% живых, "
                                   f"{res.get('speed', '—')} МБ/с — вердикт в отчёте")
                self.reset_progress()
                self.on_select()
            self.root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    # ---------- Тест скорости записи ----------


    def fake_check_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска", "Устройство не привязано к диску — проверять нечего.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор",
                                   "Проверка на поделку требует прав Администратора.")
            return
        r = messagebox.askyesnocancel(
            "Проверка на поделку",
            f"Диск: {disk['model']} ({disk_gb_label(disk)})\n\n"
            "ВНИМАНИЕ: тест ПЕРЕЗАПИСЫВАЕТ маркеры на носитель —\n"
            "данные будут уничтожены.\n\n"
            "Да — быстрый режим: 28 проб по объёму (минуты);\n"
            "Нет — полный режим: запись всего объёма, как H2testw (часы);\n"
            "Отмена — выйти.")
        if r is None:
            return
        full = (r is False)
        self.cancel_event.clear()
        self.reset_progress()
        self.journal_write("Проверка на поделку: запуск " +
                           ("полного режима (весь объём)" if full else "быстрого режима (28 проб)"))

        def work():
            handle, err = open_device(disk["id"])
            if handle is None:
                self.journal_write(f"Проверка на поделку: нет доступа (Код {err})")
                self.root.after(0, self.reset_progress)
                return
            try:
                total = get_disk_size(handle)
                if not total or total <= 0:
                    cap = read_capacity(handle)
                    if cap:
                        total = (cap[0] + 1) * cap[1]
                if not total or total <= 0:
                    self.journal_write("Проверка на поделку: объём не определён — носитель не отвечает")
                    self.root.after(0, self.reset_progress)
                    return
                res = fake_capacity_test(handle, total, full=full,
                                         progress_cb=self.set_progress,
                                         log_cb=self.journal_write,
                                         cancel=self.cancel_event)
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
            if dev.get("ll") is None:
                dev["ll"] = {}
            flash_line = (dev["ll"].get("flash") or {}).get("fl_line", "") or ""
            m = re.search(r"Total Capacity\s*=\s*([\d.]+)\s*GB", flash_line)
            if m:
                res["flash_gb"] = float(m.group(1))
            dev["ll"]["cf_check"] = res
            self.save_snapshot(dev, "проверка на поделку")

            def done():
                self.journal_write(f"Проверка на поделку: {res.get('verdict', 'готово')}")
                self.on_select()
            self.root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    def write_test_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска", "Устройство не привязано к диску — тестировать нечего.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор",
                                   "Тест записи требует прав Администратора.")
            return
        if not messagebox.askyesno(
                "Тест скорости записи",
                f"Диск: {disk['model']} ({disk_gb_label(disk)})\n\n"
                "ВНИМАНИЕ: тест ПЕРЕЗАПИСЫВАЕТ 128 МБ нулями\n"
                "(64 МБ в начале и 64 МБ в середине диска).\n"
                "Файлы в этих местах будут уничтожены.\n\n"
                "Покажет реальную скорость записи — главный признак фейка.\n\n"
                "Запустить?"):
            return
        self.cancel_event.clear()
        self.reset_progress()

        def work():
            handle, err = open_device(disk["id"])
            if handle is None:
                self.journal_write(f"Тест записи: нет доступа (Код {err})")
                self.root.after(0, self.reset_progress)
                return
            try:
                self.journal_write("Тест записи: запись 64 МБ в начало и середину (SCSI WRITE)...")
                r = benchmark_write(handle)
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
            if r:
                w1, w2 = r
                if dev.get("ll") is None:
                    dev["ll"] = {}
                _r = explain_sense()
                dev["ll"]["write_speed"] = (
                    f"запись: {w1} МБ/с (начало) / {w2} МБ/с (середина)"
                    if w1 and w2 else
                    "запись не идёт — контроллер отклонил WRITE" +
                    (f": {_r}" if _r else ""))
                self.save_snapshot(dev, "тест записи")

                def done():
                    self.journal_write(f"Тест записи: {dev['ll']['write_speed']}")
                    self.reset_progress()
                    self.on_select()
                self.root.after(0, done)
            else:
                self.root.after(0, lambda: (self.journal_write("Тест записи: размер не определён"),
                                            self.reset_progress()))

        threading.Thread(target=work, daemon=True).start()

    # ---------- Извлечь накопитель ----------

    def eject_device_handler(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор", "Извлечение требует прав Администратора.")
            return
        letters = [v["drive"] for v in dev.get("volumes", [])]
        if not messagebox.askyesno(
                "Извлечь накопитель",
                f"Устройство: {dev['name']}"
                + (f" (том {', '.join(letters)})" if letters else "")
                + "\n\nWindows запишет кэш на флешку и отключит её —"
                  " после этого её можно вынимать без риска потерять файлы.\n\n"
                "Извлечь?"):
            return
        if dev.get("ll") is None:
            dev["ll"] = {}
        dev["ll"]["eject"] = []
        ejected = eject_volumes(letters)
        if ejected:
            dev["ll"]["eject"].append(("Тома", f"безопасно отцеплены: {', '.join(ejected)}"))
            self.journal_write(f"Извлечение: тома {', '.join(ejected)} отцеплены")
        ok, msg = eject_usb_device(dev["did"])
        dev["ll"]["eject"].append(("USB-устройство", msg))
        self.journal_write(f"Извлечение: {msg}")
        if not ok and not ejected:
            messagebox.showwarning("Извлечь накопитель",
                                   "Windows не дала извлечь устройство.\n"
                                   "Закройте все окна и программы, работающие с флешкой, и повторите.")
        self.on_select()

    # ---------- Восстановление тома ----------

    def recover_volume_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска", "Устройство не привязано к диску — восстанавливать нечего.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор",
                                   "Восстановление требует прав Администратора.")
            return
        if not messagebox.askyesno(
                "Восстановление тома",
                f"Диск: {disk['model']} ({disk_gb_label(disk)})\n\n"
                "ВНИМАНИЕ: diskpart очистит таблицу разделов.\n"
                "Если на флешке нужны данные — сначала «Спасение файлов»!\n\n"
                "После очистки будет создан раздел и быстрое форматирование exFAT.\n\n"
                "Продолжить?"):
            return
        self.cancel_event.clear()
        self.reset_progress()

        def work():
            steps = recover_volume(disk.get("index"), self.journal_write,
                                   cancel_event=self.cancel_event,
                                   progress_cb=self.set_progress)
            if dev.get("ll") is None:
                dev["ll"] = {}
            dev["ll"]["recovery"] = steps
            self.save_snapshot(dev, "восстановление тома")

            def done():
                self.journal_write("Восстановление тома завершено — отчёт обновлён.")
                self.reset_progress()
                self.safe_scan()
                self.on_select()
            self.root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    # ---------- Проверить и подключить том ----------

    def reconnect_volume_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска", "Устройство не привязано к диску.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор", "Процедура требует прав Администратора.")
            return
        if not messagebox.askyesno(
                "Проверить и подключить том",
                "Данные НЕ трогаются. Программа:\n"
                "1. Проверит, что MBR и загрузочник на месте после починки.\n"
                "2. Согласует размер раздела с длиной тома из загрузочника.\n"
                "3. Скажет Windows переподключить том и назначить букву.\n\n"
                "Запустить?"):
            return

        def work():
            steps = rescan_and_attach(disk.get("index"), disk["id"], self.journal_write)
            if dev.get("ll") is None:
                dev["ll"] = {}
            dev["ll"]["attach"] = steps
            self.save_snapshot(dev, "подключение тома")

            def done():
                self.journal_write("Проверка тома завершена — отчёт обновлён.")
                self.on_select()
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    # ---------- Починка загрузочного сектора ----------

    def fix_boot_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска", "Устройство не привязано к диску.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор", "Починка требует прав Администратора.")
            return
        if not messagebox.askyesno(
                "Починка загрузчика",
                "Данные НЕ удаляются.\n\n"
                "1. Первые 16 секторов сохраняются в boot_backup_*.bin\n"
                "2. Если MBR цел — загрузочник тома восстанавливается из копии (база+6/база+12).\n"
                "3. Если MBR стёрт или содержит мусорную запись — программа ищет живой загрузочник\n"
                "   на типовых LBA (2048 и др.) и пересоздаёт MBR поверх него.\n\n"
                "Продолжить?"):
            return

        def work():
            steps = fix_fat_boot_sector(disk["id"], self.journal_write)
            if dev.get("ll") is None:
                dev["ll"] = {}
            dev["ll"]["boot_fix"] = steps
            self.save_snapshot(dev, "починка загрузочника")

            def done():
                self.journal_write("Починка загрузочника завершена — переподключите флешку.")
                self.on_select()
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    # ---------- Возврат загрузчика из бэкапа ----------

    def restore_boot_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска", "Устройство не привязано к диску.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор", "Возврат требует прав Администратора.")
            return
        if not messagebox.askyesno(
                "Вернуть загрузчик из бэкапа",
                "Секторы 0–15 будут перезаписаны из последнего boot_backup_*.bin —\n"
                "того состояния, что было ДО последней починки.\n\n"
                "Файлы не затрагиваются. Продолжить?"):
            return

        def work():
            steps = restore_boot_backup(disk["id"], self.journal_write)
            if dev.get("ll") is None:
                dev["ll"] = {}
            dev["ll"]["boot_restore"] = steps
            self.save_snapshot(dev, "возврат загрузчика из бэкапа")

            def done():
                self.journal_write("Возврат из бэкапа завершён — переподключите флешку.")
                self.on_select()
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    # ---------- Спасение файлов ----------

    def carve_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска", "Устройство не привязано к диску.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор", "Спасение требует прав Администратора.")
            return
        out_dir = filedialog.askdirectory(title="Куда сохранять найденные файлы")
        if not out_dir:
            return
        full = messagebox.askyesno(
            "Спасение файлов",
            f"Сохранять в: {out_dir}\n\n"
            "При скорости 1–5 МБ/с первые 2 ГБ занимают 10–30 минут,\n"
            "весь диск — часы. «Стоп всех процессов» прерывает в любой момент.\n\n"
            "«Да» — сканировать ВЕСЬ диск, «Нет» — первые 2 ГБ.")
        limit = None if full else 2 * (1024**3)
        self.cancel_event.clear()
        self.reset_progress()

        def work():
            handle, err = open_device(disk["id"])
            if handle is None:
                self.journal_write(f"Спасение: нет доступа (Код {err})")
                self.root.after(0, self.reset_progress)
                return
            try:
                res = carve_files(handle, out_dir, limit,
                                  cancel_event=self.cancel_event,
                                  progress_cb=self.set_progress,
                                  log_cb=self.journal_write)
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
            if dev.get("ll") is None:
                dev["ll"] = {}
            dev["ll"]["carve"] = res

            def done():
                self.journal_write(f"Спасение завершено: найдено файлов: {res.get('saved', 0)} "
                                   f"→ {out_dir}")
                self.reset_progress()
                self.on_select()
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    # ---------- Запомнить/забыть устройство ----------

    def learn_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        key = f"{dev['vid']}:{dev['pid']}"
        serial = dev.get("serial", "")
        if serial in ("Нет", "Системный ID", ""):
            serial = simpledialog.askstring(
                "Серийный номер",
                "У этой флешки серийный номер не читается.\n"
                "Введите любую метку для неё (например: синяя SanDisk):",
                parent=self.root)
            if not serial:
                return
        learned = self.db.setdefault("learned", {})
        existing = learned.get(serial) or learned.get(key)
        if existing:
            if not messagebox.askyesno("Уже есть",
                                       f"Для устройства «{serial}» уже сохранены данные:\n"
                                       f"{existing.get('controller_part', '')}\n\nОбновить?"):
                return
        paste = simpledialog.askstring(
            "Вставка из ChipGenius",
            "Вставьте строки из ChipGenius (можно обе):\n\n"
            "Controller Part-Number: SC908SN/AU6989SN [E512] - F/W FF00\n"
            "Flash ID code: 8984643C - Intel PF29F32B08MCMFS - 3CE/Single Channel "
            "[MLC-16K] -> Total Capacity = 48GB\n\n"
            "Поля заполнятся автоматически. «Отмена» — вводить вручную.",
            parent=self.root)
        parsed = parse_chipgenius_text(paste or "")
        controller_vendor = simpledialog.askstring(
            "Контроллер", "Производитель контроллера (например: Alcor Micro):",
            initialvalue="Alcor Micro" if "AU" in (parsed.get("controller_part", "") or "") else "",
            parent=self.root)
        if controller_vendor is None:
            return
        controller_part = simpledialog.askstring(
            "Контроллер", "Парт-номер с чип-кодом (например: SC908SN/AU6989SN [E512]):",
            initialvalue=parsed.get("controller_part", ""),
            parent=self.root)
        if controller_part is None:
            return
        fw = simpledialog.askstring(
            "Прошивка", "Версия прошивки F/W (например: FF00):",
            initialvalue=parsed.get("fw", ""),
            parent=self.root) or ""
        flash_id = simpledialog.askstring(
            "Flash ID", "Flash ID код с чипа памяти (например: 8984643C):",
            initialvalue=parsed.get("flash_id", ""),
            parent=self.root) or ""
        learned.pop(key, None)
        learned[serial] = {
            "vidpid": key,
            "controller_vendor": controller_vendor.strip(),
            "controller_part": controller_part.strip(),
            "fw": fw.strip(),
            "flash_id": flash_id.strip().replace(" ", "").upper(),
            "flash_line": parsed.get("flash_line", ""),
        }
        try:
            self.save_db(self.db)
            dev["learned"] = learned[serial]
            dev["serial"] = serial
            self.save_snapshot(dev, "запомнено вручную")
            self.safe_scan()
            messagebox.showinfo("Запомнено", f"Сохранено для устройства «{serial}».")
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))

    def forget_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        serial = dev.get("serial", "")
        key = f"{dev['vid']}:{dev['pid']}"
        learned = self.db.get("learned", {})
        target = serial if serial in learned else key
        if target not in learned:
            messagebox.showinfo("Нет записи", f"Для «{target}» сохранённых данных нет.")
            return
        if not messagebox.askyesno("Забыть устройство",
                                   f"Удалить сохранённые данные для «{target}»?"):
            return
        del learned[target]
        self.save_db(self.db)
        self.safe_scan()
        self.journal_write(f"Удалена запись: {target}")

    # ---------- Маркировка чипов ----------

    def _get_marking_image(self, parent):
        """Возвращает PhotoImage с картинкой-примером или None.

        Порядок: кэш на диске -> скачивание. Любая ошибка даёт None:
        диалог остаётся текстовым и не падает."""
        # 1. Кэш: если файл уже скачан, читаем его
        if os.path.isfile(MARKING_IMAGE_PATH):
            try:
                return tk.PhotoImage(file=MARKING_IMAGE_PATH)
            except Exception:
                pass  # файл битый — попробуем перекачать
        # 2. Скачивание
        try:
            os.makedirs(os.path.dirname(MARKING_IMAGE_PATH), exist_ok=True)
            req = urllib.request.Request(
                MARKING_IMAGE_URL,
                headers={"User-Agent": "Mozilla/5.0 (ModernChipGenius)"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = r.read()
            with open(MARKING_IMAGE_PATH, "wb") as f:
                f.write(data)
            return tk.PhotoImage(data=data)
        except Exception:
            return None

    def show_marking_guide(self):
        sel = self.tree.selection()
        family = "Неизвестно"
        if sel:
            try:
                dev = self.devices[int(sel[0])]
                _v, fam = assess_vid(dev["vid"], dev["pid"], dev["name"],
                                     self.db.get("controllers", {}))
                if fam:
                    family = fam
            except (ValueError, IndexError):
                pass
        g = MARKING_GUIDE.get(family, MARKING_GUIDE["Неизвестно"])

        # --- своё окно вместо messagebox (messagebox картинки не умеет) ---
        win = tk.Toplevel(self.root)
        win.title(f"Маркировка чипов — {family}")
        win.resizable(False, False)
        frame = ttk.Frame(win, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)

        txt = ("Вскройте корпус флешки (защёлки по бокам) и найдите два чипа:\n\n"
               f"КОНТРОЛЛЕР:\n{g['controller']}\n\n"
               f"ПАМЯТЬ (NAND):\n{g['nand']}\n\n"
               f"ЧТО ДЕЛАТЬ:\n{g['action']}\n\n"
               "ПРОВЕРКА ПО БАЗЕ:\n"
               f"{BESTFREE_REPAIR_URL}\n"
               "Карточки вида: FLASH VENDOR / MODEL / VID / PID /\n"
               "CHIP VENDOR / CONTROLLER / MEMORY CHIP / MEMORY SIZE /\n"
               "UTILS — в UTILS сразу готовая утилита прошивания.")
        lbl = tk.Label(frame, text=txt, justify=tk.LEFT, wraplength=460)
        lbl.pack(anchor="w")

        img = self._get_marking_image(win)
        if img is not None:
            lbl.configure(text=txt + "\n\nПример: что где на плате флешки:")
            pic = tk.Label(frame, image=img)
            pic.image = img  # держим ссылку, иначе Tk соберёт картинку
            pic.pack(pady=(6, 2))
        else:
            lbl.configure(text=txt + "\n\n(Картинка-пример сейчас недоступна: "
                                      "нет сети или файл не скачался. "
                                      "Текст выше — полная инструкция.)")

        btns = ttk.Frame(frame)
        btns.pack(fill=tk.X, pady=(10, 0))

        def _open_db():
            webbrowser.open(BESTFREE_REPAIR_URL)
            self.journal_write(f"Открыта база bestfree.ru: {BESTFREE_REPAIR_URL}")

        ttk.Button(btns, text="Открыть базу в браузере",
                   command=_open_db).pack(side=tk.LEFT)
        ttk.Button(btns, text="Закрыть",
                   command=win.destroy).pack(side=tk.RIGHT)

    # ---------- Ссылка на прошивку ----------

    def open_firmware(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        _v, fam = assess_vid(dev["vid"], dev["pid"], dev["name"],
                             self.db.get("controllers", {}))
        links = get_firmware_links(fam)
        remote_links = self.db.get("firmware_links", {})
        if fam and fam in remote_links:
            val = remote_links[fam]
            if isinstance(val, str):
                links = [("Из базы репозитория", val)] + links
        names = [n for n, _ in links]
        choice = names[0]
        if len(names) > 1:
            choice = simpledialog.askstring(
                "Открыть прошивку",
                "Доступные страницы (введите номер):\n" +
                "\n".join(f"{i + 1}. {n}" for i, n in enumerate(names)) +
                "\n\nНомер страницы:",
                initialvalue="1", parent=self.root)
            if choice is None:
                return
            try:
                choice = names[int(choice) - 1]
            except (ValueError, IndexError):
                choice = names[0]
        url = dict(links)[choice]
        webbrowser.open(url)
        self.journal_write(f"Открыта страница прошивки: {choice} — {url}")

    # ---------- Реанимация ----------

    def rescue_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор",
                                   "Реанимация требует прав Администратора (пересброс USB-порта).")
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска",
                                   "Устройство не привязано к диску — реанимировать нечего.\n"
                                   "Если флешка видна только как USB-устройство, она уже в Boot Mode.")
            return
        if not messagebox.askyesno(
                "Реанимация",
                f"Устройство: {dev['name']} (VID {dev['vid']} PID {dev['pid']})\n\n"
                "Что произойдёт:\n"
                "1. Программный пересброс USB-порта — как перетыкание, но без выдёргивания.\n"
                "2. «Раскачка» контроллера тремя командами INQUIRY.\n"
                "3. Опрос вендорных команд — попытка вытащить модель контроллера и Flash ID.\n"
                "4. Проверка читаемости секторов по всему объёму.\n\n"
                "ДАННЫЕ НЕ УДАЛЯЮТСЯ.\n"
                "Помогает, когда флешка отваливается, не видна как диск\n"
                "или криво определяется после сбоя.\n\n"
                "Запустить?"):
            return
        self.cancel_event.clear()
        self.reset_progress()

        def work():
            steps, chip, flash, raw = rescue_probe(
                disk["id"], dev["did"], dev["vid"],
                self.db.get("nand_vendors", {}), self.journal_write,
                cancel_event=self.cancel_event,
                progress_cb=self.set_progress)
            if dev.get("ll") is None:
                dev["ll"] = {}
            if chip:
                dev["ll"]["chip"] = chip
            if flash:
                dev["ll"]["flash"] = flash
            if raw:
                dev["ll"]["dump"] = " ".join(f"{b:02X}" for b in raw[:64])
            dev["ll"]["rescue"] = steps
            dev["ll"]["capacity"] = {"verdict": steps[-1][1] if steps else "—"}
            self.save_snapshot(dev, "реанимация")

            def done():
                self.journal_write("Реанимация завершена — отчёт обновлён.")
                self.reset_progress()
                self.on_select()
            self.root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    # ---------- Полный опрос (поиск Flash ID) ----------

    def flash_id_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска", "Устройство не привязано к диску — опрашивать нечего.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор", "Опрос Flash ID требует прав Администратора.")
            return
        if not messagebox.askyesno(
                "Flash ID",
                f"Устройство: {dev['name']}\n\n"
                "Опросит вендорные команды с приоритетом по VID контроллера\n"
                "(быстрее полного опроса). Все запросы безвредны:\n"
                "данные не трогаются, неподдерживаемые команды отклоняются.\n\n"
                "Запустить?"):
            return
        self.cancel_event.clear()
        self.reset_progress()
        vid = (dev.get("vidpid") or "").upper()
        vid = vid.split("VID_")[-1][:4] if "VID_" in vid else None
        nand_db = getattr(self, "nand_db", None) or {}

        def work():
            handle, err = open_device(disk["id"])
            if handle is None:
                self.journal_write(f"Flash ID: нет доступа (Код {err})")
                self.root.after(0, self.reset_progress)
                return
            found = {}
            total = max(1, len(VENDOR_CDB_POOL))
            order = list(VENDOR_CDB_POOL)
            pref = {"13FE": "Phison", "058F": "Alcor", "1F75": "Innostor",
                    "090C": "SMI", "1307": "USBest", "0D49": "Skymedi"}.get(vid)
            if pref:
                order.sort(key=lambda x: 0 if x[0].startswith(pref) else 1)
            try:
                for ci, (name, cdb, offsets) in enumerate(order):
                    if self.cancel_event.is_set():
                        break
                    self.root.after(0, lambda p=ci * 100.0 / total,
                                    m=f"Flash ID: команда {ci + 1} из {total}":
                                    self.set_progress(p, m) if hasattr(self, "set_progress") else None)
                    raw = send_raw_cdb(handle, cdb, 512, timeout=10, retries=2)
                    if not raw:
                        continue
                    f, off = find_flash_in_dump(raw, nand_db)
                    if f:
                        found = {"name": name, "cdb": bytes(cdb).hex(" ").upper(),
                                 "raw": bytes(raw), "flash": f}
                        break
            finally:
                try:
                    ctypes.windll.kernel32.CloseHandle(handle)
                except Exception:
                    pass

            def done():
                self.reset_progress()
                if found.get("flash"):
                    f = found["flash"]
                    dev.setdefault("ll", {})["flash"] = f
                    try:
                        self.save_snapshot(dev, "flash id")
                    except Exception:
                        pass
                    self.journal_write(f"Flash ID ({found['name']}): {f['fl_line']}")
                    messagebox.showinfo(
                        "Flash ID",
                        f"Ответ получен на команду «{found['name']}»:\n\n{f['fl_line']}\n\n"
                        f"Команда: {found['cdb']}\n\n"
                        f"Дамп: {found['raw'][:64].hex(' ').upper()}")
                else:
                    self.journal_write("Flash ID: не найден в обычном режиме — нужен MP-режим")
                    messagebox.showinfo(
                        "Flash ID",
                        "Flash ID не найден: ни одна вендорная команда не вернула "
                        "распознаваемый ID.\n\nКонтроллер в обычном режиме ID не отдаёт — "
                        "запустите MP-утилиту: после Update вкладка Setting покажет реальный Flash ID.")
            self.root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    def full_probe_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска", "Устройство не привязано к диску — опрашивать нечего.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор", "Полный опрос требует прав Администратора.")
            return
        if not messagebox.askyesno(
                "Полный опрос (поиск Flash ID)",
                f"Устройство: {dev['name']}\n\n"
                "Переберёт ~176 вендорных команд (1–10 минут).\n"
                "Все запросы безвредны: данные не трогаются, неподдерживаемые\n"
                "команды контроллер отклоняет.\n\n"
                "Ищет: имя контроллера, Flash ID, ONFI-страницу.\n"
                "Останавливается досрочно при находке.\n\n"
                "Запустить?"):
            return
        self.cancel_event.clear()
        self.reset_progress()

        def work():
            handle, err = open_device(disk["id"])
            if handle is None:
                self.journal_write(f"Полный опрос: нет доступа (Код {err})")
                self.root.after(0, self.reset_progress)
                return
            try:
                best = probe_full_sweep(handle, self.db.get("nand_vendors", {}),
                                        cancel_event=self.cancel_event,
                                        progress_cb=self.set_progress,
                                        log_cb=self.journal_write)
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
            if dev.get("ll") is None:
                dev["ll"] = {}
            dev["ll"]["full_probe"] = best
            if best.get("chip"):
                dev["ll"]["chip"] = best["chip"]
            if best.get("flash"):
                dev["ll"]["flash"] = best["flash"]

            def done():
                self.journal_write("Полный опрос завершён — отчёт обновлён.")
                self.reset_progress()
                self.on_select()
            self.root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    # ---------- Низкоуровневое форматирование ----------

    def ll_format_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска",
                                   "Устройство не привязано к диску — форматировать нечего.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор",
                                   "Низкоуровневый формат требует прав Администратора.")
            return
        if not messagebox.askyesno(
                "Низкоуровневое форматирование",
                f"Диск: {disk['model']} ({disk_gb_label(disk)})\n\n"
                "ВСЕ ДАННЫЕ БУДУТ УНИЧТОЖЕНЫ БЕЗВОЗВРАТНО.\n"
                "Если данные нужны — сначала «Спасение файлов»!\n\n"
                "Процедура: FORMAT UNIT + запись нулей по всему объёму.\n"
                "Продолжить?"):
            return
        if not messagebox.askyesno(
                "Подтверждение ещё раз",
                "Последняя проверка: уничтожить ВСЕ данные на диске?"):
            return
        self.cancel_event.clear()
        self.reset_progress()

        def work():
            steps = lowlevel_format(disk["id"], self.journal_write,
                                    cancel_event=self.cancel_event,
                                    progress_cb=self.set_progress)
            if dev.get("ll") is None:
                dev["ll"] = {}
            dev["ll"]["ll_format"] = steps
            self.save_snapshot(dev, "низкоуровневый формат")

            def done():
                self.journal_write("Низкоуровневый формат завершён — отчёт обновлён.")
                self.reset_progress()
                self.on_select()
            self.root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    # ---------- Интерфейс ----------

    def build_ui(self):
        style = ttk.Style()
        try:
            style.theme_use("vista")
        except Exception:
            pass
        style.configure("Status.TLabel", padding=(8, 4), anchor="w")
        style.configure("Hdr.TLabel", font=("Segoe UI", 11, "bold"))

        hdr = ttk.Frame(self.root, padding=(10, 8, 10, 2))
        hdr.pack(fill=tk.X)
        ttk.Label(hdr, text="Modern ChipGenius", style="Hdr.TLabel").pack(side=tk.LEFT)
        self.lbl_status = ttk.Label(hdr, text="База: …")
        self.lbl_status.pack(side=tk.RIGHT)

        rows = [
            [("Сканировать", self.scan),
             ("Копировать отчёт", self.copy_text),
             ("Сохранить JSON", self.save_json),
             ("Проверка здоровья", self.quick_check_device),
             ("Стоп всех процессов", self.stop_everything)],
            [("Тест поверхности", self.surface_test_device),
             ("Тест записи", self.write_test_device),
             ("Проверка на поделку", self.fake_check_device),
             ("Извлечь накопитель", self.eject_device_handler),
             ("Проверить и подключить", self.reconnect_volume_device),
             ("Починить загрузочник", self.fix_boot_device)],
            [("Вернуть из бэкапа", self.restore_boot_device),
             ("Восстановить том", self.recover_volume_device),
             ("Спасение файлов", self.carve_device),
             ("Реанимация", self.rescue_device),
             ("Полный опрос", self.full_probe_device),
             ("Низкоуровн. формат", self.ll_format_device)],
            [("Захват команд", self.capture_commands),
             ("Запомнить устройство", self.learn_device),
             ("Забыть устройство", self.forget_device),
             ("История устройства", self.show_history),
             ("Маркировка чипов", self.show_marking_guide)],
            [("Flash ID", self.flash_id_device),
             ("Открыть прошивку", self.open_firmware),
             ("Диагн. отчёт", self.export_diag),
             ("Обновить базу", lambda: self.update_db_online(silent=False)),
             ("Выгрузить досье", self.export_handoff),
             ("Загрузить обновление", self.load_patch)],
        ]
        for row in rows:
            fr = ttk.Frame(self.root, padding=(10, 1))
            fr.pack(fill=tk.X)
            for text, cmd in row:
                self._mkbtn(fr, text, cmd)

        pframe = ttk.Frame(self.root, padding=(10, 2))
        pframe.pack(fill=tk.X)
        self.progress_lbl = ttk.Label(pframe, text="")
        self.progress_lbl.pack(fill=tk.X)
        self.progress = ttk.Progressbar(pframe, orient="horizontal", mode="determinate")
        self.progress.pack(fill=tk.X)

        lbl_w = ttk.Label(self.root, text="Журнал наблюдателя USB (подключения/отвалы, прогресс операций):",
                          padding=(10, 4, 0, 0))
        lbl_w.pack(fill=tk.X)
        self.journal = scrolledtext.ScrolledText(self.root, height=6, font=("Consolas", 9),
                                                 bg="#f5f5f5", relief="groove")
        self.journal.pack(fill=tk.X, padx=10, pady=(0, 4))

        pw = ttk.Panedwindow(self.root, orient=tk.VERTICAL)
        pw.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 2))

        cols = ("name", "vid", "pid", "chip", "family", "drive", "serial")
        self.tree = ttk.Treeview(pw, columns=cols, show="headings", height=7)
        self.tree.heading("name", text="Устройство")
        self.tree.heading("vid", text="VID")
        self.tree.heading("pid", text="PID")
        self.tree.heading("chip", text="Контроллер")
        self.tree.heading("family", text="Семья")
        self.tree.heading("drive", text="Диск")
        self.tree.heading("serial", text="Серийный номер")
        self.tree.column("name", width=260, anchor="w", stretch=True)
        self.tree.column("vid", width=60, anchor=tk.CENTER)
        self.tree.column("pid", width=60, anchor=tk.CENTER)
        self.tree.column("chip", width=240, anchor="w", stretch=True)
        self.tree.column("family", width=150, anchor="w")
        self.tree.column("drive", width=170, anchor="w", stretch=True)
        self.tree.column("serial", width=170, anchor="w", stretch=True)
        self.tree.pack(fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.tag_configure("boot", background="#ffe0e0")
        self.tree.tag_configure("ok", background="")

        self.txt = scrolledtext.ScrolledText(pw, font=("Consolas", 10),
                                             bg="#1e1e1e", fg="#d4d4d4",
                                             insertbackground="#d4d4d4")
        self.txt.pack(fill=tk.BOTH, expand=True)

        self.statusbar = ttk.Label(self.root, text="Готово", style="Status.TLabel",
                                   relief="sunken", anchor="w")
        self.statusbar.pack(fill=tk.X, side=tk.BOTTOM)
        self.refresh_db_status()

    def set_statusbar(self, text):
        try:
            self.statusbar.config(text=text)
        except Exception:
            pass

    # ---------- Быстрое сканирование + фоновое дообследование ----------

    def scan(self):
        if self.scanning:
            return
        self.scanning = True
        self._last_scan_time = time.time()
        self.set_statusbar("Сканирование...")
        try:
            for item in self.tree.get_children():
                self.tree.delete(item)
            self.devices.clear()
            self.txt.delete(1.0, tk.END)
            c = wmi.WMI()
            usb_list = c.Win32_PnPEntity(PNPClass="USB")
            disk_list = c.Win32_DiskDrive(InterfaceType="USB")
            disks = []
            for d in disk_list:
                dev_id = d.DeviceID or ""
                if dev_id and not dev_id.startswith(RAW_PATH_PREFIX):
                    dev_id = RAW_PATH_PREFIX + dev_id
                disks.append({
                    "used": False,
                    "wmi": d,
                    "index": d.Index,
                    "pnp": (d.PNPDeviceID or "").upper(),
                    "id": dev_id,
                    "model": d.Model or "USB Disk",
                    "gb": round(int(d.Size) / (1024**3), 2) if d.Size else 0.0,
                    "parts": d.Partitions or 0,
                    "fw": d.FirmwareRevision or "N/A",
                })
            v_db = self.db.get("vendors", {})
            c_db = self.db.get("controllers", {})
            learned = self.db.get("learned", {})
            chip_info = dict(CHIP_INFO_DB)
            chip_info.update(self.db.get("chip_info", {}))
            for dev in usb_list:
                did = dev.DeviceID or ""
                mv = re.search(r"VID_([0-9A-Fa-f]{4})", did)
                mp = re.search(r"PID_([0-9A-Fa-f]{4})", did)
                if not mv or not mp:
                    continue
                vid = mv.group(1).upper()
                pid = mp.group(1).upper()
                parts = did.split("\\")
                serial = parts[-1] if len(parts) > 2 else "Нет"
                clean_ser = serial.split("&")[0].upper() if "&" not in serial else ""
                if "&" in serial:
                    serial = "Системный ID"
                linked = None
                is_stor = ("ЗАПОМИНАЮЩЕЕ" in (dev.Name or "").upper()
                           or "MASS STORAGE" in (dev.Name or "").upper()
                           or "USBSTOR" in (dev.Service or "").upper())
                if len(clean_ser) >= 4:
                    for d in disks:
                        if not d["used"] and clean_ser in d["pnp"]:
                            linked = d
                            d["used"] = True
                            break
                if not linked and is_stor:
                    for d in disks:
                        if not d["used"]:
                            linked = d
                            d["used"] = True
                            break
                if not linked and is_stor:
                    name_up = (dev.Name or "").upper()
                    brand_words = ("SANDISK", "KINGSTON", "TRANSCEND", "LEXAR",
                                   "ADATA", "TOSHIBA", "GOODRAM", "PATRIOT",
                                   "NETAC", "SONY", "CORSAIR", "SILICON POWER",
                                   "PNY", "VERBATIM", "APACER", "QUMO", "SAMSUNG")
                    if any(bw in name_up for bw in brand_words):
                        for d in disks:
                            if not d["used"]:
                                linked = d
                                d["used"] = True
                                break
                drive_letters = []
                if linked and linked.get("wmi"):
                    try:
                        for part in linked["wmi"].associators("Win32_DiskDriveToDiskPartition"):
                            for ld in part.associators("Win32_LogicalDiskToPartition"):
                                drive_letters.append(ld.DeviceID)
                    except Exception:
                        pass
                volumes = get_volume_details(drive_letters)
                hint = c_db.get(f"{vid}:{pid}", "Не найдено в базе")
                vid_verdict, _fam = assess_vid(vid, pid, dev.Name, c_db)
                item_data = {
                    "name": dev.Name or "USB Device",
                    "vid": vid,
                    "pid": pid,
                    "vendor": v_db.get(vid, dev.Manufacturer or "Неизвестно"),
                    "serial": serial,
                    "chip": hint,
                    "tool": "определяется...",
                    "tool_src": SEARCH_HINT,
                    "did": did,
                    "disk": linked,
                    "ll": {"deferred": True} if linked else None,
                    "learned": (learned.get(serial) if serial not in ("Нет", "Системный ID", "")
                                else None) or learned.get(f"{vid}:{pid}"),
                    "chip_info": chip_info.get(f"{vid}:{pid}"),
                    "vid_verdict": vid_verdict,
                    "family": _fam,
                    "usb_info": None,
                    "bus_desc": None,
                    "volumes": volumes,
                    "vol_diag": None,
                }
                self.devices.append(item_data)
                tags = ("boot",) if vid in ("0000", "FFFF") else ("ok",)
                self.tree.insert("", tk.END, iid=str(len(self.devices) - 1), tags=tags, values=(
                    item_data["name"], vid, pid,
                    hint if hint != "Не найдено в базе" else "—",
                    _fam or "—",
                    linked["model"] if linked else "—",
                    serial,
                ))
            self.set_statusbar(f"Готово. Устройств: {len(self.devices)}, "
                               f"флеш-дисков: {len(disks)} — дообследование в фоне")
            if self.devices:
                self.tree.selection_set("0")
                self.live_feed_count = 0
                self.txt.insert(
                    tk.END,
                    "ЖИВОЙ ВЫВОД: все результаты операций будут появляться здесь по мере готовности.\n"
                    "Выберите устройство в списке — полный отчёт заменит этот поток.\n\n")
                self.txt.see(tk.END)
            self.probe_gen += 1
            threading.Thread(target=self._deep_probe,
                             args=(self.probe_gen,), daemon=True).start()
        except Exception as e:
            self.journal_write(f"Ошибка сканирования: {e}")
            self.set_statusbar(f"Ошибка сканирования: {e}")
        finally:
            self.scanning = False

    def _deep_probe(self, gen):
        """Фоновое дообследование: контроллер, Flash ID, хаб, том —
        интерфейс при этом отзывчив, результаты появляются по мере готовности."""
        devs = list(self.devices)
        for i, dev in enumerate(devs):
            if gen != self.probe_gen:
                return
            vid, pid, did = dev["vid"], dev["pid"], dev["did"]
            disk = dev.get("disk")
            # Сначала быстрый и важный низкоуровневый опрос (Flash ID),
            # затем медленный get_usb_info с ретраями по хабам.
            if disk and disk.get("id"):
                try:
                    dev["ll"] = query_lowlevel(disk["id"], vid,
                                               self.db.get("nand_vendors", {}),
                                               claimed_gb=disk.get("gb"))
                except Exception as e:
                    dev["ll"] = {"error": f"низкоуровневый опрос не прошёл: {e}"}
                try:
                    dev["vol_diag"] = diagnose_volume(disk["id"])
                except Exception:
                    dev["vol_diag"] = None
                self.root.after(0, lambda idx=i, d=dev: self._refresh_device(idx, d))
            try:
                dev["usb_info"] = get_usb_info(vid, pid, did, log_cb=self.journal_write)
            except Exception:
                pass
            _ui = dev.get("usb_info") or {}
            if not _ui.get("port") and did:
                _m = re.search(r"&0&(\d+)$", did)
                if _m:
                    _ui["port"] = int(_m.group(1))
                    self.journal_write(
                        f"USB-инфо: порт взят из ID устройства — порт {_m.group(1)}")
            try:
                dev["bus_desc"] = get_bus_reported_desc(did)
            except Exception:
                pass
            self.root.after(0, lambda idx=i, d=dev: self._refresh_device(idx, d))

    def _refresh_device(self, idx, dev):
        if idx >= len(self.devices) or self.devices[idx] is not dev:
            return
        ll = dev.get("ll") or {}
        chip = ll.get("chip")
        hint = self.db.get("controllers", {}).get(f"{dev['vid']}:{dev['pid']}", "Не найдено в базе")
        final_chip = f"{chip} ({hint})" if chip else hint
        dev["chip"] = final_chip
        tool, tool_src = recommend_mptool(dev["vid"], final_chip, dev["pid"])
        dev["tool"], dev["tool_src"] = tool, tool_src
        try:
            self.tree.item(str(idx), values=(
                dev["name"], dev["vid"], dev["pid"],
                final_chip if final_chip != "Не найдено в базе" else "—",
                dev.get("family") or "—",
                dev["disk"]["model"] if dev.get("disk") else "—",
                dev["serial"]))
        except Exception:
            pass
        ui = dev.get("usb_info") or {}
        _p, _s = ui.get("port"), ui.get("speed")
        port_lbl = (f"порт {_p} · {_s}" if (_p and _s)
                    else _s or (f"порт {_p}" if _p else "—"))
        parts = [
            f"ГОТОВО: {dev['name'][:40]}",
            f"  Порт              : {port_lbl}",
            (f"  Declared Power    : {ui.get('max_current')} mA"
             if ui.get("max_current")
             else ("  Declared Power    : — (устройство нашлось, ток не сообщён)"
                   if _p else "  Declared Power    : — (хабы SetupAPI недоступны)")),
            f"  Контроллер        : {dev.get('chip') or '—'}",
        ]
        fl = (ll.get("flash") or {}).get("fl_line")
        if fl:
            parts.append(f"  Flash ID          : {fl}")
        if ll.get("real_gb") is not None:
            parts.append(f"  Реальный объём    : {ll['real_gb']} GB")
        if ll.get("speed"):
            parts.append(f"  Скорость          : {ll['speed']}")
        vd = dev.get("vol_diag") or {}
        if vd.get("verdict"):
            parts.append(f"  Том               : {vd['verdict']}")
        self.journal_write("\n".join(parts))
        sel = self.tree.selection()
        if sel and sel[0] == str(idx):
            self.on_select()

    # ---------- Отчёт ----------

    def format_report(self, d):
        disk = d.get("disk")
        ll = d.get("ll") or {}
        learned = d.get("learned") or {}
        chip_info = d.get("chip_info") or {}

        ctrl_vendor = learned.get("controller_vendor") or chip_info.get("controller_vendor")
        ctrl_part = learned.get("controller_part") or chip_info.get("controller_part")
        ctrl_fw = learned.get("fw") or chip_info.get("fw") or ll.get("fw")

        flash_line = learned.get("flash_line")
        if not flash_line:
            fid_manual = learned.get("flash_id")
            if fid_manual and re.fullmatch(r"[0-9A-F?]{6,12}", fid_manual):
                try:
                    fb = bytes.fromhex(fid_manual.replace("?", "0")[:12])
                except ValueError:
                    fb = None
                if fb:
                    flash = decode_flash_id(fb, self.db.get("nand_vendors", {}))
                    if flash and flash.get("fl_line"):
                        flash_line = flash["fl_line"]
        if not flash_line and ll.get("flash") and ll["flash"].get("fl_line"):
            flash_line = ll["flash"]["fl_line"]
        if not flash_line and chip_info.get("flash_line"):
            flash_line = chip_info["flash_line"]

        _v, fam = assess_vid(d["vid"], d["pid"], d["name"], self.db.get("controllers", {}))
        links = get_firmware_links(fam)
        remote_links = self.db.get("firmware_links", {})
        if fam and fam in remote_links:
            val = remote_links[fam]
            if isinstance(val, str):
                links = [("Из базы репозитория", val)] + links
        links_str = "; ".join(f"{n}: {u}" for n, u in links)

        lines = ["=" * 76,
                 f"Description        : {d['name']} ({(disk or {}).get('model', 'USB Flash Disk')})",
                 "Device Type        : Mass Storage Device",
                 f"ID устройства      : {d['did']}",
                 f"Производитель USB  : {d['vendor']}",
                 f"USB Device ID      : VID = {d['vid']} PID = {d['pid']}",
                 f"Серийный номер     : {d['serial']}",
                 f"Семья контроллера  : {fam or 'не определена'}",
                 f"Проверка VID       : {d.get('vid_verdict', '—')}"]

        bd = d.get("bus_desc")
        if bd:
            lines.append(f"Имя от контроллера : {bd}")
        ui = d.get("usb_info") or {}
        cur = ui.get("max_current")
        speed = ui.get("speed")
        port_txt = (f"порт {ui['port']}" + (f" · {speed}" if speed else "")
                    if ui.get("port") else speed or "— (хаб не найден)")
        lines.append(f"USB-порт           : {port_txt}")
        if cur:
            lines.append(f"Declared Power     : {cur} mA")
        else:
            lines.append("Declared Power     : — (хабы SetupAPI недоступны)"
                         if not ui.get("port") else
                         "Declared Power     : — (устройство нашлось, ток не сообщён)")
        # Блок в стиле оригинального ChipGenius
        bcd = ui.get("bcd_usb")
        if bcd:
            lines.append(f"Protocol Version : USB {bcd >> 8}.{(bcd & 0xFF):02d}")
        if speed:
            short_speed = {
                "High-Speed (480 Мбит/с)": "High Speed",
                "Full-Speed (12 Мбит/с)": "Full Speed",
                "Low-Speed (1.5 Мбит/с)": "Low Speed",
                "SuperSpeed (5 Гбит/с)": "SuperSpeed",
                "SuperSpeed+ (10 Гбит/с)": "SuperSpeed+"}.get(speed, speed)
            lines.append(f"Current Speed    : {short_speed}")
        if cur:
            lines.append(f"Max Current      : {cur}mA")

        for v in d.get("volumes") or []:
            lines.append(f"Том                : {v['drive']} {v['fs']}, "
                         f"метка «{v['label']}», серийник тома {v['serial']}")

        vd = d.get("vol_diag") or {}
        if vd:
            mbr_txt = vd.get("mbr", "—")
            if mbr_txt == "сектор 0 не читается":
                mbr_txt = ("не читается — контроллер не предъявляет носитель "
                           "(нужен MP-режим)")
            lines.append(f"Состояние тома     : {mbr_txt}")
            if vd.get("verdict"):
                lines.append(f"Диагноз тома       : {vd['verdict']}")

        if disk:
            gb_txt = disk_gb_label(disk)
            if disk.get("parts"):
                disk_extra = f", разделов: {disk['parts']}"
            else:
                disk_extra = ", разделов нет — носитель не предъявлен (нужен MP-режим)"
            lines += [f"Диск               : {disk['model']} ({gb_txt}{disk_extra})",
                      f"Device Revision    : {disk['fw']}"]
        lines.append("-" * 76)

        if ll.get("deferred"):
            lines.append("Низкоуровневый опрос: выполняется в фоне — результаты появятся через несколько секунд")
        elif ll.get("error"):
            lines.append(f"Низкоуровневый опрос: {ll['error']}")

        if ll.get("inq_family"):
            lines.append(f"Определён по INQUIRY  : {ll['inq_family']} "
                         f"(маркер контроллера, независимо от VID)")

        if ctrl_vendor or ctrl_part:
            lines.append(f"Controller Vendor     : {ctrl_vendor or '—'}")
            part_line = ctrl_part or "—"
            if ctrl_fw:
                part_line += f" - F/W {ctrl_fw}"
            lines.append(f"Controller Part-Number: {part_line}")
        elif ll.get("chip"):
            lines.append("Controller Vendor     : (из вендорной команды)")
            lines.append(f"Controller Part-Number: {ll['chip']}")
        elif d.get("chip") and d["chip"] != "Не найдено в базе":
            lines.append("Controller Vendor     : (по базе VID:PID)")
            lines.append(f"Controller Part-Number: {d['chip']}")
        else:
            lines.append("Controller Part-Number: не определён (см. «Маркировка чипов» или вставьте данные из ChipGenius)")

        if flash_line:
            lines.append(f"Flash ID code      : {flash_line}")
            if ll.get("flash") and ll["flash"].get("from_db") is False:
                lines.append("Надёжность ID      : ID НЕ ИЗ БАЗЫ — предварительная расшифровка "
                             "(не совпадает с базой известных чипов)")
            _idn = flash_mismatch_note_line(flash_line, ll.get("real_gb"))
            if _idn:
                lines.append(f"Надёжность ID      : {_idn}")
            fid_key_for_extra = (learned.get("flash_id") or "")[:8]
            if not fid_key_for_extra and chip_info.get("flash_id"):
                fid_key_for_extra = chip_info["flash_id"][:8]
            if not fid_key_for_extra and ll.get("flash"):
                fid_key_for_extra = (ll["flash"]["fl_line"].split(" ")[0])[:8]
            for blk in flash_extra_blocks(fid_key_for_extra):
                lines.append(blk)
        elif ll.get("probe"):
            lines.append(f"Flash ID code      : не определён ({ll['probe']}; Flash ID не найден)")
        elif ll.get("error"):
            lines.append(f"Flash ID code      : {ll['error']}")
        else:
            lines.append("Flash ID code      : не определён")

        if ll.get("real_gb") is not None:
            lines.append(f"Реальный объём     : {ll['real_gb']} GB (по READ CAPACITY)")
            if ll.get("capacity_note"):
                lines.append(f"Сверка объёма      : {ll['capacity_note']}")

        if ll.get("speed"):
            lines.append(f"Скорость           : {ll['speed']}")
        if ll.get("write_speed"):
            lines.append(f"Скорость записи    : {ll['write_speed']}")

        cap = ll.get("capacity")
        if cap:
            lines.append(f"Проверка ёмкости   : заявлено {cap['claimed_gb']} GB — {cap['verdict']}")
            for det in cap.get("details", []):
                lines.append(f"                     {det}")
            if ll.get("real_gb") is not None:
                claimed = cap.get("claimed_gb") or 0
                real = ll.get("real_gb") or 0
                if claimed > 0 and real < claimed * 0.5:
                    lines.append(f"ВЕРДИКТ            : ОБМАНКА — реально {real} GB из заявленных {claimed} GB")
                elif claimed > 0 and real >= claimed * 0.5:
                    lines.append(f"ВЕРДИКТ            : объём честный — реальный {real} GB соответствует заявленному")

        cf = ll.get("cf_check")
        if cf:
            lines.append("")
            lines.append("---- Проверка на поделку (заявлено vs реально) ----")
            lines.append(f"Режим              : {cf.get('mode', '')}, проб: {cf.get('points', '?')}")
            lines.append(f"Заявлено           : {cf.get('claimed_gb', '?')} GB (READ CAPACITY)")
            if cf.get("flash_gb"):
                fg = cf["flash_gb"]
                cg = cf.get("claimed_gb") or 0
                rel = ("совпадает с заявленным" if abs(fg - cg) < max(1.0, cg * 0.1)
                       else ("МЕНЬШЕ заявленного — признак подделки" if fg < cg * 0.6
                             else "не совпадает с заявленным"))
                lines.append(f"Объём по чипу      : {fg} GB — {rel}")
            if cf.get("real_gb") is not None:
                lines.append(f"Реально (записью)  : {cf['real_gb']} GB")
            if cf.get("write_mbps"):
                lines.append(f"Скорость записи    : {cf['write_mbps']} МБ/с (средняя по маркерам)")
            for sc in (cf.get("speed_curve") or [])[:6]:
                lines.append(f"  скорость @{sc[0]} GB: {sc[1]} МБ/с")
            if cf.get("speed_note"):
                lines.append(f"Кэш-обвал          : {cf['speed_note']}")
            lines.append(f"ВЕРДИКТ ОБЪЁМА     : {cf.get('verdict', '')}")
            for det in cf.get("details", []):
                lines.append(f"                     {det}")

        parts_info = ll.get("partitions")
        if parts_info:
            lines.append(f"Разделы            : {parts_info.get('verdict', '—')}")
            for det in parts_info.get("details", []):
                lines.append(f"                     {det}")

        surf = ll.get("surface")
        if surf:
            lines.append(f"Тест поверхности   : {surf.get('verdict', '—')}")
            if surf.get("health_pct") is not None:
                lines.append(f"  живая память      : {surf['health_pct']}% из 100%")
            if surf.get("bad_sectors") is not None:
                lines.append(f"  сбойных секторов  : {surf['bad_sectors']} "
                             f"(≈{surf.get('err_gb', 0)} GB)")
            if surf.get("ok_gb") is not None:
                lines.append(f"  читается: {surf['ok_gb']} GB, "
                             f"пройдено {surf.get('scanned_pct', '—')}% объёма")
            if surf.get("speed"):
                lines.append(f"  средняя скорость чтения: {surf['speed']} МБ/с")
            if surf.get("bad_ranges"):
                lines.append("  сбойные зоны (% объёма): " +
                             "; ".join(f"{a}–{b}" for a, b in surf["bad_ranges"]))

        quick = ll.get("quick") if isinstance(ll, dict) else None
        if quick:
            lines.append(f"Проверка здоровья  : {quick.get('health_pct', '—')}% точек живые "
                         f"({quick.get('ok_samples', 0)} из {quick.get('samples', 0)})")
            if quick.get("speed"):
                lines.append(f"  средняя скорость  : {quick['speed']} МБ/с")
            if quick.get("bad_pcts"):
                lines.append("  сбойные точки (% объёма): " +
                             "; ".join(str(p) for p in quick["bad_pcts"]))
            if quick.get("recommendation"):
                lines.append(f"  ВЕРДИКТ           : {quick['recommendation']}")

        if ll.get("probe"):
            lines.append(f"Вендорная команда  : {ll['probe']}")
        if ll.get("dump"):
            lines.append(f"Dump (128 байт)   : {ll['dump']}")

        ej = ll.get("eject") if isinstance(ll, dict) else None
        if ej:
            lines.append("-" * 76)
            lines.append("ИЗВЛЕЧЕНИЕ НАКОПИТЕЛЯ:")
            for name, res in ej:
                lines.append(f"  {name:<22}: {res}")

        rec = ll.get("recovery") if isinstance(ll, dict) else None
        if rec:
            lines.append("-" * 76)
            lines.append("ВОССТАНОВЛЕНИЕ ТОМА:")
            for name, res in rec:
                lines.append(f"  {name:<22}: {res}")

        attach = ll.get("attach") if isinstance(ll, dict) else None
        if attach:
            lines.append("-" * 76)
            lines.append("ПРОВЕРКА И ПОДКЛЮЧЕНИЕ ТОМА:")
            for name, res in attach:
                lines.append(f"  {name:<22}: {res}")

        bootfix = ll.get("boot_fix") if isinstance(ll, dict) else None
        if bootfix:
            lines.append("-" * 76)
            lines.append("ПОЧИНКА ЗАГРУЗОЧНОГО СЕКТОРА:")
            for name, res in bootfix:
                lines.append(f"  {name:<22}: {res}")

        bootrest = ll.get("boot_restore") if isinstance(ll, dict) else None
        if bootrest:
            lines.append("-" * 76)
            lines.append("ВОЗВРАТ ЗАГРУЗЧИКА ИЗ БЭКАПА:")
            for name, res in bootrest:
                lines.append(f"  {name:<22}: {res}")

        carve = ll.get("carve") if isinstance(ll, dict) else None
        if carve:
            lines.append("-" * 76)
            lines.append("СПАСЕНИЕ ФАЙЛОВ:")
            lines.append(f"  найдено файлов        : {carve.get('saved', 0)}")
            if carve.get("output"):
                lines.append(f"  папка                 : {carve['output']}")
            if carve.get("speed"):
                lines.append(f"  скорость чтения       : {carve['speed']} МБ/с")
            if carve.get("stopped"):
                lines.append("  (остановлено пользователем)")

        llfmt = ll.get("ll_format") if isinstance(ll, dict) else None
        if llfmt:
            lines.append("-" * 76)
            lines.append("НИЗКОУРОВНЕВЫЙ ФОРМАТ:")
            for name, res in llfmt:
                lines.append(f"  {name:<22}: {res}")

        rescue = ll.get("rescue") if isinstance(ll, dict) else None
        if rescue:
            lines.append("-" * 76)
            lines.append("РЕЖИМ РЕАНИМАЦИИ:")
            for name, res in rescue:
                lines.append(f"  {name:<22}: {res}")

        fp = ll.get("full_probe") if isinstance(ll, dict) else None
        if fp:
            lines.append("-" * 76)
            lines.append("ПОЛНЫЙ ОПРОС (ПОИСК FLASH ID):")
            if fp.get("src"):
                lines.append(f"  ответ              : {fp['src']} (score {fp.get('score', 0)})")
            if fp.get("chip"):
                lines.append(f"  контроллер         : {fp['chip']}")
            if fp.get("flash"):
                lines.append(f"  Flash ID           : {fp['flash'].get('fl_line', '—')}")
            if fp.get("raw"):
                lines.append("  Dump (64 байта)    : " + " ".join(f"{b:02X}" for b in fp["raw"][:64]))
            if not fp.get("src"):
                lines.append("  ответов нет        : контроллер не отдаёт Flash ID через SCSI — "
                             "доступен только через MP-утилиту (нативный режим прошивки)")

        tool_txt = d.get("tool") or "определяется..."
        if tool_txt == "определяется...":
            hint = self.db.get("controllers", {}).get(f"{d['vid']}:{d['pid']}", "")
            ci = d.get("chip_info") or {}
            chip_str = "; ".join(str(x) for x in (ci.get("controller_vendor"),
                                                  ci.get("controller_part")) if x)
            t_fb, t_fb_src = recommend_mptool(
                d["vid"], (f"{chip_str} ({hint})" if chip_str else hint), d["pid"])
            tool_txt = (f"{t_fb} (низкоуровневый опрос ещё идёт — "
                        "результат уточнится в течение минуты)")
        lines += ["-" * 76,
                  f"Рекомендуемая утилита: {tool_txt}",
                  f"Где скачать          : {d.get('tool_src', SEARCH_HINT)}",
                  f"Ссылки на прошивки   : {links_str}",
                  "                     (кнопка «Открыть прошивку» запустит браузер)",
                  "=" * 76, ""]
        return "\n".join(lines)

    def on_select(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        self.txt.delete(1.0, tk.END)
        self.live_feed_count = 0
        try:
            idx = int(sel[0])
            self.txt.insert(tk.END, self.format_report(self.devices[idx]))
        except (ValueError, IndexError):
            pass

    def copy_text(self):
        text = self.txt.get(1.0, tk.END).strip()
        if not text:
            self.journal_write("Копирование: отчёт пуст — сначала выберите устройство в списке.")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()
        path = filedialog.asksaveasfilename(
            defaultextension=".txt", filetypes=[("Текстовый файл", "*.txt")],
            initialfile=time.strftime("report_%Y%m%d_%H%M%S.txt"),
            initialdir=get_app_dir(),
            title="Куда сохранить отчёт (или Отмена — только в буфере)")
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                self.journal_write(f"Отчёт: скопирован в буфер И сохранён в {path}")
            except Exception as e:
                self.journal_write(f"Отчёт: сохранение не удалось ({e}); текст остался в буфере обмена")
        else:
            self.journal_write("Отчёт: скопирован в буфер обмена (файл не сохранялся)")

    def save_json(self):
        if not self.devices:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json", filetypes=[("JSON", "*.json")],
            initialfile=time.strftime("report_%Y%m%d_%H%M%S.json"),
            initialdir=get_app_dir(),
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.devices, f, ensure_ascii=False, indent=2, default=str)
            self.journal_write(f"JSON сохранён: {path}")
            messagebox.showinfo("Сохранить JSON", f"Файл сохранён:\n{path}")
        except Exception as e:
            messagebox.showerror("Ошибка сохранения", str(e))

    # ---------- Диагностический отчёт в файл ----------

    def export_diag(self):
        lines = ["Modern ChipGenius — диагностический отчёт",
                 f"Версия: v{APP_VERSION} | Администратор: {is_admin()} | "
                 f"{time.strftime('%Y-%m-%d %H:%M:%S')}",
                 "=" * 76, ""]
        if not self.devices:
            lines.append("Устройств не обнаружено (сделайте «Сканировать»).")
        for i, d in enumerate(self.devices, 1):
            lines.append(f"### Устройство {i} из {len(self.devices)} ###")
            lines.append(self.format_report(d))
        lines.append("=" * 76)
        lines.append("Журнал наблюдателя (последние 60 строк):")
        try:
            jlines = self.journal.get("1.0", tk.END).strip().splitlines()
            lines += jlines[-60:]
        except Exception:
            pass
        path = os.path.join(get_app_dir(), "diagnostic_report.txt")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            self.journal_write(f"Диагностический отчёт сохранён: {path}")
            if messagebox.askyesno("Диагностический отчёт",
                                   f"Сохранено:\n{path}\n\nОткрыть папку?"):
                os.startfile(get_app_dir())
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))

    # ---------- Досье и обновление ----------

    def export_handoff(self):
        data = export_handoff_data(self)
        path = os.path.join(get_app_dir(), "handoff.json")
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))
            return
        self.journal_write(f"Досье сохранено: {path}")
        self.upload_handoff_worker(path)

    def upload_handoff_worker(self, path):
        def work():
            link = None
            try:
                link = http_post_file_any(path)
                self.journal_write(f"Досье выгружено в интернет: {link}")
            except Exception as e:
                self.journal_write(f"Досье: выгрузка в интернет не удалась ({e})")
            try:
                text = fetch_url_text(REMOTE_PATCH_URL)
                patch = json.loads(text)
                self.journal_write("Автообновление: SHA-256 патча "
                                   + hashlib.sha256(text.encode("utf-8")).hexdigest())
                if patch.get("kind") == "modern_chipgenius_patch":
                    ppath = os.path.join(get_app_dir(), "patch_auto.json")
                    with open(ppath, "w", encoding="utf-8") as f:
                        f.write(text)
                    report = apply_patch_file(self, ppath)
                    self.journal_write("Автообновление: " + " | ".join(report))
                    self.safe_scan()
                else:
                    self.journal_write("Автообновление: файла обновления пока нет — досье ждёт обработки")
            except Exception as e:
                self.journal_write(f"Автообновление: скачать файл обновления не удалось ({e})")
        threading.Thread(target=work, daemon=True).start()

    def load_patch(self):
        path = filedialog.askopenfilename(
            filetypes=[("Файл обновления", "*.json")],
            initialdir=get_app_dir(),
            title="Выберите файл обновления")
        if not path:
            return
        report = apply_patch_file(self, path)
        self.safe_scan()
        self.journal_write("Обновление: " + " | ".join(report))
        messagebox.showinfo("Загрузить обновление", "\n".join(report))


if __name__ == "__main__":
    root = tk.Tk()
    app = ModernChipGenius(root)
    root.mainloop()


