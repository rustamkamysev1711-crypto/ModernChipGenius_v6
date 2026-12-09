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
# Запушили новую версию файла - у всех пользователей база обновилась.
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
    "13FE:3E00": "Phison MPALL v3.72.0B",
    "13FE:4100": "Phison MPALL v3.63.0C / UPtool v2.070",
    "090C:1000": "SMI MPTool V2.5.x",
    "090C:3000": "SMI MPTool V2.5.42+ (Boot Mode)",
    "058F:6387": "AlcorMP 17.x / 19.x",
    "0951:1666": "Kingston DataTraveler 3.0: Phison MPALL v3.72.0B или ST-Tool",
    "0951:1600": "Kingston: MPALL / ST-Tool - смотрите тег контроллера в отчёте",
}

VID_TOOLS_DB = {
    "13FE": "Phison: MPALL / ST-Tool / UPTool - версию подбирайте по тегу контроллера",
    "0951": "Kingston: чаще Phison - MPALL / ST-Tool; иногда SMI - SM32xx MPTool",
    "090C": "SMI: MPTool (версия по чипу SM32xx)",
    "058F": "Alcor: AlcorMP 14.x/17.x/19.x или AlcorDSMP",
    "1F75": "Innostor: MPTool (903/916/917/918)",
    "1E3D": "Chipsbank: APTool / CBM209X UMPTool",
    "0BDA": "Realtek: UMPtool / RTL9210 Firmware Updater",
    "152D": "JMicron: JMS583/JMS578 FW Update Tool",
    "174C": "ASMedia: ASM2362/ASM2364 MPTool",
}

SEARCH_HINT = "Где взять: usbdev.ru (раздел Файлы), flashboot.ru - поиск по VID/PID или тегу контроллера"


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
    return "Утилита не определена - ищите по VID/PID", SEARCH_HINT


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
        "13FE:4100": "Phison PS2251-67 / PS2251-68",
        "0951:1600": "Kingston DataTraveler (контроллер смотрите в низкоуровневом отчёте)",
        "0951:1666": "Kingston DataTraveler 3.0 (часто Phison PS2251)",
        "090C:1000": "Silicon Motion SM3257 / SM3267 / SM3281",
        "090C:3000": "Silicon Motion SM3255AA / SM3257ENLT (ISP/Boot Mode)",
        "058F:6387": "Alcor AU6989SN / AU6998SN",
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
    "updated_at": 0,
}

# ---------- Расшифровка Flash ID (ONFI) ----------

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
    maker_name = nand_db.get(maker_hex, f"Unknown ({maker_hex}h)")
    cell_byte = fid_bytes[2] if len(fid_bytes) > 2 else 0
    cell_bits = (cell_byte >> 2) & 0x03
    cell_types = {
        0: "SLC (1 бит/ячейку)",
        1: "MLC (2 бита/ячейку)",
        2: "TLC (3 бита/ячейку)",
        3: "QLC (4 бита/ячейку)",
    }
    cell_str = cell_types.get(cell_bits, "NAND")
    dens_gbit = ONFI_DENSITY_LO.get(fid_bytes[3] & 0x0F) if len(fid_bytes) > 3 else None
    if dens_gbit is None and len(fid_bytes) > 4:
        dens_gbit = ONFI_DENSITY_HI.get((fid_bytes[4] >> 4) & 0x0F)
    if dens_gbit:
        gb = round(dens_gbit / 8)
        dens_str = f"~{gb} ГБ на кристалл ({dens_gbit} Гбит)"
    else:
        dens_str = "не определён"
    fid_hex = " ".join(f"{b:02X}" for b in fid_bytes[:6])
    return {"fid_hex": fid_hex, "maker": maker_name,
            "cell_type": cell_str, "density": dens_str}


