import ctypes
from ctypes import wintypes
import json
import os
import queue
import sqlite3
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
import shutil
import csv
import html
import datetime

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


def classify_usb_device(dev):
    """Шина + тип устройства для дерева портов: USB 3.x / 2.0 / 1.1 + категория."""
    name = str(dev.get("name") or "").lower()
    dtype = str(dev.get("type") or dev.get("description") or "").lower()
    vid = str(dev.get("vid") or "").upper()
    ui = dev.get("usb_info") or {}
    speed = str(ui.get("speed") or "").lower()
    disk = str((dev.get("disk") or {}).get("model") or "").lower()

    sock = str(ui.get("socket") or "").lower()
    if "3.0" in sock:
        bus = "USB 3.0 гнездо"
    elif "2.0" in sock:
        bus = "USB 2.0 гнездо"
    elif "1.1" in sock or "1.0" in sock:
        bus = "USB 1.1 гнездо"
    elif "super" in speed or re.search(r"usb\s?3", speed):
        bus = "USB 3.x (шина)"
    elif "high" in speed or re.search(r"usb\s?2", speed) or "usb 2.0" in name:
        bus = "USB 2.0 (шина)"
    elif "full" in speed or "low" in speed or "1.1" in speed:
        bus = "USB 1.1 (шина)"
    elif re.search(r"3\.[012]", name):
        bus = "USB 3.x"
    else:
        bus = "Прочие"

    if "composite" in name or "составное" in name:
        return bus, "Составное устройство"
    if "mass storage" in dtype or "запоминающее" in name or "usb disk" in name \
            or "flash" in dtype or "flash" in name:
        if "ssd" in disk or "ssd" in name:
            return bus, "SSD"
        if ("hdd" in disk or "hard" in disk or "external" in disk
                or "wd " in disk or "seagate" in disk or "toshiba" in disk):
            return bus, "Жёсткий диск"
        return bus, "Флешка"
    if "мышь" in name or "mouse" in name:
        return bus, "Мышь"
    if "клавиатур" in name or "keyboard" in name:
        return bus, "Клавиатура"
    if "принтер" in name or "printer" in name or vid in ("03F0", "04A9"):
        return bus, "Принтер"
    if "wireless" in name or "wi-fi" in name or "wlan" in name or "802.11" in name:
        return bus, "Wi-Fi-модуль"
    if "webcam" in name or "camera" in name or "камер" in name:
        return bus, "Камера"
    if "audio" in name or "audio" in dtype or "наушник" in name:
        return bus, "Аудио"
    if "hub" in name or "хаб" in name:
        return bus, "USB-хаб"
    return bus, "Другое устройство"


def get_app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


DB_FILENAME = os.path.join(get_app_dir(), "usb_ids.json")
LOG_FILENAME = os.path.join(get_app_dir(), "chipgenius_log.txt")
USB_IDS_URL = "https://usb-ids.gowdy.us/usb.ids"
REMOTE_DB_URL = (
    "https://raw.githubusercontent.com/rustamkamyshev1711-crypto/"
    "ModernChipGenius_v8.62/main/controllers.json"
)
UPDATE_INTERVAL_DAYS = 7
HANDOFF_UPLOAD_URL = "https://0x0.st"
BESTFREE_REPAIR_URL = "https://www.bestfree.ru/article/device/flash-repair.php"
REMOTE_PATCH_URL = (
    "https://raw.githubusercontent.com/rustamkamyshev1711-crypto/"
    "ModernChipGenius_v8.62/main/patch.json"
)
APP_VERSION = "8.62"
THEME_FILE = os.path.join(get_app_dir(), "theme.json")
MARKING_IMAGE_URL = "https://www.bestfree.ru/article/device/FlashRepair_11_small.png"
MARKING_IMAGE_PATH = os.path.join(get_app_dir(), "markings", "flash_repair.png")
PATCH_FORMAT = 1

# ---------- Встроенная инструкция пользователя ----------

INSTRUCTION_TEXT = """
MODERN CHIPGENIUS v8.62 — ИНСТРУКЦИЯ ПОЛЬЗОВАТЕЛЯ
================================================================

ПЕРЕД НАЧАЛОМ
----------------------------------------------------------------
Запускайте программу правой кнопкой -> «Запуск от имени
администратора». Без прав Администратора диагностика (тест
поверхности, починка, спасение) работать не будет.
Рядом с программой живут служебные файлы — НЕ УДАЛЯЙТЕ их:
  usb_ids.json        база контроллеров и выученных флешек
  flash_knowledge.db  база знаний (SQL)
  ai_knowledge.json   память ИИ-советника
  chipgenius_log.txt  журнал
  theme.json          выбранная тема
  boot_backup_*.bin   БЭКАПЫ ЗАГРУЗЧИКОВ — ваш откат!
  папка markings      картинки маркировки чипов

УСТРОЙСТВО ОКНА
----------------------------------------------------------------
- Селектор «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху: «все устройства» или
  закреплённая флешка — опрос и операции идут только по ней.
  Справа: «Обновить базу» (свежая база VID/PID) и
  «Загрузить обновление» (подхватить файл патча).
- Слева — дерево СЕКЦИЙ. Клик по секции меняет кнопки справа.
- Середина — дерево ПОРТОВ: шины USB 3.x / 2.0 / 1.1, под ними
  устройства с VID, PID, контроллером и диском. Клик по строке —
  полный отчёт в нижнем окне.
- Нижнее окно — отчёт устройства и живой журнал.
- Наведите мышь на кнопку — всплывёт подсказка.
- КРАСНАЯ секция «Опасная зона» — кнопки, стирающие данные.
  Программа всегда спросит подтверждение перед стиранием.

СЕКЦИЯ «СКАНИРОВАНИЕ И ОТЧЁТЫ»
----------------------------------------------------------------
Сканировать        пересканирует USB; контроллер, Flash ID и
                   скорость приходят фоном через несколько секунд
Копировать отчёт   отчёт в буфер обмена + сохранение в .txt
Сохранить JSON     всё сканирование в .json
Проверка здоровья  быстрый тест памяти (16 точек, 1–3 мин).
                   Вердикт: живая / деградирует / на грани отказа
Стоп всех процессов останавливает все фоновые операции
ИИ-советник        локальный самообучающийся советник (офлайн)
Сравнить           таблица всех устройств
Экспорт CSV/HTML   таблица в Excel / готовый HTML-отчёт
Сменить тему       тёмная <-> светлая, запоминается

СЕКЦИЯ «ДИАГНОСТИКА НОСИТЕЛЯ»
----------------------------------------------------------------
Тест поверхности     читает весь диск, считает сбойные секторы.
                     «Стоп» сохраняет пройденную часть.
Проверка на поделку  тест объёма: пишет маркеры и перечитывает.
                     Подделка рапортует «записано», данные
                     теряются. СТИРАЕТ ДАННЫЕ!
Извлечь накопитель   безопасное извлечение
Проверить и подключить сверка раздела с загрузочником, rescan,
                     возврат буквы диска
Спасение файлов      вытаскивает фото/PDF/архивы/mp3 по
                     сигнатурам даже при мёртвой ФС. Сохраняйте
                     ТОЛЬКО на другой диск!
Полный опрос         перебор ~176 вендорных команд — ищет Flash ID
                     у неизвестного контроллера
Flash ID             точечный запрос Flash ID. Работает в
                     MP/Boot-режиме; в обычном контроллер ID не
                     отдаёт — программа честно скажет об этом
График деградации    здоровье устройства по всем прошлым тестам

СЕКЦИЯ «ОПАСНАЯ ЗОНА — ДАННЫЕ БУДУТ УНИЧТОЖЕНЫ»
----------------------------------------------------------------
Тест записи          перезаписывает 128 МБ нулями, показывает
                     реальную скорость записи
Низкоуровн. формат   FORMAT UNIT + нули по всему объёму. Чинит
                     фантомную разметку, готовит к MP-утилите
Восстановить том     diskpart: чистая разметка, exFAT, буква.
                     Файлы НЕ вернуть
Реанимация           пересброс USB-порта без выдёргивания,
                     «раскачка» контроллера, опрос команд
Починить загрузочник восстанавливает загрузчик БЕЗ потери
                     данных: чинит VBR из его копии; если MBR
                     стёрт — ищет живой загрузочник по типовым
                     LBA и пересоздаёт MBR. Перед записью —
                     автоматический бэкап в boot_backup_*.bin
Вернуть из бэкапа    откат секторов 0–15 к состоянию до починки
Макс. восстановление один запуск: спасение файлов -> тест
                     поверхности -> починка загрузчика

СЕКЦИЯ «ЭКСТРЕННЫЕ МЕРЫ»
----------------------------------------------------------------
Диагноз Boot-режима       ждёт ли контроллер прошивку (Boot/MP)
Экстренное восстановление конвейер из 7 шагов: диагноз ->
                          проба живости -> переподключение ->
                          diskpart online -> защитный MBR ->
                          chkdsk (чтение) -> повторная проба
Проверка живости          одна проба INQUIRY (2 с): отвечает ли
                          накопитель вообще

СЕКЦИЯ «ОБУЧЕНИЕ И БАЗА»
----------------------------------------------------------------
Захват команд        записывает вендорные команды в патч
Запомнить устройство закрепляет Flash ID в базе навсегда:
                     после MP-утилиты нажмите сюда — ID будет
                     подставляться сразу в таблицы и отчёты
Забыть устройство    убрать запись из базы
История устройства   все прошлые сканы и операции по серийнику
Маркировка чипов     инструкция по вскрытию: где контроллер
                     (PS2251…, AU6989SN…), где NAND
                     (TH58…, K9A…, MT29F…)
База знаний (SQL)    содержимое flash_knowledge.db
Спросить ИИ онлайн   облачный вопрос (нужен ключ AI_API_KEY)
Обновить база        онлайн-база VID/PID
Загрузить обновление подхватить свежий flash_patch_*.json
Заметка              личная пометка по устройству

СЕКЦИЯ «ПРОШИВКИ»
----------------------------------------------------------------
Открыть прошивку   браузер на страницу утилит под ваш контроллер
Диагн. отчёт       полный текстовый отчёт в файл
Выгрузить досье    досье устройства для «второго врача»

СЕКЦИЯ «СПРАВКА»
----------------------------------------------------------------
Инструкция         это окно — полная инструкция всегда под рукой
Открыть PDF        открывает PDF-версию инструкции, если она
                   лежит рядом с программой или в «Загрузках»

ТИПОВЫЕ СЦЕНАРИИ
----------------------------------------------------------------
«Флешка работает, проверить здоровье»:
   Сканировать -> выбрать устройство -> Проверка здоровья.
   99%+ — рабочая; 95%+ — деградирует, копируйте важное;
   ниже 80% — не доверять.

«Проводник просит форматировать»:
   НЕ СОГЛАШАЙТЕСЬ! Сначала «Спасение файлов» (на другой
   диск), потом «Починить загрузочник», затем «Проверить и
   подключить». Если починка сделала хуже — «Вернуть из бэкапа».

«Флешка не видна / видна криво»:
   «Проверка живости» -> «Реанимация» -> «Диагноз Boot-режима».

«Готовлюсь к прошивке»:
   Отчёт даёт контроллер и утилиту; «Открыть прошивку» откроет
   страницу загрузки. В обычном режиме Flash ID большинство
   контроллеров не отдаёт: запустите MP-утилиту, переведите
   флешку в MP, нажмите «Flash ID», затем «Запомнить устройство».

«Подозрение на подделку»:
   «Проверка на поделку» — только на флешке без важных данных.

ЗОЛОТОЕ ПРАВИЛО: СНАЧАЛА СПАСЕНИЕ, ПОТОМ РЕМОНТ.
Любая кнопка «Опасной зоны» — только после «Спасения файлов».
================================================================
"""

INSTRUCTION_SEARCH_NAMES = [
    "Modern_ChipGenius_v862_инструкция.pdf",
    "Modern_ChipGenius_v862_инструкция.PDF",
]


