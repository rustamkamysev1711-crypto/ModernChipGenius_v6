import ctypes
from ctypes import wintypes
import json
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk
import urllib.request
import wmi

try:
    import pythoncom
except Exception:
    pythoncom = None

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


# ---------- Ссылки на страницы прошивок ----------

FIRMWARE_LINKS_DB = {
    "Phison": [
        ("usbdev.ru — файлы Phison", "https://www.usbdev.ru/files/phison/"),
        ("flashboot.ru — файлы Phison", "https://flashboot.ru/files/phison/"),
    ],
    "Alcor Micro": [
        ("usbdev.ru — AlcorMP (в т.ч. 6989SNL)", "https://www.usbdev.ru/files/alcor/alcormpmd/"),
        ("usbdev.ru — все утилиты Alcor", "https://www.usbdev.ru/files/alcor/"),
    ],
    "Silicon Motion (SMI)": [
        ("usbdev.ru — файлы SMI", "https://www.usbdev.ru/files/smi/"),
    ],
    "Chipsbank": [
        ("usbdev.ru — файлы Chipsbank", "https://www.usbdev.ru/files/chipsbank/"),
    ],
    "Innostor": [
        ("usbdev.ru — файлы Innostor", "https://www.usbdev.ru/files/innostor/"),
    ],
    "Kingston": [
        ("usbdev.ru — поиск по Kingston", "https://www.usbdev.ru/?s=kingston"),
    ],
}
FIRMWARE_LINKS_FALLBACK = [
    ("usbdev.ru — поиск по VID/PID", "https://www.usbdev.ru/"),
    ("flashboot.ru — база флешек и утилит", "https://flashboot.ru/"),
]


def get_firmware_links(family):
    links = list(FIRMWARE_LINKS_DB.get(family, []))
    if not links:
        links = list(FIRMWARE_LINKS_FALLBACK)
    return links


# ---------- Проверка VID ----------

VID_FAMILIES = {
    "13FE": "Phison", "058F": "Alcor Micro", "090C": "Silicon Motion (SMI)",
    "1F75": "Innostor", "1E3D": "Chipsbank", "0BDA": "Realtek",
    "152D": "JMicron", "174C": "ASMedia", "0951": "Kingston",
    "0781": "SanDisk", "048D": "ITE",
}
GENERIC_STRINGS = ("GENERIC", "MASS STORAGE", "USB FLASH", "FLASH DISK", "USB DISK")


def assess_vid(vid, pid, name, controllers_db):
    """Сверка VID:PID с таблицами. Возвращает (вердикт, семейство)."""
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
                      "PS2251-07, PS2251-67, PS2251-09, PS2307 (самая длинная строка, начинается с PS). "
                      "Kingston ставит SC-кодировку: SCxxxx.",
        "nand": "Крупный чип с маркировкой TH58TExx (Kioxia), K9Axxx (Samsung), H27Uxxx (Hynix), "
                "29Fxxx (Intel/Spectek), FGBxxx (YMTC).",
        "action": "Введите парт-номер кнопкой «Запомнить устройство». Утилита — MPALL или ST-Tool; "
                  "конкретная сборка подбирается по тегу контроллера (виден в MPALL после подключения).",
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
        "fw": "9275",
    },
    "13FE:3200": {
        "controller_vendor": "Phison Electronics",
        "controller_part": "PS2231/PS2251 [PMAP]",
        "fw": "PMAP",
    },
}

FLASH_ID_DB = {
    "8984643C": {
        "maker": "Intel",
        "cell": "MLC",
        "layout": "3CE/Single Channel",
        "capacity": "48GB",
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
    },
    "controllers": {
        "13FE:3200": "Phison PS2231 / PS2251 (старая серия, USB 2.0)",
        "13FE:5200": "Phison PS2251-67 / PS2251-68 / PS2251-07",
        "13FE:5500": "Phison PS2251-07 / PS2251-09 (USB 3.0)",
        "13FE:6300": "Phison PS2251-17 / PS2317 (USB 3.2)",
        "13FE:3E00": "Phison PS2251-61 / PS2251-67",
        "13FE:4100": "Phison PS2251-67 / PS2251-68",
        "0951:1600": "Kingston DataTraveler (контроллер смотрите в низкоуровневом отчёte)",
        "0951:1666": "Kingston DataTraveler 3.0 (часто Phison PS2251)",
        "090C:1000": "Silicon Motion SM3257 / SM3267 / SM3281",
        "090C:3000": "Silicon Motion SM3255AA / SM3257ENLT (ISP/Boot Mode)",
        "058F:6387": "Alcor AU6989SN / AU6998SN",
        "058F:1234": "Alcor SC908SN / AU6989SN (Generic USB Flash Disk, сборные флешки)",
        "0BDA:9210": "Realtek RTL9210 / RTL9210B (USB 3.2 to NVMe/SATA Bridge)",
        "152D:0583": "JMicron JMS583 (USB 3.1 Gen2 to NVMe Bridge)",
        "174C:2362": "ASMedia ASM2362 (USB 3.1 Gen2 to NVMe Bridge)",
    },
    "nand_vendors": {
        "98": "Kioxia (Toshiba)",
        "AD": "SK Hynix",
        "EC": "Samsung",
        "45": "SanDisk / Western Digital",
        "2C": "Micron Technology",
        "89": "Intel",
        "C2": "Macronix",
        "01": "AMD / Spansion",
        "EF": "Sanyo",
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
    },
    "firmware_links": {},
    "learned": {},
    "updated_at": 0,
}

