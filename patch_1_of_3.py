# -*- coding: utf-8 -*-
"""
patch_1_of_3.py — обновление chip_genius.py до v8.22, часть 1 из 3.
Правки: версия, импорты, Flash ID Micron, SM3281, карточка 090C:2000,
чип-код Alcor (E512), дамп 128 байт, подкоманды Alcor, подсказка сборок.
Запуск: python patch_1_of_3.py   (рядом с chip_genius.py)
"""
import re, shutil, time, py_compile

FILENAME = "chip_genius.py"


def load():
    with open(FILENAME, "r", encoding="utf-8") as f:
        return f.read()


def save(src):
    with open(FILENAME, "w", encoding="utf-8") as f:
        f.write(src)


def rep(code, find, replace, name, already):
    n = code.count(find)
    if n == 1:
        return code.replace(find, replace), f"OK    {name}"
    if n == 0:
        if already and already in code:
            return code, f"SKIP  {name}: уже применено"
        return code, f"MISS  {name}: фрагмент не найден"
    return code, f"DUP   {name}: найдено {n} раз"


def insert_before(code, anchor, add, name, already):
    if already and already in code:
        return code, f"SKIP  {name}: уже применено"
    i = code.find(anchor)
    if i < 0:
        return code, f"MISS  {name}: якорь не найден"
    return code[:i] + add + code[i:], f"OK    {name}"


def insert_after_entry(code, anchor, add, name, already):
    """Вставляет add после записи, начинающейся с anchor (до следующей записи)."""
    if already and already in code:
        return code, f"SKIP  {name}: уже применено"
    i = code.find(anchor)
    if i < 0:
        return code, f"MISS  {name}: якорь не найден"
    j = code.find("\n    (", i)
    if j < 0:
        return code, f"MISS  {name}: не найдена следующая запись"
    return code[:j + 1] + add + code[j + 1:], f"OK    {name}"


def backup():
    b = time.strftime("chip_genius_backup_p1_%Y%m%d_%H%M%S.py")
    shutil.copy2(FILENAME, b)
    return b


# ---------- ПРАВКИ ЧАСТИ 1 ----------

code, m1 = rep(code_src := load(),
    'APP_VERSION = "8.18"',
    'APP_VERSION = "8.22"',
    "версия -> 8.22",
    'APP_VERSION = "8.22"')

code, m2 = rep(code,
    "import urllib.request",
    "import urllib.request\nimport base64\nimport hashlib",
    "импорты base64/hashlib",
    "import hashlib")

code, m3 = rep(code,
    '''        "capacity": "7.45GB (подтверждено MPALL на PS2251-37)", "die_gbit": 4096, "ce_count": 1,
    },
}''',
    '''        "capacity": "7.45GB (подтверждено MPALL на PS2251-37)", "die_gbit": 4096, "ce_count": 1,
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
}''',
    "Flash ID Micron 2CD31C32",
    "2CD31C32")

