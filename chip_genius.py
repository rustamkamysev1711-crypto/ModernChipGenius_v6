import ctypes
from ctypes import wintypes
import json
import os
import re
import sys
import threading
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
USB_IDS_URL = "http://www.linux-usb.org/usb.ids"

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
        "4857": "FirstChip Microelectronics",
        "8564": "Transcend Information, Inc.",
        "125F": "ADATA Technology Co., Ltd.",
    },
    "controllers": {
        "13FE:3200": "Phison PS2251-50 / PS2251-33 / PS2251-60 (PMAP Mode) | Phison MPALL v3.29 / v3.63",
        "13FE:3600": "Phison PS2251-50 / PS2251-60 (PRAM Mode) | Phison MPALL v3.63",
        "13FE:3E00": "Phison PS2251-60 / PS2251-61 | Phison MPALL v3.63",
        "13FE:4100": "Phison PS2251-67 | Phison MPALL v3.63 / v3.72",
        "13FE:4200": "Phison PS2251-68 | Phison UPTOOL v2.093",
        "13FE:5100": "Phison PS2251-03 (USB 3.0) | Phison MPALL v3.72",
        "13FE:5500": "Phison PS2251-07 / PS2251-09 (USB 3.0) | Phison MPALL / UPTOOL",
        "13FE:6300": "Phison PS2251-09 / PS2251-17 (USB 3.1/3.2) | Phison ST-TOOL",
        "13FE:6500": "Phison PS2251-17 / PS2251-19 | Phison ST-TOOL v3.81+",
        "0951:1666": "Phison PS2251-07 / PS2251-09 / PS2251-19 (Kingston) | Phison MPALL / ST-TOOL",
        "0951:1643": "Phison PS2251-61 / PS2251-67 (Kingston) | Phison MPALL v3.72",
        "090C:1000": "Silicon Motion SM3257 / SM3267 / SM3271 / SM3281 | SMI MPTool",
        "090C:3000": "Silicon Motion SM3255AA / SM3257ENLT (ISP/Test Mode) | SMI MPTool",
        "058F:6387": "Alcor Micro AU6989SN / AU6998SN | AlcorMP",
        "058F:1234": "Alcor Micro Boot / Test Mode | AlcorMP",
        "4857:5050": "FirstChip FC1178BC / FC1179 | FirstChip MpTools",
        "1F75:0903": "Innostor IS903 (USB 3.0) | Innostor IS903 MPTool",
        "1F75:0917": "Innostor IS917 (USB 3.0) | Innostor IS917 MPTool",
        "1E3D:2099": "Chipsbank CBM2099E / CBM2099S | Chipsbank UMPTool",
        "0BDA:9210": "Realtek RTL9210 / RTL9210B (NVMe/SATA Bridge) | Realtek UTHSB_MPtool",
        "152D:0583": "JMicron JMS583 (NVMe Bridge) | JMicron FW Tool",
        "174C:2362": "ASMedia ASM2362 (NVMe Bridge) | ASMedia FW Tool",
    },
    "nand_vendors": {
        "98": "Kioxia (Toshiba)",
        "45": "SanDisk / Western Digital",
        "2C": "Micron Technology",
        "89": "Intel",
        "AD": "SK Hynix",
        "EC": "Samsung",
        "9B": "YMTC (Yangtze Memory)",
        "C8": "ESMT / GigaDevice",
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


def query_lowlevel_device(physical_drive_path, vid, pid, nand_db):
    if not physical_drive_path:
        return {"error": "Путь к физическому диску не найден"}

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = wintypes.HANDLE

    handle = kernel32.CreateFileW(
        physical_drive_path,
        GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        0,
        None,
    )

    if handle == INVALID_HANDLE_VALUE or handle == 0xFFFFFFFFFFFFFFFF:
        return {
            "error": f"Нет доступа к {physical_drive_path} (Код: {ctypes.GetLastError()}). Нужны права Администратора."
        }

    try:
        inq_raw = send_raw_cdb(handle, [0x12, 0x00, 0x00, 0x00, 96, 0x00], 96)
        if not inq_raw:
            return {"error": "Устройство отклонило стандартную команду SCSI INQUIRY."}

        removable = bool((inq_raw[1] >> 7) & 1)
        scsi_version = inq_raw[2]
        vendor_id = inq_raw[8:16].decode("ascii", errors="replace").strip()
        product_id = inq_raw[16:32].decode("ascii", errors="replace").strip()
        product_rev = inq_raw[32:36].decode("ascii", errors="replace").strip()
        vs_bytes = inq_raw[36:56]

        result = {
            "scsi_vendor": vendor_id,
            "scsi_product": product_id,
            "scsi_rev": product_rev,
            "removable": "Да (Flash)" if removable else "Нет (Fixed / USB-Bridge)",
            "scsi_version": f"SPC-{scsi_version}",
            "vendor_specific_ascii": "".join(
                chr(b) if 32 <= b <= 126 else "." for b in vs_bytes
            ),
            "vendor_specific_hex": " ".join(f"{b:02X}" for b in vs_bytes[:16]),
            "vendor_probe": None,
        }

   if vid in ("13FE", "0951"):
            phison_raw = send_raw_cdb(
                handle, [0x06, 0x05, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], 512
            )
            if not phison_raw:
                phison_raw = send_raw_cdb(
                    handle, [0x06, 0x06, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], 512
                )
            if phison_raw:
                fid_bytes = phison_raw[16:24] if phison_raw[0] == 0 else phison_raw[0:8]
                fid_hex = " ".join(f"{b:02X}" for b in fid_bytes[:6])
                nand_maker = nand_db.get(f"{fid_bytes[0]:02X}", "Не распознан (режим PMAP)")
                fw_ver = (
                    f"{phison_raw[0x94]:02X}.{phison_raw[0x95]:02X}.{phison_raw[0x96]:02X}"
                    if len(phison_raw) > 0x96
                    else "N/A"
                )
                result["vendor_probe"] = {
                    "protocol": "Phison GetInfo (CDB 0x06 0x05 / 0x06)",
                    "flash_id_hex": fid_hex,
                    "nand_vendor": nand_maker,
                    "internal_fw": fw_ver,
                    "raw_dump": " ".join(f"{b:02X}" for b in phison_raw[:32]),
                }


        elif vid == "090C":
            smi_raw = send_raw_cdb(
                handle,
                [0xF0, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01],
                512,
            )
            if smi_raw:
                fid_bytes = smi_raw[0:8]
                fid_hex = " ".join(f"{b:02X}" for b in fid_bytes)
                nand_maker = nand_db.get(f"{fid_bytes[0]:02X}", "Неизвестный чип NAND")
                result["vendor_probe"] = {
                    "protocol": "Silicon Motion Vendor-Specific (CDB 0xF0 0x20)",
                    "flash_id_hex": fid_hex,
                    "nand_vendor": nand_maker,
                    "raw_dump": " ".join(f"{b:02X}" for b in smi_raw[:32]),
                }

        elif vid in ("0BDA", "152D", "174C"):
            vpd_raw = send_raw_cdb(handle, [0x12, 0x01, 0x80, 0x00, 64, 0x00], 64)
            if vpd_raw and vpd_raw[1] == 0x80:
                page_len = vpd_raw[3]
                nvme_serial = (
                    vpd_raw[4 : 4 + page_len].decode("ascii", errors="replace").strip()
                )
                result["vendor_probe"] = {
                    "protocol": "SCSI VPD Page 0x80 (Bridge Pass-Through)",
                    "bridge_target_serial": nvme_serial,
                    "raw_dump": " ".join(
                        f"{b:02X}" for b in vpd_raw[: min(32, 4 + page_len)]
                    ),
                }

        return result
    finally:
        kernel32.CloseHandle(handle)


class ModernChipGenius:

    def __init__(self, root):
        self.root = root
        admin_badge = (
            "[Администратор]" if is_admin() else "[Без прав Администратора]"
        )
        self.root.title(
            f"Modern ChipGenius v3.0 (Vendor-Specific + Auto-Update DB) {admin_badge}"
        )
        self.root.geometry("940x720")
        self.root.minsize(800, 600)

        self.db = self.load_or_create_db()
        self.devices_data = []
        self.setup_ui()
        self.scan_usb_devices()

    def load_or_create_db(self):
        if not os.path.exists(DB_FILENAME):
            try:
                with open(DB_FILENAME, "w", encoding="utf-8") as f:
                    json.dump(DEFAULT_DATABASE, f, ensure_ascii=False, indent=4)
            except Exception:
                pass
            return DEFAULT_DATABASE
        try:
            with open(DB_FILENAME, "r", encoding="utf-8") as f:
                data = json.load(f)
                for k, v in DEFAULT_DATABASE.items():
                    if k not in data:
                        data[k] = v
                return data
        except Exception:
            return DEFAULT_DATABASE

    def start_online_db_update(self):
        self.btn_update_db.config(state=tk.DISABLED, text="⏳ Загрузка базы...")
        self.status_var.set(f"Подключение к {USB_IDS_URL}...")
        threading.Thread(target=self._download_and_parse_usb_ids, daemon=True).start()

    def _download_and_parse_usb_ids(self):
        try:
            req = urllib.request.Request(
                USB_IDS_URL, headers={"User-Agent": "ModernChipGenius/3.0"}
            )
            with urllib.request.urlopen(req, timeout=15) as response:
                raw_data = response.read().decode("latin-1", errors="replace")

            new_vendors = dict(self.db.get("vendors", {}))
            new_controllers = dict(self.db.get("controllers", {}))

            current_vid = None
            added_devices = 0

            for line in raw_data.splitlines():
                if not line or line.startswith("#"):
                    continue

                if not line.startswith("\t"):
                    match_v = re.match(r"^([0-9a-fA-F]{4})\s+(.+)$", line)
                    if match_v:
                        current_vid = match_v.group(1).upper()
                        v_name = match_v.group(2).strip()
                        new_vendors[current_vid] = v_name
                elif line.startswith("\t") and not line.startswith("\t\t") and current_vid:
                    match_d = re.match(r"^\t([0-9a-fA-F]{4})\s+(.+)$", line)
                    if match_d:
                        pid = match_d.group(1).upper()
                        d_name = match_d.group(2).strip()
                        key = f"{current_vid}:{pid}"
                        if key not in new_controllers:
                            new_controllers[key] = d_name
                            added_devices += 1

            self.db["vendors"] = new_vendors
            self.db["controllers"] = new_controllers

            with open(DB_FILENAME, "w", encoding="utf-8") as f:
                json.dump(self.db, f, ensure_ascii=False, indent=2)

            self.root.after(
                0,
                lambda: self._on_db_update_success(
                    len(new_vendors), len(new_controllers), added_devices
                ),
            )

        except Exception as e:
            self.root.after(0, lambda: self._on_db_update_error(str(e)))

    def _on_db_update_success(self, total_v, total_c, added_d):
        self.btn_update_db.config(
            state=tk.NORMAL, text="🌐 Обновить базу (linux-usb.org)"
        )
        self.status_var.set(
            f"База обновлена! Производителей: {total_v}, Устройств/Контроллеров: {total_c}"
        )
        self.scan_usb_devices()
        messagebox.showinfo(
            "Обновление завершено",
            f"База VID/PID успешно обновлена из сети!\n\n"
            f"Всего производителей: {total_v}\n"
            f"Всего записей VID:PID: {total_c} (+{added_d} новых)",
        )

    def _on_db_update_error(self, err_msg):
        self.btn_update_db.config(
            state=tk.NORMAL, text="🌐 Обновить базу (linux-usb.org)"
        )
        self.status_var.set("Ошибка обновления базы данных.")
        messagebox.showerror(
            "Ошибка сети", f"Не удалось скачать базу usb.ids:\n{err_msg}"
        )

    def setup_ui(self):
        toolbar = ttk.Frame(self.root, padding=10)
        toolbar.pack(fill=tk.X)

        ttk.Button(
            toolbar, text="🔄 Сканировать шину", command=self.scan_usb_devices
        ).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(
            toolbar, text="📋 Копировать отчет", command=self.copy_report
        ).pack(side=tk.LEFT, padx=5)
        ttk.Button(
            toolbar, text="💾 Экспорт в JSON", command=self.export_json
        ).pack(side=tk.LEFT, padx=5)

        self.btn_update_db = ttk.Button(
            toolbar,
            text="🌐 Обновить базу (linux-usb.org)",
            command=self.start_online_db_update,
        )
        self.btn_update_db.pack(side=tk.RIGHT)

        columns = ("name", "vid", "pid", "drive", "serial")
        self.tree = ttk.Treeview(
            self.root, columns=columns, show="headings", height=9
        )
        self.tree.heading("name", text="Устройство")
        self.tree.heading("vid", text="VID")
        self.tree.heading("pid", text="PID")
        self.tree.heading("drive", text="Диск")
        self.tree.heading("serial", text="Серийный номер")

        self.tree.column("name", width=330)
        self.tree.column("vid", width=75, anchor=tk.CENTER)
        self.tree.column("pid", width=75, anchor=tk.CENTER)
        self.tree.column("drive", width=130, anchor=tk.CENTER)
        self.tree.column("serial", width=250)

        self.tree.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
        self.tree.bind("<<TreeviewSelect>>", self.on_select_device)

        lbl_details = ttk.Label(
            self.root,
            text="Детальный отчет (WMI + SCSI Inquiry + Vendor-Specific Commands):",
        )
        lbl_details.pack(anchor=tk.W, padx=10)

        self.details_text = scrolledtext.ScrolledText(
            self.root, height=18, font=("Consolas", 10), bg="#1e1e1e", fg="#d4d4d4"
        )
        self.details_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=(2, 5))

        self.status_var = tk.StringVar(
            value=f"Загружено записей в базе: {len(self.db.get('vendors', {}))} VID / {len(self.db.get('controllers', {}))} PID"
        )
        status_bar = ttk.Label(
            self.root,
            textvariable=self.status_var,
            relief=tk.SUNKEN,
            anchor=tk.W,
            padding=(5, 2),
        )
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

    def scan_usb_devices(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.devices_data.clear()
        self.details_text.delete(1.0, tk.END)

        try:
            c = wmi.WMI()
            usb_devices = c.Win32_PnPEntity(PNPClass="USB")
            disk_drives = c.Win32_DiskDrive(InterfaceType="USB")

            disk_map = {}
            for disk in disk_drives:
                pnp_id = disk.PNPDeviceID or ""
                disk_map[pnp_id] = {
                    "device_id": disk.DeviceID,
                    "model": disk.Model,
                    "size_gb": (
                        round(int(disk.Size) / (1024**3), 2) if disk.Size else "N/A"
                    ),
                    "partitions": disk.Partitions,
                    "firmware": disk.FirmwareRevision or "N/A",
                }

            vendors_db = self.db.get("vendors", {})
            controllers_db = self.db.get("controllers", {})
            nand_db = self.db.get("nand_vendors", {})

            for dev in usb_devices:
                dev_id = dev.DeviceID or ""
                vid_match = re.search(r"VID_([0-9A-Fa-f]{4})", dev_id)
                pid_match = re.search(r"PID_([0-9A-Fa-f]{4})", dev_id)

                if not vid_match or not pid_match:
                    continue

                vid = vid_match.group(1).upper()
                pid = pid_match.group(1).upper()

                parts = dev_id.split("\\")
                serial = parts[-1] if len(parts) > 2 else "Нет данных"
                if "&" in serial:
                    serial = "Не задан (системный ID)"

                vendor_name = vendors_db.get(
                    vid, dev.Manufacturer or "Неизвестный производитель"
                )
                controller = controllers_db.get(
                    f"{vid}:{pid}", "Не найдено в базе (обновите базу или см. SCSI)"
                )

                linked_disk = None
                lowlevel_data = None
                for d_pnp, d_info in disk_map.items():
                    if serial != "Не задан (системный ID)" and serial in d_pnp:
                        linked_disk = d_info
                        lowlevel_data = query_lowlevel_device(
                            d_info["device_id"], vid, pid, nand_db
                        )
                        break

                drive_label = linked_disk["device_id"] if linked_disk else "—"

                info = {
                    "Name": dev.Name or "USB Device",
                    "VID": vid,
                    "PID": pid,
                    "Vendor": vendor_name,
                    "SerialNumber": serial,
                    "ControllerGuess": controller,
                    "DeviceID": dev_id,
                    "Status": dev.Status or "OK",
                    "DiskInfo": linked_disk,
                    "LowLevel": lowlevel_data,
                }
                self.devices_data.append(info)
                self.tree.insert(
                    "", tk.END, values=(info["Name"], vid, pid, drive_label, serial)
                )

            if self.tree.get_children():
                first_item = self.tree.get_children()[0]
                self.tree.selection_set(first_item)
                self.on_select_device(None)

        except Exception as e:
            messagebox.showerror("Ошибка WMI", f"Не удалось просканировать шину USB:\n{e}")

    def format_report(self, info):
        lines = [
            f"Описание устройства  : {info['Name']}",
            f"Статус               : {info['Status']}",
            f"PnP Device ID        : {info['DeviceID']}",
            "=" * 72,
            f"USB Vendor ID (VID)  : {info['VID']} ({info['Vendor']})",
            f"USB Product ID (PID) : {info['PID']}",
            f"Серийный номер       : {info['SerialNumber']}",
            f"Определение по базе  : {info['ControllerGuess']}",
        ]

        if info["DiskInfo"]:
            d = info["DiskInfo"]
            lines.extend([
                "=" * 72,
                f"Физический диск      : {d['device_id']}",
                f"Модель накопителя    : {d['model']}",
                f"Объем                : {d['size_gb']} ГБ (Разделов: {d['partitions']})",
                f"Прошивка (WMI)       : {d['firmware']}",
            ])

        if info["LowLevel"]:
            s = info["LowLevel"]
            lines.append("=" * 72)
            lines.append("[НИЗКОУРОВНЕВЫЙ ОПРОС — SCSI INQUIRY 0x12]")
            if "error" in s:
                lines.append(f"Ошибка опроса        : {s['error']}")
            else:
                lines.extend([
                    f"SCSI Vendor ID       : '{s['scsi_vendor']}'",
                    f"SCSI Product ID      : '{s['scsi_product']}'",
                    f"SCSI Revision        : '{s['scsi_rev']}'",
                    f"Тип носителя         : {s['removable']} ({s['scsi_version']})",
                    f"Vendor-Specific ASCII: {s['vendor_specific_ascii']}",
                    f"Vendor-Specific HEX  : {s['vendor_specific_hex']}",
                ])

                if s.get("vendor_probe"):
                    vp = s["vendor_probe"]
                    lines.append("-" * 72)
                    lines.append(f"[VENDOR-SPECIFIC PROBE — {vp['protocol']}]")
                    if "flash_id_hex" in vp:
                        lines.append(f"Flash ID (FID) HEX   : {vp['flash_id_hex']}")
                        lines.append(f"Производитель NAND   : {vp['nand_vendor']}")
                    if "internal_fw" in vp:
                        lines.append(f"Внутренняя прошивка  : {vp['internal_fw']}")
                    if "bridge_target_serial" in vp:
                        lines.append(
                            f"Серийный № за мостом : {vp['bridge_target_serial']}"
                        )
                    lines.append(f"Сырой дамп (32 байта): {vp['raw_dump']}")

        return "\n".join(lines)

    def on_select_device(self, event):
        selected = self.tree.selection()
        if not selected:
            return
        index = self.tree.index(selected[0])
        info = self.devices_data[index]
        self.details_text.delete(1.0, tk.END)
        self.details_text.insert(tk.END, self.format_report(info))

    def copy_report(self):
        text = self.details_text.get(1.0, tk.END).strip()
        if text:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            messagebox.showinfo("Готово", "Отчет скопирован в буфер обмена!")

    def export_json(self):
        if not self.devices_data:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
            title="Сохранить отчет",
        )
        if path:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.devices_data, f, ensure_ascii=False, indent=4)
            messagebox.showinfo("Успех", f"Данные сохранены в {path}")


if __name__ == "__main__":
    if not is_admin():
        if getattr(sys, "frozen", False):
            ctypes.windll.shell32.ShellExecuteW(
                None, "runas", sys.executable, "", None, 1
            )
        else:
            ctypes.windll.shell32.ShellExecuteW(
                None, "runas", sys.executable, f'"{os.path.abspath(__file__)}"', None, 1
            )
        sys.exit(0)

    root = tk.Tk()
    app = ModernChipGenius(root)
    root.mainloop()