# ---------- Низкоуровневый доступ (SCSI passthrough) ----------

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
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def fetch_url_text(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "ModernChipGenius/6.2"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def send_raw_cdb(handle, cdb_bytes, transfer_len=512):
    kernel32 = ctypes.windll.kernel32
    data_buffer = ctypes.create_string_buffer(transfer_len)
    sptwb = SCSI_PASS_THROUGH_DIRECT_WITH_BUFFER()
    sptwb.spt.Length = ctypes.sizeof(SCSI_PASS_THROUGH_DIRECT)
    sptwb.spt.CdbLength = len(cdb_bytes)
    sptwb.spt.SenseInfoLength = 32
    sptwb.spt.DataIn = SCSI_IOCTL_DATA_IN
    sptwb.spt.DataTransferLength = transfer_len
    sptwb.spt.TimeOutValue = 5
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
    if not status or sptwb.spt.ScsiStatus != 0:
        return None
    return data_buffer.raw


def phison_read(handle, res, p_rev, nand_db):
    raw = send_raw_cdb(handle, [0x06, 0x05, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], 512)
    if not raw:
        return
    m = re.search(rb"(PS2251-[0-9A-Z]{2}|2251-[0-9A-Z]{2}|230[0-9])", raw)
    chip_name = m.group(1).decode("ascii") if m else f"Phison (Rev: {p_rev})"
    if not chip_name.startswith("PS") and chip_name.startswith("22"):
        chip_name = "PS" + chip_name
    mode = "Boot Mode" if (len(raw) > 0xA0 and raw[0xA0] in (0x01, 0xA5)) else "Normal Mode"
    res["chip"] = f"{chip_name} [{mode}]"
    res["flash"] = decode_flash_id(raw[0:8], nand_db) or decode_flash_id(raw[0x10:0x18], nand_db)
    res["fw"] = f"{raw[0x94]:02X}.{raw[0x95]:02X}.{raw[0x96]:02X}" if len(raw) > 0x96 else p_rev
    res["dump"] = " ".join(f"{b:02X}" for b in raw[:32])


def query_lowlevel(drive_path, vid, nand_db):
    if not drive_path:
        return {"error": "Диск не привязан."}
    if not is_admin():
        return {"error": "Запустите программу от имени Администратора для чтения Flash ID и памяти NAND."}
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = wintypes.HANDLE
    handle = kernel32.CreateFileW(
        drive_path, GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None,
    )
    if handle == INVALID_HANDLE_VALUE or handle == 0xFFFFFFFFFFFFFFFF:
        return {"error": f"Нет доступа к {drive_path} (Код: {ctypes.GetLastError()})."}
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
        }
        if vid in ("13FE", "0951") or "PHISON" in v_id.upper():
            phison_read(handle, res, p_rev, nand_db)
            if vid == "0951" and not res["chip"]:
                res["chip"] = f"Kingston (Rev: {p_rev}) - контроллер не опознан"
        elif vid == "090C":
            raw = send_raw_cdb(handle, [0xF0, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
                                        0x00, 0x00, 0x00, 0x01], 512)
            if raw:
                m = re.search(rb"(SM32[0-9A-Z]{2,6})", raw)
                res["chip"] = m.group(1).decode("ascii") if m else f"SMI (Rev: {p_rev})"
                res["flash"] = decode_flash_id(raw[0:8], nand_db)
                res["dump"] = " ".join(f"{b:02X}" for b in raw[:32])
        elif vid == "058F":
            raw = send_raw_cdb(handle, [0x06, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
                                        0x01, 0x00, 0x00, 0x00], 512)
            if raw:
                res["chip"] = f"Alcor AU6989/AU6998 (Rev: {p_rev})"
                res["flash"] = decode_flash_id(raw[0:8], nand_db)
                res["dump"] = " ".join(f"{b:02X}" for b in raw[:32])
        return res
    finally:
        kernel32.CloseHandle(handle)


def parse_usb_ids(text):
    """Разбирает файл usb.ids в словари vendors и controllers."""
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


# ---------- Приложение ----------