code, m4 = rep(code,
    '"SM3281": "SMI MPTool U0518 / V1227+",',
    '''"SM3281": "SMI MPTool: Star_SM3281series_W1116 (MP 23.10.12.21, FW W1116V3) — "
              "подтверждено; альтернатива U0518 / V1227+",'',
    "утилита SM3281",
    "Star_SM3281series_W1116")

code, m5 = rep(code,
    '''    "090C:2000": {"controller_vendor": "Silicon Motion (SMI)",
                  "controller_part": "SM325x/SM32xx (generic PID 2000; точный чип — по вендорной "
                                     "команде или маркировке)", "fw": "SMI"},''',
    '''    "090C:2000": {"controller_vendor": "Silicon Motion (SMI)",
                  "controller_part": "SM3281 (подтверждено MPTool: FW W1116V3; на этом VID:PID "
                                     "встречаются и другие SM32xx — точный чип по Flash ID "
                                     "из «Полного опроса»)", "fw": "W1116V3"},''',
    "карточка 090C:2000",
    "SM3281 (подтверждено MPTool")

code, m6 = insert_before(code,
    "def find_flash_in_dump(raw, nand_db):",
    r'''def detect_alcor_chipcode(raw):
    """Ответ Alcor на вендорную команду — это таблица чип-кода контроллера,
    а не Flash ID памяти: первые байты E5 xx — код (E512, E419...),
    дальше повторяющиеся блоки по 16 байт. Возвращает строку кода или None."""
    if not raw or len(raw) < 32:
        return None
    if raw[0] != 0xE5:
        return None
    if raw[16:32] == raw[0:16]:
        return f"{raw[0]:02X}{raw[1]:02X}"
    return None


''',
    "функция detect_alcor_chipcode",
    "def detect_alcor_chipcode")

code, m7 = rep(code,
    '''                        res["flash"]["fl_line"] += (f" (Phison EC, смещение 0x{off:02X})")
                        break
            if name.startswith("Phison") and len(raw) > 0x96:''',
    '''                        res["flash"]["fl_line"] += (f" (Phison EC, смещение 0x{off:02X})")
                        break
            if (vid == "058F" or fam_marker == "Alcor Micro"):
                alcor_code = detect_alcor_chipcode(raw)
                if alcor_code:
                    res["chip"] = f"Alcor [чип-код {alcor_code}]"
                    if res["flash"] and res["flash"].get("maker") == "GigaDevice":
                        res["flash"] = None  # это код контроллера, а не Flash ID памяти
            if name.startswith("Phison") and len(raw) > 0x96:''',
    "чип-код Alcor в опросе",
    "alcor_code = detect_alcor_chipcode")

code, m8 = rep(code,
    '''    flash = None
    for off in offsets:
        f = decode_flash_id(raw[off:off + 8], nand_db)
        if f:
            flash = f
            score += 5
            break''',
    '''    flash = None
    alcor_cc = detect_alcor_chipcode(raw)
    if alcor_cc:
        # Это конфигурационная таблица Alcor: чип-код E5 xx — контроллер,
        # а не память. Ищем Flash ID в таблице с офсета 16 и дальше.
        chip = f"Alcor [чип-код {alcor_cc}]"
        score += 4
        for off in range(16, min(len(raw) - 8, 256)):
            f = decode_flash_id(raw[off:off + 8], nand_db)
            if f:
                flash = f
                flash["fl_line"] += f" (Alcor-таблица, смещение 0x{off:02X})"
                score += 5
                break
    else:
        for off in offsets:
            f = decode_flash_id(raw[off:off + 8], nand_db)
            if f:
                flash = f
                score += 5
                break''',
    "разбор таблицы Alcor в score_response",
    "Alcor-таблица")

code, m9 = rep(code,
    '''            res["dump"] = " ".join(f"{b:02X}" for b in raw[:64])''',
    '''            res["dump"] = " ".join(f"{b:02X}" for b in raw[:128])''',
    "дамп 128 байт (опрос)",
    "raw[:128]")

code, m10 = rep(code,
    '''            lines.append(f"Dump (64 байта)    : {ll['dump']}")''',
    '''            lines.append(f"Dump (128 байт)   : {ll['dump']}")''',
    "дамп 128 байт (отчёт)",
    "Dump (128 байт)")

code, m11 = insert_after_entry(code,
    '("Alcor #3"',
    '''    ("Alcor #4", [0x06, 0x02, 0x22, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Alcor #5", [0x06, 0x02, 0x23, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Alcor #6", [0x06, 0x04, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Alcor #7", [0x06, 0x05, 0x02, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (0,)),
    ("Alcor #8", [0x9A, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (16, 0x0E, 0x10)),
    ("Alcor #9", [0x9A, 0x02, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01], (16, 0x0E, 0x10)),''',
    "подкоманды Alcor #4–#9",
    '"Alcor #4"')

code, m12 = rep(code,
    '''    "058F:1234": "Alcor AU6989SN: AlcorMP(140806.MD)_6989SNL → 15.09.15 → 16.11.01.MD → "
                 "17.10.30.MD → AlcorU2MP 20.09.16.MD (сборка подтверждена)",''',
    '''    "058F:1234": "Alcor AU6989SN: сборку AlcorMP подбирайте по чип-коду из отчёта "
                 "(E512, E419...): в Setting подходящей сборки этот код числится, и она "
                 "примет флешку на Start. Цепочка сборок: 140806.MD_6989SNL → 15.09.15 → "
                 "16.11.01.MD → 17.10.30.MD → AlcorU2MP 20.09.16.MD",''',
    "подсказка сборок 058F:1234",
    "подбирайте по чип-коду")

save(code)
print("=" * 60)
for m in (m1, m2, m3, m4, m5, m6, m7, m8, m9, m10, m11, m12):
    print(m)
print("=" * 60)
try:
    py_compile.compile(FILENAME, doraise=True)
    print("СИНТАКСИС: OK")
except py_compile.PyCompileError as e:
    print("СИНТАКСИС: ОШИБКА — восстановите файл из бэкапа!")
    print(e)