# ---------- Расшифровка Flash ID ----------

ONFI_DENSITY_LO = {
    0x0: None, 0x1: 1, 0x2: 2, 0x3: 4, 0x4: 8, 0x5: 16,
    0x6: 32, 0x7: 64, 0x8: 128, 0x9: 256, 0xA: 512,
}
ONFI_DENSITY_HI = {
    0x0: None, 0x1: 128, 0x2: 256, 0x3: 512, 0x4: 1024,
    0x5: 2048, 0x6: 4096, 0x7: 8192,
}


def decode_flash_id(fid_bytes, nand_db):
    if not fid_bytes or all(b == 0x00 or b == 0xFF for b in fid_bytes[:4]):
        return None
    maker_hex = f"{fid_bytes[0]:02X}"
    if maker_hex not in nand_db:
        return None
    maker_name = nand_db[maker_hex]
    fid_hex = " ".join(f"{b:02X}" for b in fid_bytes[:6])
    fid_key = "".join(f"{b:02X}" for b in fid_bytes[:4])

    known = FLASH_ID_DB.get(fid_key)
    if known:
        line = (f"{fid_key} - {known['maker']} - {known['layout']} "
                f"[{known['cell']}] -> Total Capacity = {known['capacity']}")
        return {"fid_hex": fid_hex, "maker": known["maker"],
                "cell_type": known["cell"], "density": known["capacity"],
                "fl_line": line}

    cell_byte = fid_bytes[2] if len(fid_bytes) > 2 else 0
    cell_bits = (cell_byte >> 2) & 0x03
    cell_types = {0: "SLC", 1: "MLC", 2: "TLC", 3: "QLC/3D"}
    cell_str = cell_types.get(cell_bits, "NAND")
    dens_gbit = ONFI_DENSITY_LO.get(fid_bytes[3] & 0x0F) if len(fid_bytes) > 3 else None
    if dens_gbit is None and len(fid_bytes) > 4:
        dens_gbit = ONFI_DENSITY_HI.get((fid_bytes[4] >> 4) & 0x0F)
    if dens_gbit:
        gb = round(dens_gbit / 8)
        dens_str = f"≈{gb} ГБ на кристалл ({dens_gbit} Гбит)"
    else:
        dens_str = "не определён"
    return {"fid_hex": fid_hex, "maker": maker_name,
            "cell_type": cell_str, "density": dens_str,
            "fl_line": f"{fid_key} - {maker_name} [{cell_str}] -> {dens_str}"}


def find_flash_in_dump(raw, nand_db):
    """Ищет валидный Flash ID по всему дампу ответа контроллера."""
    if not raw:
        return None, None
    for off in range(0, min(len(raw) - 8, 256)):
        f = decode_flash_id(raw[off:off + 8], nand_db)
        if f:
            return f, off
    return None, None


