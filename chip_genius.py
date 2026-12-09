import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import subprocess
import threading
import re
import ctypes
import webbrowser
from datetime import datetime

try:
    import wmi
    import pythoncom
    HAS_WMI = True
except ImportError:
    HAS_WMI = False


CONTROLLER_DB = {
    ("0951", "1666"): ("Phison PS2251-07 / PS2251-09", "Kingston DataTraveler", "Phison MPALL / Phison ST-TOOL"),
    ("0951", "1643"): ("Phison PS2251-61 / PS2251-67", "Kingston DataTraveler G3", "Phison MPALL v3.72"),
    ("13FE", "5500"): ("Phison PS2251-07 (PS2307)", "Phison Reference / OEM", "Phison MPALL / UPTOOL"),
    ("13FE", "6300"): ("Phison PS2251-09 (PS2309)", "Phison USB 3.1 Gen1", "Phison ST-TOOL / MPALL"),
    ("13FE", "4100"): ("Phison PS2251-67", "Phison USB 2.0", "Phison MPALL v3.63"),
    ("090C", "1000"): ("Silicon Motion SM3257EN / SM3267 / SM3281", "SMI Reference / Transcend / A-Data", "SMI MPTool (Dyna Mass Storage)"),
    ("090C", "3000"): ("Silicon Motion (ISP Recovery / Test Mode)", "SMI Bootloader Mode", "SMI MPTool (требуется прошивка ISP)"),
    ("8564", "1000"): ("Silicon Motion SM3257 / SM3267 / Alcor", "Transcend JetFlash", "Transcend Online Recovery / SMI MPTool"),
    ("058F", "6387"): ("Alcor Micro AU6989SN / AU6989AN", "Alcor Reference / Generic", "AlcorMP (Alcor Micro MPTool)"),
    ("058F", "1234"): ("Alcor Micro (Flash Not Detected / Test Mode)", "Alcor Boot Mode", "AlcorMP (проверьте контакт NAND)"),
    ("0781", "5567"): ("SanDisk Controller (Proprietary)", "SanDisk Cruzer Blade", "Не прошивается публичными MPTool"),
    ("0781", "5581"): ("SanDisk USB 3.0 Controller", "SanDisk Ultra", "Не прошивается публичными MPTool"),
    ("048D", "1167"): ("ITE IT1167B", "Integrated Technology Express", "ITE U1167 MPTool"),
    ("048D", "1176"): ("ITE IT1176", "Integrated Technology Express", "ITE IT1176 MPTool"),
    ("1E3D", "198A"): ("Chipsbank CBM2098 / CBM2099", "Chipsbank Reference", "Chipsbank APTool / UMPTool"),
    ("1E3D", "2099"): ("Chipsbank CBM2099E", "Chipsbank Reference", "Chipsbank UMPTool v7200"),
    ("154B", "00ED"): ("Phison / Silicon Motion OEM", "PNY Attache", "Phison MPALL / SMI MPTool"),
    ("04E8", "61F5"): ("Samsung UFS / eMMC Bridge (ASMedia/JMicron)", "Samsung Portable SSD T5/T7", "Samsung Magician"),
    ("174C", "55AA"): ("ASMedia ASM1153E / ASM2362", "SATA / NVMe USB Bridge", "ASMedia MPTool / Firmware Updater"),
    ("152D", "0578"): ("JMicron JMS578", "SATA to USB 3.0 Bridge", "JMicron FW Update Tool"),
    ("0BDA", "9210"): ("Realtek RTL9210 / RTL9210B", "NVMe/SATA USB 3.1 Bridge", "Realtek UTHSB_MPtool"),
}

VENDOR_DB = {
    "0951": "Kingston Technology",
    "13FE": "Phison Electronics Corp.",
    "090C": "Silicon Motion, Inc.",
    "8564": "Transcend Information, Inc.",
    "058F": "Alcor Micro Corp.",
    "0781": "SanDisk Corp.",
    "048D": "Integrated Technology Express (ITE)",
    "1E3D": "Chipsbank Microelectronics",
    "154B": "PNY Technologies",
    "04E8": "Samsung Electronics",
    "174C": "ASMedia Technology Inc.",
    "152D": "JMicron Technology Corp.",
    "0BDA": "Realtek Semiconductor Corp.",
    "05AC": "Apple Inc.",
    "046D": "Logitech Inc.",
    "8087": "Intel Corp.",
    "045E": "Microsoft Corp.",
    "04F2": "Chicony Electronics",
}


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False


def format_bytes(size_bytes):
    if not size_bytes or size_bytes <= 0:
        return "0 Б (Нет носителя / 0 MB)"
    gb = size_bytes / (1024 ** 3)
    gib = size_bytes / (1000 ** 3)
    return f"{gb:.2f} ГиБ ({gib:.1f} ГБ / {size_bytes:,} байт)"


class ModernChipGeniusApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Modern ChipGenius + FlashFix Suite v6.0")
        self.root.geometry("1120x740")
        self.root.minsize(960, 620)
        self.root.configure(bg="#0f172a")

        self.devices = []
        self.selected_device = None

        self._setup_styles()
        self._build_ui()
        self.refresh_devices()

    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")

        bg_dark = "#0f172a"
        bg_panel = "#1e293b"
        fg_text = "#f8fafc"
        accent = "#3b82f6"

        style.configure("TFrame", background=bg_dark)
        style.configure("Panel.TFrame", background=bg_panel)
        style.configure("TLabel", background=bg_dark, foreground=fg_text, font=("Segoe UI", 10))
        style.configure("Header.TLabel", background=bg_dark, foreground="#38bdf8", font=("Segoe UI", 15, "bold"))
        style.configure("Sub.TLabel", background=bg_dark, foreground="#94a3b8", font=("Segoe UI", 9))

        style.configure(
            "Treeview",
            background=bg_panel,
            foreground=fg_text,
            fieldbackground=bg_panel,
            rowheight=28,
            font=("Segoe UI", 9),
            borderwidth=0,
        )
        style.configure(
            "Treeview.Heading",
            background="#334155",
            foreground="#f8fafc",
            font=("Segoe UI", 9, "bold"),
            borderwidth=1,
        )
        style.map("Treeview", background=[("selected", accent)], foreground=[("selected", "#ffffff")])
        style.configure("Accent.TButton", font=("Segoe UI", 9, "bold"), padding=6)

    def _build_ui(self):
        top_bar = ttk.Frame(self.root, padding=(14, 10))
        top_bar.pack(fill=tk.X)

        title_frame = ttk.Frame(top_bar)
        title_frame.pack(side=tk.LEFT)
        ttk.Label(title_frame, text="Modern ChipGenius + FlashFix Suite", style="Header.TLabel").pack(anchor=tk.W)
        admin_status = "Администратор (Полный доступ WMI/DiskPart)" if is_admin() else "Обычный пользователь (Часть функций ограничена)"
        ttk.Label(title_frame, text=f"Анализ USB-контроллеров, VID/PID, геометрии разделов и диагностика NAND | {admin_status}", style="Sub.TLabel").pack(anchor=tk.W)

        btn_frame = ttk.Frame(top_bar)
        btn_frame.pack(side=tk.RIGHT)

        ttk.Button(btn_frame, text="Обновить устройства", style="Accent.TButton", command=self.refresh_devices).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn_frame, text="Копировать отчёт", style="Accent.TButton", command=self.copy_report).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn_frame, text="Сохранить в TXT", style="Accent.TButton", command=self.save_report).pack(side=tk.LEFT, padx=4)

        paned = ttk.PanedWindow(self.root, orient=tk.VERTICAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 12))

        tree_frame = ttk.Frame(paned)
        paned.add(tree_frame, weight=2)

        columns = ("port", "name", "vid_pid", "serial", "controller", "drive", "size")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", selectmode="browse")

        self.tree.heading("port", text="Шина / Порт")
        self.tree.heading("name", text="Устройство USB")
        self.tree.heading("vid_pid", text="VID : PID")
        self.tree.heading("serial", text="Серийный номер")
        self.tree.heading("controller", text="Контроллер (Предполож.)")
        self.tree.heading("drive", text="Буква")
        self.tree.heading("size", text="Объём")

        self.tree.column("port", width=110, anchor=tk.W)
        self.tree.column("name", width=230, anchor=tk.W)
        self.tree.column("vid_pid", width=110, anchor=tk.CENTER)
        self.tree.column("serial", width=165, anchor=tk.W)
        self.tree.column("controller", width=220, anchor=tk.W)
        self.tree.column("drive", width=65, anchor=tk.CENTER)
        self.tree.column("size", width=150, anchor=tk.E)

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<<TreeviewSelect>>", self.on_select_device)

        notebook = ttk.Notebook(paned)
        paned.add(notebook, weight=3)

        tab_report = ttk.Frame(notebook)
        notebook.add(tab_report, text="Детальный паспорт устройства (ChipGenius)")

        self.report_text = tk.Text(
            tab_report,
            bg="#1e293b",
            fg="#e2e8f0",
            insertbackground="#ffffff",
            font=("Consolas", 10),
            padx=12,
            pady=12,
            borderwidth=0,
            wrap=tk.WORD,
        )
        self.report_text.pack(fill=tk.BOTH, expand=True)

        tab_tools = ttk.Frame(notebook, padding=14)
        notebook.add(tab_tools, text="FlashFix: Диагностика и очистка")

        ttk.Label(
            tab_tools,
            text="Инструменты низкоуровневой проверки и сброса таблицы разделов накопителя",
            font=("Segoe UI", 11, "bold"),
            foreground="#38bdf8",
        ).pack(anchor=tk.W, pady=(0, 6))

        ttk.Label(
            tab_tools,
            text="Внимание: Операция DiskPart Clean полностью удаляет все разделы и данные на выбранном физическом USB-накопителе. Используйте при ошибках RAW, защите от записи или сбое разметки.",
            foreground="#fca5a5",
            wraplength=980,
        ).pack(anchor=tk.W, pady=(0, 12))

        tools_btn_row = ttk.Frame(tab_tools)
        tools_btn_row.pack(anchor=tk.W, pady=4)

        ttk.Button(tools_btn_row, text="Снять атрибут Read-Only (DiskPart)", command=self.clear_readonly).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(tools_btn_row, text="Очистить разметку (DiskPart Clean)", command=self.clean_disk).pack(side=tk.LEFT, padx=8)
        ttk.Button(tools_btn_row, text="Поиск MPTool по VID/PID в базе", command=self.search_mptool_web).pack(side=tk.LEFT, padx=8)

        self.tool_log = tk.Text(
            tab_tools,
            height=10,
            bg="#0b1120",
            fg="#34d399",
            font=("Consolas", 9),
            padx=10,
            pady=10,
            borderwidth=0,
        )