class ModernChipGenius:
    def __init__(self, root):
        self.root = root
        badge = "[Администратор]" if is_admin() else "[Обычный режим]"
        self.root.title(f"Modern ChipGenius v6.2 {badge}")
        self.root.geometry("920x720")
        self.db = self.load_db()
        self.devices = []
        self.build_ui()
        self.scan()
        self.auto_check_updates()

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

    def save_db(self, db):
        db["updated_at"] = int(time.time())
        try:
            with open(DB_FILENAME, "w", encoding="utf-8") as f:
                json.dump(db, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
        self.refresh_db_status()

    def db_age_days(self):
        ts = self.db.get("updated_at", 0)
        return (time.time() - ts) / 86400 if ts else None

    def refresh_db_status(self):
        days = self.db_age_days()
        if days is None:
            txt = "База: никогда не обновлялась"
        else:
            txt = f"База обновлена: {int(days)} дн. назад"
        if hasattr(self, "lbl_status"):
            self.lbl_status.config(text=txt)

    # ---------- Обновление базы ----------

    def auto_check_updates(self):
        days = self.db_age_days()
        if days is None or days >= UPDATE_INTERVAL_DAYS:
            self.update_db_online(silent=True)

    def update_db_online(self, silent=False):
        self.btn_upd.config(state=tk.DISABLED, text="Загрузка...")
        threading.Thread(target=self._download_worker, args=(silent,), daemon=True).start()

    def _download_worker(self, silent):
        report = []
        try:
            # 1) USB VID/PID с usb-ids
            text = fetch_url_text(USB_IDS_URL)
            vendors, ctrls = parse_usb_ids(text)
            self.db["vendors"].update(vendors)
            merged = 0
            for k, v in ctrls.items():
                if k not in self.db["controllers"]:
                    self.db["controllers"][k] = v
                    merged += 1
            report.append(f"USB VID/PID: +{merged} новых записей")
        except Exception as e:
            if not silent:
                report.append(f"usb-ids: ошибка ({e})")

        try:
            # 2) База контроллеров/Flash из вашего репозитория
            remote = json.loads(fetch_url_text(REMOTE_DB_URL))
            for section in ("controllers", "nand_vendors"):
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
                report.append(f"{section}: +{added} обновлений")
        except Exception:
            # Файл может ещё не существовать - это не ошибка
            pass

        self.save_db(self.db)
        self.root.after(0, lambda: self._update_done(report, silent))

    def _update_done(self, report, silent):
        self.btn_upd.config(state=tk.NORMAL, text="Обновить базу")
        self.refresh_db_status()
        self.scan()
        if silent:
            if report:
                self.txt.insert(tk.END, "База обновлена: " + "; ".join(report) + "\n")
        else:
            msg = "\n".join(report) if report else "Не удалось получить данные."
            messagebox.showinfo("Обновление базы", msg)

    # ---------- Самообучение ----------

    def learn_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Нет выбора", "Сначала выберите устройство в списке.")
            return
        try:
            dev = self.devices[int(sel[0])]
        except (ValueError, IndexError):
            return
        key = f"{dev[chr(118)+chr(105)+chr(100)]}:{dev[chr(112)+chr(105)+chr(100)]}"
        if key in self.db["controllers"]:
            messagebox.showinfo("Уже есть", f"{key} уже есть в базе.")
            return
        name = dev["name"]
        self.db["controllers"][key] = name
        if dev["vid"] not in self.db["vendors"]:
            self.db["vendors"][dev["vid"]] = dev.get("vendor", "Неизвестно")
        try:
            self.save_db(self.db)
            messagebox.showinfo("Запомнено", f"{key} сохранён как {name}")
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))

    # ---------- Интерфейс ----------

    def build_ui(self):
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill=tk.X)
        ttk.Button(top, text="Сканировать", command=self.scan).pack(side=tk.LEFT, padx=3)
        ttk.Button(top, text="Копировать отчет", command=self.copy_text).pack(side=tk.LEFT, padx=3)
        ttk.Button(top, text="Сохранить JSON", command=self.save_json).pack(side=tk.LEFT, padx=3)
        ttk.Button(top, text="Запомнить устройство", command=self.learn_device).pack(side=tk.LEFT, padx=3)
        self.btn_upd = ttk.Button(top, text="Обновить базу", command=lambda: self.update_db_online(silent=False))
        self.btn_upd.pack(side=tk.RIGHT)
        self.lbl_status = ttk.Label(top, text="")
        self.lbl_status.pack(side=tk.RIGHT, padx=10)

        cols = ("name", "vid", "pid", "drive", "serial")
        self.tree = ttk.Treeview(self.root, columns=cols, show="headings", height=8)
        self.tree.heading("name", text="Устройство")
        self.tree.heading("vid", text="VID")
        self.tree.heading("pid", text="PID")
        self.tree.heading("drive", text="Диск")
        self.tree.heading("serial", text="Серийный номер")
        self.tree.column("name", width=310)
        self.tree.column("vid", width=70, anchor=tk.CENTER)
        self.tree.column("pid", width=70, anchor=tk.CENTER)
        self.tree.column("drive", width=150, anchor=tk.CENTER)
        self.tree.column("serial", width=240)
        self.tree.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        self.txt = scrolledtext.ScrolledText(self.root, height=18, font=("Consolas", 10),
                                             bg="#1e1e1e", fg="#d4d4d4")
        self.txt.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        self.refresh_db_status()

    # ---------- Сканирование ----------

    def scan(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.devices.clear()
        self.txt.delete(1.0, tk.END)
        try:
            c = wmi.WMI()
            usb_list = c.Win32_PnPEntity(PNPClass="USB")
            disk_list = c.Win32_DiskDrive(InterfaceType="USB")
            disks = []
            for d in disk_list:
                dev_id = d.DeviceID or ""
                if dev_id and not dev_id.startswith("\\\\.\\"):
                    dev_id = "\\\\.\\" + dev_id
                disks.append({
                    "used": False,
                    "pnp": (d.PNPDeviceID or "").upper(),
                    "id": dev_id,
                    "model": d.Model or "USB Disk",
                    "gb": round(int(d.Size) / (1024**3), 2) if d.Size else 0.0,
                    "parts": d.Partitions or 0,
                    "fw": d.FirmwareRevision or "N/A",
                })
            v_db = self.db.get("vendors", {})
            c_db = self.db.get("controllers", {})
            n_db = self.db.get("nand_vendors", {})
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
                ll = query_lowlevel(linked["id"], vid, n_db) if linked else None
                hint = c_db.get(f"{vid}:{pid}", "Не найдено в базе")
                final_chip = f"{ll['chip']} ({hint})" if (ll and ll.get("chip")) else hint
                tool, tool_src = recommend_mptool(vid, final_chip, pid)
                item_data = {
                    "name": dev.Name or "USB Device",
                    "vid": vid,
                    "pid": pid,
                    "vendor": v_db.get(vid, dev.Manufacturer or "Неизвестно"),
                    "serial": serial,
                    "chip": final_chip,
                    "tool": tool,
                    "tool_src": tool_src,
                    "did": did,
                    "disk": linked,
                    "ll": ll,
                }
                self.devices.append(item_data)
                self.tree.insert("", tk.END, iid=str(len(self.devices) - 1), values=(
                    item_data["name"], vid, pid,
                    linked["model"] if linked else "-",
                    serial,
                ))
        except Exception as e:
            self.txt.insert(tk.END, f"Ошибка сканирования: {e}\n")

    # ---------- Отчёт ----------

    def format_report(self, d):
        lines = ["=" * 72,
                 f"Устройство      : {d['name']}",
                 f"ID устройства   : {d['did']}",
                 f"Производитель   : {d['vendor']}",
                 f"VID / PID       : {d['vid']} / {d['pid']}",
                 f"Серийный номер  : {d['serial']}"]
        disk = d.get("disk")
        if disk:
            lines += [f"Диск            : {disk['model']} ({disk['gb']} GB, разделов: {disk['parts']})",
                      f"Прошивка диска  : {disk['fw']}"]
        lines.append("-" * 72)
        ll = d.get("ll")
        if ll is None:
            lines.append("Низкоуровневые данные: диск не привязан (подключите накопитель).")
        elif ll.get("error"):
            lines.append(f"Низкоуровневые данные: {ll['error']}")
        else:
            lines += [f"SCSI Vendor     : {ll['scsi_vendor']}",
                      f"SCSI Product    : {ll['scsi_product']}",
                      f"SCSI Revision   : {ll['scsi_rev']}",
                      f"Vendor String   : {ll['vs_ascii']}"]
            if ll.get("chip"):
                lines.append(f"Контроллер      : {ll['chip']}")
            if ll.get("flash"):
                fl = ll["flash"]
                lines += [f"Flash ID        : {fl['fid_hex']}",
                          f"Производитель   : {fl['maker']}",
                          f"Тип ячеек       : {fl['cell_type']}",
                          f"Объём кристалла : {fl.get('density', 'не определён')}"]
            if ll.get("fw"):
                lines.append(f"Прошивка (FW)   : {ll['fw']}")
            if ll.get("dump"):
                lines.append(f"Dump (32 байта) : {ll['dump']}")
        lines += ["-" * 72,
                  f"Рекомендуемая утилита: {d['tool']}",
                  f"Где скачать         : {d.get('tool_src', SEARCH_HINT)}",
                  "=" * 72, ""]
        return "\n".join(lines)

    def on_select(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        self.txt.delete(1.0, tk.END)
        try:
            idx = int(sel[0])
            self.txt.insert(tk.END, self.format_report(self.devices[idx]))
        except (ValueError, IndexError):
            pass

    def copy_text(self):
        text = self.txt.get(1.0, tk.END).strip()
        if not text:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()

    def save_json(self):
        if not self.devices:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json", filetypes=[("JSON", "*.json")],
            initialfile="report.json",
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.devices, f, ensure_ascii=False, indent=2, default=str)
        except Exception as e:
            messagebox.showerror("Ошибка сохранения", str(e))


if __name__ == "__main__":
    root = tk.Tk()
    app = ModernChipGenius(root)
    root.mainloop()