# ---------- Низкоуровневый доступ ----------

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = -1
FILE_BEGIN = 0
IOCTL_SCSI_PASS_THROUGH_DIRECT = 0x4D014
SCSI_IOCTL_DATA_IN = 1
IOCTL_DISK_GET_LENGTH_INFO = 0x0007405C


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


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def fetch_url_text(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "ModernChipGenius/6.9"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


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


def send_raw_cdb(handle, cdb_bytes, transfer_len=512,
                 timeout=10, retries=2, retry_delay=0.3):
    """SCSI passthrough с повторами."""
    kernel32 = ctypes.windll.kernel32
    for attempt in range(max(1, retries)):
        data_buffer = ctypes.create_string_buffer(transfer_len)
        sptwb = SCSI_PASS_THROUGH_DIRECT_WITH_BUFFER()
        sptwb.spt.Length = ctypes.sizeof(SCSI_PASS_THROUGH_DIRECT)
        sptwb.spt.CdbLength = len(cdb_bytes)
        sptwb.spt.SenseInfoLength = 32
        sptwb.spt.DataIn = SCSI_IOCTL_DATA_IN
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
        if status and sptwb.spt.ScsiStatus == 0:
            raw = data_buffer.raw
            if any(b != 0x00 for b in raw) or any(b != 0xFF for b in raw):
                return raw
        if attempt < max(1, retries) - 1:
            time.sleep(retry_delay)
    return None


def read_capacity(handle):
    """SCSI READ CAPACITY (10): реальный объём от контроллера."""
    raw = send_raw_cdb(handle, [0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0], 8,
                       timeout=10, retries=2)
    if not raw or len(raw) < 8:
        return None
    last_lba = int.from_bytes(raw[0:4], "big")
    block_size = int.from_bytes(raw[4:8], "big")
    if block_size == 0 or last_lba == 0:
        return None
    return last_lba, block_size


# ---------- Пул вендорных команд ----------

VENDOR_CDB_POOL = [
    ("Phison #1", [0x06, 0x05, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0, 0x10)),
    ("Phison #2", [0x06, 0x05, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x02], (0, 0x10)),
    ("Phison #3", [0x06, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0, 0x10)),
    ("SMI #1", [0xF0, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Alcor #1", [0x06, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00], (0,)),
    ("Alcor #2", [0x06, 0x03, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00], (0,)),
    ("Alcor #3", [0x06, 0x02, 0x21, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00], (0,)),
    ("Chipsbank #1", [0xCB, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00], (0,)),
    ("Innostor #1", [0xEC, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
]

CHIP_NAME_PATTERNS = [
    rb"(PS2251-[0-9A-Z]{2}|PS230[0-9]|PS22[23][13])",
    rb"(AU6989[A-Z]{0,2}|AU6998[A-Z]{0,2}|AU6999|SC908[A-Z0-9]{0,3})",
    rb"(SM32[0-9A-Z]{2,6})",
    rb"(CBM20[0-9A-Z]{2,4})",
    rb"(IS9[0-9A-Z]{3})",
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
    for off in offsets:
        f = decode_flash_id(raw[off:off + 8], nand_db)
        if f:
            flash = f
            score += 5
            break
    if not flash:
        flash, _ = find_flash_in_dump(raw, nand_db)
        if flash:
            score += 3
    printable = sum(1 for b in raw[:64] if 32 <= b <= 126)
    if printable > 16:
        score += 2
    return score, chip, flash, raw


def probe_vendor_commands(handle, nand_db, prefer_vid=None,
                          timeout=10, retries=2, retry_delay=0.3):
    best = (0, None, None, None, None)
    order = list(VENDOR_CDB_POOL)
    if prefer_vid in ("13FE", "0951"):
        order.sort(key=lambda x: 0 if x[0].startswith("Phison") else 1)
    elif prefer_vid == "090C":
        order.sort(key=lambda x: 0 if x[0].startswith("SMI") else 1)
    elif prefer_vid == "058F":
        order.sort(key=lambda x: 0 if x[0].startswith("Alcor") else 1)
    elif prefer_vid == "1E3D":
        order.sort(key=lambda x: 0 if x[0].startswith("Chipsbank") else 1)
    elif prefer_vid == "1F75":
        order.sort(key=lambda x: 0 if x[0].startswith("Innostor") else 1)
    for name, cdb, offsets in order:
        raw = send_raw_cdb(handle, cdb, 512, timeout=timeout,
                           retries=retries, retry_delay=retry_delay)
        score, chip, flash, ok_raw = score_response(raw, nand_db, offsets)
        if score > best[0]:
            best = (score, chip, flash, ok_raw, name)
        if flash and chip:
            break
    return best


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
    bad = 0
    for pct in probe_pct:
        offset = int(total * pct / 100)
        offset -= offset % 512
        data = read_sector(handle, offset)
        if data is None:
            results.append(f"{pct}%: ОШИБКА чтения")
            bad += 1
        elif all(b in (0x00, 0xFF) for b in data):
            results.append(f"{pct}%: пусто (0x00/0xFF)")
            bad += 1
        else:
            results.append(f"{pct}%: OK")
    if bad == len(probe_pct):
        verdict = "флешка не отдаёт данные — канал данных мёртв или переразметка"
    elif bad:
        verdict = "вероятен фейковый объём: данные читаются не по всему объёму"
    else:
        verdict = "секторы по всему объёму читаются"
    return {"verdict": verdict, "details": results,
            "claimed_gb": round(total / (1024**3), 2)}


# ---------- Пересброс USB-порта (реанимация) ----------

CR_SUCCESS = 0


def reset_usb_port(pnp_device_id):
    try:
        cfg = ctypes.windll.cfgmgr32
        devinst = ctypes.c_ulong(0)
        pid = pnp_device_id or ""
        ret = cfg.CM_Locate_DevNodeW(ctypes.byref(devinst), pid, 0)
        if ret != CR_SUCCESS:
            return f"устройство не найдено (CR={ret})"
        ret = cfg.CM_Disable_DevNode(devinst, None, None, 0)
        if ret != CR_SUCCESS:
            return f"не удалось отключить (CR={ret})"
        time.sleep(2.0)
        ret = cfg.CM_Enable_DevNode(devinst, 0)
        if ret != CR_SUCCESS:
            return f"отключено, но не включено (CR={ret}) — перетыкните флешку вручную"
        return "OK: USB-устройство перезапущено"
    except Exception as e:
        return f"ошибка: {e}"


def rescue_probe(drive_path, usb_pnpid, vid, nand_db, log_cb):
    steps = []
    log_cb("Реанимация: пересброс USB-устройства...")
    r = reset_usb_port(usb_pnpid)
    steps.append(("Пересброс USB", r))
    log_cb(f"  → {r}")
    time.sleep(2.0)

    handle, err = open_device(drive_path)
    if handle is None:
        steps.append(("Открытие дисkа", f"нет доступа (Код {err}); переподключите флешку и повторите"))
        return steps, None, None, None
    try:
        log_cb("Реанимация: раскачка контроллера...")
        for i in range(3):
            send_raw_cdb(handle, [0x12, 0x00, 0x00, 0x00, 96, 0x00], 96,
                         timeout=30, retries=1)
            time.sleep(0.5)
        steps.append(("Раскачка", "3 команды INQUIRY отправлены"))

        log_cb("Реанимация: агрессивный опрос вендорных команд (до 5 попыток на команду)...")
        score, chip, flash, raw, src = probe_vendor_commands(
            handle, nand_db, vid, timeout=30, retries=5, retry_delay=1.0)
        steps.append(("Опрос пула", f"лучший ответ: «{src}» (score {score})" if src else "ответов нет"))
        if src:
            log_cb(f"  → ответ получен на команду «{src}», score {score}")

        log_cb("Реанимация: проверка секторов по всему объёму...")
        cap = check_real_capacity(handle, probe_pct=(1, 10, 25, 50, 75, 90, 99))
        steps.append(("Проверка ёмкости", f"заявлено {cap['claimed_gb']} GB — {cap['verdict']}"))
        for det in cap.get("details", []):
            log_cb(f"  → {det}")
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
        res = {
            "scsi_vendor": v_id, "scsi_product": p_id, "scsi_rev": p_rev,
            "vs_ascii": "".join(chr(b) if 32 <= b <= 126 else "." for b in vs_bytes),
            "chip": None, "flash": None, "fw": None, "dump": None,
            "probe": None, "capacity": None, "real_gb": None,
        }

        if vid in ("13FE", "0951") or "PHISON" in v_id.upper():
            # Перебор трёх вендорных CDB Phison: прошивки PS2231 отвечают на разные субкоманды
            raw = None
            for cdb in ([0x06, 0x05, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01],
                        [0x06, 0x05, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x02],
                        [0x06, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01]):
                raw = send_raw_cdb(handle, cdb, 512, timeout=10, retries=3)
                if raw:
                    break
            if raw:
                m = re.search(rb"(PS2251-[0-9A-Z]{2}|2251-[0-9A-Z]{2}|230[0-9])", raw)
                chip_name = m.group(1).decode("ascii") if m else f"Phison (Rev: {p_rev})"
                if not chip_name.startswith("PS") and chip_name.startswith("22"):
                    chip_name = "PS" + chip_name
                mode = "Boot Mode" if (len(raw) > 0xA0 and raw[0xA0] in (0x01, 0xA5)) else "Normal Mode"
                res["chip"] = f"{chip_name} [{mode}]"
                res["flash"] = decode_flash_id(raw[0:8], nand_db) or decode_flash_id(raw[0x10:0x18], nand_db)
                res["fw"] = f"{raw[0x94]:02X}.{raw[0x95]:02X}.{raw[0x96]:02X}" if len(raw) > 0x96 else p_rev
                res["dump"] = " ".join(f"{b:02X}" for b in raw[:64])
        elif vid == "090C":
            ...
        elif vid == "058F":
            ...
        # Пул команд, если Flash ID так и не найден
        if not res.get("flash"):
            score, chip2, flash2, raw2, src = probe_vendor_commands(handle, nand_db, vid)
            ...
        # READ CAPACITY
        rc = read_capacity(handle)
        ...
        if claimed_gb and claimed_gb > 0:
            res["capacity"] = check_real_capacity(handle)
        return res
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)