def log_file(msg):
    try:
        with open(LOG_FILENAME, "a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + msg + "\n")
    except Exception:
        pass


def _parse_capacity_gb(text):
    """'32GB', '1.88 GB', '32GB (расчёт: кристалл × 1 CE)' -> float GB или None."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(ГБ|Гб|GB|Gb|gb)", str(text or ""), re.I)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", "."))
    except ValueError:
        return None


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
        "flash_id": "2C846454A900",
        "flash_line": "2C 84 64 54 A9 00 - Micron MT29F128G08CBECB - "
                      "1CE/Single Channel [MLC] -> Total Capacity = 16GB "
                      "(подтверждено вашим профилем AlcorMP; ID снят в MP-режиме — "
                      "проверяйте по Setting своей сборки)",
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
                                     "из «Полного опроса»)", "fw": "W1116V3",
                  "flash_id": "2CD31C32C600",
                  "flash_line": "2C D3 1C 32 C6 00 - Micron MT29F4T08GBCAG - "
                                "1CE/Single Channel [QLC-16K] -> Total Capacity = 128GB "
                                "(подтверждено MPTool/Dyna для этой платы)"},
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
    "2C846454": {
        "maker": "Micron", "part": "MT29F128G08CBECB", "cell": "MLC",
        "layout": "1CE/Single Channel (AlcorMP: ID 2C,84,64,54,A9,00)",
        "capacity": "16GB", "die_gb": 16, "ce_count": 1,
    },
    "8984643C": {
        "maker": "Intel", "part": "PF29FxxG08xCMFx (L85A) / xx29F16B08LxMFx (L85C)",
        "cell": "MLC",
        "layout": "Single Channel (AlcorMP: ID 89,89,64,3C,A5,00)",
        "capacity": "16GB (L85A/L85C; варианты на 64GB отличаются пятым байтом A9 — "
                    "SMI support list и база IS917 дают по геометрии ~16GB)",
        "die_gb": 16,
        "ce_count": 1,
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
    "2CD31C32C600": {
        "maker": "Micron", "part": "MT29F4T08GBCAG (N28A QLC, 96L, 1024 Гбит/CE)",
        "cell": "QLC (N28A)",
        "layout": "1CE/Single Channel [QLC-16K]",
        "capacity": "128GB (131040 MB, подтверждено MPTool/Dyna слот 04)",
        "die_gb": 128, "ce_count": 1,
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

# ---------- База Flash ID из support list SMI (вшита в программу) ----------
# Список поддержки MP-утилит SMI: part number, Flash ID, описание (поколение
# памяти). Разбирается при старте и доливается в FLASH_ID_DB; ручные записи и
# записи из патчей всегда приоритетнее.

SMI_FLASH_SUPPORT_LIST = r"""
FP29F01P2ALCQL1(Q5171A)                89092832C200          Intel 192L N4PA
PF29F01T2ALCQK2                               89092932C200          Intel 192L N4PA
PF29F01T2ALCQK4                               89092A32C200          Intel 192L N4PA
MT29F1T08GBLDH(N58R)                    2CD30C42EE30          Micron N58R
MT29F1T08GBLDH(N58R)                    2CD30C42EE31          Micron N58R
MT29F1T08GBLDH(N58R)                    2CD30C42EE3C         Micron N58R
MT29F8T08GULDHD5(N58R)               2CE38D42EE30          Micron N58R
MT29F8T08GULDH(N58R)                    2CE38D42EE31          Micron N58R
MT29F8T08GULDH(N58R)                    2CE38D42EE3C          Micron N58R
MT29F16T08GWLDHD8(N58R)             2CF38E42EE30           Micron N58R
MT29F16T08GWLDH(N58R)                 2CF38E42EE31           Micron N58R
MT29F16T08GWLDH(N58R)                 2CF38E42EE3C          Micron N58R
MT29F1T08GBLCEJ4(N48R)*2B             2CE38D32EA30          Micron N48R
MT29F16T08GWLCE                             2CF38E32EA30          Micron N48R
MT29F2T08GBLBH                               2CE31C42E830          Micron N69R
MT29F16T08GULBH                             2CF39D42E830          Micron N69R
MT29F32T08GWLBH                            2C039E42E830           Micron N69R
MT29F128G08CBCEB(L05B)                  2C844432AA04          Micron L05B
K9AFGD8J0M                                       EC5E983FCBEC          Samsung SSV5
K9AHGD8J0B                                        EC5E98AFCDEC         Samsung SSV5
K9OMGY8J5B                                       EC5ED9BF88CC         Samsung SSV5_CER
K9OKGY8S7C                                       EC1A881F70C8          Samsung SSV2_TLC
K9DMGB8S7C                                      EC1CC91F74C8          Samsung SSV2_TLC
K9PKGY8S7A(V2_MLC)                         EC1A94F364C8          Samsung SSV2_MLC
K9OUGY8J5M                                       EC5FD93F88CB          Samsung CER(SSV4_TLC)
K9XVGY8J5M(V4Q)                               EC51DD1F88CB         Samsung SSV4(QLC)
K9XVGB8J1M(V4Q)                              EC52DE1F8CCB         Samsung SSV4(CER_QLC)
K9DUGB8H1A                                      EC119B3F8ECB          Samsung CER(SSV4_TLC)
K9DUGB8SJM                                       EC119B2F8EC9          Samsung CER(SSV3_TLC)
K9OMGY8S7M                                     EC1C982F84C9          Samsung SSV3_TLC
K9DUGB8S7M                                      EC1ED92F88C9          Samsung SSV3_TLC
K9UUGY8S7M                                      EC1ED55368C9          Samsung SSV3_MLC
K9DVGB8J1M                                       EC529B3F8ECB          Samsung CER(SSV4_TLC)
K9AFGD8H0A                                       EC1ED93F88CB          Samsung CER(SSV4_TLC)
K9DUGY8H5A                                       EC1F9A3F8CCB          Samsung CER(SSV4_TLC)
K9OUGY8J5M_2Die                              EC1FD93F88CB          Samsung CER(SSV4_TLC)
K9OUGB8J1M                                       EC519A3F8CCB         Samsung CER(SSV4_TLC)
K9PMGY8J7M                                       EC5C94D364CB         Samsung SSV4_MLC(CERCE3)
K9GFGD8H0A                                       EC1C94D364CB         Samsung SSV4_MLC(CERCE3)
K9PMGY8J5A                                        EC5ED5D368CB        Samsung SSV4_MLC(CERCE3)
K9UUGB8J1A                                        EC5197D36ECB        Samsung SSV4_MLC(CERCE3)
K9UUGB8J1A                                        EC1197D36ECB        Samsung SSV4_MLC(CERCE3)
K9UUGYBJ5A                                        EC5F96D36CCB        Samsung SSV4_MLC(CERCE3)
K9PMGB8J1A                                        EC1F96D36CCB         Samsung SSV4_MLC
KLUGGAR1FA                                       EC1FD9BF88CC         Samsung SSV5
K9OUGA8J1A                                        EC519ABF8CCC         Samsung CER(SSV5)
K9DUGB8J1B                                        EC519BBF8ECC          Samsung CER(SSV5)
K9AFGD8J0B                                        EC5C98BF84CC         Samsung SSV5
K9AFGD8J0B                                        EC5C98BF84C0          Samsung SSV5
K9OMGB8J1B                                       EC5F9ABF8CCC         Samsung CER(SSV5)
K9DVGB8J1A                                        EC529BBF8ECC          Samsung CER(SSV5)
K9XVGY8J5A(V5Q)                               EC52DE6B8CCC         Samsung SSV5(CER_QLC)
K9OUGY8J6D                                       EC51E91F8CCF          Samsung SSV8
K9OVGD8J2B                                        EC51E93F8CCF          Samsung SSV8(CER)
K9OUGY8J8F                                        EC51EA3F8ECF          Samsung SSV8
K9DYGY8J5B(V8T)                                EC52EA3F8ECF          Samsung SSV8(CER_TLC)
K9OUGY8J8D                                       EC53EB3F81CF          Samsung SSV8
K9OUGY8J8H                                       EC5EA83F88CF          Samsung SSV8
K9OUGY8J8F                                        EC5FA83F88CF          Samsung SSV8
K9AKGD8J0B                                        EC5FA83F88DF          Samsung SSV8P
K9AKGD8J0B                                        EC5FA83F88EF           Samsung SSV8
K9OUGY8J8H                                       EC5FE93F8CCF          Samsung SSV8(CER)
K9AKGD8J0D                                        EC5FA89F88C3          Samsung SSV9T
H25BFT8A1BLR                                    AD7E285302B2          Hynix 128L 3Dv6
H25JGT4D1C8R                                    AD892A5300B0         Hynix 128L 3Dv6
H25BFT8A1B                                        AD5E295302B0          Hynix 128L 3Dv6
H25JGT8A1MDA-BCH                          AD89285300B2          Hynix 128L 3Dv6
H25T2TB88E                                         AD7E295302B0          Hynix 128L 3Dv6
H25BFT8A1B8R                                    AD7E285302B0          Hynix 128L 3Dv6
H25BFT8A1B                                        AD5E285302B0          Hynix 128L 3Dv6
H25JGT8A1M8R                                   AD89285300B0          Hynix 128L 3Dv6
H25JGT8B3M8R                                   AD89295300B0          Hynix 128L 3Dv6
H25BFT4D1C8R                                    AD7E2A5302B0         Hynix 128L 3Dv6
H25T3TM88C                                       AD89295300B2          Hynix 128L 3Dv6
PF29F02T2AMCQK1(N38A)                  89E3AD32C600         Intel 144L(N38)
PF29F04T2ANCQK1(N38A)                   89F3AE32C600          Intel 144L(N38)
MT29F256G08EBLCE                            2CA37832E510          Micron 128L(B36R)
MT29F512G08EBLDE(B37R)                  2CC37832EA10          Micron 128L(B37R)
MT29F2T08EMLDE                               2CD3F932EA10          Micron 128L(B37R)
MT29F2T08EMLDE                               2CE3FA32EA10          Micron 128L(B37R)
K9AHGD8J0B*2B                                  EC5FD9AF88CD        Samsung 136L 3Dv6(SSV6_CER)
K9AHGD8H0B                                      EC1E98AF84CD         Samsung 136L 3Dv6(SSV6)
K9AHGD8J0B                                        EC5E98AF84CD         Samsung 136L 3Dv6(SSV6)
K9AFGD8J0C                                        EC1C98AF84CD         Samsung 136L 3Dv6(SSV6)
K9AFGD8J0C                                        EC5C98AF84CD         Samsung 136L 3Dv6(SSV6)
JS29F01T2ALCQJ1(N38B)                     89D3AC32C204         Intel 144L(N38B)
PF29F01T2ALCQKA(N38B)                    89E3AD32C204         Intel 144L(N38B)
SDUNCIAMA-064GB(BICS5)_4B            454999037AE4          Sandisk 112L BiCS5
SDUNCIAMA-128GB(0T25)                  454898037664           Sandisk 112L BiCS5
SDUNCIAMA-128GB(0T25)                  45489803766C          Sandisk 112L BiCS5
SDUNCIAMB1TB(bics5Q)                      45489C037664          Sandisk(BiCS5)(QLC)
SDUNCIAMC1TB(bics5Q)                     45489D037A64          Sandisk(BiCS5)(QLC)
SDUNCIAMA-064GB(BICS5)_4B            454999037AEC          Sandisk 112L BiCS5
SDUNCIAMA-256GB(BICS5)                 45499A037EEC          Sandisk 112L BiCS5
SDUNCIAMA-064GB(BICS5)                 453E98037664           Sandisk 112L BiCS5
SDUNCIAMA-064GB(BICS5)                 453E980376E4           Sandisk 112L BiCS5
SDUNCIAMB-064GB(BICS5)                 453E9B03F264           Sandisk 112L BiCS5
SDUNEIOMZ-128GCE(BICS5)               45499A037E64          Sandisk 112L BiCS5
SDUNEIOMA-128GCE(BICS5)               45499A037E6C          Sandisk 112L BiCS5
SDUNCIAMA-064GB(BICS5)_2B            454899037A64          Sandisk 112L BiCS5
SDUNCIAMA-064GB(9T45)                  453EA8037AE4          Sandisk 112L BiCS5
SDUNCIAMA-064GB(9T45)                  453EA8037A64          Sandisk 112L BiCS5
SDUNCIAMA-064GB(BICS5)                 453E9803766C           Sandisk 112L BiCS5
SDUNCIAMA1-064GB(BICS5)               453E99037A64          Sandisk 112L BiCS5
SDUNEIAMA-064GCE(bics5)                453E99037A6C          Sandisk 112L BiCS5
SDUNEIOMG-128GCE(BICS5)               4548980376E4           Sandisk 112L BiCS5
SDUNCIAMA-064GB(BICS5)_2B            454899037A6C          Sandisk 112L BiCS5
SDUNCIAMA-064GB(BICS5)_2B            454899037AE4          Sandisk 112L BiCS5
SDUNCIAMA-064GB(BICS5)_2B            454899037AEC          Sandisk 112L BiCS5
SDUNCIAMA-1T00B54DEC                  45489C03766C          Sandisk 112L BiCS5
SDUNCIAMA-064GB(BICS5)_4B            454999037A6C          Sandisk 112L BiCS5
SDUNCIAMA1TB(bics5Q)                     45489C0376E4          Sandisk 112L BiCS5_QLC
SDUNCIAMA-1T00B54DEC                  45489C0376EC          Sandisk 112L BiCS5
SDUNCIAMA-256GB(BICS5)                 45499A037EE4          Sandisk 112L BiCS5
SDUNCIAMA-064GB(BICS5)_4B            454999037A64          Sandisk 112L BiCS5
SDUNEIOMA-064GCE(BICS5)               45FF98037664           Sandisk 112L BiCS5
SDUNEIOMA-064GCE(BICS5)               45FF99037A64           Sandisk 112L BiCS5
SDUNEIOBA-128GCE(BICS5)                45FF9A037E64           Sandisk 112L BiCS5
SDUNEIOMB-128GCE(BICS5)               45FF9B03F264           Sandisk 112L BiCS5
SDUNCIAMA-1TB(bics5Q)                    45FF9C037664           Sandisk(BiCS5)(QLC)
SDUNCIAMA-1TB(bics5Q)                    45FF9D037A64          Sandisk(BiCS5)(QLC)
SDUNCIAMD-2TB(bics5Q)                   45FF9E037E64           Sandisk(BiCS5)(QLC)
SDUNCIAMC-2TB(bics5Q)                    45409E037E64           Sandisk(BiCS5)(QLC)
SDUNCIAMA-1TB(bics5Q)                    45419F03F264           Sandisk(BiCS5)(QLC)
SDUNCIAMC-1TB(bics5Q)                    45499D037A64          Sandisk(BiCS5)(QLC)
H27TDG8T2D                                       AD3A14030850         Hynix 14nm
K9GDGD8U0B                                      EC3A9443A4CA         Samsung 14nm
K9GDGD8U0D                                      EC3A94C3A4CA        Samsung 14nm
H27QDG8D2B8R                                  AD3A14AB424A        Hynix 16nm
H27QFG8PDM5R                                  AD3A18A36125         Hynix 16nm
MT29F128G08CBECB(L94C)                  2C646456A5              Micron 16nm(L94C)
K9GCGD8U0D                                      ECDE94F3A4C6         Samsung 16nm
H25BFT9TC1(3DV7)_QLC                      AD892C1B30C0         Hynix 176L 3Dv7(QLC)
H25T3QA88CX548                               AD892D1B30C0         Hynix 3Dv7(QLC)
H25JGQ8F4M9R(V5QLC)                      AD892C5330A0         Hynix 3Dv5(QLC)
H25BFT9TC1(3DV7)                              AD7E280B00C0         Hynix 176L 3Dv7
H25BFT9TC1(3DV7)                              AD7E280B00C2         Hynix (HYV7)
H25BFT9TC1*2(3DV7)                          AD7E290B00C0         Hynix 176L 3Dv7
H25G9TC18CX488(3DV7)                     AD7E290B00C2         Hynix (HYV7)
H25T2TC88C(3DV7)                             AD7E2A0B00C0         Hynix (HYV7)
H25G9TD18CX576(3DV8)_1                 AD7E283B00D2         Hynix (HYV8)
H25T2TD88C_2die(V8)                         AD7E293B00D2         Hynix HYV8
SDUNCIAMA-064GB(BICS5)_4B            984999037A64          Toshiba 112L BiCS5
SDUNCIAMA-256GB(BICS5)                 98499A037EE4          Toshiba 112L BiCS5
TH58LKT1X45BADE(9T45)                    983EA8037AE4          Toshiba 112L BiCS5
SDUNCIAMA-064GB(BICS5)_2B            984899037AEC          Toshiba 112L BiCS5
TOSHI-1T00B54DEC                             98489C0376E4          Toshiba 112L BiCS5
SDUNCIAMA-1T00B54DEC                  98489C0376EC          Toshiba 112L BiCS5
TH58LKT2T25BA8H                              984899037AE4          Toshiba 112L BiCS5
SDUNCIAMA-064GB(9T45)                  983EA8037A64          Toshiba 112L BiCS5
TH58LKT0T25BA4C                               983E980376E4           Toshiba 112L BiCS5
Toshiba-064GB(BICS5)                         983E9803766C           Toshiba 112L BiCS5
TOSHI-064GB(BICS5)_2B                      984899037A6C          Toshiba 112L BiCS5
TH58LKT0T25BA4D                              983E98037664           Toshiba 112L BiCS5
TOSHI-064GB(BICS5)_2B                      984899037A64          Toshiba 112L BiCS5
SDUNCIAMA-064GB(BICS5)_4B            984999037A6C          Toshiba 112L BiCS5
TH58LKT3T25BA8J                                984999037AE4          Toshiba 112L BiCS5
TH58LKT1T25BA4K                               9848980376E4           Toshiba 112L BiCS5
TH58LKT2Y45BA8H                              9848A9037EE4          Toshiba 112L BiCS5
SDUNCIAMA-256GB(BICS5)                 98499A037EEC          Toshiba 112L BiCS5
SDUNCIAMA-064GB(BICS5)_4B            984999037AEC          Toshiba 112L BiCS5
Toshiba-128GB(0T25)                           98489803766C          Toshiba 112L BiCS5
SDUNCIAMA-256GB(BICS5)                 98499A037E64          Toshiba 112L BiCS5
Toshiba-128GB(0T25)                           984898037664           Toshiba 112L BiCS5
SDUNCIAMA-256GB(BICS5)                 98499A037E6C          Toshiba 112L BiCS5
TH58LKB4F25BA8K(BICS5Q)                 98739C0376E4          KIOXIA(BiCS5)(QLC)
TH58LKB8F25BA8J(BICS5Q)                  98779D037AE4          KIOXIA(BiCS5)(QLC)
MT29F128G08CBCAB(L95B)                 89846454A9              Intel 16nm(L95B)
MT29F128G08CBCAB(L95B)                 2C846454A9              Micron 16nm(L95B)
MT29F128G08CBCAB(L84C)                 8964643CA1              Intel 20nm(L84C)
MT29F128G08CBCAB(L84C)                 8964643CA5              Intel 20nm(L84C)
MT29F128G08CBCAB(L85C)                 8984643CA5              Intel 20nm(L85A)
MT29F128G08CBCAB(L85C)                 8984643CA9              Intel 20nm(L85C)
FNMB47R512G1KLBAEJ4(B47R)            2CC30832EA30          Micron 176L(B47R)
FNMB47R512G1KLBAEJ4(B47R)            2CC30832EA31          Micron 176L(B47R)
FNMB47R512G1KLBAEJ4(B47R)            2CC30832EA34          Micron 176L(B47T)
MT29F512G08MBLKE(B47T)                 2CC30832EA36          Micron 176L(B47T)
MT29F2T08EMLDE(B47T)                     2CE38A32EA34          Micron 176L(B47T)
FNMB47R512G1KLBAEJ4(B47R)*2        2CD38932EA30         Micron 176L(B47R)
MT29F4T08EULEE(B47R)                       2CD38932EA31         Micron 176L(B47R)
MT29F4T08EULKE(B47T)                       2CD38932EA34         Micron 176L(B47T)
MT29F8T08EWLEE                                2CE38A32EA30          Micron 176L(B47R)
FNMB47R512G1KLBAEJ4(B47R)*4        2CE38A32EA31          Micron 176L(B47R)
MT29F1T08GBLCEJ4(N48r)                   2CD30C32EA30         Micron 176L(N48R)
MT29F128G08CBCAB(L84C)                 2C64643CA1             Micron 20nm(L84C)
MT29F128G08CBCAB(L84C)*2B            2C84E53CA5             Micron 20nm(L84C)
MT29F128G08CBCAB(L84C)                 2C64643CA5             Micron 20nm(L84C)
MT29F128G08CBCAB(L85C)                 2C84643CA5             Micron 20nm(L85A)
MT29F128G08CBCAB(L85C)                 2C84643CA9             Micron 20nm(L85C)
MT29F1T08EBLCH(B58R)                      2CD30832E830          Micron 232L(B58R)
MT29F4T08EMLCH(B58R)                     2CD30832E831          Micron 232L(B58R)
MT29F8T08EULCH(B58R)                     2CE38932E830           Micron 232L(B58R)
MT29F8T08EULCH(B58R)                     2CE38932E831           Micron 232L(B58R)
MT29F16T08EWLCH(B58R)                   2CF38A32E830          Micron 232L(B58R)
MT29F16T08EWLCH(B58R)                   2CF38A32E831          Micron 232L(B58R)
MT29F1T08EBLEH3W                           2CD30832E834          Micron 276L(B68S)
MT29F1T08EBLEHD4                            2CD30832E835          Micron 276L(B68S)
MT29F8T08EULEHD5                           2CE38932E834           Micron 276L(B68S)
MT29F8T08EULEHD5                           2CE38932E835           Micron 276L(B68S)
MT29F1T08EBLEH36(B68S)                   2CD30832E836          Micron 276L(B68S)
SDYNSGDPM-128GIR1(1zMlc)             453C95937AD1         Sandisk 15nm[1z]
SDTNSHAMA-016GB(7DFL)                 453AA4937A51          Sandisk 15nm[1z]
SD15139-0128G                                   453AA6937E51          Sandisk 15nm[1z]
SDTNSHAMA-064G                             453E96937ED1          Sandisk 15nm[1z]
TC58NVG6DDLTA00                            45DE94937651          Sandisk 15nm[1z]
TC58NVG7DDLTA00                            453A94937651          Sandisk 15nm[1z]
TC58NVG6DDLTA00                            45DE949376D1          Sandisk 15nm[1z]
TC58NVG7DDLTA00                            453A949376D1          Sandisk 15nm[1z]
TC58NVG7DDLTA00                            453E96937E51           Sandisk 15nm[1z]
SDINBDG4-64G(1zMlc)                        453E97937E51           Sandisk 15nm[1z]
SDTNSHAMA-016GB(7DFL)*2              453CA5937ED1         Sandisk 15nm[1z]
SDRNKCCCH-256G                              453CA5937E50          Sandisk 15nm[1z]
SDTNSHAMA-016GB(7DFL)*2              453CA5937E51          Sandisk 15nm[1z]
TC58NVG6DDLTA00*2B                       453A95937A51          Sandisk 15nm[1z]
TC58NVG6DDLTA00*2B                       453A95937AD1         Sandisk 15nm[1z]
SDTNSHAMA-016GB(7DFL)                 453EA6937E51          Sandisk 15nm[1z]
SDYNSGERM-016G(1zMlc)                   453A96937E51          Sandisk 15nm[1z]
SDTNSHAMA-016GB(7DFL)                 453AA4937AD1         Sandisk 15nm[1z]
TC58NVG7DDLTA00*2B                       453C95937A51          Sandisk 15nm[1z]
SDYNSGERM-0128G(1zMLC)               454897937E51           Sandisk 15nm[1z]
SDYNSHERM1-0256G(1zMlc)               4548A7937E51          Sandisk 15nm[1z]
SDYNSGERM-0160G(1zMLC)               455897937E51           Sandisk 15nm[1z]
SDYNSGERM-0160G(1zMLC)               455897937ED1          Sandisk 15nm[1z]
SDYNEHBRG-256G(BICS6)                   4548A8037AE5          Sandisk 162L BiCS6
SDYNEHBRG1-256G(BICS6)                 4548A8037A65          Sandisk 162L BiCS6
FYGLRJ08028M8A-128G                      4548A9037EE5          Sandisk 162L BiCS6
FYGLRJ08028M6A-128G                      4540AA03F265          Sandisk 162L BiCS6
FYGLRJ0185B6A-128G                         4540AB03F665          Sandisk 162L BiCS6
FYGLRJ08028M8A-128G                      4548A9037E65          Sandisk BiCS6
FYGLRJ08028M4B-128G(BiCS6Q)         4540AE03F265           Sandisk BiCS6_QLC
FYGLRJ08028M4B-128G(BiCS6Q)         4540AE03F2E5           Sandisk BiCS6_QLC
FYGLRJ08028M4C-128G(BiCS6Q)        4541AF03F665           Sandisk BiCS6_QLC
FYGLRJ08028M4B-128G(BiCS6Q)         4541AF03F6E5           Sandisk BiCS6_QLC
FYGLRJ08028M4C-128G(BiCS6Q)        4548AC037A65          Sandisk BiCS6_QLC
FYGLRJ08028M4B-128G(BiCS6Q)         4548AC037AE5          Sandisk BiCS6_QLC
FYGLRJ08028M4B-128G(BiCS6Q)         4548AE03F265           Sandisk BiCS6_QLC
FYGLRJ08028M4C-128G(BiCS6Q)        4549AD037E65          Sandisk BiCS6_QLC
FYGLRJ08028M4A-128G(BiCS6Q)        4549AD037EE5          Sandisk BiCS6_QLC
SDYNEHBRG-256G(bics8)                    4549A9037EE6          Sandisk BiCS8
SDYNEHBRG-256G(BiCS8)                   4540AA03F2E6          Sandisk BiCS8
SDYNEHBRG-256G(BiCS8)                   4548A8037AE6          Sandisk BiCS8
TH58LKT2F48BA8R(BiCS8Q)                 4548AC037AE6          Sandisk BiCS8_QLC
TH58LKT3T48BA8J(bics8)                     9849A9037EE6          Koxia BiCS8
MT29F128G08CBCAB(L95B)                 B5846454A9              Spectek 16nm(L95B)
SDTNQFAMA-008G(6DDJ)*4                453C9693F457           Sandisk 19nm
SANDISK_6DDJTA00                             45DE949376D7          Sandisk 19nm
SDTNQFAMA-008G(6DDJ)                   45DE94937657          Sandisk 19nm
MT29F128G08CBCAB(L85C)                 B584643CA5              Spectek 20nm(L85A)
MT29F128G08CBCAB(L85C)                 B584643CA9              Spectek 20nm(L85C)
H25G9TD18CX576(3DV8)                     AD7E283B00D0         Hynix 238L 3Dv8
H25T2TD88C(HYV8)                             AD7E2A3B00D0         Hynix 238L 3Dv8
H25G9TD18CX576(3DV8)                     AD89283B00D0         Hynix 238L 3Dv8
H25T3TC88CX658(3DV8)                      AD89293B00D0         Hynix 238L 3Dv8
MT29F128G08CBCEB(L05B)                  89844434AA              Intel 32L(L05B)
MT29F128G08CBCEB(L05B)                  8984C434AA             Intel 32L(L05B)
FNNB05A128G1KDBAB(B05A)              2C845832A100          Micron 32L(B05A)
MT29F128G08EBCDB                           2C845832A104          Micron 32L(B05A)
MT29F128G08EBCDB                           2C84D832A100         Micron 32L(B05A)
H27QEG8M3MDA-BCC                        AD5C28BA0080         Hynix 48L 3Dv3
H27Q2T8QFB9R                                   AD5C29BA0080         Hynix 48L 3Dv3
H25QFT8A1A                                       AD5E28221080          Hynix 48L 3Dv3
H27QDG8M2C8R                                 AD5A28BA0080         Hynix 48L 3Dv3
H27QDG8T2C8R                                  AD5A14F30070          Hynix 3Dv2(HYV2)
H27Q1T8YEC                                        AD5A15F30070          Hynix 3Dv2(HYV2)
H27Q2T87EC9R                                    AD5A16F30070          Hynix 3Dv2(HYV2)
MT29F1HT08EMHBB(B0KB)                  2CB47832AA04         Micron 32L(B0KB)
MT29F384G08EBCBB(B0KB)                  2CB47832AA05         Micron 32L(B0KB)
MT29F1HT08EMCBB(B0KB)                  2CB4F832AA04          Micron 32L(B0KB)
MT29F3T08EUCBB                                2CCCF932AA04         Micron 32L(B0KB)
MT29E6T08ETHBBM5                           2CCCF932AA05         Micron 32L(B0KB)
MT29F128G08CBCEB(L05B)                  2C844434AA00          Micron 32L(L05B)
MT29F128G08CBCEB(L05B)                  2C84C434AA00         Micron 32L(L05B)
MT29F128G08CBCEE                            2CA4C534AA00         Micron 32L(L05B)
H27QEG8M2A                                      AD5C282A0190         Hynix 72L 3Dv4
H27Q2T8QEA9B                                   AD5C292A0190         Hynix 72L 3Dv4
H27Q4T8LEA9R                                    AD5C2A2A0190         Hynix 72L 3Dv4
H25QEM8A1BDA(V4M)                        AD5C14630890         Hynix 3Dv4 MLC
H25QFT8A1A*2BANK                           AD5E29221090          Hynix 72L 3Dv4
H25QFT8A1A                                       AD5E28221090          Hynix 72L 3Dv4
H25QFTMF4A9R                                   AD5E2A221090         Hynix 72L 3Dv4
MT29F256G08EBHAF_1(L06B)              89A46432AA04          Intel 32L(L06B)
MT29F256G08EBHAF_1(L06B)              89A46432AA01          Intel 32L(L06B_B0KB)
MT29F256G08EBHAF_1(L06B)              89A46432AA05          Intel 32L(L06B)
PF29F48B2ALCTG2                               89B47832AA01          Intel (L06B_B0KB)
PF29F02T2APCMG2                             89C4E532AA01          Intel (L06B_B0KB)
PF29F02T2APCMG2                             89CCF932AA01         Intel (L06B_B0KB)
PF29F04T2ASCMG2                              89D4E632AA01         Intel (L06B_B0KB)
PF29F04T2ASCMG2                              89DCFA32AA01         Intel (L06B_B0KB)
H25BFT8A1MDA-BCH                          AD5E283300A0         Hynix 96L 3Dv5
H25BFT8A1M8R-BDJ                            AD7E283300A0         Hynix 96L 3Dv5
H25BFT4M9R8R                                   AD5E293300A0         Hynix 96L 3Dv5
H25BFT4M9R8R                                   AD5E2A3300A0         Hynix 96L 3Dv5
H25BFT8A1M8R                                   AD7E283300A2         Hynix 96L 3Dv5
H25T2TD88C(V8)                                  AD7E293B00D0         Hynix HYV8
MT29F256G08CBCBB(L06B)                  2CA46432AA05         Micron 32L(L06B)
MT29F2T08CUCBB(L06B)                      2CC4E532AA04         Micron 32L(L06B)
MT29F2T08CQCBBG2(L06B)                 2CC4E532AA05         Micron 32L(L06B)
MT29F512G08CECBB(L06B)                  2CA46432AA04         Micron 32L(L06B)
MT29F256G08EBHAF_1(L06B)              2CA46432AA01         Micron 32L(L06B)
K9AHGD8H0E                                       EC1E981F84C2          Samsung SSV6P
K9DVGY8J5E                                         EC51DA1F8CC2        Samsung CER(SSV6P)
K9CMGY8J5E                                        EC5E981F84C2          Samsung (SSV6P)
K9OUGY8J5E                                        EC5FD91F88C2          Samsung CER(SSV6P)
K9DVGB8J1B                                        EC52DBAF8ECD         Samsung CER(SSV6)
K9DUGY8J5C                                        EC5FDAAF8CCD        Samsung CER(SSV6)
K9BKGD8J1A                                        EC5ED9AF88CD         Samsung SSV6P
K9DVGY8J5B                                        EC51DAAF8CCD        Samsung CER(SSV6)
K9DVGY8J5B                                        EC51DBAF8ECD         Samsung SSV6
K9DVGY8J5E                                         EC52DB1F8EC2          Samsung SSV6
K9AHGD8J0E                                        EC1EA88F88C1          Samsung SSV7
K9OUGY8J5D                                       EC1FE98F8EC1           Samsung SSV7
K9CMGD8J0D                                       EC51EA8F81C1          Samsung CER(SSV7)
K9AFGD8J0D                                        EC52EE4B8EC1         Samsung SSV7_CER(QLC)
K9AHGD8J0D                                       EC5EA88F88C1          Samsung SSV7
K9AHGD8J0D                                       EC5FE98F8EC1           Samsung CER(SSV7)
K9XVGD8J5C(V7Qlc)                            EC51ED4B8CC1              Samsung SSV7_CER(QLC)
K9ADGD8U0E                                       EC1A882F80C9          Samsung 48L 3Dv3(SSV3_TLC)
K9GFGD8F0M                                       EC1C945364C9          Samsung SSV3_MLC
MT29F256G08EBHAF_1(L06B)              B5A46432AA04         Spectek 32L(L06B)
FNNB16A256G1DHBAF(B16A)              B5A40832A100          Spectek (B16A)
SDTNAIAMA-032G                               453C98B376F1          Sandisk 48L BiCS2
SDTNAIAMA-032G                               453C98B376F9          Sandisk 48L BiCS2
SDTNAIAMA-032G                               453C98B37679          Sandisk 48L BiCS2
K9AFGD8J0M                                       EC5E983F84CB          Samsung CER(SSV4_TLC)
K9AFGD8J0M                                       EC1E983F84CB          Samsung 64L 3Dv4(SSV4)
K9AFGD8H0A                                       EC1C983F84CB          Samsung 64L 3Dv4(SSV4)
SANDISK_7T23TA0D                             453A98B37672          Sandisk 64L BiCS3
SDYNAIAMA-032G(8T23)                     453C98B37672          Sandisk 64L BiCS3
SANDISK_8T23TA0D                             453C98B376F2          Sandisk 64L BiCS3
SDYNBICMA-032G                               453C9AB37E72          Sandisk 64L BiCS3
SDYNBIAMA-032G                               453C9BB37E72          Sandisk 64L BiCS3
SDYNAIAMA-064G(9T23)                     453E98B37672           Sandisk 64L BiCS3
SDZNBIAMA-064G                               453E98B376F2           Sandisk 64L BiCS3
SDYNAIAMA-064G(8T23*2B)               453E99B37A72          Sandisk 64L BiCS3
SDYNAIAMA-064G(8T23*2B)               453E99B37AF2          Sandisk 64L BiCS3
9316DVJAF06N                                    453E9BB37E72           Sandisk 64L BiCS3
SDYNAIAMA-064G(8T23*8B)               45409BB37E72           Sandisk 64L BiCS3
SDYNBIAMA-064G                               454899B37A72          Sandisk 64L BiCS3
SDYNBIAMA-032G                               454899B37AF2          Sandisk 64L BiCS3
SDYNAIAMA-064G(8T23*8B)               45499BB37E72           Sandisk 64L BiCS3
SDYNAIAMA-064G(8T23*4B)               45489AB37E72          Sandisk 64L BiCS3
SDUNBIEMM-32G                                45489AB37EF2          Sandisk 64L BiCS3
SDTNAIAMA-064G                               453E99B37A71          Sandisk 48L BiCS2
SDTNAIAMA-064G                               453E99B37A79          Sandisk 48L BiCS2
SDTNAIAMA-120G                               45489AB37E71          Sandisk 48L BiCS2
SDTNAIAMA-120G                               45489AB37E79          Sandisk 48L BiCS2
SNDK 512GB                                        45489AB37EF9          Sandisk 48L BiCS2
SDTNAIAMA-032G                               453C98B37671          Sandisk 64L BiCS3
SDYNAIAMA-064G(9T23)*4B               45499AB37E72          Sandisk 64L BiCS3
SNDK 128GB                                        45499AB37EF2          Sandisk 64L BiCS3
TC58NVG6DDLTA00                            98DE94937651          Toshiba 15nm[1z]
SDTNSHAMA-016GB(7DFL)*2              983CA5937ED1         Toshiba 15nm[1z]
SDTNSHAMA-016GB(7DFL)                 983AA4937A51          Toshiba 15nm[1z]
SDTNSHAMA-016GB(7DFL)                 983AA4937AD1         Toshiba 15nm[1z]
TC58NVG7DDLTA00*2B                       983C95937A51          Toshiba 15nm[1z]
TC58NVG7DDLTA00*2B                       983C95937AD1         Toshiba 15nm[1z]
TC58NVG6DDLTA00*4B                       983EA6937E51          Toshiba 15nm[1z]
TH58TFT1EFKBA8N                              983EA6937ED0          Toshiba 15nm[1z]
TH58TFT1DFLBA8P                               983EA6937ED1          Toshiba 15nm[1z]
TC58NVG6DDLTA00*2B                       983A95937AD1         Toshiba 15nm[1z]
TC58NVG7DDLTA00*2B                       983A95937A51          Toshiba 15nm[1z]
TC58NVG6DDLTA00                            98DE949376D1          Toshiba 15nm[1z]
TC58NVG7DDLTA00                            983A949376D1          Toshiba 15nm[1z]
TH58TFT0DFLBA8H                              983CA5937E51          Toshiba 15nm[1z]
TC58NVG7DDLTA00                            983A94937651          Toshiba 15nm[1z]
TH58LKT1T25BA8K                               983EA8037AE5          Toshiba 162L BiCS6
TH58LKT2V46BA8S                               983EA9037E65          Toshiba 162L BiCS6
TH58LKT1T25BA8K                               9848A8037AE5          Toshiba 162L BiCS6
TH58LKT1T25BA8K                               9848A8037A65          Toshiba 162L BiCS6
TH58LKT1T25BA8K                               9848A9037EE5          Toshiba 162L BiCS6
TH58LKT3T46BA8S                               9849A9037EE5          Toshiba 162L BiCS6
TH58LKT2F46BA8K(bics6)(QLC)            9848AC037AE5          Toshiba BiCS6_QLC
TH58LKT3F46BA8J(bics6)(QLC)             9849AD037EE5          Toshiba BiCS6_QLC
TC58TEG6DDJTA00                              98DE948376D7          Toshiba 19nm
SDTNQFAMA-008G(6DDJ)*4                983C9693F457           Toshiba 19nm
TH58TEG9TDKTA00                              983CA9927AD0         Toshiba 19nm[1y]
TH58TET0THLBA8H                              983C99A37AD1         Toshiba 15nm[1z]
SDTNQFAMA-008G(6DDJ)                   98DE94937657          Toshiba 19nm
TC58NVG6D2HTA00_512                     98DEA49276D7         Toshiba 19nm
TC58TEG6DDJTA00                              98DE949376D7          Toshiba 19nm
TC58NVG6D2HTA00                            98DEA48276D6         Toshiba 24nm
TC58TEG8T22TA0D                              983C98B376F1          Toshiba 48L BiCS2
TH58TFT1T22BA8H                              983E99B37A71          Toshiba 48L BiCS2
TH58TFT1T22BA8H                              983E99B37AF1          Toshiba 48L BiCS2(3)
YMN08TB1B1AU1B_64GB(JGS)             9BC449251000                  YMTC 3Dv2-JGS-64L(x1-9050)
YMN08TB1B1AU1B_32GB(JGS)             9BC348251000                  YMTC 3Dv2-JGS-64L(x1-9050)
YMN08TB1B1HU1B(JGS)                      9BC54A251000              YMTC 3Dv2-JGS-64L(x1-9050)
YMN0WQC1B1AC6C(HUS)                   9BD5588D2000                 YMTC 3Dv3-HUS-128L(x2-6070)
YMN09TC1B1DC6C_64GB(TAS)            9BC529492000                   YMTC 3Dv3-TAS-128L(x2-9060)
YMN09TC1B1DC6C_64GB(TAS)            9BC428492000                   YMTC 3Dv3-TAS-128L(x2-9060)
YMTC(9B,C6,2A,49,20,00)(TAS)             9BC62A492000          YMTC TAS (x2-9060)
YMN0AQF1B1JCAD(EMS-128G)           9BC55C553000                YMTC 3Dv4-EMS-232L(x3-6070)
YMN0AQF1B1JCAD(EMS)                     9BC65D553000           YMTC 3Dv4-EMS-232L(x3-6070)
YMN0ATF1W00CAD(WDS)                   9BC558713000             YMTC 3Dv4-WDS-232L(x3-9070)
YMTC(9B,C6,59,71,30,00)(WDS)            9BC659713000           YMTC 3Dv4-WDS-232L(x3-9070)
KRN09TC1W03MXD_64GB(WYS)          9BC428493000              YMTC 3Dv4-WYS-128L(x3-9060)
YMN09TC1B1HCAD(WYS)                    9BC428494000         YMTC 3Dv4-WYS-128L(x3-9060)
YMN09TC1B1DCAD(WYS)                    9BC529493000         YMTC 3Dv4-WYS-128L(x3-9060)
YMN09TF1B5DCBE(WTS)                      9BC458554000          YMTC WTS(X4-9060)
YMN09TF1B5JCBE(WTS)                       9BC559554000          YMTC WTS(X4-9060)
YMN0ATF1B1HPAD2(WTS)                   9BC428554000          YMTC WTS(X4-9060)
YMN0BQF1B5JCBE(PTS)                       9BC65D954000          YMTC PTS(X4-6080)
YMN0BQF1B5HCBE(PTS)                      9BC65C954000          YMTC PTS(X4-6080)
YMN0ATF1B5JCBE(SQS)                       9BC659754000          YMTC SQS(X4-9070)
YMN0ATF1B5HFBE(SQS)                      9BC558754000          YMTC SQS(X4-9070)
YMN0ATF1B5JFBE(SQS)                       9BC659794000          YMTC SQS(X4-9070)
YMN0ATF1B5HFBE(SQS)                      9BC558794000          YMTC SQS(X4-9070)
MT29F2T08GBLBHD4(N69R)                2CE31C42E831          Micron N69R
TH58LKT2F48BA8R(BiCS8Q)                 4540AE03F2E6           Sandisk BiCS8_QLC
SDUNEIOMA-1TBCE(bics5)                  45419B03F264           Sandisk 112L BiCS5
SDUNEIOBA-128GCE(bics5)                 45FF9A037E6C          Sandisk 112L BiCS5
FYGLRJ08028M4D-128G(BiCS6Q)        4549AF03F665           Sandisk BiCS6_QLC
TH58TFG9T23TA2D                              983E98B37672           Toshiba 64L BiCS3
TH58TFT0T23BA4K                               983E98B376F2           Toshiba 64L BiCS3
TH58TFT1W23BASH                             983E99B37AF2          Toshiba 64L BiCS3
TH58TFT1V23BA8H                              983E99B37A72          Toshiba 64L BiCS3
TC58TFG8T23TA0D(8T23*4B)               98489AB37EF2          Toshiba 64L BiCS3
TC58TFG8T23TA0D                              983C98B376F2          Toshiba 64L BiCS3
TC58TFG8T23TA0D                              983C98B37672          Toshiba 64L BiCS3
TC58TFG8T23TA0D                              983C9AB37E72          Toshiba 64L BiCS3
SDYNAIAMA-064G(8T23*8B)               98409BB37E72           Toshiba 64L BiCS3
TC58TFG7T23TA0D                              983A98B37672          Toshiba 64L BiCS3
TH58TFT2V23BA8J                               984899B37A72          Toshiba 64L BiCS3
TH58TFT2V23BA8J                               984899B37AF2          Toshiba 64L BiCS3
TOSHI-032G(8T23*8B)                         98499BB37E72           Toshiba 64L BiCS3
SDYNAIAMA-064G(9T23)*4B               98499AB37E72          Toshiba 64L BiCS3
TH58TGT3V23BB8N(9T23)                    98499AB37EF2          Toshiba 64L BiCS3
TH58LJT3V24BB8N(9T24)                     98499AB37EE3          Toshiba 64L BiCS3
MT29F256G08EBHAF(B16A)                 89A48832A100          Intel 64L(B16A)
JS29F256G08EBHAF_1(B16A)                89A40832A104          Intel 64L(B16A)
JS29F256G08EBHAF_2(B16A)                89A40832A108          Intel 64L(B16A)
JS29F256G08EBHAF(B16A)                   89A40832A100          Intel 64L(B16A)
PF29F04T4AWCTH2                             89C48932A100          Intel 64L(B16A)
JS29F512G08EBHAF_1(B17A)                89C40832A600          Intel 64L(B17A)
MT29F512G08EBHAF_1(B17A)              89C40832A601          Intel 64L(B17A)
PF29F08T2AWCTH1                             89D48932A600          Intel 64L(B17A)
MT29F512G08EBHAF2                          89E48A32A600          Intel 64L(B17A)
MT29F01T2ALCQH1(N18)                    89D40C32AA00         Intel 64L(N18A)
PF29F16T2AWCQH1(N18)                    89E48D32AA00         Intel 64L(N18A)
MT29F256G08EBHAF(B16A)                 2CA40832A100          Micron 64L(B16A)
MT29F256G08EBHBF-R(B16C)             2CA40832A104          Micron 64L(B16A)
MT29F512G08EDCCG(B16E)                 2CA40832A108          Micron 64L(B16A)
MT29F256G08EBHAF(B16A)                 2CA48832A100          Micron 64L(B16A)
MT29F256G08EBHAF1(B16C)               2CC48932A104          Micron B16C
JS29F256G08EBHAF_1(B16A)                B5A40832A1              Spectek 64L(B16A)
MT29F256G08EBHAF(B16A)                 B5A48832A100          Spectek 64L(B16A)
JS29F512G08EBHBF(B27-1)                  89C41832A200          Intel 96L(B27A)
MT29F512G08EBHBF                            89C42832A200          Intel 96L(B27A)
PF29H01T2AMCTJ1                              89C41832A201          Intel 96L(B27A)
MT29F4T08EUHBF                                89D49932A200          Intel 96L(B27A)
JS29F512G08EBLCE(B27B)                    89C30832E600          Intel 96L(B27B)
JS29F512G08EBLCE_1(B27B)                 89C30832E601          Intel 96L(B27B)
MT29F01T2ALCQJ1(N28)                     89D31C32C600         Intel 96L(N28A)
PF29F04T2ANCQJ2(N28A)                   89E39D32C600          Intel 96L(N28A)
MT29F512G08EBHAF_1(B17A)              2CC40832A600          Micron 64L(B17A)
MT29F512G08EBHAF_1(B17A)              2CC40832A601          Micron 64L(B17A)
MT29F4T08EUHAF                               2CD48932A600         Micron 64L(B17A)
MT29F256G08EBHAF1                          2CD48932A601         Micron 64L(B17A)
MT29F512G08EBHAF2                          2CE48A32A600          Micron 64L(B17A)
MT29F512G08EBHAF1                          2CE48A32A601          Micron 64L(B17A)
MT29F01T2ALCQH1(N18)                    2CD40C32AA00         Micron 64L(N18A)
PF29F16T2AWCQH1(N18)                    2CE48D32AA00         Micron 64L(N18A)
K9AFGD8J0A_1                                     EC1E98BF84CC          Samsung 92L 3Dv5
K9AFGD8H0B*2B                                  EC1ED9BF88CC         Samsung 92L 3Dv5
K9AHGD8J0A                                       EC5E98BF84CC          Samsung 92L 3Dv5
K9AHGD8J0A*2B                                  EC5FD9BF88CC         Samsung 92L 3Dv5
K9AFGD8H0B                                       EC1C98BF84CC         Samsung 92L 3Dv5
MT29F512G08EBHBF(B27-1)                2CC41832A200          Micron 96L(B27A)
MT29F512G08EBHBF(B27-2)                2CC41832A201          Micron 96L(B27A)
MT29F512G08EBHBF(B27)                    2CC40832A200          Micron 96L(B27A)
MT29F512G08EBHBF(B27)*4                2CE49A32A200          Micron 96L(B27A)
MT29F8T08EWHBFM5(B27)                  2CE49A32A201          Micron 96L(B27A)
MT29F512G08EBHBF(B27)*2                2CD49932A200         Micron 96L(B27A)
MT29F4T08EUHBF(B27A)                     2CD49932A201         Micron 96L(B27A)
MT29F512G08EBLGE(B27B)                  2CC30832E601          Micron B27C
MT29F512G08EBLGE(B27B)                  2CC30832E604          Micron B27C
FBNB57T512G1KLBAEJ4(B57T)             2CC30832E630          Micron 96L(B57T)
PF29F512G08EBLCE(B27B)*4                2CE38A32E600          Micron 96L(B27B)
MT29F2T08EMLCE(B27B)                     2CE38A32E601          Micron 96L(B27B)
PF29F512G08EBLCE(B27B)                   2CC30832E600          Micron 96L(B27B)
MT29F1T08EBLCE                                 2CD38932E600          Micron 96L(B27B)
BW29F1T08EMLCE                               2CD38932E601          Micron 96L(B27B)
BW29F4T08EMLCE                               2CD38932E604          Micron 96L(B27B)
MT29F01T2ALCQJ1(N28)                     2CD39C32C600         Micron 96L(N28A)
MT29F01T2ALCQJ1(N28)                     2CD31C32C600         Micron 96L(N28A)
MT29F01T2ALCQJ1(N28)*2B                2CE39D32C600         Micron 96L(N28A)
MT29F01T2ALCQJ1(N28)*4B                2CF39E32C600          Micron 96L(N28A)
MT29F2T08GELDHD4(N58R)                2CD30842EE31          Micron N58R
MT29F16T08EWLEHD8(B68S)               2CF38A32E834          Micron 276L(B68S)
MT29F32T08GWLBHD6(N69R)             2C039E42E834           Micron N69R
MT29F16T08GULBHD5(N69R)              2CF39D42E834          Micron N69R
MT29F8T08GMLBHD4(N69R)               2CE31C42E834          Micron N69R
MT29F4T08GELBHD4(N69R)                 2CC48932A108          Micron N69R
MT29F4T08EULKE(B47T)                       2CD38932EA36         Micron 176L(B47T)
MT29F8T08EWLKE(B47T)                      2CE38A32EA36          Micron 176L(B47T)
PF29F01T2ALCQKA(N38B)                    89CB9832C204          Intel 144L(N38B)
YMN08TB1B1HU1B(JGS)                      9BC318251000          YMTC 3Dv2-JGS-64L(x1-9050)
H25T2TD48C(V9)                                  AD89284B00E0          Hynix HYV9
H25T3TD88C(V9)                                  AD89294B00E0          Hynix HYV9
H25T4TDG8C(V9)                                 AD892A4B00E0         Hynix HYV9
TH58LKT1T48BA4K(bics8)                     9848A8037AE6          Koxia BiCS8
TH58LKT2F48BA8R(bics8Q)                  9848AC037AE6          Koxia BiCS8 QLC
TH58LKT3F48BA8R(bics8)                     9849AC037AE6          Koxia BiCS8
TH58LKT3F48BA8S(bics8)                     9849AD037EE6          Koxia BiCS8
TH58LKT4F48BA8S(bics8Q)                  9840AD037EE6          Koxia BiCS8 QLC
TH58LLT0V49BA4R(bics9)                     983EA8037AE7          Koxia BiCS9
TH58LLT2V49BA8S(bics9)                     9848A9037EE7          Koxia BiCS9
MT29F8T08EULEE(B47R)                       2CE38A32EA33          Micron 176L(B47R)
PF29F01T2BLCQKM(N38E)                   89D32C32C608         Intel,N38E
K9AHGD8J0E(V6P)                                EC5E981F84D2          Samsung,SSV6P
K99UGY8J5C(V7Q)                               EC5FAC4B88C1         Samsung,SSV7 QLC
K9XVGD8J5D(V9)                                 EC51ED6B8CC3         Samsung,SSV9
K9YYGD8J5D(V9)                                  EC52EE6B8EC3          Samsung,SSV9
K9YYGA8J1D(V9)                                  EC53EF6B81C3          Samsung,SSV9
K9OVGY8J5D(V9T)                               EC51E99F8CC3          Samsung,SSV9T
K9XVGY8J5A(V5)                                  EC51DD6B88CC        Samsung,SSV5
SDUNEIOMA-64GCE(bics6)                  453EA8037A65          Sandisk BiCS6
PF29F08T2AOCQK1(N38)                     892BAF32C600          Intel N38A
PF29F08T4AOCQK1(N38)                     892BAF32C600          Intel N38A
PF29F01T2ALCQK1(N38A)                    89CB9832C600          Intel N38A
MT29F2T08EUHAF(B16A)                     2CC48932A100          Micron B16A
MT29F2T08EUHAF(B16A)                     2CC48932A101          Micron B16A
FNNM26A256G1KHBAG                       2CA36032C600          Spectek(M26A to N28)
SDUNCIAMA1-064GB                          454999B37A6B          Sandisk 96L BiCS4
SDUNCICMA-032GB                            453C9AB37E6B          Sandisk 96L BiCS4
SDUNCIAMA-064GB_2B(0T24)             454899B3FA6B          Sandisk 96L BiCS4
SDUNCIAMA-0256GB                          454899B37AE3          Sandisk 96L BiCS4
SDUNCIAMA-128GB(8T24*4B)             45499BB37E63           Sandisk 96L BiCS4
SDUNCIAMA-256GB_4B(9T24)             45499AB37E6B          Sandisk 96L BiCS4
SDUNCIAMA-256GB_4B(9T24)             45499AB37E63          Sandisk 96L BiCS4
SDUNCIAMA-128GB(8T24*4B)             454998B37E6B           Sandisk 96L BiCS4
SDUNCIAMA-128GB(8T24*4B)             454998B37E63           Sandisk 96L BiCS4
SDUNDIAMB-64GCE(Bics4.5)               454899B3FAE3          Sandisk 96L BiCS4
SDUNCIAMA-032GB_4B(Bics4.5)          45489AB3FE6B          Sandisk 96L BiCS4
SDUNCIAMA-128GB_4B(0T24)             45489AB37E6B          Sandisk 96L BiCS4
SDUNCIAMA-128GB_4B(0T24)             45489AB37E63          Sandisk 96L BiCS4
SDUNCIAMA-0128GB                          45489AB37EEB          Sandisk 96L BiCS4
TH58LJB4F24BA8K(fsp0)                       45739CB376EB          Sandisk 96L BiCS4
SDUNCIAMA-064GB_2B(0T24)             454899B3FA63          Sandisk 96L BiCS4
SDUNCIAMA-064GB_2B(0T24)             454899B37AEB          Sandisk 96L BiCS4
SDUNCIAMA-064GB_2B(0T24)             454899B37A6B          Sandisk 96L BiCS4
SDUNCIAMA-064GB_2B(0T24)             454899B37A63          Sandisk 96L BiCS4
SDUNCIAMA-064GB_4B(9T24)             45409BB37E6B          Sandisk 96L BiCS4
0251DXDE50ZC                                    45409BB3FE6B           Sandisk 96L BiCS4
SDUNCIAZZ-256GCE(Bics4.5)               453E99B3FA6B          Sandisk 96L BiCS4
SDUNCIAMA-064GB(8T24*2B)             453E99B37AEB          Sandisk 96L BiCS4
SDUNCIAMA-064GB(8T24*2B)             453E99B37AE3          Sandisk 96L BiCS4
SDUNCIAMA-064GB(8T24*2B)             453E99B37A6B          Sandisk 96L BiCS4
SDUNCIAMA-064GB(Bics4.5)               453E98B3F66B           Sandisk 96L BiCS4
SDUNCIAMA-064GB(Bics4.5)               453E98B3F663           Sandisk 96L BiCS4
SDUNDIAMA-64GCE(Bics4.5)               453E98B3F6E3           Sandisk 96L BiCS4
SDUNCIAMC-064GB(Bics4.5)               453E9AB3FE6B          Sandisk 96L BiCS4
SDUNCIAMA-064GB_1(9T24)               453E98B3766B           Sandisk 96L BiCS4
SDUNCIAMA-0256GB                          453E98B376EB           Sandisk 96L BiCS4
SDUNCIAMA-064GB_1(9T24)               453E98B37663           Sandisk 96L BiCS4
SDUNCIAMB1-064GB_4die                  453E9AB37E6B          Sandisk 96L BiCS4
SDUNCIAMA1-064GB-4Die                 453E9A037E64          Sandisk BiCS5
SDUNEIOBB-128GCE                           45409A037E64          Sandisk BiCS5
SDUNEIOBA-128GCE                           45409A037EE4          Sandisk BiCS5
SDUNEIOMA-128GCE                          45409B03F264           Sandisk BiCS5
SDUNEIOMA-128GCE                          45409B03F26C          Sandisk BiCS5
FYGLRJ08028M3A-128G                      453EA8037AE5          Sandisk 162L BiCS6
FYGLRJ08028M6A-128G                      4540AA03F2E5          Sandisk 162L BiCS6
FYGLRJ0185B6A-128G                         4541AB03F665          Sandisk 162L BiCS6
SDYNEHBRGM-256G                           4549A9037E65          Sandisk 162L BiCS6
SDYNEHBRGM-256G                           4549A9037EE5          Sandisk 162L BiCS6
SDYNEHBRGK-256G                             4549AA03F2E5          Sandisk 162L BiCS6
SDWNCJAMA_1V2-128GCE(8F24)                45739CB37663          Sandisk(BiCS4)(QLC)
SDWNCJAMA_1V2-128GCE(8F24)               45739CB3766B          Sandisk(BiCS4)(QLC)
SDWNCJAMA_1V2-128GCE(8F24)               45739CB376E3          Sandisk(BiCS4)(QLC)
SNDK-1TB(bics4Q)                               45739DB37A63          Sandisk(BiCS4)(QLC)
Sandisk_FXE4(Bics4.5)                           453C98B3F6EB          Sandisk 96L BiCS4
SDUNCIAMA-032GB(Bics4.5)               453C98B3F66B          Sandisk 96L BiCS4
SDUNCIAMA-032GB(Bics4.5)               453C98B3F663          Sandisk 96L BiCS4
SDUNCIAMA-032GB(8T24)                  453C98B3766B          Sandisk 96L BiCS4
SDUNCIAMA-032GB(8T24)                  453C98B37663          Sandisk 96L BiCS4
1215DFKHEOFC-0128GB(Bics4.5)         45499AB3FEE3           Sandisk 96L BiCS4
SDUNCIAMA-032GB-toggle                453C98B376EB          Sandisk 96L BiCS4
SDUNCIAMA2-064GB                          45499AB37EEB          Sandisk 96L BiCS4
SDUNCIAMA-064GB_4B                       45499AB3FE6B          Sandisk 96L BiCS4
14756YFFN50NZ-064GB(Bics4.5)         45499AB3FE63          Sandisk BiCS4
SDTNAIAMA_H45-64GB(bics4)             453E99B37A63          Sandisk BiCS4
SDUNCIAMA-064GCE(bics5)                450098037664           Sandisk BiCS5
SDUNCIAMA-128GB(8T24*4B)             45499BB37E6B          Sandisk 96L BiCS4
SDUNCIAMB-0512GB                          45709BB37E6B          Sandisk 96L BiCS4
SNDK-1TB(bics4Q)                               45409EB37E63           Sandisk(BiCS4)(QLC)
SNDK-1TB(bics4Q)                               45419FB37E63           Sandisk(BiCS4)(QLC)
SNDK 128GB(bics4Q)                           98779DB37AE3          Sandisk(BiCS4)(QLC)
SDTNQFAMA-008G(6DDK)                  45DE949376D0          Sandisk A19nm[1y]
SNDK 05485 8G                                   45DEA8927650          Sandisk A19nm[1y]
SDTNQFAMA-0032G(8DDK)                453CA5937ED0         Sandisk A19nm[1y]
SNDK 05485 32G                                  453CAA927E50          Sandisk A19nm[1y]
SDTNQFAMA-008G(6DDK)                  45DE94937650          Sandisk A19nm[1y]
SDTNRIAMA-008GK                             453EAB927E50          Sandisk A19nm[1y]
SNDK 05485 16G                                  454CA9927A50          Sandisk A19nm[1y]
TC58LJG8T24TA0D(Bics4.5)                  983C98B3F663          Toshiba 96L BiCS4
TH58LKT0T2MBADE(Bics4.5)                983C98B3F6E3          Toshiba 96L BiCS4
SDUNCIAMA-064GB(8T24*2B)             983E99B37AEB          Toshiba 96L BiCS4
TH58LJT1T24BA8C                               983E9AB37EE3           Toshiba 96L BiCS4
TH58LJB4F24BA8K(fsp0)                       98739CB376E3          Toshiba 96L BiCS4
SDUNCIAMA-064GB_4B                       98499AB3FE6B          Toshiba 96L BiCS4
TC_8T24-032GB_2                                983398B37663           Toshiba 96L BiCS4
TC_8T24-032GB_2                                983C98B37663          Toshiba 96L BiCS4
TC58LJG8T24TA0D                               983C98B3766B          Toshiba 96L BiCS4
TC58LJG8T24TA0D                               983C98B376E3          Toshiba 96L BiCS4
SDUNCIAMA-064GB(8T24*2B)             983E99B3FA6B          Toshiba 96L BiCS4
Toshiba_FXE4(Bics4.5)                          983C98B3F66B          Toshiba 96L BiCS4
TH58LJT1V24BA8H                               983E99B37AE3          Toshiba 96L BiCS4
Toshiba_FXE4(Bics4.5)                          983C98B3F6EB          Toshiba 96L BiCS4
SDUNCIAMA-064GB_2B(0T24)             984899B37A6B          Toshiba 96L BiCS4
TOSHI-064GB_1(9T24)                         983E98B37663           Toshiba 96L BiCS4
TC58LJG9T24TA0D                               983E98B3766B           Toshiba 96L BiCS4
TH58LJT1T24BA8C(9T24)                      983E98B376E3           Toshiba 96L BiCS4
TH58LJT1T24BA8C(9T24)                      983E98B3F6E3           Toshiba 96L BiCS4
SDUNCIAMA-064GB_2B(0T24)             984899B3FA63          Toshiba 96L BiCS4
SDUNCIAMA-064GB_2B(0T24)             984899B37AEB          Toshiba 96L BiCS4
TH58LJT2T24BA8H                               984899B37AE3          Toshiba 96L BiCS4
TH58TFG8DFKBA4K(8DFK)                   983AA4937AD0         Toshiba A19nm[1y]
SDTNQFAMA-0032G(8DDK)                983CA5937ED0         Toshiba A19nm[1y]
SDTNQFAMA-008G(6DDK)                  98DE949376D0          Toshiba A19nm[1y]
SDTNQFAMA-008G(6DDK)                  98DE94937650          Toshiba A19nm[1y]
"""

SMI_MAKER_BY_BYTE = {
    "2C": "Micron", "89": "Intel", "45": "SanDisk", "98": "Toshiba/Kioxia",
    "AD": "SK Hynix", "EC": "Samsung", "9B": "YMTC", "20": "STMicro/Numonyx",
    "C8": "ESMT/GigaDevice", "EF": "Winbond", "C2": "Macronix",
    "01": "Spansion/AMD", "B5": "SpecTek", "92": "Eon", "4A": "Kingston",
}

_SMI_LINE_RE = re.compile(
    r"^\s*(?P<part>\S.*?)\s+(?P<fid>[0-9A-Fa-f]{8,16})\s+(?P<desc>\S.*?)\s*$")

# Меры предосторожности: TLC в списке не пишут явно (только QLC/MLC/SLC),
# поэтому тип ячейки выводится по семейству поколений; там, где семья не
# говорит однозначно, остаётся честное "3D NAND"/пусто.
_SMI_TLC_PATTERNS = (
    r"\bBICS[2-6]\b", r"\bSSV[4-6]", r"\b3DV[4-6]\b",
    r"\bN[4568]\dR?\b", r"\bB1[6-9]A?\b", r"\bB2[0-9]A?\b",
    r"\bB3[0-9]R?\b", r"\bB4[0-9]R?\b",
)

def _smi_cell_from_desc(desc):
    d = desc.upper()
    m = re.search(r"\b(QLC|MLC|SLC)\b", d)
    if m:
        return m.group(1)
    if re.search(r"\(\s*V4Q\s*\)|BICS5Q", d):
        return "QLC"
    for pat in _SMI_TLC_PATTERNS:
        if re.search(pat, d):
            return "TLC (3D)"
    if re.search(r"\b\d{2,3}L\b", d):
        return "3D NAND"
    return ""

def _smi_capacity_from_part(part):
    m = re.search(r"[-_](\d)TB\b", part, re.IGNORECASE)
    if m:
        return f"{m.group(1)}TB"
    m = re.search(r"[-_](\d{3})GB?\b", part, re.IGNORECASE)
    if m:
        return f"{int(m.group(1))}GB"
    return ""

def merge_smi_support_list():
    """Разбирает вшитый support list SMI и доливает записи в FLASH_ID_DB.

    На ключ (первые 4 байта ID) собираются все варианты строк: основная
    запись получает part number, тип ячейки, ёмкость (если выводится из
    part number) и поколение из описания; остальные варианты — в поле
    possible («Possible Flash Part-Number»), полный ID — в mapping
    («Flash ID mapping table», канал 0). Ручные записи и записи из
    патчей не перезаписываются.
    """
    groups = {}
    for line in SMI_FLASH_SUPPORT_LIST.splitlines():
        m = _SMI_LINE_RE.match(line)
        if not m:
            continue
        fid = m.group("fid").upper()
        if len(fid) < 8:
            continue
        groups.setdefault(fid[:4], []).append(
            (m.group("part").strip(), fid, m.group("desc").strip()))
    added = 0
    for key, items in groups.items():
        if key in FLASH_ID_DB:
            continue
        items.sort(key=lambda it: (bool(_smi_cell_from_desc(it[2])),
                                   bool(_smi_capacity_from_part(it[0]))),
                   reverse=True)
        part0, fid0, desc0 = items[0]
        spaced = re.findall(r"[0-9A-Fa-f]{2}", fid0)
        mce = re.search(r"\*(\d)B\b", desc0)
        rec = {
            "maker": SMI_MAKER_BY_BYTE.get(key[:2], f"ID {key[:2]}"),
            "part": part0,
            "cell": _smi_cell_from_desc(desc0) or "",
            "layout": f"SMI support list — {desc0}",
            "capacity": _smi_capacity_from_part(part0),
            "ce_count": int(mce.group(1)) if mce else 1,
            "source": "SMI support list",
            "mapping": [(" ".join(spaced[:4]),
                         " ".join(spaced[4:]) or "—")],
        }
        if len(items) > 1:
            rec["possible"] = [(p, d) for p, _f, d in items]
        FLASH_ID_DB[key] = rec
        added += 1
    return added

FLASH_IDS_FROM_SMI = merge_smi_support_list()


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
    if not known and len(fid_bytes) >= 6:
        # запасной поиск по полному (до 6 байт) ID — так хранятся записи,
        # приходящие с патчами обновлений
        known = FLASH_ID_DB.get("".join(f"{b:02X}" for b in fid_bytes[:6]))
    if known:
        part = known.get("part", "")
        part_str = f" - {part}" if part else ""
        cell = known.get("cell") or ""
        cell_str = cell or "не указано"
        cap = known.get("capacity") or ""
        line = f"{fid_key} - {known['maker']}{part_str}"
        if known.get("layout"):
            line += f" - {known['layout']}"
        line += f" [{cell_str}]"
        calc = None
        if known.get("die_gbit"):
            calc = compute_capacity_str(known["die_gbit"], known.get("ce_count", 1))
        elif known.get("die_gb"):
            calc = (f"{known['die_gb'] * known.get('ce_count', 1)}GB "
                    f"(расчёт: кристалл × {known.get('ce_count', 1)} CE)")
        if calc:
            line += f" -> Total Capacity = {cap} | {calc}" if cap else f" -> Total Capacity = {calc}"
        elif cap:
            line += f" -> Total Capacity = {cap}"
        return {"from_db": True, "fid_hex": fid_hex, "maker": known["maker"],
                "cell_type": cell or "NAND",
                "density": cap or (calc or "не определён"),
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
    if raw[:4] in (b"USBC", b"USBS"):
        return None, None  # служебный SCSI-пакет (CBW/CSW), не Flash ID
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


# ==============================================================================
# ИИ-СОВЕТНИК И БАЗА ЗНАНИЙ (SQLite) — v8.52
# Всё работает офлайн; облачный ИИ включается только если вписан ключ.
# ==============================================================================

AI_FILENAME = os.path.join(get_app_dir(), "ai_knowledge.json")
KB_FILENAME = os.path.join(get_app_dir(), "flash_knowledge.db")

AI_API_KEY = ""  # впишите ключ OpenAI-совместимого сервиса для онлайн-ответов; офлайн-режим работает без него
AI_BASE_URL = "https://api.deepseek.com"
AI_MODEL = "deepseek-chat"

SEED_VID_PID = [
    ("090C", "1000", "Silicon Motion SM3257 / SM3267 / SM3281 Series"),
    ("090C", "3000", "Silicon Motion SM3257EN / SM3267AB (ISP / ROM Mode)"),
    ("090C", "3267", "Silicon Motion SM3267AE / AB"),
    ("090C", "3281", "Silicon Motion SM3281L-AB / BB"),
    ("13FE", "3600", "Phison PS2251-50 / PS2251-60"),
    ("13FE", "4100", "Phison PS2251-67 / PS2251-68"),
    ("13FE", "5200", "Phison PS2251-07 (UP307)"),
    ("13FE", "5500", "Phison PS2251-09 (UP309)"),
    ("13FE", "6300", "Phison PS2251-19 (USB 3.2)"),
    ("058F", "6387", "Alcor Micro AU6989SN / AU6989AN"),
    ("058F", "1234", "Alcor Micro AU698x (ROM / Test Mode)"),
    ("048D", "1178", "FirstChip FC1178BC / ITE IT1178"),
    ("048D", "1179", "FirstChip FC1179AB / FC1179AC"),
    ("1E3D", "198A", "Chipsbank CBM2099E / CBM2199"),
    ("1E3D", "2099", "Chipsbank CBM2099S / CBM2199E"),
    ("1F75", "0903", "Innostor IS903 (Dual Channel USB 3.0)"),
    ("1F75", "0917", "Innostor IS917 (Single Channel USB 3.0)"),
    ("0781", "5581", "SanDisk Ultra USB 3.0 (Monolith)"),
    ("0951", "1666", "Kingston DataTraveler 100 G3 (Phison / SMI / SSS)"),
]

SEED_FLASH_IDS = [
    ("2C D5 94 3E 74 00", "Micron MT29F16G08CBACA (20nm MLC, 2GB)", 2.0,
     "SMI MPTool V2.5.36 / AlcorMP v14.01"),
    ("EC D5 94 76 54 43", "Samsung K9GAG08U0E (32nm MLC, 2GB)", 2.0,
     "AlcorMP v13.02 / Phison MPALL v3.63"),
    ("45 D7 84 93 72 57", "SanDisk SDTNQFAMA-004G (19nm TLC, 4GB)", 4.0,
     "Innostor 917 MP Tool / SMI MPTool V2.5.42"),
    ("EC D7 94 7E 64 44", "Samsung K9GBG08U0B (21nm MLC, 4GB)", 4.0,
     "AlcorMP v14.01 / SMI MPTool V2.5.36"),
    ("2C 84 64 3C A5 00", "Micron MT29F64G08CBABA (20nm MLC L84A, 8GB)", 8.0,
     "SMI MPTool V2.5.42 / AlcorMP v14.09"),
    ("AD DE 14 A7 42 4A", "SK Hynix H27UCG8T2ETR (16nm MLC, 8GB)", 8.0,
     "AlcorMP v15.09.15 / SMI MPTool V2.5.52"),
    ("98 DE 94 93 76 50", "Toshiba TC58TEG6TDKTA00 (19nm TLC, 8GB)", 8.0,
     "Phison MPALL v3.72 / AlcorMP v14.11"),
    ("89 84 64 3C A5 00", "Intel PF29F64B08NCMFI (20nm MLC 128Gb, 16GB)", 16.0,
     "AlcorMP v14.08.12 / SMI MPTool V2.5.54"),
    ("2C A4 08 32 A1 00", "Micron MT29F256G08CECAB (3D TLC B16A, 32GB)", 32.0,
     "SMI MPTool V2.5.68 / AlcorMP v19.04 / FirstChip MpTools"),
    ("AD 3A 18 A3 61 25", "SK Hynix H25BFT8A1M8R (3D V4 TLC, 32GB)", 32.0,
     "SMI MPTool V2.5.75 / FirstChip FC1179 MP"),
    ("45 3E 98 B3 76 6B", "SanDisk SDUN4GDM-032G (BiCS3 3D TLC, 32GB)", 32.0,
     "SMI MPTool V2.5.77 / FirstChip FC1179"),
    ("EC 1E 98 3F 84 CB", "Samsung K9ADGD8U0M (3D V4 TLC, 64GB)", 64.0,
     "SMI MPTool V2.5.77 / Phison ST-TOOL"),
    ("98 3C 98 B3 76 72", "Kioxia TH58TFT0T23BAEF (BiCS4 3D TLC, 64GB)", 64.0,
     "Phison MPALL / SMI MPTool V2.5.77 / FirstChip"),
    ("9B C3 28 25 10 00", "YMTC JGS 3D TLC (64-layer, 64GB)", 64.0,
     "FirstChip FC1179 2022+ / Dyna SM3281"),
    ("2C D3 1C 32 C6 00", "Micron MT29F4T08GBCAG-ESA (3D QLC N28, 128GB)", 128.0,
     "Dyna MPTool SM3281 W1116 / SMI MPTool V2.5.77"),
    ("2C C3 08 32 E6 00", "Micron MT29F1T08GBCAG (3D QLC N28, 128GB)", 128.0,
     "Dyna MPTool SM3281 / Phison MPALL / FirstChip 2023"),
    ("89 D3 AC 32 C6 00", "Intel 29F01T2ANCTH2 (3D QLC N18, 128GB)", 128.0,
     "Dyna MPTool SM3281 / Innostor IS917 MP"),
]


class GeniusAI:
    """Самообучающийся советник: копит статистику по вашим устройствам
    (VID:PID, серийники, контроллеры, Flash ID, утилиты) и с каждым сканом
    повышает уверенность предсказаний. Знания — в ai_knowledge.json."""

    def __init__(self):
        self.path = AI_FILENAME
        self.data = {"version": 1, "seen": 0, "devices": {}}
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                self.data = json.load(f)
        except Exception:
            pass
        if not isinstance(self.data, dict):
            self.data = {"version": 1, "seen": 0, "devices": {}}
        if not isinstance(self.data.get("devices"), dict):
            self.data["devices"] = {}
        self._last_save = 0.0

    def save(self, force=False):
        now = time.time()
        if not force and now - self._last_save < 10:
            return
        self._last_save = now
        try:
            rotate_bak(self.path)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    @staticmethod
    def dev_key(dev):
        vid = (dev.get("vid") or "").upper()
        pid = (dev.get("pid") or "").upper()
        serial = dev.get("serial") or ""
        if serial in ("Нет", "Системный ID", ""):
            return f"{vid}:{pid}"
        return f"{vid}:{pid}|{serial[:16]}"

    def observe(self, dev):
        """Учится на каждом скане: запоминает, что реально ответило устройство."""
        vid, pid = dev.get("vid") or "", dev.get("pid") or ""
        if not vid or not pid:
            return
        key = self.dev_key(dev)
        rec = self.data["devices"].setdefault(key, {
            "vid": vid, "pid": pid, "serial": dev.get("serial") or "",
            "name": dev.get("name") or "", "scans": 0,
            "chips": {}, "flash": {}, "tools": {}, "gb": {},
            "updated": int(time.time())})
        rec["scans"] += 1
        rec["updated"] = int(time.time())
        ll = dev.get("ll") or {}
        learned = dev.get("learned") or {}
        chip = (learned.get("controller_part") or ll.get("chip")
                or (dev.get("chip") or "").split(" (")[0])
        if chip and chip not in ("Не найдено в базе", "—", ""):
            rec["chips"][chip] = rec["chips"].get(chip, 0) + 1
        fl = ((ll.get("flash") or {}).get("fl_line")
              or learned.get("flash_line") or "")
        if fl:
            rec["flash"][fl] = rec["flash"].get(fl, 0) + 1
        tool = dev.get("tool") or ""
        if tool and not tool.startswith("Составное"):
            rec["tools"][tool] = rec["tools"].get(tool, 0) + 1
        if ll.get("real_gb"):
            rec["gb"][str(ll["real_gb"])] = rec["gb"].get(str(ll["real_gb"]), 0) + 1
        self.data["seen"] += 1
        self.save()
        try:
            KB.remember(vid, pid, chip, fl, rec.get("name") or "", tool)
        except Exception:
            pass

    def advise(self, dev):
        """Предсказание по накопленной статистике; уверенность = доля лидера."""
        rec = self.data["devices"].get(self.dev_key(dev))
        if not rec or rec.get("scans", 0) < 2:
            return ""
        total = max(rec.get("scans", 1), 1)

        def best(d):
            if not d:
                return None
            val, cnt = max(d.items(), key=lambda kv: kv[1])
            return val, int(100 * cnt / total)

        out = []
        b = best(rec.get("chips"))
        if b:
            out.append(f"контроллер: {b[0]} — уверенность {b[1]}% ({rec['scans']} сканов)")
        f = best(rec.get("flash"))
        if f:
            out.append(f"Flash: {f[0]} (уверенность {f[1]}%)")
        t = best(rec.get("tools"))
        if t:
            out.append(f"утилита: {t[0][:60]} (уверенность {t[1]}%)")
        return "; ".join(out)

    def stats_text(self):
        devs = self.data.get("devices") or {}
        if not devs:
            return ("ИИ-советник пока ничего не знает.\n"
                    "Прогоните скан — с каждым подключением он учится:\n"
                    "запоминает контроллеры, Flash ID и удачные утилиты.")
        out = [f"ИИ-советник: {self.data.get('seen', 0)} наблюдений "
               f"по {len(devs)} устройствам.", ""]
        for _k, rec in sorted(devs.items(), key=lambda kv: -kv[1].get("scans", 0))[:12]:
            chips = rec.get("chips") or {}
            bc = max(chips.items(), key=lambda kv: kv[1])[0] if chips else "—"
            out.append(f"• {rec.get('name') or 'устройство'} — "
                       f"сканов: {rec.get('scans', 0)}, контроллер: {bc}")
        return "\n".join(out)


class FlashKnowledge:
    """База знаний SQLite: словарь VID:PID, чипы NAND по Flash ID,
    выученные накопители. Файл flash_knowledge.db рядом с программой."""

    def __init__(self):
        self.conn = sqlite3.connect(KB_FILENAME)
        c = self.conn.cursor()
        c.execute("""CREATE TABLE IF NOT EXISTS vid_pid_dict (
            vid TEXT, pid TEXT, description TEXT, source TEXT,
            PRIMARY KEY (vid, pid))""")
        c.execute("""CREATE TABLE IF NOT EXISTS flash_id_dict (
            flash_id TEXT PRIMARY KEY, chip_model TEXT,
            die_gb REAL DEFAULT 0, recommended_mptool TEXT DEFAULT '',
            source TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS learned_drives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vid TEXT, pid TEXT, controller TEXT, flash_id TEXT,
            chip_name TEXT, mptool_version TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(vid, pid, controller, flash_id))""")
        c.executemany("INSERT OR IGNORE INTO vid_pid_dict VALUES (?, ?, ?, ?)",
                      [(v, p, d, "BuiltIn") for v, p, d in SEED_VID_PID])
        c.executemany("INSERT OR IGNORE INTO flash_id_dict VALUES (?, ?, ?, ?, ?)",
                      [(fid, m, gb, tl, "BuiltIn")
                       for fid, m, gb, tl in SEED_FLASH_IDS])
        self.conn.commit()

    def remember(self, vid, pid, controller, flash_id, chip_name, mptool):
        if not vid or not pid:
            return
        self.conn.execute(
            "INSERT OR IGNORE INTO learned_drives "
            "(vid, pid, controller, flash_id, chip_name, mptool_version) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (vid, pid, controller or "", flash_id or "",
             chip_name or "", mptool or ""))
        self.conn.commit()

    def lookup_flash(self, flash_id):
        if not flash_id:
            return None
        fid = re.sub(r"[^0-9A-Fa-f ]", "", str(flash_id)).strip()
        parts = fid.split()
        for probe in (fid, " ".join(parts[:4]), " ".join(parts[:3])):
            if not probe:
                continue
            row = self.conn.execute(
                "SELECT chip_model, die_gb, recommended_mptool "
                "FROM flash_id_dict WHERE flash_id = ?", (probe,)).fetchone()
            if row:
                return row
        return None

    def stats(self):
        c = self.conn.cursor()
        n_vp = c.execute("SELECT COUNT(*) FROM vid_pid_dict").fetchone()[0]
        n_fid = c.execute("SELECT COUNT(*) FROM flash_id_dict").fetchone()[0]
        n_lr = c.execute("SELECT COUNT(*) FROM learned_drives").fetchone()[0]
        rows = c.execute(
            "SELECT vid, pid, controller, flash_id FROM learned_drives "
            "ORDER BY updated_at DESC LIMIT 10").fetchall()
        return n_vp, n_fid, n_lr, rows


KB = FlashKnowledge()


def ask_cloud_ai(question):
    """Онлайн-совет через OpenAI-совместимый API. Без ключа — офлайн-подсказка."""
    if not AI_API_KEY:
        return ("Онлайн-ИИ выключен: не вписан ключ AI_API_KEY в коде.\n"
                "Программа полностью работает офлайн: локальный ИИ-советник "
                "учится на ваших сканах (кнопка «ИИ-советник»).")
    url = AI_BASE_URL.rstrip("/") + "/chat/completions"
    payload = json.dumps({
        "model": AI_MODEL,
        "messages": [
            {"role": "system", "content":
             "Ты консультант по ремонту USB-флешек: контроллеры Phison, SMI, "
             "Alcor, Chipsbank, Innostor, FirstChip; MP-утилиты и Flash ID. "
             "Отвечай кратко и по делу."},
            {"role": "user", "content": question},
        ],
        "max_tokens": 700,
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST", headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {AI_API_KEY}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        return data["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return f"Ошибка запроса к ИИ: {e}"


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
    "Сравнить": "Показывает таблицу сравнения всех запомненных устройств: контроллер, Flash ID, здоровье.",
    "Экспорт CSV": "Сохраняет все собранные данные в таблицу .csv — открывается в Excel.",
    "Экспорт HTML": "Сохраняет полный отчёт в один .html-файл со всеми блоками — удобно переслать.",
    "Сменить тему": "Переключает интерфейс между тёмной и светлой темой; выбор запоминается.",
    "Проверка на поделку": "Тест объёма: пишет маркеры и перечитывает их. Подделка рапортует «записано», "
                          "а данные теряются. Тест уничтожает данные на флешке!",
    "График деградации": "Строит график здоровья по всем прошлым тестам этого устройства — видно, как умирает память.",
    "Макс. восстановление": "Последовательность выживания: спасение файлов + тест поверхности + починка "
                           "загрузчика одним запуском, в порядке сохранности данных.",
    "Заметка": "Личная заметка по текущему устройству — сохраняется в базу и видна в истории.",
    "Инструкция": "Полная инструкция по программе — встроена, работает офлайн.",
    "Открыть PDF": "Открывает PDF-версию инструкции, если файл лежит рядом с программой или в «Загрузках».",
}
TOOLTIPS.update({
    "ИИ-советник": "Самообучающийся локальный ИИ: статистика по вашим устройствам "
                   "и предсказания с уверенностью (работает офлайн)",
    "База знаний (SQL)": "Локальная база flash_knowledge.db: словарь VID:PID, чипы NAND "
                         "по Flash ID, выученные накопители",
    "Спросить ИИ онлайн": "Задать вопрос облачному ИИ (если вписан ключ AI_API_KEY в коде); "
                          "без ключа работает офлайн-советник",
})
TOOLTIPS.update({
    "Диагноз Boot-режима": "Проверяет VID:PID по таблице Boot-режимов (Alcor, SMI, Phison в MP-режиме) и пробует контроллер коротким INQUIRY. Подсказывает путь: MP-утилита или «Экстренное восстановление». Безвредно.",
    "Экстренное восстановление": "Конвейер из 7 шагов: диагноз Boot-режима, проба живости, переподключение USB без выдёргивания, diskpart online, защитный MBR, chkdsk (только чтение), повторная проба. Данные не стирает; пишет только защитный MBR при GPT.",
    "Проверка живости": "Одна проба INQUIRY с таймаутом 2 с: отвечает ли контроллер. Устройство не трогает, данные не читает.",
})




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
             5: "том занят системой или read-only — закройте проводник с флешкой, снимите read-only (программа делает это сама); также: MP-утилиты и антивирус",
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
    result = {"speed": None, "max_current": None, "port": None, "socket": None}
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
                        # Поколение ГНЕЗДА — IOCTL_USB_GET_NODE_CONNECTION_
                        # INFORMATION_EX_V2 (0x00220494): ядро возвращает маску
                        # протоколов, которые ПОДДЕРЖИВАЕТ САМО ГНЕЗДО
                        # (Usb300 → 3.0, Usb200 → 2.0, Usb110 → 1.1). Это честный
                        # способ увидеть 3.0-гнездо, когда устройство работает
                        # на 2.0-скорости. Запасной путь — дескриптор хаба (порт 0).
                        sock = None
                        try:
                            v2 = ctypes.create_string_buffer(32)
                            ctypes.memmove(v2, ctypes.byref(wintypes.DWORD(p)), 4)
                            ctypes.memmove(ctypes.byref(v2, 4),
                                           ctypes.byref(wintypes.DWORD(20)), 4)
                            ret2 = wintypes.DWORD(0)
                            if kernel32.DeviceIoControl(
                                    hub, 0x00220494,
                                    v2, 20, v2, 32, ctypes.byref(ret2), None) \
                                    and ret2.value >= 12:
                                prot = int.from_bytes(v2.raw[8:12], "little")
                                if prot & 0x4:
                                    sock = "USB 3.0 гнездо"
                                elif prot & 0x2:
                                    sock = "USB 2.0 гнездо"
                                elif prot & 0x1:
                                    sock = "USB 1.1 гнездо"
                        except Exception:
                            sock = None
                        if sock is None:
                            try:
                                hd = get_desc(hub, 0, 0x0100, 18)
                                if hd and len(hd) >= 4:
                                    hbcd = hd[2] | (hd[3] << 8)
                                    if hbcd >= 0x0300:
                                        sock = "USB 3.0 гнездо"
                                    elif hbcd >= 0x0200:
                                        sock = "USB 2.0 гнездо"
                                    elif hbcd >= 0x0110:
                                        sock = "USB 1.1 гнездо"
                            except Exception:
                                sock = None
                        result["socket"] = sock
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
                        log_cb(f"USB-инфо: устройство найдено на хабе …{hub_path[-48:]}, "
                               f"порт {p} · {sock or 'гнездо не определён'}")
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
    # SMI: семейство 0xF0 с подкомандами + альтернативные семейства инфо-команд
    # (рабочая прошивка W1116V3 отвечает на инфо-команды охотнее, чем Boot-режим).
    ("SMI #1", [0xF0, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("SMI #2", [0xF0, 0x21, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("SMI #3", [0xF0, 0x25, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("SMI #4", [0xF0, 0x22, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("SMI #5", [0xF0, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("SMI #6", [0xE0, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("SMI #7", [0xE1, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("SMI #8", [0xCF, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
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
    ("Innostor #5", [0xE1, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Innostor #6", [0xEC, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Innostor #7", [0xF0, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Innostor #8", [0xCF, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Innostor #9", [0xF8, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Innostor #10", [0xF8, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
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
    if raw[:4] in (b"USBC", b"USBS"):
        # сигнатура служебного SCSI-пакета (CBW/CSW) — это не Flash ID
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
    # Семейство Innostor: подкоманда 0x01 может отдавать инфо-страницу.
    subs_inno = (0x00, 0x01, 0x20)
    total_cmds = sum(len(subs_alcor) if op in (0x06, 0x9A)
                     else (len(subs_inno) if op in (0xE0, 0xEC, 0xF0, 0xF8)
                           else len(subs_default))
                     for op in FULL_SWEEP_OPCODES)
    done = 0
    best = {"score": 0, "chip": None, "flash": None, "raw": None, "src": None}
    for op in FULL_SWEEP_OPCODES:
        if cancel_event is not None and cancel_event.is_set():
            break
        for sub in (subs_alcor if op in (0x06, 0x9A)
                    else (subs_inno if op in (0xE0, 0xEC, 0xF0, 0xF8) else subs_default)):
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
    """Разбор пакетов USBPcap.
    v8.61: исправлены смещения заголовка MM (27 байт): endpoint=21, transfer=22,
    длина данных=23..26, полезная нагрузка начинается с headerLen (а не с 27) —
    ранее читались байты на 3 позже, из-за чего часть пакетов пропадала.
    CDB в CBW начинается с байта 15 (не 16)."""
    pos = 0
    found = 0
    while len(buf) - pos >= 27:
        hlen = int.from_bytes(buf[pos:pos + 2], "little")
        if hlen < 27:
            break
        dlen = int.from_bytes(buf[pos + 23:pos + 27], "little")
        transfer = buf[pos + 22]
        endpoint = buf[pos + 21]
        total = hlen + dlen
        if len(buf) - pos < total:
            break
        if transfer == 0:
            pos += total
            continue
        payload = buf[pos + hlen:pos + total]
        if (transfer == 3 and not (endpoint & 0x80)
                and len(payload) >= 31 and payload[:4] == b"USBC"):
            cdb_len = payload[14]
            if 1 <= cdb_len <= 16:
                cdb = tuple(payload[15:15 + cdb_len])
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
    ff_slots = 0
    for i in range(4):
        e = sector[446 + i * 16:446 + (i + 1) * 16]
        if e == b"\xFF" * 16:
            ff_slots += 1
            continue
        ptype = e[4]
        if ptype == 0:
            continue
        lba = int.from_bytes(e[8:12], "little")
        size = int.from_bytes(e[12:16], "little")
        parts.append((ptype, lba, size))
    if not parts:
        if ff_slots:
            return {"verdict": f"MBR есть, но все {ff_slots} занятые записи — пустые байты 0xFF: "
                               "том не размечен; файлы могут быть целы — «Спасение файлов»",
                    "details": [f"  пустых записей 0xFF в таблице: {ff_slots} из 4"]}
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
                steps.append(("Чтение", f"сектор LBA {base} не читается — ищу загрузочник "
                                        "на типовых адресах"))
                found = None
                for lba in VBR_CANDIDATE_LBAS:
                    if total_sectors and lba >= total_sectors:
                        continue
                    kind = vbr_kind(read_sector(handle, lba * 512))
                    if kind:
                        found = (lba, kind)
                        break
                if found and found[0] != base:
                    lba, kind = found
                    ptype = 0x0C if kind in ("FAT32", "FAT16") else 0x07
                    if write_sector(handle, 0, build_mbr(lba, total_sectors, ptype)):
                        ret = wintypes.DWORD(0)
                        ctypes.windll.kernel32.DeviceIoControl(
                            handle, IOCTL_DISK_UPDATE_PROPERTIES, None, 0, None, 0,
                            ctypes.byref(ret), None)
                        steps.append(("Починка", f"MBR пересоздан: раздел указывает на LBA {lba} "
                                                 f"(найден живой загрузочник {kind}) — "
                                                 "переподключите флешку и проверьте в проводнике"))
                        log_cb(f"Починка: MBR пересоздан, раздел указывает на LBA {lba} ({kind})")
                    else:
                        steps.append(("Починка", "запись MBR отклонена контроллером — "
                                                 "«Реанимация», потом повтор"))
                    return steps
                steps.append(("Починка", "загрузочника не найдено ни на одном типовом LBA — "
                                         "данные целы, используйте «Спасение файлов»"))
                return steps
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
                if write_sector(handle, base, copy):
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
            if write_sector(handle, i, data[i * 512:(i + 1) * 512]):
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


# ---------- Экстренные меры: Boot-PID, живость, конвейер ----------

BOOT_PID_DB = {
    "058F:1234": {"chip": "Alcor AU6989SN / AU6989SN-G (Boot)",
                  "note": "Alcor в Boot-режиме: прошивка слетела или контроллер ждёт "
                          "MP-утилиту. В обычный режим возвращает только прошивание."},
    "058F:6362": {"chip": "Alcor (Boot Mode)",
                  "note": "Alcor Boot Mode: вход через AlcorMP / Pad-Hole"},
    "0000:0002": {"chip": "Generic Boot ROM",
                  "note": "нулевой VID:PID — контроллер в Boot ROM без прошивки"},
    "090C:3000": {"chip": "SMI (Boot Mode)",
                  "note": "SMI Boot Mode: ждёт SMI MPTool"},
    "13FE:1D00": {"chip": "Phison (MP-режим)",
                  "note": "Phison в MP-режиме: ждёт MPALL"},
}

INQUIRY_CDB = bytes([0x12, 0x00, 0x00, 0x00, 0x24, 0x00])
CREATE_NO_WINDOW = 0x08000000


def probe_alive(disk_id, timeout=2.0, retries=1):
    """Проба живости: короткий INQUIRY с малым таймаутом. Устройство не трогает.
    Возвращает (ok, мс, причина)."""
    handle, err = open_device(disk_id)
    if handle is None:
        return False, 0.0, f"нет доступа (Код {err})"
    t0 = time.perf_counter()
    try:
        raw = send_raw_cdb(handle, INQUIRY_CDB, 64,
                           timeout=max(1, int(round(timeout))),
                           retries=retries, retry_delay=0.2)
        ms = (time.perf_counter() - t0) * 1000.0
        if raw:
            return True, ms, "INQUIRY ответ"
        return False, ms, (explain_sense() or "нет ответа на INQUIRY")
    except Exception as e:
        return False, (time.perf_counter() - t0) * 1000.0, str(e)
    finally:
        try:
            ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:
            pass


def usb_cycle_device(vid, pid):
    """Переподключает USB-устройство без выдёргивания: pnputil /restart-device."""
    try:
        c = wmi.WMI()
        target = f"VID_{vid}&PID_{pid}".upper()
        for dev in c.Win32_PnPEntity():
            did = dev.DeviceID or ""
            if target in did.upper():
                r = subprocess.run(["pnputil", "/restart-device", did],
                                   capture_output=True, text=True, timeout=60,
                                   creationflags=CREATE_NO_WINDOW)
                msg = (r.stdout or r.stderr or "").strip().replace("\n", " ")[:160]
                return r.returncode == 0, msg or ("код " + str(r.returncode))
        return False, "устройство не найдено в дереве PnP"
    except Exception as e:
        return False, str(e)


def _diskpart_script(script_text, timeout=120):
    tmp = os.path.join(os.environ.get("TEMP", "."), "mcg_diskpart.txt")
    with open(tmp, "w", encoding="ascii", errors="replace") as f:
        f.write(script_text)
    r = subprocess.run(["diskpart", "/s", tmp], capture_output=True, text=True,
                       timeout=timeout, creationflags=CREATE_NO_WINDOW)
    return (r.stdout or "") + (r.stderr or ""), r.returncode


def diskpart_online(disk_index):
    """Снимает readonly-флаг и ставит диск online, затем rescan."""
    if disk_index is None:
        return False, "номер диска неизвестен"
    try:
        out, rc = _diskpart_script(
            "select disk {}\nattributes disk clear readonly\nonline disk\nrescan\n".format(
                int(disk_index)))
        tail = out.strip().splitlines()[-1] if out.strip() else "нет вывода"
        return rc == 0 or "DiskPart successfully" in out, tail[:160]
    except Exception as e:
        return False, str(e)


def volume_letters_for_disk(disk_index):
    """Буквы томов на диске: парсинг вывода 'list volume' diskpart
    (работает и на русской локали — строки 'Том 3  D  ...')."""
    if disk_index is None:
        return []
    try:
        out, _rc = _diskpart_script("list volume\n", timeout=60)
        letters = []
        for ln in out.splitlines():
            if not re.search(rf"(?:Disk|Диск)\s+{int(disk_index)}\s", ln):
                continue
            m = re.search(r"(?:Volume|Том)\s+\d+\s+([A-Za-z])\s", ln)
            if m:
                letters.append(m.group(1).upper())
        return letters
    except Exception:
        return []


def chkdsk_ro(disk_index):
    """chkdsk БЕЗ ключей исправления — только чтение, данные не трогает."""
    letters = volume_letters_for_disk(disk_index)
    if not letters:
        return False, "томов с буквой на диске нет — chkdsk пропущен"
    msgs = []
    for lt in letters[:2]:
        try:
            r = subprocess.run(["chkdsk", lt + ":"], capture_output=True, text=True,
                               timeout=240, creationflags=CREATE_NO_WINDOW)
            out = (r.stdout or "").strip()
            tail = out.splitlines()[-1] if out else "выполнен (только чтение)"
            msgs.append(f"{lt}: {tail[:120]}")
        except subprocess.TimeoutExpired:
            msgs.append(f"{lt}: chkdsk прерван по таймауту (данные не тронуты)")
        except Exception as e:
            msgs.append(f"{lt}: {e}")
    return True, "; ".join(msgs)


def emergency_restore_run(vid, pid, disk_id, disk_index,
                          log_cb=None, progress_cb=None, cancel=None):
    """Конвейер экстренного восстановления из 7 шагов. Запись на носитель —
    только защитный MBR (шаг 5), всё остальное безопасно."""
    log = log_cb or (lambda m: None)
    prog = progress_cb or (lambda p, m: None)

    def cancelled():
        return bool(cancel and cancel.is_set())

    log("Экстренное восстановление: старт")
    boot_info = BOOT_PID_DB.get(f"{vid}:{pid}".upper())
    prog(7, "Boot-диагноз")
    log("Шаг 1/7 Boot-диагноз: {}:{} — {}".format(
        vid, pid, boot_info["chip"] if boot_info else "не входит в таблицу Boot-режимов"))
    prog(14, "Проба живости (до)")
    ok, ms, why = probe_alive(disk_id)
    log("Шаг 2/7 Проба ДО: {} ({:.0f} мс; {})".format(
        "ОТВЕЧАЕТ" if ok else "НЕ ОТВЕЧАЕТ", ms, why))
    if cancelled():
        log("Экстренное восстановление: отменено")
        return
    prog(28, "Переподключение USB-устройства")
    okc, msgc = usb_cycle_device(vid, pid)
    log("Шаг 3/7 Переподключение: {} — {}".format("OK" if okc else "не удалось", msgc))
    time.sleep(3)
    if cancelled():
        log("Экстренное восстановление: отменено")
        return
    prog(42, "diskpart: online + снятие readonly")
    okd, msgd = diskpart_online(disk_index)
    log("Шаг 4/7 diskpart: {} — {}".format("OK" if okd else "не удалось", msgd))
    if cancelled():
        log("Экстренное восстановление: отменено")
        return
    prog(56, "Защитный MBR (GPT)")
    if disk_index is not None:
        try:
            r = try_gpt_restore(disk_index, log_cb=log)
            log("Шаг 5/7 Защитный MBR: {}".format(
                "установлен/проверен" if r else "GPT-заголовок не найден — пропущено"))
        except Exception as e:
            log(f"Шаг 5/7 Защитный MBR: ошибка — {e}")
    else:
        log("Шаг 5/7 Защитный MBR: номер диска неизвестен — пропущено")
    if cancelled():
        log("Экстренное восстановление: отменено")
        return
    prog(70, "chkdsk (только чтение)")
    okk, msgk = chkdsk_ro(disk_index)
    log(f"Шаг 6/7 chkdsk: {msgk}")
    prog(85, "Проба живости (после)")
    ok2, ms2, why2 = probe_alive(disk_id)
    log("Шаг 7/7 Проба ПОСЛЕ: {} ({:.0f} мс; {})".format(
        "ОТВЕЧАЕТ" if ok2 else "НЕ ОТВЕЧАЕТ", ms2, why2))
    prog(100, "Экстренное восстановление: готово")
    if ok2:
        if boot_info:
            log("Итог: устройство отвечает, но PID — Boot-режим. Финальную прошивку "
                "ставьте в MP-утилите производителя (кнопка «Открыть прошивку»); "
                "после прошивания PID вернётся обычный.")
        else:
            log("Итог: устройство отвечает — проверьте том в проводнике; если том пуст, "
                "запустите «Проверить и подключить».")
    else:
        log("Итог: проба не отвечает. Откройте MP-утилиту производителя — если и она "
            "не видит контроллер, попробуйте другой USB-порт (задний, USB 2.0).")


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
    (b"7z\xBC\xAF\x27\x1C", "7z", None),
    (b"GIF8", "gif", None),
    (b"RIFF", "riff/avi", None),
    (b"\x1A\x45\xDF\xA3", "mkv/webm", None),
    (b"OggS", "ogg", None),
    (b"\x00\x00\x00 ftyp", "mp4", None),
    (b"SQLite format 3\x00", "sqlite", None),
    (b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1", "doc/xls (OLE)", None),
]
CARVE_MAX_FILE = 200 * 1024 * 1024


# ---------- v8.59: резервные копии баз, SMART, GPT, FAT-извлечение ----------

THEMES = {
    "dark": {"bg": "#0e120e", "btn_bg": "#1c2418", "btn_fg": "#bde8bd",
             "danger_bg": "#2a0f0f", "danger_fg": "#ff6b6b",
             "active": "#ffd77a", "txt_bg": "#0a0f0a", "txt_fg": "#9fe89f",
             "fg": "#dfe8df"},
    "light": {"bg": "#f2f4f0", "btn_bg": "#e6efe4", "btn_fg": "#1c3a1c",
              "danger_bg": "#f7dede", "danger_fg": "#8b1a1a",
              "active": "#ffd77a", "txt_bg": "#ffffff", "txt_fg": "#1a241a",
              "fg": "#22301f"},
}
THEME = dict(THEMES["dark"])


def rotate_bak(path, keep=3):
    """Кольцевые бэкапы файла: path -> .bak1 -> .bak2 -> .bak3 (защита базы)."""
    try:
        if not os.path.exists(path):
            return
        for i in range(keep, 0, -1):
            older = f"{path}.bak{i}"
            newer = f"{path}.bak{i - 1}" if i > 1 else path
            if os.path.exists(newer):
                try:
                    if os.path.exists(older):
                        os.remove(older)
                    os.replace(newer, older)
                except Exception:
                    pass
        shutil.copy2(path, f"{path}.bak1")
    except Exception:
        pass


SMART_ATTR_NAMES = {
    5: "Reallocated sectors", 9: "Power-on hours", 12: "Power cycles",
    173: "Wear levelling avg", 177: "Wear levelling count",
    183: "SATA downshift", 187: "Uncorrectable errors",
    196: "Reallocation events", 197: "Pending sectors",
    198: "Offline uncorrectable", 199: "UDMA CRC errors",
}


def read_smart(handle):
    """SMART-атрибуты через DeviceIoControl SMART_RCV_DRIVE_DATA.
    Через USB-бридж часто недоступен — тогда вернёт None (это норма)."""
    k32 = ctypes.windll.kernel32
    try:
        inp = bytearray(32)
        int(512).to_bytes(4, "little", signed=False)  # sanity
        inp[0:4] = (512).to_bytes(4, "little")   # cBufferSize
        inp[4] = 0xD0                            # SMART READ DATA (features)
        inp[7] = 0x4F                            # cyl high
        inp[6] = 0xC4                            # cyl low
        inp[9] = 0xA0                            # drive/head
        inp[10] = 0xB0                           # ATA command SMART
        inp[12] = 0                              # drive number
        out = ctypes.create_string_buffer(528)
        got = ctypes.c_ulong(0)
        ok = k32.DeviceIoControl(handle, 0x7C088, bytes(inp), 32,
                                 out, 528, ctypes.byref(got), None)
        if not ok or got.value < 528:
            return None
        data = out.raw[16:16 + 512]
        attrs = []
        for i in range(30):
            e = data[2 + i * 12: 2 + (i + 1) * 12]
            if not e or e[0] == 0:
                continue
            raw = int.from_bytes(e[5:11], "little")
            attrs.append({"id": e[0], "value": e[3], "raw": raw,
                          "name": SMART_ATTR_NAMES.get(e[0], f"attr {e[0]}")})
        return attrs or None
    except Exception:
        return None


GPT_BASIC_GUID = bytes([
    0xEB, 0xD0, 0xA0, 0xA2, 0xB9, 0xE5, 0x44, 0x33,
    0x87, 0xC0, 0x68, 0xB6, 0xB7, 0x26, 0x99, 0xC7])


def _pd_read(handle, off, size):
    k32 = ctypes.windll.kernel32
    k32.SetFilePointer(handle, off, None, 0)
    buf = ctypes.create_string_buffer(size)
    got = ctypes.c_ulong(0)
    if not k32.ReadFile(handle, buf, size, ctypes.byref(got), None) or got.value != size:
        return None
    return buf.raw


def try_gpt_restore(disk_index, log_cb=None):
    """Читает GPT-заголовок, перечисляет разделы и ставит защитный MBR,
    если тот отсутствует или перезаписан (классика «флешка на 0 байт»)."""
    k32 = ctypes.windll.kernel32
    path = "\\\\.\\PhysicalDrive{}".format(int(disk_index))
    handle = k32.CreateFileW(path, 0xC0000000, 7, None, 3, 0, None)
    if handle in (-1, 0xFFFFFFFFFFFFFFFF):
        raise OSError("нет доступа к PhysicalDrive")
    try:
        gpt = _pd_read(handle, 512, 512)
        if not gpt or gpt[0:8] != b"EFI PART":
            return False
        entries_lba = int.from_bytes(gpt[72:80], "little")
        n = int.from_bytes(gpt[80:84], "little")
        sz = int.from_bytes(gpt[84:88], "little")
        last_usable = int.from_bytes(gpt[48:56], "little")
        raw = None
        if sz and sz * min(n, 512) <= 1024 * 1024:
            raw = _pd_read(handle, entries_lba * 512, sz * min(n, 512))
        if raw:
            for i in range(min(n, 512)):
                e = raw[i * sz:(i + 1) * sz]
                if len(e) < 128 or e[:16] == b"\x00" * 16:
                    continue
                first = int.from_bytes(e[32:40], "little")
                last = int.from_bytes(e[40:48], "little")
                name = e[56:128].decode("utf-16-le", "ignore").strip("\x00")
                if log_cb:
                    log_cb("GPT: раздел '{}' LBA {}-{} ({:.2f} GB){}".format(
                        name, first, last, (last - first + 1) * 512 / (1024 ** 3),
                        " (данные)" if e[:16] == GPT_BASIC_GUID else ""))
        mbr = _pd_read(handle, 0, 512)
        need = (not mbr or mbr[510:512] != b"\x55\xAA"
                or all(mbr[446 + i * 16 + 4] == 0 for i in range(4)))
        if need:
            stub = bytearray(512)
            stub[446 + 4] = 0xEE
            stub[446 + 8:446 + 12] = (1).to_bytes(4, "little")
            stub[446 + 12:446 + 16] = (max(last_usable + 1, 0)).to_bytes(4, "little")
            stub[510:512] = b"\x55\xAA"
            k32.SetFilePointer(handle, 0, None, 0)
            wrote = ctypes.c_ulong(0)
            ok = k32.WriteFile(handle, bytes(stub), 512, ctypes.byref(wrote), None)
            if log_cb:
                log_cb("GPT: защитный MBR восстановлен" if ok and wrote.value == 512
                       else "GPT: не удалось записать защитный MBR (нет прав?)")
        return True
    finally:
        k32.CloseHandle(handle)


def fat_extract_files(handle, out_dir, limit_bytes=None, cancel_event=None,
                      log_cb=None, max_files=1000):
    """Извлекает файлы из живой FAT (16/32): обходит корень и подпапки,
    читает цепочки кластеров. Работает, если FAT цела, но том не монтируется."""
    k32 = ctypes.windll.kernel32

    def read(off, size):
        k32.SetFilePointer(handle, off, None, 0)
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_ulong(0)
        if not k32.ReadFile(handle, buf, size, ctypes.byref(got), None):
            return None
        return buf.raw[:got.value]

    bs = read(0, 512)
    if not bs or len(bs) < 512 or bs[510:512] != b"\x55\xAA":
        return None
    bps = int.from_bytes(bs[11:13], "little") or 512
    spc = bs[13] or 1
    rsvd = int.from_bytes(bs[14:16], "little")
    nfats = bs[16] or 2
    root_ent = int.from_bytes(bs[17:19], "little")
    fat_sz16 = int.from_bytes(bs[22:24], "little")
    fat_sz32 = int.from_bytes(bs[36:40], "little")
    root_cluster = int.from_bytes(bs[44:48], "little")
    fat_size = (fat_sz16 or fat_sz32) * bps
    if fat_size <= 0:
        return None
    is32 = fat_sz16 == 0 and fat_sz32 > 0
    data_offset = rsvd * bps + nfats * fat_size + (root_ent * 32 if not is32 else 0)

    def cluster_off(cl):
        return data_offset + (cl - 2) * spc * bps

    def fat_entry(cl):
        w = 4 if is32 else 2
        raw = read(fat_offset_ := rsvd * bps + cl * w, w)
        return int.from_bytes(raw, "little") if raw else 0

    def dir_name(e):
        base = e[0:8].decode("cp437", "replace").strip()
        ext = e[8:11].decode("cp437", "replace").strip()
        return base + ("." + ext if ext else "")

    files = []

    def scan_dir(start_cluster, depth=0):
        if depth > 4:
            return
        cl = start_cluster if start_cluster >= 2 else 2
        visited = set()
        while cl >= 2 and cl < 0x0FFFFFF8 and cl not in visited:
            visited.add(cl)
            data = read(cluster_off(cl), spc * bps)
            if not data:
                break
            for off in range(0, len(data) - 32, 32):
                e = data[off:off + 32]
                if e[0] in (0x00, 0xE5):
                    continue
                if (e[11] & 0x3F) == 0x0F:
                    continue  # фрагмент длинного имени
                size = int.from_bytes(e[28:32], "little")
                c = int.from_bytes(e[26:28], "little") | (int.from_bytes(e[20:22], "little") << 16)
                if e[11] & 0x10:
                    if c >= 2 and dir_name(e) not in (".", ".."):
                        scan_dir(c, depth + 1)
                    continue
                if size > 0:
                    files.append((dir_name(e), c, size))
            cl = fat_entry(cl)

    if is32:
        scan_dir(root_cluster or 2)
    elif root_ent:
        root = read(rsvd * bps + nfats * fat_size, root_ent * 32)
        if root:
            for off in range(0, len(root) - 32, 32):
                e = root[off:off + 32]
                if e[0] in (0x00, 0xE5) or (e[11] & 0x3F) == 0x0F:
                    continue
                size = int.from_bytes(e[28:32], "little")
                if size > 0 and not (e[11] & 0x10):
                    files.append((dir_name(e), int.from_bytes(e[26:28], "little"), size))

    saved = 0
    total_written = 0
    for name, c, size in files:
        if cancel_event and cancel_event.is_set():
            break
        if saved >= max_files or (limit_bytes and total_written + size > limit_bytes):
            break
        safe = re.sub(r'[\\/:*?"<>|]', "_", name) or "file"
        outp = os.path.join(out_dir, "{}_{}".format(saved, safe))
        left = size
        cl = c
        chain = 0
        ok_file = True
        try:
            with open(outp, "wb") as fo:
                while left > 0 and cl >= 2 and cl < 0x0FFFFFF8:
                    chunk = read(cluster_off(cl), min(spc * bps, left))
                    if chunk is None:
                        ok_file = False
                        break
                    fo.write(chunk)
                    left -= len(chunk)
                    total_written += len(chunk)
                    cl = fat_entry(cl)
                    chain += 1
                    if chain > 2_000_000:
                        break
        except Exception:
            ok_file = False
        if ok_file:
            saved += 1
            if log_cb and saved % 20 == 0:
                log_cb("FAT: восстановлено файлов: {}".format(saved))
    return {"saved": saved, "output": out_dir}


def expected_gb_from_flash_id(fid_hex):
    """Оценка ёмкости по Flash ID из вшитой базы: die × число CE."""
    fid = re.sub(r"[^0-9A-F]", "", str(fid_hex or "").upper())
    if not fid:
        return None
    for k, v in FLASH_ID_DB.items():
        if fid.startswith(k):
            die = v.get("die_gb")
            if die:
                return float(die) * int(v.get("ce_count") or 1)
            gbit = v.get("die_gbit")
            if gbit:
                return gbit / 8.0 * int(v.get("ce_count") or 1)
    return None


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


def query_lowlevel(drive_path, vid, nand_db, claimed_gb=None, prefer_cmds=None):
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
        if prefer_cmds:
            # Команды, запомненные самообучением, идут самыми первыми.
            _pc = {str(n).upper() for n in prefer_cmds if n}
            order.sort(key=lambda x: 0 if x[0].upper() in _pc else 1)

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


class AlivenessGuard(threading.Thread):
    """v8.61: сторож живости. Раз в 15 с пробует каждый накопитель коротким
    INQUIRY (таймаут 2 с, устройство не трогает). Три промаха подряд — «ПОДВИСЛА»,
    ответ после промахов — «ОТВЕЧАЕТ СНОВА», рост времени ответа втрое —
    ранний признак деградации. Пропускает пробы, пока идёт скан или захват."""

    PERIOD = 15.0

    def __init__(self, app):
        super().__init__(daemon=True)
        self.app = app
        self.stop_flag = threading.Event()
        self.state = app.alive_status  # общий dict: key -> статус

    def run(self):
        if pythoncom:
            pythoncom.CoInitialize()
        while not self.stop_flag.wait(self.PERIOD):
            try:
                app = self.app
                if getattr(app, "scanning", False) or getattr(app, "capturing", False):
                    continue
                for dev in list(getattr(app, "devices", []) or []):
                    disk = dev.get("disk")
                    if not disk or not dev.get("vid"):
                        continue
                    key = f"{(dev.get('vid') or '').upper()}:{(dev.get('pid') or '').upper()}"
                    try:
                        ok, ms, why = probe_alive(disk["id"])
                    except Exception as e:
                        ok, ms, why = False, 0.0, str(e)
                    st = self.state.setdefault(
                        key, {"misses": 0, "times": [], "status": "ОТВЕЧАЕТ"})
                    if ok:
                        if st["misses"] >= 3:
                            app.journal_write(
                                f"Сторож: {key} — ОТВЕЧАЕТ СНОВА (INQUIRY {ms:.0f} мс)")
                        st["times"] = (st["times"] + [ms])[-10:]
                        avg = sum(st["times"]) / len(st["times"])
                        if len(st["times"]) >= 5 and ms > avg * 3 and avg > 0:
                            app.journal_write(
                                f"Сторож: {key} — ответ занял {ms:.0f} мс при среднем "
                                f"{avg:.0f} мс: ранний признак деградации")
                        st["status"] = "ОТВЕЧАЕТ"
                        st["last_ms"] = ms
                        st["misses"] = 0
                    else:
                        st["misses"] += 1
                        st["status"] = "НЕ ОТВЕЧАЕТ"
                        st["last_why"] = why
                        if st["misses"] == 1:
                            app.journal_write(
                                f"Сторож: {key} — проба не ответила ({why}); "
                                "возможно, идёт опрос — повтор через 15 с")
                        elif st["misses"] == 3:
                            app.journal_write(
                                f"Сторож: {key} — ⚠ ПОДВИСЛА: 3 пробы подряд без ответа ({why})")
            except Exception:
                pass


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


def apply_patch_file(app, path, apply_code=True):
    """Применяет файл обновления: базы — сразу, код — к исходнику с бэкапом.
    apply_code=False — только базы (автозагрузка патчей при старте)."""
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
    try:
        _fmt = int(patch.get("format", 0))
    except (TypeError, ValueError):
        _fmt = 0
    if _fmt > PATCH_FORMAT:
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
    if not apply_code:
        report.append("кодовые правки пропущены: автозагрузка применяет только базы")
        return report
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



class BalloonTip:
    """Ненавязчивый тост-уведомление в углу окна (без иконки в трее)."""

    def __init__(self, root):
        self.root = root
        self._win = None

    def show(self, title, msg, ms=4000):
        try:
            if self._win is not None and self._win.winfo_exists():
                self._win.destroy()
        except Exception:
            pass
        try:
            win = tk.Toplevel(self.root)
            self._win = win
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            fr = tk.Frame(win, bg=THEME["active"], bd=2, relief="solid")
            fr.pack(fill="both", expand=True)
            tk.Label(fr, text=title, bg=THEME["txt_bg"], fg=THEME["btn_fg"],
                     font=("Segoe UI", 10, "bold"), anchor="w",
                     padx=10, pady=(6, 0)).pack(fill="x")
            tk.Label(fr, text=msg, bg=THEME["txt_bg"], fg=THEME["txt_fg"],
                     font=("Segoe UI", 9), wraplength=320, justify="left",
                     padx=10, pady=(2, 8)).pack(fill="x")
            self.root.update_idletasks()
            x = self.root.winfo_x() + self.root.winfo_width() - 360
            y = self.root.winfo_y() + 40
            win.geometry("350x100+{}+{}".format(max(x, 0), max(y, 0)))
            win.after(ms, self._hide)
        except Exception:
            pass

    def _hide(self):
        try:
            if self._win is not None and self._win.winfo_exists():
                self._win.destroy()
        except Exception:
            pass
        self._win = None
class ModernChipGenius:
    def __init__(self, root):
        self.root = root
        badge = "[Администратор]" if is_admin() else "[Обычный режим]"
        self.root.title(f"Modern ChipGenius v{APP_VERSION} {badge}")
        self.root.geometry("1200x900")
        self.root.minsize(1000, 700)
        self.db = self.load_db()
        self.ai = GeniusAI()
        # v8.61: очередь задач для UI — виджеты трогает только главный поток
        # (записи в журнал из фоновых потоков без очереди подвешивали Tkinter)
        self.ui_queue = queue.Queue()
        self.alive_status = {}
        try:
            self.auto_load_patches()
        except Exception:
            pass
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
        self._smart_cache = {}
        self.load_theme()
        self.apply_theme()
        self.build_ui()
        self.balloon = BalloonTip(self.root)
        self.load_captured_cdb()
        self.watcher = UsbWatcher(self.watch_queue)
        self.watcher.start()
        # v8.61: сторож живости + слив очереди UI
        self.guard = AlivenessGuard(self)
        self.guard.start()
        self.drain_ui_queue()
        self.poll_watch_queue()
        self.safe_scan()
        self.safe_auto_updates()

    # ---------- База ----------

    def load_db(self):
        if not os.path.exists(DB_FILENAME):
            self.save_db(DEFAULT_DATABASE)
            return dict(DEFAULT_DATABASE)
        # v8.61: каскад восстановления при битом JSON: .bak1 -> .bak2 -> .bak3
        # -> частичное спасение по закрытым ключам верхнего уровня
        data = None
        candidates = (DB_FILENAME,) + tuple(
            f"{DB_FILENAME}.bak{i}" for i in (1, 2, 3))
        for cand in candidates:
            if not os.path.exists(cand):
                continue
            try:
                with open(cand, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and data:
                    if cand != DB_FILENAME:
                        log_file(f"База usb_ids.json повреждена — восстановлена из "
                                 f"{os.path.basename(cand)}")
                        try:
                            with open(DB_FILENAME, "w", encoding="utf-8") as f:
                                json.dump(data, f, ensure_ascii=False, indent=2)
                            log_file("База: восстановленная копия записана в usb_ids.json")
                        except Exception:
                            pass
                    break
                data = None
            except Exception:
                data = None
        if data is None:
            data = self._salvage_db_partial() or None
        if not data:
            log_file("База usb_ids.json не восстановлена — начата с нуля")
            data = dict(DEFAULT_DATABASE)
        for k, v in DEFAULT_DATABASE.items():
            data.setdefault(k, v)
        return data

    def _salvage_db_partial(self):
        """Частичное спасение битой базы: JSON писался с indent=2, ключи верхнего
        уровня всегда на 2 пробелах — пробуем восстановить всё до места обрыва."""
        raw = ""
        try:
            with open(DB_FILENAME, "r", encoding="utf-8", errors="ignore") as f:
                raw = f.read()
        except Exception:
            return None
        if not raw.strip():
            return None
        best = None
        for m in re.finditer(r'^  "[^"]+":', raw, re.M):
            frag = raw[:m.start()].rstrip().rstrip(',')
            if not frag.startswith('{'):
                continue
            try:
                data = json.loads(frag + '\n}')
            except Exception:
                continue
            if isinstance(data, dict) and len(data) > (len(best) if best else 0):
                best = data
        if best:
            log_file("База: частичное восстановление — спасены ключи: "
                     + ", ".join(list(best)[:8]))
        else:
            log_file("База: частичное восстановление не удалось")
        return best

    def save_db(self, db, touch=False):
        if touch:
            db["updated_at"] = int(time.time())
        try:
            rotate_bak(DB_FILENAME)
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
        btn_upd = self.btn_map.get("Обновить базу")
        if btn_upd is not None:
            btn_upd.config(state=tk.DISABLED, text="Загрузка...")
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
        btn_upd = self.btn_map.get("Обновить базу")
        if btn_upd is not None:
            btn_upd.config(state=tk.NORMAL, text="Обновить базу")
        self.refresh_db_status()
        self.safe_scan()
        if silent:
            if report:
                self.journal_write("База обновлена: " + "; ".join(report))
        else:
            msg = "\n".join(report) if report else "Не удалось получить данные."
            messagebox.showinfo("Обновление базы", msg)

    # ---------- Прогресс ----------

    def set_progress(self, pct, text="", journal=True):
        def upd():
            try:
                self.progress["value"] = max(0, min(100, pct))
                if text:
                    self.progress_lbl.config(text=text)
                    if journal and text != self._last_progress_text:
                        self._last_progress_text = text
                        self.journal_write(text)
            except Exception:
                pass
        self.ui_call(upd)

    def reset_progress(self):
        self.ui_call(lambda: (self.progress.config(value=0),
                              self.progress_lbl.config(text="")))

    # ---------- Журнал + живой поток в чёрное окно ----------

    def journal_write(self, line):
        # v8.61: из любого потока — только постановка в очередь; виджеты трогает
        # исключительно главный поток (drain_ui_queue). Прямые insert из фоновых
        # потоков вызывали deadlock Tkinter — окно замирало.
        try:
            self.ui_queue.put(("log", line))
        except Exception:
            pass
        log_file(line)

    def ui_call(self, fn):
        """Безопасный вызов любого действия в главном потоке из фона."""
        try:
            self.ui_queue.put(("call", fn))
        except Exception:
            pass

    def drain_ui_queue(self):
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "log":
                    self._journal_write_ui(payload)
                else:
                    try:
                        payload()
                    except Exception:
                        pass
        except queue.Empty:
            pass
        self.root.after(150, self.drain_ui_queue)

    def _journal_write_ui(self, line):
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
        try:
            total = int(self.journal.index("end-1c").split(".")[0])
            if total > 2000:
                self.journal.delete("1.0", f"{total - 2000}.0")
        except Exception:
            pass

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
                    try:
                        self.balloon.show("USB-накопитель подключён", name or key)
                    except Exception:
                        pass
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

    DESTRUCTIVE_BTNS = ("Тест записи", "Низкоуровн. формат", "Восстановить том",
                        "Реанимация", "Починить загрузочник", "Вернуть из бэкапа",
                        "Макс. восстановление", "Экстренное восстановление")

    def _mkbtn(self, parent, text, cmd):
        if text in self.DESTRUCTIVE_BTNS:
            bg, fg = THEME["danger_bg"], THEME["danger_fg"]
        else:
            bg, fg = THEME["btn_bg"], THEME["btn_fg"]
        b = tk.Button(parent, text=text, font=("Segoe UI", 9), relief="raised",
                      padx=8, pady=3, bg=bg, fg=fg, activebackground=bg,
                      command=lambda: self._press(text, cmd))
        b.pack(side=tk.LEFT, padx=3, pady=1)
        self.btn_map[text] = b
        tip = TOOLTIPS.get(text)
        if tip:
            ToolTip(b, tip)
        return b

    def _press(self, text, cmd):
        if text in self.DESTRUCTIVE_BTNS:
            if not messagebox.askyesno(
                    "Предупреждение о данных",
                    "Вы запускаете «" + text + "».\n\n"
                    "Эта операция может УДАЛИТЬ или ИСПОРТИТЬ данные на флешке.\n"
                    "Перед продолжением убедитесь, что важные файлы спасены\n"
                    "(кнопка «Спасение файлов» или DMDE).\n\nПродолжить?"):
                try:
                    self.journal_write(
                        f"Операция «{text}» отменена пользователем (защита данных)")
                except Exception:
                    pass
                return
        for t, b in self.btn_map.items():
            b.config(bg=THEME["btn_bg"], activebackground=THEME["btn_bg"])
        self.btn_map[text].config(bg=THEME["active"], activebackground=THEME["active"])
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
        # v8.61: слушаем ВСЕ каналы USBPcap сразу — команды с любого порта
        self.capture_threads = []
        for p in pipes:
            t = threading.Thread(target=capture_worker,
                                 args=(p, self.cdb_dict, self.cancel_event,
                                       self.journal_write), daemon=True)
            t.start()
            self.capture_threads.append(t)
        self.capture_thread = self.capture_threads[0] if self.capture_threads else None
        self.journal_write(f"Захват запущен на {', '.join(pipes)} — запустите MP-утилиту и нажмите в ней Scan")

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

    # ---------- Экстренные меры (v8.61) ----------

    def _probe_async(self, disk, label):
        def work():
            try:
                ok, ms, why = probe_alive(disk["id"])
            except Exception as e:
                ok, ms, why = False, 0.0, str(e)
            self.journal_write("{}: {} — {:.0f} мс ({})".format(
                label, "ОТВЕЧАЕТ" if ok else "НЕ ОТВЕЧАЕТ", ms, why))
            self.ui_call(self.reset_progress)
        threading.Thread(target=work, daemon=True).start()

    def alive_probe_device(self):
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo(
                "Нет выбора",
                "Выберите устройство в дереве портов или закрепите его в селекторе "
                "«ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска",
                                   "Устройство не привязано к диску — пробовать нечего.")
            return
        key = f"{(dev.get('vid') or '').upper()}:{(dev.get('pid') or '').upper()}"
        self.journal_write(f"Проверка живости: {key} — проба INQUIRY (таймаут 2 с)")
        self._probe_async(disk, "Проверка живости")

    def boot_diagnosis_device(self):
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo(
                "Нет выбора",
                "Выберите устройство в дереве портов или закрепите его в селекторе "
                "«ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
            return
        vidpid = f"{(dev.get('vid') or '').upper()}:{(dev.get('pid') or '').upper()}"
        disk = dev.get("disk")

        def work():
            info = BOOT_PID_DB.get(vidpid)
            out = [f"Boot-диагноз {vidpid}:"]
            if info:
                out.append(f"  {info['chip']} — {info['note']}")
                tools = PID_TOOLS_DB.get(vidpid)
                if tools:
                    out.append(f"  Утилита: {tools}")
            else:
                out.append("  VID:PID не входит в таблицу Boot-режимов — обычный режим прошивки")
            if disk:
                try:
                    ok, ms, why = probe_alive(disk["id"])
                except Exception as e:
                    ok, ms, why = False, 0.0, str(e)
                out.append("  Живость: {} ({:.0f} мс; {})".format(
                    "ОТВЕЧАЕТ" if ok else "НЕ ОТВЕЧАЕТ", ms, why))
                if info and ok:
                    out.append("  Вывод: PID Boot-режима, но контроллер отвечает — флешка видна как диск.")
                    out.append("  Путь 1: MP-утилита производителя — «Start» перепрошьёт и вернёт обычный PID.")
                    out.append("  Путь 2: «Экстренное восстановление» — переподключение, diskpart, защитный MBR.")
                elif info and not ok:
                    out.append("  Вывод: PID Boot-режима, пробы не отвечают — откройте MP-утилиту производителя;")
                    out.append("  после «Update» она перепрошьёт контроллер, PID вернётся обычный.")
            else:
                out.append("  Диск не привязан — живость не проверить")
            for ln in out:
                self.journal_write(ln)
            self.ui_call(self.reset_progress)
        threading.Thread(target=work, daemon=True).start()

    def emergency_restore_device(self):
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo(
                "Нет выбора",
                "Выберите устройство в дереве портов или закрепите его в селекторе "
                "«ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска",
                                   "Устройство не привязано к диску — восстанавливать нечего.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор",
                                   "Экстренное восстановление требует прав Администратора.")
            return
        if not messagebox.askyesno(
                "Экстренное восстановление",
                f"Устройство: {dev['name']} ({dev.get('vid')}:{dev.get('pid')})\n\n"
                "Конвейер из 7 шагов: Boot-диагноз → проба живости → переподключение USB →\n"
                "diskpart online → защитный MBR (если на диске GPT) → chkdsk (только чтение) →\n"
                "повторная проба.\n\n"
                "Файлы НЕ удаляются: единственная запись — защитный MBR при GPT-разметке.\n"
                "Запустить?"):
            return
        self.cancel_event.clear()
        self.reset_progress()
        vid = (dev.get("vid") or "").upper()
        pid = (dev.get("pid") or "").upper()
        disk_id = disk["id"]
        disk_index = disk.get("index")

        def work():
            try:
                emergency_restore_run(vid, pid, disk_id, disk_index,
                                      log_cb=self.journal_write,
                                      progress_cb=lambda p, m: self.set_progress(p, m, journal=False),
                                      cancel=self.cancel_event)
            except Exception as e:
                self.journal_write(f"Экстренное восстановление: ошибка — {e}")
            self.ui_call(self.reset_progress)
            self.ui_call(self.safe_scan)
        threading.Thread(target=work, daemon=True).start()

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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
            try:
                if str(res.get("verdict", "")).startswith("размер не определён"):
                    fl = (dev.get("ll") or {}).get("flash") or {}
                    gb = expected_gb_from_flash_id((fl.get("fid_hex") or "").replace(" ", ""))
                    if gb:
                        res["verdict"] += (" (по Flash ID ожидается ≈ {:g} GB — размер не "
                                           "сообщён системой, вердикт ориентирный)".format(gb))
            except Exception:
                pass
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
            try:
                if str(res.get("verdict", "")).startswith("размер не определён"):
                    fl = (dev.get("ll") or {}).get("flash") or {}
                    gb = expected_gb_from_flash_id((fl.get("fid_hex") or "").replace(" ", ""))
                    if gb:
                        res["verdict"] += (" (по Flash ID ожидается ≈ {:g} GB — размер не "
                                           "сообщён системой, вердикт ориентирный)".format(gb))
            except Exception:
                pass
            if dev.get("ll") is None:
                dev["ll"] = {}
            dev["ll"]["quick"] = res
            self.save_snapshot(dev, "проверка здоровья")

            def done():
                self.journal_write(f"Проверка здоровья: {res.get('health_pct', '—')}% живых, "
                                   f"{res.get('speed', '—')} МБ/с — вердикт в отчёте")
                try:
                    hist = self.db.setdefault("device_history", {})
                    lst = hist.setdefault(self._dev_key(dev), [])
                    lst.append([time.strftime("%Y-%m-%d %H:%M"),
                                float(res.get("health_pct") or 0),
                                res.get("recommendation", "")])
                    self.save_db(self.db)
                except Exception:
                    pass
                self.reset_progress()
                self.on_select()
            self.root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    # ---------- Тест скорости записи ----------


    def fake_check_device(self):
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
            # Готовим диск: снимаем read-only и отмонтируем тома — иначе Windows
            # отклоняет прямой WRITE (SCSI pass-through) с кодом 5 (отказ доступа)
            try:
                _idx = disk.get("index")
                if _idx is not None:
                    _diskpart_script(
                        "select disk {}\nattributes disk clear readonly\n".format(int(_idx)))
                    self.journal_write("Проверка на поделку: read-only снят, тома отмонтируются")
                    FSCTL_DISMOUNT_VOLUME = 0x00090020
                    for _lt in (volume_letters_for_disk(int(_idx)) or []):
                        _vh = ctypes.windll.kernel32.CreateFileW(
                            "\\\\.\\%s:" % _lt, 0xC0000000, 0, None, 3, 0, None)
                        if _vh not in (0, -1, 0xFFFFFFFF):
                            try:
                                ctypes.windll.kernel32.DeviceIoControl(
                                    _vh, FSCTL_DISMOUNT_VOLUME, None, 0, None, 0, None, None)
                            except Exception:
                                pass
                            ctypes.windll.kernel32.CloseHandle(_vh)
            except Exception:
                self.journal_write("Проверка на поделку: подготовка диска не удалась — "
                                   "закройте проводник с флешкой и повторите")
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
            try:
                self.journal_write("Восстановление: сначала проверяю GPT-заголовок…")
                try_gpt_restore(disk.get("index"), self.journal_write)
            except Exception:
                pass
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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

    def _learned_cmds(self, vid):
        """Имена вендорных команд, запомненные самообучением для этого VID."""
        out = []
        try:
            _v = (vid or "").upper()
            for _k, rec in (self.db.get("learned") or {}).items():
                if not isinstance(rec, dict):
                    continue
                _vp = (rec.get("vidpid") or "").upper()
                if _vp.split(":")[0] == _v and rec.get("cmd_name"):
                    out.append(rec["cmd_name"])
        except Exception:
            pass
        return out

    def auto_learn(self, dev, source="авто"):
        """Самообучение с валидацией: найденный Flash ID сверяется с реальным
        объёмом устройства и только потом записывается в базу «learned».
        Мусорные/служебные ответы контроллера в базу не попадают."""
        ll = dev.get("ll") or {}
        flash = ll.get("flash")
        if not flash or not flash.get("fid_hex"):
            return
        vid, pid = dev.get("vid", ""), dev.get("pid", "")
        if not vid or not pid:
            return
        key = f"{vid}:{pid}"
        serial = dev.get("serial", "")
        store_key = serial if serial not in ("Нет", "Системный ID", "") else key
        learned = self.db.setdefault("learned", {})
        rec = learned.get(store_key) or {}
        if rec.get("flash_id") and not rec.get("auto"):
            dev["learned"] = rec
            return  # ручная запись («Запомнить устройство»/патч) — главнее, не трогаем
        fid = (flash.get("fid_hex") or "").replace(" ", "").upper()
        # --- валидация кандидата ---
        cap_gb = _parse_capacity_gb(flash.get("density") or "")
        real = ll.get("real_gb")
        ok, why = True, ""
        if cap_gb is not None and cap_gb < 1:
            ok, why = False, (f"объём по ID {cap_gb:g} GB — меньше 1 GB: "
                              "в ответе служебный мусор, а не Flash ID")
        elif cap_gb is not None and real:
            ratio = cap_gb / float(real)
            if ratio > 1.7 or ratio < 0.55:
                ok, why = False, (f"объём по ID {cap_gb:g} GB не сходится "
                                  f"с реальным {real:g} GB")
        elif cap_gb is None:
            ok, why = False, "объём по ID не распознан"
        elif not real:
            ok, why = False, ("реальный объём устройства неизвестен — автообучение "
                              "не делается; используйте MP-утилиту и «Запомнить "
                              "устройство» для ручной записи")
        if not ok:
            self.journal_write(f"Самообучение ({source}): Flash ID {fid} ОТКЛОНЁН — "
                               f"{why}; база не испорчена (можно запомнить вручную)")
            return
        cmd_name = ""
        m = re.search(r"«(.+?)»", ll.get("probe") or "")
        if m:
            cmd_name = m.group(1)
        new_rec = {
            "vidpid": key,
            "controller_vendor": rec.get("controller_vendor") or "",
            "controller_part": rec.get("controller_part") or ll.get("chip") or "",
            "fw": rec.get("fw") or "",
            "flash_id": fid,
            "flash_line": flash.get("fl_line", ""),
            "cmd_name": cmd_name,
            "auto": True,
        }
        learned.pop(key, None)
        learned[store_key] = new_rec
        self.save_db(self.db)
        dev["learned"] = new_rec
        cap_note = (f", объём сходится: {cap_gb:g} GB против {real:g} GB"
                    if cap_gb is not None and real else "")
        self.journal_write(f"Самообучение ({source}): Flash ID {fid} "
                           f"запомнен для «{store_key}»{cap_note} — "
                           "в следующий раз подставится сразу")

    def auto_load_patches(self):
        """Автозагрузка всех flash_patch_*.json из папки программы при старте:
        сохранённые патчи (включая IS917) работают без кнопки «Загрузить обновление»."""
        # --- самоочистка: мусорные автозаписи от старых версий удаляются ---
        try:
            learned = self.db.get("learned") or {}
            removed = []
            for k, rec in list(learned.items()):
                if not isinstance(rec, dict) or not rec.get("auto"):
                    continue
                fid = (rec.get("flash_id") or "").upper()
                fl = rec.get("flash_line") or ""
                cap = _parse_capacity_gb(fl)
                garbage = (fid[:8] in ("010000AB", "01000200")
                           or "блоков/кристалл 1)" in fl
                           or (cap is not None and cap < 1))
                if garbage:
                    del learned[k]
                    removed.append(k)
            if removed:
                self.save_db(self.db)
                self.journal_write(
                    "Самоочистка базы: удалены мусорные автозаписи от старых "
                    "версий: " + ", ".join(removed))
        except Exception:
            pass
        try:
            import glob
            files = sorted(glob.glob(os.path.join(get_app_dir(), "flash_patch_*.json")))
        except Exception:
            return
        for path in files:
            try:
                report = apply_patch_file(self, path, apply_code=False)
            except Exception as e:
                self.journal_write(f"Автопатч {os.path.basename(path)}: ошибка {e}")
                continue
            merged = next((r for r in report if r.startswith("базы:")), "")
            self.journal_write(f"Автопатч {os.path.basename(path)}: {merged or 'изменений нет'}")

    def learn_device(self):
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
            "Flash ID code: 2C846454 - Micron MT29F128G08CBECB - 1CE/Single Channel "
            "[MLC] -> Total Capacity = 16GB\n\n"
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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

    def show_instruction(self):
        """Встроенная инструкция: всегда под рукой, офлайн."""
        win = tk.Toplevel(self.root)
        win.title("Инструкция — Modern ChipGenius v8.62")
        win.geometry("760x640")
        frame = ttk.Frame(win, padding=(8, 6))
        frame.pack(fill=tk.BOTH, expand=True)
        txt = scrolledtext.ScrolledText(frame, wrap=tk.WORD,
                                        bg="#101010", fg="#7dff7d",
                                        insertbackground="#7dff7d")
        try:
            txt.configure(font=("Consolas", 10))
        except Exception:
            pass
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert("1.0", INSTRUCTION_TEXT)
        txt.configure(state=tk.DISABLED)
        btns = ttk.Frame(win, padding=(8, 4))
        btns.pack(fill=tk.X)
        ttk.Button(btns, text="Открыть PDF", command=self.open_instruction_pdf
                   ).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="Закрыть", command=win.destroy
                   ).pack(side=tk.RIGHT, padx=4)

    def open_instruction_pdf(self):
        """Открывает PDF-инструкцию, если она рядом с программой или в Загрузках."""
        import glob
        candidates = []
        for name in INSTRUCTION_SEARCH_NAMES:
            candidates.append(os.path.join(get_app_dir(), name))
        try:
            downloads = os.path.join(os.path.expanduser("~"), "Downloads")
            for name in INSTRUCTION_SEARCH_NAMES:
                candidates.append(os.path.join(downloads, name))
            candidates.extend(glob.glob(os.path.join(
                get_app_dir(), "Modern_ChipGenius*инструкция*.pdf")))
            candidates.extend(glob.glob(os.path.join(
                downloads, "Modern_ChipGenius*инструкция*.pdf")))
            docs = os.path.join(os.path.expanduser("~"), "Documents")
            desk = os.path.join(os.path.expanduser("~"), "Desktop")
            for base in (docs, desk, os.getcwd()):
                candidates.extend(glob.glob(os.path.join(
                    base, "Modern_ChipGenius*инструкция*.pdf")))
            # подпапки «Загрузок» (например, распакованный архив сборки)
            try:
                for sub in os.listdir(downloads):
                    subpath = os.path.join(downloads, sub)
                    if os.path.isdir(subpath):
                        candidates.extend(glob.glob(os.path.join(
                            subpath, "Modern_ChipGenius*инструкция*.pdf")))
            except Exception:
                pass
        except Exception:
            pass
        for path in candidates:
            if os.path.isfile(path):
                try:
                    os.startfile(path)
                    self.journal_write(f"Инструкция PDF открыта: {path}")
                    return
                except Exception:
                    pass
        messagebox.showinfo(
            "Инструкция PDF",
            "PDF-файл инструкции не найден.\n\n"
            "Положите файл «Modern_ChipGenius_v862_инструкция.pdf» рядом "
            "с программой (или в папку «Загрузки») и повторите.\n\n"
            "Полная инструкция всегда доступна кнопкой «Инструкция» — "
            "она встроена в программу и не требует файла.")

    def show_marking_guide(self):
        dev, _idx = self._sel_dev()
        family = "Неизвестно"
        if dev:
            try:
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
                                    m=f"Flash ID: {ci + 1}/{total}" +
                                      (f" (приоритет: {pref})" if pref else ""):
                                    self.set_progress(p, m, journal=False)
                                    if hasattr(self, "set_progress") else None)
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
                        self.auto_learn(dev, "Flash ID")
                    except Exception:
                        pass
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
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
            try:
                self.auto_learn(dev, "Полный опрос")
            except Exception:
                pass

            def done():
                self.journal_write("Полный опрос завершён — отчёт обновлён.")
                self.reset_progress()
                self.on_select()
            self.root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    # ---------- Низкоуровневое форматирование ----------

    def ll_format_device(self):
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Нет выбора",
                                "Выберите устройство в дереве портов или закрепите "
                                "его в селекторе «ЦЕЛЕВОЕ УСТРОЙСТВО» сверху.")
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
            style.theme_use("clam")
        except Exception:
            pass
        # Тёмная терминальная тема (как в образце «USB Frankenstein»)
        BG = "#101410"; BG_DARK = "#0a0e0a"; BG_PANEL = "#151a15"
        FG = "#c8f0c8"; FG_GREEN = "#7dff7d"; FG_DIM = "#9fe89f"
        self.root.configure(bg=BG)
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=FG)
        style.configure("Hdr.TLabel", font=("Consolas", 12, "bold"),
                        foreground=FG_GREEN, background=BG)
        style.configure("Status.TLabel", padding=(8, 4), anchor="w",
                        background=BG, foreground=FG)
        style.configure("Treeview", background=BG_DARK, fieldbackground=BG_DARK,
                        foreground="#bde8bd")
        style.configure("Treeview.Heading", background="#1c2418",
                        foreground=FG_GREEN)
        style.map("Treeview", background=[("selected", "#2f5d2f")])
        style.configure("TCombobox", fieldbackground=BG_DARK,
                        background="#1c2418", foreground="#bde8bd")
        style.configure("TNotebook", background=BG)
        style.configure("Horizontal.TProgressbar", background="#2f5d2f",
                        troughcolor=BG_DARK)

        hdr = ttk.Frame(self.root, padding=(10, 8, 10, 2))
        hdr.pack(fill=tk.X)
        ttk.Label(hdr, text="Modern ChipGenius", style="Hdr.TLabel").pack(side=tk.LEFT)
        self.lbl_status = ttk.Label(hdr, text="База: …")
        self.lbl_status.pack(side=tk.RIGHT)
        self.lbl_ai = tk.Label(hdr, text="ИИ: 0 набл. / 0 устр.", bg="#101410",
                               fg="#ffd77a", font=("Consolas", 9))
        self.lbl_ai.pack(side=tk.RIGHT, padx=12)

        # Целевое устройство: работаем только с одной закреплённой флешкой
        self.pin_key = None
        self._combo_keys = [None]
        selrow = tk.Frame(self.root, bg=BG_PANEL, relief="ridge", borderwidth=1)
        selrow.pack(fill=tk.X, padx=10, pady=(6, 2))
        tk.Label(selrow, text=" ЦЕЛЕВОЕ УСТРОЙСТВО: ", bg=BG_PANEL,
                 fg=FG_GREEN, font=("Consolas", 9, "bold")).pack(side=tk.LEFT)
        self.pin_combo = ttk.Combobox(selrow, state="readonly", width=68)
        self.pin_combo.pack(side=tk.LEFT, padx=6, pady=3)
        self.pin_combo.bind("<<ComboboxSelected>>", self.on_pin_select)
        tk.Button(selrow, text="Загрузить обновление", font=("Segoe UI", 9),
                  bg="#202020", fg="#ffd77a", activebackground="#202020",
                  command=self.load_patch).pack(side=tk.RIGHT, padx=3, pady=2)
        tk.Button(selrow, text="Обновить базу", font=("Segoe UI", 9),
                  bg="#202020", fg=FG_GREEN, activebackground="#202020",
                  command=lambda: self.update_db_online(silent=False)
                  ).pack(side=tk.RIGHT, padx=3, pady=2)

        self.sections = {
            "Сканирование и отчёты": [
                ("Сканировать", self.scan),
                ("Копировать отчёт", self.copy_text),
                ("Сохранить JSON", self.save_json),
                ("Проверка здоровья", self.quick_check_device),
                ("Стоп всех процессов", self.stop_everything),
                ("ИИ-советник", self.ai_advisor),
                ("Сравнить", self.compare_devices),
                ("Экспорт CSV", self.export_csv),
                ("Экспорт HTML", self.export_html),
                ("Сменить тему", self.toggle_theme),
            ],
            "Диагностика носителя": [
                ("Тест поверхности", self.surface_test_device),
                ("Проверка на поделку", self.fake_check_device),
                ("Извлечь накопитель", self.eject_device_handler),
                ("Проверить и подключить", self.reconnect_volume_device),
                ("Спасение файлов", self.carve_device),
                ("Полный опрос", self.full_probe_device),
                ("Flash ID", self.flash_id_device),
                ("График деградации", self.plot_degradation),
            ],
            "Опасная зона — данные будут уничтожены": [
                ("Тест записи", self.write_test_device),
                ("Низкоуровн. формат", self.ll_format_device),
                ("Восстановить том", self.recover_volume_device),
                ("Реанимация", self.rescue_device),
                ("Починить загрузочник", self.fix_boot_device),
                ("Вернуть из бэкапа", self.restore_boot_device),
                ("Макс. восстановление", self.max_recovery_device),
            ],
            "Экстренные меры": [
                ("Диагноз Boot-режима", self.boot_diagnosis_device),
                ("Экстренное восстановление", self.emergency_restore_device),
                ("Проверка живости", self.alive_probe_device),
            ],
            "Обучение и база": [
                ("Захват команд", self.capture_commands),
                ("Запомнить устройство", self.learn_device),
                ("Забыть устройство", self.forget_device),
                ("История устройства", self.show_history),
                ("Маркировка чипов", self.show_marking_guide),
                ("База знаний (SQL)", self.kb_stats),
                ("Спросить ИИ онлайн", self.ask_ai_online),
                ("Обновить базу", lambda: self.update_db_online(silent=False)),
                ("Загрузить обновление", self.load_patch),
                ("Заметка", self.edit_note),
            ],
            "Прошивки": [
                ("Открыть прошивку", self.open_firmware),
                ("Диагн. отчёт", self.export_diag),
                ("Выгрузить досье", self.export_handoff),
            ],
            "Справка": [
                ("Инструкция", self.show_instruction),
                ("Открыть PDF", self.open_instruction_pdf),
            ],
        }
        btnarea = ttk.Frame(self.root, padding=(10, 2))
        btnarea.pack(fill=tk.X)
        self.sec_tree = ttk.Treeview(btnarea, show="tree", height=6,
                                     selectmode="browse")
        self.sec_tree.column("#0", width=280)
        for _name in self.sections:
            self.sec_tree.insert("", tk.END, iid=_name, text=_name,
                                 tags=("danger",) if "Опасная" in _name else ())
        self.sec_tree.tag_configure("danger", foreground="#a00000")
        self.sec_tree.pack(side=tk.LEFT, fill=tk.Y)
        self.btn_frame = ttk.Frame(btnarea)
        self.btn_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.sec_tree.bind("<<TreeviewSelect>>", self.on_section_select)
        self.sec_tree.selection_set("Сканирование и отчёты")
        self.on_section_select()


        pframe = ttk.Frame(self.root, padding=(10, 2))
        pframe.pack(fill=tk.X)
        self.progress_lbl = ttk.Label(pframe, text="")
        self.progress_lbl.pack(fill=tk.X)
        self.progress = ttk.Progressbar(pframe, orient="horizontal", mode="determinate")
        self.progress.pack(fill=tk.X)

        lbl_w = ttk.Label(self.root, text="Журнал наблюдателя USB (подключения/отвалы, прогресс операций):",
                          padding=(10, 4, 0, 0))
        lbl_w.pack(fill=tk.X)
        self.journal = scrolledtext.ScrolledText(
            self.root, height=6, font=("Consolas", 9),
            bg="#0a0f0a", fg="#9fe89f", insertbackground="#9fe89f",
            relief="groove")
        self.journal.pack(fill=tk.X, padx=10, pady=(0, 4))

        pw = ttk.Panedwindow(self.root, orient=tk.VERTICAL)
        pw.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 2))

        cols = ("name", "vid", "pid", "chip", "family", "drive", "serial")
        self.tree = ttk.Treeview(pw, columns=cols, show="tree headings", height=7)
        self.tree.heading("name", text="Устройство")
        self.tree.heading("vid", text="VID")
        self.tree.heading("pid", text="PID")
        self.tree.heading("chip", text="Контроллер")
        self.tree.heading("family", text="Семья")
        self.tree.heading("drive", text="Диск")
        self.tree.heading("serial", text="Серийный номер")
        self.tree.column("#0", width=300, anchor="w", stretch=False)
        self.tree.column("name", width=260, anchor="w", stretch=True)
        self.tree.column("vid", width=60, anchor=tk.CENTER)
        self.tree.column("pid", width=60, anchor=tk.CENTER)
        self.tree.column("chip", width=240, anchor="w", stretch=True)
        self.tree.column("family", width=150, anchor="w")
        self.tree.column("drive", width=170, anchor="w", stretch=True)
        self.tree.column("serial", width=170, anchor="w", stretch=True)
        self.tree.pack(fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.tag_configure("boot", background="#3a0f0f", foreground="#ff6b6b")
        self.tree.tag_configure("ok", background="")

        self.txt = scrolledtext.ScrolledText(pw, font=("Consolas", 10),
                                             bg="#1e1e1e", fg="#d8f3d8",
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
                    "chip_hint": hint if hint != "Не найдено в базе" else "",
                }
                self.devices.append(item_data)
                self.rebuild_port_tree()
            self.set_statusbar(f"Готово. Устройств: {len(self.devices)}, "
                               f"флеш-дисков: {len(disks)} — дообследование в фоне")
            if self.devices:
                self.tree.selection_set("dev::0")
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
            try:
                self.update_device_selector()
            except Exception:
                pass

    def _deep_probe(self, gen):
        """Фоновое дообследование: контроллер, Flash ID, хаб, том —
        интерфейс при этом отзывчив, результаты появляются по мере готовности."""
        devs = list(self.devices)
        pairs = None
        key = getattr(self, "pin_key", None)
        if key:
            for _i, _d in enumerate(devs):
                if self._dev_key(_d) == key:
                    pairs = [(_i, _d)]
                    self.journal_write("Селектор: глубокий опрос только закреплённого устройства")
                    break
        if pairs is None:
            _fp = tuple(self._dev_key(d) for d in devs)
            _probed = bool(devs) and all((d.get("ll") or d.get("usb_info")) for d in devs)
            if getattr(self, "_last_probe_fp", None) == _fp and _probed:
                self.journal_write("Селектор: список устройств не изменился — повторный "
                                   "полный опрос пропущен")
                return
            self._last_probe_fp = _fp
            pairs = list(enumerate(devs))
        for i, dev in pairs:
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
                                               claimed_gb=disk.get("gb"),
                                               prefer_cmds=self._learned_cmds(vid))
                except Exception as e:
                    dev["ll"] = {"error": f"низкоуровневый опрос не прошёл: {e}"}
                try:
                    self.auto_learn(dev, "фоновый опрос")
                except Exception:
                    pass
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
            self.tree.item("dev::" + str(idx), values=(
                dev["name"], dev["vid"], dev["pid"],
                final_chip if final_chip != "Не найдено в базе" else "—",
                dev.get("family") or "—",
                dev["disk"]["model"] if dev.get("disk") else "—",
                dev["serial"]))
        except Exception:
            pass
        ui = dev.get("usb_info") or {}
        _p, _s = ui.get("port"), ui.get("speed")
        _sk = ui.get("socket")
        port_lbl = f"порт {_p}" if _p else "—"
        if _sk:
            port_lbl += f" · {_sk}"
        if _s:
            port_lbl += f" · {_s}"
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
        try:
            self.ai.observe(dev)
        except Exception:
            pass
        try:
            ai_line = self.ai.advise(dev)
        except Exception:
            ai_line = ""
        if ai_line:
            parts.append(f"  ИИ-советник       : {ai_line}")

        try:
            iid = "dev::" + str(idx)
            if self.tree.exists(iid):
                bus, cat = classify_usb_device(dev)
                root_iid = "port::" + bus
                if self.tree.parent(iid) != root_iid:
                    # Скорость пришла позже — переносим устройство в свою шину
                    if not self.tree.exists(root_iid):
                        self.tree.insert("", tk.END, iid=root_iid,
                                         text=f"{bus} — устройств: 0", open=True,
                                         values=("", "", "", "", "", "", ""))
                    self.tree.move(iid, root_iid, tk.END)
                    self._update_port_counts()
                self.tree.item(iid, text=f"{cat}: {dev.get('name', '')}", values=(
                    dev.get("name", ""), dev.get("vid", ""), dev.get("pid", ""),
                    dev.get("chip") or dev.get("chip_hint") or "—",
                    dev.get("family") or "—",
                    (dev.get("disk") or {}).get("model") or "—",
                    dev.get("serial", "")))
        except Exception:
            pass

        self.journal_write("\n".join(parts))
        sel = self.tree.selection()
        if sel and sel[0] == "dev::" + str(idx):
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

        # v8.59: конфликт базы по Flash ID
        try:
            known = CHIP_INFO_DB.get("{}:{}".format(d.get("vid"), d.get("pid"))) or {}
            kf = (known.get("flash_id") or "").replace(" ", "").upper()
            fid = ((ll.get("flash") or {}).get("fid_hex") or "").replace(" ", "").upper()
            if kf and fid and not fid.startswith(kf[:8]):
                lines.append("⚠ Конфликт базы: для {}:{} записан Flash ID {}, фактически {} — доверяйте фактическому".format(
                    d.get("vid"), d.get("pid"), kf, fid))
        except Exception:
            pass
        bd = d.get("bus_desc")
        if bd:
            lines.append(f"Имя от контроллера : {bd}")
        ui = d.get("usb_info") or {}
        cur = ui.get("max_current")
        speed = ui.get("speed")
        sock = ui.get("socket")
        if ui.get("port"):
            port_txt = f"порт {ui['port']}"
            if sock:
                port_txt += f" · {sock}"
            if speed:
                port_txt += f" · {speed}"
        else:
            port_txt = speed or "— (хаб не найден)"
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
            if bcd and (bcd >> 8) >= 3 and "High-Speed" in str(speed):
                lines.append("Совместимость     : устройство умеет USB 3.x, но связь на High-Speed — "
                             "SuperSpeed-линии гнезда не поднялись (кабель/переходник) или гнездо 2.0")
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
        note = (self.db.get("device_notes") or {}).get(self._dev_key(d), "")
        if note:
            lines.append("Заметка            : " + note)
        sm = (getattr(self, "_smart_cache", {}) or {}).get(self._dev_key(d))
        if sm:
            lines.append("SMART              : " + "; ".join(
                "{}={}".format(a["name"], a["raw"]) for a in sm[:4]))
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
            if learned.get("auto"):
                lines.append("Источник ID       : самообучение (запомнено автоматически)")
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
            lines.append("  Контроллер отвечает, но вендорных команд Flash ID пока не знает.")
            lines.append("  Пути: 1) «Полный опрос» — переберёт все семейства команд, найденный ID")
            lines.append("  запомнится автоматически и в следующий раз подставится сразу;")
            lines.append("  2) MP-утилита производителя, затем «Запомнить устройство» — ID станет постоянным.")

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

        try:
            ai_pred = self.ai.advise(d)
        except Exception:
            ai_pred = ""
        if ai_pred:
            lines.append("-" * 76)
            lines.append("ИИ-СОВЕТНИК (самообучение на ваших сканах):")
            for _al in ai_pred.split("; "):
                lines.append(f"  {_al}")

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
            raw = sel[0]
            if raw.startswith("dev::"):
                raw = raw[5:]
            idx = int(raw)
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

    # ---------- ИИ и база знаний ----------

    def ai_advisor(self):
        msg = self.ai.stats_text()
        if messagebox.askyesno("ИИ-советник", msg + "\n\nСбросить знания ИИ?"):
            self.ai.data = {"version": 1, "seen": 0, "devices": {}}
            self.ai.save(force=True)
            self.journal_write("ИИ-советник: знания сброшены")

    def kb_stats(self):
        try:
            n_vp, n_fid, n_lr, rows = KB.stats()
        except Exception as e:
            messagebox.showerror("База знаний", f"Ошибка базы: {e}")
            return
        out = ["База знаний: " + KB_FILENAME,
               f"Словарь VID:PID: {n_vp} записей",
               f"Чипы NAND по Flash ID: {n_fid} записей",
               f"Выученные накопители: {n_lr} записей", ""]
        if rows:
            out.append("Последние записи (самые свежие):")
            for r in rows:
                out.append(f"  {r[0]}:{r[1]}  контроллер: {r[2] or '—'}  "
                           f"flash: {r[3] or '—'}")
        messagebox.showinfo("База знаний (SQL)", "\n".join(out))

    def ask_ai_online(self):
        q = simpledialog.askstring(
            "Спросить ИИ онлайн",
            "Вопрос по ремонту флешки / контроллеру / прошивке:",
            parent=self.root)
        if not q:
            return
        self.journal_write("ИИ онлайн: отправляю вопрос…")
        self.journal_write("ИИ онлайн:\n" + ask_cloud_ai(q))

    def on_section_select(self, _event=None):
        sel = self.sec_tree.selection()
        if not sel:
            return
        name = sel[0]
        for w in self.btn_frame.winfo_children():
            w.destroy()
        self.btn_map.clear()
        btns = self.sections.get(name, [])
        for k in range(0, len(btns), 6):
            row_frame = tk.Frame(self.btn_frame)
            row_frame.pack(side=tk.TOP, anchor="w", fill=tk.X)
            for text, cmd in btns[k:k + 6]:
                self._mkbtn(row_frame, text, cmd)
        self.lbl_status.config(
            text=self.lbl_status.cget("text").split("  |")[0])


    # ---------- Дерево портов и закрепление устройства ----------

    @staticmethod
    def _dev_key(dev):
        return (f"{(dev.get('vid') or '').upper()}:{(dev.get('pid') or '').upper()}"
                f"|{(dev.get('serial') or '')[:24]}")

    def _sel_dev(self):
        """Целевое устройство: закреплённое в селекторе или выбранное в дереве."""
        key = getattr(self, "pin_key", None)
        if key:
            for d in self.devices:
                if self._dev_key(d) == key:
                    return d, self.devices.index(d)
        sel = self.tree.selection()
        if not sel:
            return None, None
        try:
            raw = sel[0]
            if raw.startswith("dev::"):
                raw = raw[5:]
            idx = int(raw)
            return self.devices[idx], idx
        except (ValueError, IndexError):
            return None, None

    def update_device_selector(self):
        vals = ["— все устройства (выбор в дереве) —"]
        keys = [None]
        for i, d in enumerate(self.devices):
            disk = (d.get("disk") or {}).get("model", "")
            vals.append(f"{i + 1}. {d['name']} — {d['vid']}:{d['pid']} "
                        f"[{d.get('serial', '')[:20]}] {disk}")
            keys.append(self._dev_key(d))
        self.pin_combo["values"] = vals
        self._combo_keys = keys
        cur = self.pin_key
        if cur and cur in keys:
            self.pin_combo.current(keys.index(cur))
        else:
            self.pin_key = None
            self.pin_combo.current(0)
        try:
            ai = getattr(self, "ai", None)
            if ai is not None:
                self.lbl_ai.config(text=f"ИИ: {ai.data.get('seen', 0)} набл. / "
                                        f"{len(ai.data.get('devices', {}))} устр.")
        except Exception:
            pass

    def on_pin_select(self, _event=None):
        try:
            self.pin_key = self._combo_keys[self.pin_combo.current()]
        except Exception:
            self.pin_key = None
        if self.pin_key:
            self.journal_write("Селектор: закреплено устройство «" +
                               self.pin_combo.get() + "»")
        else:
            self.journal_write("Селектор: режим «все устройства»")

    def rebuild_port_tree(self):
        """Дерево USB-портов: шины USB 3.x / 2.0 / 1.1, внутри — устройства
        по типу (флешка, SSD, жёсткий диск, мышь, принтер и т.д.).
        Клик по порту раскрывает его, клик по устройству — выбирает его."""
        self.tree.delete(*self.tree.get_children())
        groups = {}
        for d in self.devices:
            bus, cat = classify_usb_device(d)
            groups.setdefault(bus, []).append((d, cat))
        order = ["USB 3.0 гнездо", "USB 3.x (шина)", "USB 3.x",
                 "USB 2.0 гнездо", "USB 2.0 (шина)", "USB 2.0",
                 "USB 1.1 гнездо", "USB 1.1 (шина)", "USB 1.1", "Прочие"]
        buses = [b for b in order if b in groups] + \
                [b for b in groups if b not in order]
        for bus in buses:
            self.tree.insert("", tk.END, iid="port::" + bus,
                             text=f"{bus} — устройств: {len(groups[bus])}",
                             open=True, values=("", "", "", "", "", "", ""))
            for d, cat in groups[bus]:
                idx = str(self.devices.index(d))
                tags = ("boot",) if d.get("vid") in ("0000", "FFFF") else ("ok",)
                chip = (d.get("chip") or d.get("chip_hint") or "—")
                disk = (d.get("disk") or {}).get("model") or "—"
                self.tree.insert(
                    "port::" + bus, tk.END, iid="dev::" + idx, tags=tags,
                    text=f"{cat}: {d.get('name', '')}",
                    values=(d.get("name", ""), d.get("vid", ""),
                            d.get("pid", ""), chip,
                            d.get("family") or "—", disk,
                            d.get("serial", "")))

    def _update_port_counts(self):
        """Актуальные счётчики устройств в корнях дерева портов."""
        for root_iid in self.tree.get_children(""):
            try:
                n = len(self.tree.get_children(root_iid))
                bus = root_iid.replace("port::", "", 1)
                self.tree.item(root_iid, text=f"{bus} — устройств: {n}")
            except Exception:
                pass


    # ---------- v8.59: тема, сравнение, экспорт, заметка, график, конвейер ----------

    def load_theme(self):
        self.theme_name = "dark"
        try:
            with open(THEME_FILE, encoding="utf-8") as f:
                self.theme_name = (json.load(f) or {}).get("theme", "dark") or "dark"
        except Exception:
            pass
        THEME.clear()
        THEME.update(THEMES.get(self.theme_name, THEMES["dark"]))

    def apply_theme(self):
        t = THEME
        try:
            self.root.configure(bg=t["bg"])
        except Exception:
            pass
        try:
            for b in getattr(self, "btn_map", {}).values():
                dest = b.cget("text") in self.DESTRUCTIVE_BTNS
                bg, fg = (t["danger_bg"], t["danger_fg"]) if dest else (t["btn_bg"], t["btn_fg"])
                b.config(bg=bg, fg=fg, activebackground=bg)
        except Exception:
            pass
        try:
            for w in ("txt", "journal"):
                wgt = getattr(self, w, None)
                if wgt is not None:
                    wgt.config(bg=t["txt_bg"], fg=t["txt_fg"], insertbackground=t["txt_fg"])
        except Exception:
            pass

    def toggle_theme(self):
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        THEME.clear()
        THEME.update(THEMES[self.theme_name])
        self.apply_theme()
        try:
            with open(THEME_FILE, "w", encoding="utf-8") as f:
                json.dump({"theme": self.theme_name}, f)
        except Exception:
            pass
        self.journal_write("Тема переключена: " + self.theme_name)

    def _rows_for_export(self):
        rows = []
        notes = self.db.get("device_notes") or {}
        for d in self.devices:
            ll = d.get("ll") or {}
            fl = ll.get("flash") or {}
            q = ll.get("quick") or {}
            rows.append({
                "name": d.get("name", ""), "vid": d.get("vid", ""),
                "pid": d.get("pid", ""),
                "chip": d.get("chip") or d.get("chip_hint") or "",
                "family": d.get("family") or "",
                "disk": (d.get("disk") or {}).get("model") or "",
                "serial": d.get("serial", ""),
                "flash_id": fl.get("fid_hex") or (d.get("learned") or {}).get("flash_id") or "",
                "health_pct": str(q.get("health_pct", "")),
                "verdict": q.get("recommendation") or q.get("verdict") or "",
                "note": notes.get(self._dev_key(d), ""),
            })
        return rows

    def export_csv(self):
        rows = self._rows_for_export()
        if not rows:
            messagebox.showinfo("Экспорт CSV", "Список устройств пуст — сначала «Сканировать».")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV", "*.csv")],
            initialfile="chipgenius_devices.csv", parent=self.root)
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=";")
                w.writeheader()
                w.writerows(rows)
            self.journal_write("Экспорт CSV: {} ({} устройств)".format(path, len(rows)))
        except Exception as e:
            messagebox.showerror("Экспорт CSV", "Не удалось сохранить: {}".format(e))

    def export_html(self):
        rows = self._rows_for_export()
        if not rows:
            messagebox.showinfo("Экспорт HTML", "Список устройств пуст — сначала «Сканировать».")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".html", filetypes=[("HTML", "*.html")],
            initialfile="chipgenius_report.html", parent=self.root)
        if not path:
            return
        try:
            cols = list(rows[0].keys())
            parts = [
                "<html><head><meta charset='utf-8'>",
                "<title>Modern ChipGenius — отчёт</title>",
                "<style>body{font-family:'Segoe UI',Arial;background:#111;color:#dfe8df;padding:20px}",
                "table{border-collapse:collapse;width:100%}",
                "th,td{border:1px solid #446;padding:6px 10px;font-size:13px;text-align:left}",
                "th{background:#1c2418;color:#bde8bd}tr:nth-child(even){background:#141a14}",
                "</style></head><body>",
                "<h2>Modern ChipGenius v{} — {}</h2>".format(
                    APP_VERSION, datetime.datetime.now().strftime("%Y-%m-%d %H:%M")),
                "<table><tr>"]
            parts += ["<th>{}</th>".format(html.escape(c)) for c in cols]
            parts.append("</tr>")
            for r in rows:
                parts.append("<tr>" + "".join(
                    "<td>{}</td>".format(html.escape(str(r[c]))) for c in cols) + "</tr>")
            parts.append("</table></body></html>")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(parts))
            self.journal_write("Экспорт HTML: " + path)
            webbrowser.open("file:///" + path.replace("\\", "/").lstrip("/"))
        except Exception as e:
            messagebox.showerror("Экспорт HTML", "Не удалось сохранить: {}".format(e))

    def compare_devices(self):
        if len(self.devices) < 2:
            messagebox.showinfo(
                "Сравнение",
                "Нужно минимум два устройства — подключите и нажмите «Сканировать».")
            return
        a, b = self.devices[0], self.devices[1]
        fields = [
            ("Модель", lambda d: d.get("name", "")),
            ("VID:PID", lambda d: "{}:{}".format(d.get("vid"), d.get("pid"))),
            ("Контроллер", lambda d: d.get("chip") or d.get("chip_hint") or "—"),
            ("Семья", lambda d: d.get("family") or "—"),
            ("Диск", lambda d: (d.get("disk") or {}).get("model") or "—"),
            ("Объём", lambda d: disk_gb_label(d.get("disk"))),
            ("Serial", lambda d: d.get("serial", "")),
            ("Flash ID", lambda d: ((d.get("ll") or {}).get("flash") or {}).get("fid_hex")
                                   or (d.get("learned") or {}).get("flash_id") or "—"),
            ("Здоровье", lambda d: "{}%".format(
                ((d.get("ll") or {}).get("quick") or {}).get("health_pct", "—"))),
        ]
        lines = ["{:<12} | {:<32} | {}".format("Параметр", "Устройство 1", "Устройство 2"),
                 "-" * 92]
        for label, fn in fields:
            va, vb = fn(a), fn(b)
            mark = "   <-- различие" if va != vb else ""
            lines.append("{:<12} | {:<32} | {}{}".format(label, va, vb, mark))
        self.txt.delete(1.0, tk.END)
        self.live_feed_count = 0
        self.txt.insert(tk.END, "\n".join(lines) + "\n")
        self.journal_write("Сравнение: первые два устройства из списка")

    def edit_note(self):
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Заметка", "Сначала выберите устройство в дереве портов.")
            return
        key = self._dev_key(dev)
        notes = self.db.setdefault("device_notes", {})
        cur = notes.get(key, "")
        note = simpledialog.askstring("Заметка об устройстве",
                                      "Заметка для {}:".format(dev.get("name", "")),
                                      initialvalue=cur, parent=self.root)
        if note is None:
            return
        if note.strip():
            notes[key] = note.strip()
            self.journal_write("Заметка сохранена")
        else:
            notes.pop(key, None)
            self.journal_write("Заметка удалена")
        self.save_db(self.db)
        self.on_select()

    def plot_degradation(self):
        dev, _idx = self._sel_dev()
        key = self._dev_key(dev) if dev else None
        hist = (self.db.get("device_history") or {}).get(key or "", [])
        if len(hist) < 2:
            messagebox.showinfo(
                "График деградации",
                "Истории замеров пока мало.\n"
                "Запустите «Проверка здоровья» 2+ раза в разные дни —\n"
                "каждый замер автоматически попадёт в график.")
            return
        win = tk.Toplevel(self.root)
        win.title("Деградация памяти: " + str(dev.get("name", "")))
        win.geometry("640x420")
        t = THEME
        txt = scrolledtext.ScrolledText(win, bg=t["txt_bg"], fg=t["txt_fg"],
                                        font=("Consolas", 10))
        txt.pack(fill="both", expand=True)
        txt.insert(tk.END, "Здоровье памяти по замерам (100% — идеально):\n\n")
        for ts, h, note in hist:
            bar = "#" * max(int(h / 2.5), 1)
            txt.insert(tk.END, "{}  {:5.1f}% {}\n".format(ts, h, bar))
        trend = hist[-1][1] - hist[0][1]
        txt.insert(tk.END, "\nДинамика: {:+.1f}% с первого замера.\n".format(trend))
        if trend < -2:
            txt.insert(tk.END, "Память деградирует — спасайте данные и планируйте перепрошивку.\n")
        elif trend < 0:
            txt.insert(tk.END, "Небольшое падение — повторите замер через неделю.\n")
        else:
            txt.insert(tk.END, "Устойчивое состояние — память стабильна.\n")
        txt.config(state="disabled")

    def max_recovery_device(self):
        dev, _idx = self._sel_dev()
        if not dev:
            messagebox.showinfo("Максимальное восстановление",
                                "Выберите устройство в дереве портов.")
            return
        disk = dev.get("disk")
        if not disk:
            messagebox.showwarning("Нет диска",
                                   "Устройство не привязано к диску — восстанавливать нечего.")
            return
        if not is_admin():
            messagebox.showwarning("Нужен Администратор",
                                   "Конвейер восстановления требует прав Администратора.")
            return
        out_dir = filedialog.askdirectory(title="Куда сохранять восстановленные файлы",
                                          parent=self.root)
        if not out_dir:
            return
        self.cancel_event.clear()
        self.reset_progress()

        def work():
            handle, err = open_device(disk["id"])
            if handle is None:
                self.journal_write("Макс. восстановление: нет доступа (Код {})".format(err))
                self.root.after(0, self.reset_progress)
                return
            report = []
            try:
                self.journal_write("Макс. восстановление: шаг 1/4 — SMART")
                sm = read_smart(handle)
                if sm:
                    try:
                        self._smart_cache[self._dev_key(dev)] = sm
                    except Exception:
                        pass
                    for a in sm[:6]:
                        self.journal_write("SMART {}: {} = {}".format(a["id"], a["name"], a["raw"]))
                else:
                    self.journal_write("SMART: недоступен через USB-бридж (норма)")
                self.journal_write("Макс. восстановление: шаг 2/4 — GPT/MBR")
                try:
                    try_gpt_restore(disk.get("index"), self.journal_write)
                except Exception as e:
                    self.journal_write("GPT: {}".format(e))
                self.journal_write("Макс. восстановление: шаг 3/4 — файлы из FAT")
                try:
                    fr = fat_extract_files(handle, out_dir, cancel_event=self.cancel_event,
                                           log_cb=self.journal_write)
                    if fr:
                        report.append("FAT: восстановлено файлов {} -> {}".format(
                            fr["saved"], fr["output"]))
                except Exception as e:
                    self.journal_write("FAT-извлечение: {}".format(e))
                self.journal_write("Макс. восстановление: шаг 4/4 — carving по сигнатурам")
                try:
                    total = get_disk_size(handle) or 0
                    cv = carve_files(handle, out_dir, min(total or CARVE_MAX_FILE, CARVE_MAX_FILE),
                                     cancel_event=self.cancel_event)
                    line = "Carving: спасено файлов {} -> {}".format(cv.get("saved", 0),
                                                                     cv.get("output", out_dir))
                    if cv.get("speed"):
                        line += " ({})".format(cv["speed"])
                    report.append(line)
                except Exception as e:
                    self.journal_write("Carving: {}".format(e))
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
            final = "Макс. восстановление завершено: " + ("; ".join(report) if report else "файлы не найдены")

            def done():
                self.journal_write(final)
                self.reset_progress()
                self.on_select()
            self.root.after(0, done)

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


def cli_scan_report(out_path=None):
    """CLI-режим: перечисляет USB-устройства и печатает отчёт в стиле ChipGenius.
    Запуск: python chip_genius_v859.py --scan [--report отчёт.txt]"""
    try:
        if pythoncom:
            pythoncom.CoInitialize()
    except Exception:
        pass
    c = wmi.WMI()
    out = ["Modern ChipGenius v{} — скан {}".format(
        APP_VERSION, datetime.datetime.now().strftime("%Y-%m-%d %H:%M")), ""]
    try:
        usb_list = c.Win32_PnPEntity()
    except Exception as e:
        usb_list = []
        out.append("Не удалось получить список устройств: {}".format(e))
    for usb in usb_list:
        try:
            name = usb.Caption or usb.Name or ""
            dev_id = usb.DeviceID or ""
            mv = re.search(r"VID_([0-9A-Fa-f]{4})", dev_id)
            mp = re.search(r"PID_([0-9A-Fa-f]{4})", dev_id)
            if not mv:
                continue
            vid = mv.group(1).upper()
            pid = mp.group(1).upper() if mp else "----"
            bus, cat = classify_usb_device({"name": name, "type": name, "vid": vid})
            verdict, fam = assess_vid(vid, pid, name, {})
            tool, _hint = recommend_mptool(vid, "", pid)
            out.append("{}: {}".format(cat, name))
            out.append("  VID:PID = {}:{}".format(vid, pid))
            out.append("  Семья: {} | шина: {}".format(fam or "—", bus))
            out.append("  VID-вердикт: {}".format(verdict))
            out.append("  Утилита: {}".format(tool))
            out.append("")
        except Exception:
            continue
    text = "\n".join(out)
    if out_path:
        try:
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(text + "\n")
            print("Отчёт сохранён: " + out_path)
        except Exception as e:
            print("Не удалось сохранить отчёт: " + str(e))
    print(text)


if __name__ == "__main__":
    if "--scan" in sys.argv:
        rpt = None
        if "--report" in sys.argv:
            try:
                rpt = sys.argv[sys.argv.index("--report") + 1]
            except IndexError:
                rpt = None
        cli_scan_report(rpt)
    else:
        root = tk.Tk()
        app = ModernChipGenius(root)
        root.mainloop()



