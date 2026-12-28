#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""04-rubric/check.py —— 门店销售分析看板的自动判定。

每条判据输出一行：

    PASS|FAIL  编号  名称  实测值

A1–A6 是合同验收条款的自检（文件清单、R 与 rubric 对应、README 指令、vendor 许可、选题、生成物与文本卫生），
V1–V4、F1–F6、Q1–Q4 是 04-rubric/rubric.md 的 14 条判据。
期望值全部由 02-inputs/sales_daily.csv 与 01-brief/需求原文.md 独立算出，页面状态读真实 DOM、
真实 ECharts 实例与截图像素，不读页面自己写的状态对象。

用法（两种写法都按本文件位置解析路径，与当前目录无关）：
    python task/04-rubric/check.py     # 在仓库根目录
    python 04-rubric/check.py          # 在 task/ 目录

退出码：0 = 全部 PASS；1 = 有 FAIL；2 = 缺依赖或页面打不开（打印 SKIP，不算通过）。
输出里不打印路径、端口与耗时，便于逐字节比对。
"""
import base64
import csv
import datetime as dt
import functools
import hashlib
import http.server
import math
import os
import pathlib
import re
import stat
import struct
import subprocess
import sys
import threading
import xml.etree.ElementTree as ET
import zlib

HERE = pathlib.Path(__file__).resolve().parent
TASK = HERE.parent
REPO = TASK.parent
REF = TASK / "03-reference"
CSV_PATH = TASK / "02-inputs" / "sales_daily.csv"
SVG_PATH = TASK / "02-inputs" / "参考图-布局.svg"
BRIEF_PATH = TASK / "01-brief" / "需求原文.md"
RUBRIC_PATH = HERE / "rubric.md"
README_PATH = REF / "README.md"
LICENSE_PATH = TASK / "05-licenses" / "来源与授权.md"
INDEX = REF / "index.html"
VENDOR = REF / "vendor"

ECHARTS_SHA256 = "E84270BD0CD5BDF60FEFC26D00C2A391CB2E81F4D26A7A9EE16185A54773A3CF"
ECHARTS_VERSION = "5.5.1"
APACHE_SHA256 = "B98D85AD865232D6BE2B10469E0B92813647FECCE80B696A0962E5166FFBE796"
D3_SHA256 = "3D2B5C83EAB19D41A09103AB539212665339EC74FC6D0481E668A07B15C89490"
ZRENDER_SHA256 = "A681E9D183C72B4AF4856935893805EB48C08F0F5A3F260203DB7444C20FB98A"
HEADER = "CHECK-OUTPUT-10755"
ZRENDER_VERSION = "5.6.0"

# 合同逐字文件清单（相对 task/）
FILE_LIST = [
    "01-brief/需求原文.md",
    "02-inputs/sales_daily.csv",
    "02-inputs/参考图-布局.svg",
    "03-reference/index.html",
    "03-reference/src/sales_data.js",
    "03-reference/src/net.js",
    "03-reference/src/board.js",
    "03-reference/vendor/echarts.min.js",
    "03-reference/README.md",
    "04-rubric/rubric.md",
    "04-rubric/check.py",
    "05-licenses/来源与授权.md",
    "tools/build_sales.py",
]

# README 里写的指令：（工作目录, 指令, 路径参数）
README_COMMANDS = [
    ("task", "python -m http.server 4173 --directory 03-reference", "03-reference"),
    ("root", "python -m http.server 4173 --directory task/03-reference", "task/03-reference"),
    ("task", "python 04-rubric/check.py", "04-rubric/check.py"),
    ("root", "python task/04-rubric/check.py", "task/04-rubric/check.py"),
    ("task", "python tools/build_sales.py", "tools/build_sales.py"),
    ("root", "python task/tools/build_sales.py", "task/tools/build_sales.py"),
]

VIEWPORTS = (("1440x900", 1440, 900), ("1920x1080", 1920, 1080))
BLOCKS = ["#filters", "#cards", "#panel-line", "#panel-bar"]
REF_IDS = ["filters", "cards", "card-net", "card-orders", "card-aov", "card-refund", "panel-line", "panel-bar"]

CSV_HEADER = ["sale_date", "city", "channel", "orders", "gross_cents", "discount_cents", "refund_cents"]
BATCH_DATES = {"2026-12-09": 2, "2026-12-24": 4}

TYPE_LEVELS = [
    ("页面标题", [".topbar h1"]),
    ("区块标题", [".filter-group h2", ".panel-head h2"]),
    ("指标数值", [".num"]),
    ("正文", ["body", ".card-label", ".chip", ".empty"]),
    ("辅助文字", [".unit", ".panel-note", ".filter-note", ".topbar-meta", ".scope", ".link"]),
]
INK_TARGETS = [".topbar h1", ".panel-head h2", ".num", ".card-label", ".panel-note"]

STYLE_CHECKS = [
    ("面板圆角", ".card", "borderTopLeftRadius"),
    ("面板圆角", ".panel", "borderTopLeftRadius"),
    ("面板圆角", ".filters", "borderTopLeftRadius"),
    ("筛选按钮圆角", ".chip", "borderTopLeftRadius"),
    ("边框宽度", ".card", "borderTopWidth"),
    ("边框宽度", ".panel", "borderTopWidth"),
    ("边框宽度", ".filters", "borderTopWidth"),
    ("边框宽度", ".chip", "borderTopWidth"),
    ("区块间距", ".app", "rowGap"),
    ("区块间距", ".layout", "columnGap"),
    ("区块间距", ".main", "rowGap"),
    ("指标卡间距", ".cards", "columnGap"),
    ("筛选按钮间距", ".chips", "rowGap"),
    ("筛选按钮间距", ".chips", "columnGap"),
    ("页面内边距", ".app", "padding"),
    ("面板内边距", ".panel", "padding"),
    ("指标卡内边距", ".card", "padding"),
    ("筛选器内边距", ".filters", "padding"),
    ("筛选按钮高度", ".chip", "height"),
]

COLOR_VARS = [
    ("页面底色", "--bg"),
    ("面板底色", "--surface"),
    ("墨色", "--ink"),
    ("次级文字", "--ink-2"),
    ("边框与分隔线", "--line"),
    ("图表网格线", "--grid"),
    ("强调色", "--accent"),
    ("强调色上的文字", "--on-accent"),
]

TEXT_BAD_PATTERNS = [
    r"(?<![\w/])[A-Za-z]:[\\/]",
    r"/Users/",
    r"/home/",
    r"file:///",
    r"127\.0\.0\.1",
    r"localhost",
    r"(?i)\b(password|passwd|secret|api[_-]?key|access[_-]?token)\b",
    r"BEGIN [A-Z ]*PRIVATE KEY",
]

PARTS = {}
NAMES = {}
ORDER = ["A1", "A2", "A3", "A4", "A5", "A6",
         "V1", "V2", "V3", "V4",
         "F1", "F2", "F3", "F4", "F5", "F6",
         "Q1", "Q2", "Q3", "Q4"]


def add(cid, label, ok, value):
    PARTS.setdefault(cid, []).append((label, bool(ok), value))


def _force_utf8_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    except Exception:
        pass


# ------------------------------------------------------------------ CSV 侧的独立重算

def load_rows():
    rows = []
    with CSV_PATH.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        header = list(reader.fieldnames or [])
        for r in reader:
            rows.append({
                "date": r["sale_date"],
                "city": r["city"],
                "channel": r["channel"],
                "orders": int(r["orders"]),
                "gross": int(r["gross_cents"]),
                "discount": int(r["discount_cents"]),
                "refund": int(r["refund_cents"]),
            })
    return header, rows


def net_cents(row):
    return row["gross"] - row["discount"] - row["refund"]


def all_dates(rows):
    return sorted({r["date"] for r in rows})


def window_dates(rows, days):
    dates = all_dates(rows)
    last = dt.date.fromisoformat(dates[-1])
    cut = (last - dt.timedelta(days=days - 1)).isoformat()
    return [d for d in dates if d >= cut]


def select(rows, days, cities=None, channels=None):
    cut = window_dates(rows, days)[0]
    return [r for r in rows
            if r["date"] >= cut
            and (cities is None or r["city"] in cities)
            and (channels is None or r["channel"] in channels)]


def city_order(rows):
    seen = []
    for r in rows:
        if r["city"] not in seen:
            seen.append(r["city"])
    return seen


def channel_order(rows):
    seen = []
    for r in rows:
        if r["channel"] not in seen:
            seen.append(r["channel"])
    return seen


def expected_cards(sel):
    orders = sum(r["orders"] for r in sel)
    gross = sum(r["gross"] for r in sel)
    refund = sum(r["refund"] for r in sel)
    netc = sum(net_cents(r) for r in sel)
    return {
        "net": netc,
        "orders": orders,
        "aov_cents": (netc / orders) if orders else None,
        "ratio": (refund / gross) if gross else None,
    }


def expected_daily(rows, days, sel):
    acc = {d: 0 for d in window_dates(rows, days)}
    for r in sel:
        if r["date"] in acc:
            acc[r["date"]] += net_cents(r)
    return [(d, acc[d]) for d in window_dates(rows, days)]


def expected_cities(rows, days, sel):
    order = city_order(rows)
    present = {r["city"] for r in sel}
    acc = {c: 0 for c in order if c in present}
    for r in sel:
        acc[r["city"]] += net_cents(r)
    return sorted(acc.items(), key=lambda kv: (-kv[1], order.index(kv[0])))


def fmt_int(n):
    return ("−" if n < 0 else "") + "{:,}".format(abs(int(n)))


def fmt_cents(cents):
    whole, frac = divmod(abs(int(cents)), 100)
    return ("−" if cents < 0 else "") + "{:,}".format(whole) + ".%02d" % frac


def fmt_aov(aov_cents):
    """客单价（元）：与页面 fmtCents(Math.round(net / orders)) 同一条规则——四舍五入到分。"""
    if aov_cents is None:
        return "—"
    return fmt_cents(math.floor(aov_cents + 0.5))


def fmt_rate(ratio):
    """退款率（百分数，两位小数）：与页面 fmtRate 同一条规则——四舍五入到 0.01 个百分点。"""
    if ratio is None:
        return "—"
    return "%.2f" % (math.floor(ratio * 10000 + 0.5) / 100)


def expected_neg_marks(rows, days, cities=None, channels=None):
    """按 CSV 算出某个筛选状态下折线里净销售额为负的日期数与柱状图里为负的城市数。"""
    sel = select(rows, days, cities=cities, channels=channels)
    return (sum(1 for _d, c in expected_daily(rows, days, sel) if c < 0),
            sum(1 for _c, v in expected_cities(rows, days, sel) if v < 0))


# ------------------------------------------------------------------ 文本解析

def read_text(path):
    return path.read_text(encoding="utf-8")


def parse_brief():
    text = read_text(BRIEF_PATH)
    r_ids = re.findall(r"^### (R\d+) (.+)$", text, re.M)
    ladder = {}
    for m in re.finditer(r"^\| (页面标题|区块标题|指标数值|正文|辅助文字) \| (\d+)px \| (\d+)px \| (\d+) \|", text, re.M):
        ladder[m.group(1)] = {"fs": int(m.group(2)), "lh": int(m.group(3)), "fw": m.group(4)}
    kv = {}
    for m in re.finditer(r"^\| ([^|]+?) \| ([^|]+?) \|$", text, re.M):
        key, val = m.group(1).strip(), m.group(2).strip()
        if key in ("项", "字段", "层级") or set(key) <= set("-: "):
            continue
        kv[key] = val
    return {"r_ids": [r[0] for r in r_ids], "ladder": ladder, "kv": kv, "text": text}


def parse_rubric():
    text = read_text(RUBRIC_PATH)
    groups = re.findall(r"^## (视觉|功能|定量)（(\d+) 条）$", text, re.M)
    items = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^\d+\. \*\*([VFQ]\d+) (.+?)\*\*（对应 (R\d+(?:、R\d+)*)）$", line)
        if not m:
            continue
        cid, name, refs = m.group(1), m.group(2), m.group(3).split("、")
        how = yes = no = None
        for j in range(i + 1, min(i + 4, len(lines))):
            s = lines[j].strip()
            if s.startswith("- 判定办法："):
                how = s[len("- 判定办法："):]
            elif s.startswith("- 是：") and "；否：" in s:
                yes, no = s[len("- 是："):].rsplit("；否：", 1)
        items.append({"id": cid, "name": name, "refs": refs, "how": how, "yes": yes, "no": no})
    return {"groups": [(g[0], int(g[1])) for g in groups], "items": items, "text": text}


def parse_reference_svg():
    root = ET.fromstring(read_text(SVG_PATH))
    ns = "{http://www.w3.org/2000/svg}"
    rects = {}
    swatches = {}
    texts = []
    dots = []
    polyline = []
    zero_y = None
    for el in root.iter():
        tag = el.tag.replace(ns, "")
        if tag == "rect" and el.get("id"):
            rects[el.get("id")] = (float(el.get("x")), float(el.get("y")),
                                   float(el.get("width")), float(el.get("height")))
        if tag == "rect" and el.get("data-token"):
            swatches[el.get("data-token")] = el.get("fill")
        if tag == "text" and el.text:
            texts.append(el.text.strip())
        if tag == "circle" and (el.get("fill") or "").upper() == "#DC2626":
            dots.append((float(el.get("cx")), float(el.get("cy"))))
        if tag == "polyline" and not polyline:
            polyline = [tuple(float(v) for v in pair.split(",")) for pair in el.get("points").split()]
        if tag == "line" and (el.get("stroke") or "").upper() == "#57534E":
            zero_y = float(el.get("y1"))
    return {"rects": rects, "swatches": swatches, "texts": texts, "dots": dots, "polyline": polyline,
            "zero_y": zero_y, "viewBox": root.get("viewBox"), "width": root.get("width"),
            "height": root.get("height")}


def iter_repo_files(skip_cache):
    for p in REPO.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(REPO).parts
        if ".git" in rel:
            continue
        if any(part in (".idea", ".vscode") for part in rel):
            continue
        if skip_cache and "__pycache__" in rel:
            continue
        yield p


SKIPPED_OWN = []
PAGE_ERRORS = []
EMPTY_TEXT = "未选择城市或渠道请在左侧至少勾选一个城市和一条渠道"


def own_output_keys():
    """判定脚本自己的 stdout / stderr 若是普通文件，记下 (st_dev, st_ino)。"""
    keys = set()
    for stream in (sys.stdout, sys.stderr):
        try:
            st = os.fstat(stream.fileno())
        except Exception:
            continue
        if stat.S_ISREG(st.st_mode):
            keys.add((st.st_dev, st.st_ino))
    return keys


def is_own_output(path):
    """文件是不是判定脚本自己的输出：inode 相同，或首个非空行等于表头。
    PowerShell 的 > 是管道，inode 对不上，所以再按内容认一次（UTF-8、UTF-16、GBK 依次试读首行）。"""
    try:
        st = os.stat(path)
    except OSError:
        return False
    if (st.st_dev, st.st_ino) in own_output_keys():
        return True
    try:
        head = path.read_bytes()[:4096]
    except OSError:
        return False
    for enc in ("utf-8", "utf-16", "utf-16-le", "gbk"):
        data = head[:len(head) // 2 * 2] if enc.startswith("utf-16") else head
        try:
            text = data.decode(enc, "ignore")
        except (LookupError, UnicodeDecodeError):
            continue
        for line in text.splitlines():
            first = line.replace("\x00", "").replace("\ufeff", "").strip()
            if first:
                if first == HEADER:
                    return True
                break
    return False


def repo_files(skip_cache):
    """仓库里的文件，去掉判定脚本自己的输出文件（记进 SKIPPED_OWN）。"""
    out = []
    for p in iter_repo_files(skip_cache):
        if is_own_output(p):
            rel = str(p.relative_to(REPO)).replace(os.sep, "/")
            if rel not in SKIPPED_OWN:
                SKIPPED_OWN.append(rel)
            continue
        out.append(p)
    return out


# ------------------------------------------------------------------ PNG 解码与像素统计（标准库）

def decode_png(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos = 8
    idat = bytearray()
    width = height = depth = ctype = interlace = None
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, ctype, _comp, _filt, interlace = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"IDAT":
            idat += chunk
        elif kind == b"IEND":
            break
    if depth != 8 or interlace != 0 or ctype not in (2, 6):
        raise ValueError("unsupported PNG (depth=%s ctype=%s interlace=%s)" % (depth, ctype, interlace))
    bpp = 3 if ctype == 2 else 4
    raw = zlib.decompress(bytes(idat))
    stride = width * bpp
    out = bytearray(height * stride)
    prev = bytes(stride)
    pos = 0
    for y in range(height):
        ftype = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        pos += stride
        if ftype == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif ftype == 2:
            line = bytearray((a + b) & 255 for a, b in zip(line, prev))
        elif ftype == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 255
        elif ftype == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        out[y * stride:(y + 1) * stride] = line
        prev = bytes(line)
    return width, height, bpp, out


def png_selftest():
    """用五种滤波器各编一行，再交给 decode_png 解码，核对往返是否逐字节一致。"""
    width, height = 6, 5
    stride = width * 3
    src = bytes((x * 37 + y * 91 + c * 53) % 256 for y in range(height) for x in range(width) for c in range(3))
    raw = bytearray()
    prev = bytes(stride)
    for y in range(height):
        ftype = y % 5
        row = src[y * stride:(y + 1) * stride]
        line = bytearray(stride)
        for i in range(stride):
            a = row[i - 3] if i >= 3 else 0
            b = prev[i]
            c = prev[i - 3] if i >= 3 else 0
            if ftype == 0:
                pr = 0
            elif ftype == 1:
                pr = a
            elif ftype == 2:
                pr = b
            elif ftype == 3:
                pr = (a + b) >> 1
            else:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
            line[i] = (row[i] - pr) & 255
        raw.append(ftype)
        raw += line
        prev = row

    def chunk(kind, payload):
        body = kind + payload
        return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw)))
           + chunk(b"IEND", b""))
    try:
        dw, dh, bpp, data = decode_png(png)
    except Exception:
        return False
    return (dw, dh, bpp) == (width, height, 3) and bytes(data) == src


def image_stats(png_bytes):
    """返回（宽, 高, 亮度标准差, 蓝紫像素占比）。蓝紫：色相 225°–300°、饱和度 ≥ 0.30、明度 0.06–0.90。"""
    width, height, bpp, data = decode_png(png_bytes)
    n = width * height
    lum_sum = 0.0
    lum_sq = 0.0
    blue = 0
    for i in range(0, n * bpp, bpp):
        r, g, b = data[i], data[i + 1], data[i + 2]
        y = 0.2126 * r + 0.7152 * g + 0.0722 * b
        lum_sum += y
        lum_sq += y * y
        mx = max(r, g, b)
        mn = min(r, g, b)
        d = mx - mn
        if d <= 0 or mx <= 0:
            continue
        sat = d / mx
        if sat < 0.30 or mx < 0.06 * 255 or mx > 0.90 * 255:
            continue
        if mx == r:
            hue = ((g - b) / d) % 6
        elif mx == g:
            hue = (b - r) / d + 2
        else:
            hue = (r - g) / d + 4
        hue *= 60
        if 225.0 <= hue <= 300.0:
            blue += 1
    mean = lum_sum / n
    std = math.sqrt(max(0.0, lum_sq / n - mean * mean))
    return width, height, std, blue / n


def ink_height(png_bytes, bg):
    """截图里与背景色相差超过 24 的像素行数（字墨高度）。"""
    width, height, bpp, data = decode_png(png_bytes)
    rows = []
    for y in range(height):
        base = y * width * bpp
        for x in range(width):
            i = base + x * bpp
            if (abs(data[i] - bg[0]) > 24 or abs(data[i + 1] - bg[1]) > 24
                    or abs(data[i + 2] - bg[2]) > 24):
                rows.append(y)
                break
    return (rows[-1] - rows[0] + 1) if rows else 0


def frames_match(a, b):
    """逐像素比对：单通道容差 1.01，失配像素占比不超过 1e-5。返回（是否一致, 失配占比）。"""
    if a == b:
        return True, 0.0
    wa, ha, bppa, da = decode_png(a)
    wb, hb, bppb, db = decode_png(b)
    if (wa, ha, bppa) != (wb, hb, bppb):
        return False, 1.0
    n = wa * ha
    bad = 0
    for i in range(n):
        o = i * bppa
        if da[o:o + 3] != db[o:o + 3] and (
                abs(da[o] - db[o]) > 1.01 or abs(da[o + 1] - db[o + 1]) > 1.01
                or abs(da[o + 2] - db[o + 2]) > 1.01):
            bad += 1
    return (bad / n) < 1e-5, bad / n


# ------------------------------------------------------------------ 页面侧脚本

INIT_SCRIPT = r"""
window.__probe = { line: 0, bar: 0 };
window.__animLog = [];
(function () {
  function hook() {
    if (!window.echarts) { return false; }
    var ok = true;
    [['chart-line', 'line'], ['chart-bar', 'bar']].forEach(function (pair) {
      var el = document.getElementById(pair[0]);
      var chart = el ? window.echarts.getInstanceByDom(el) : null;
      if (!chart) { ok = false; return; }
      if (!chart.__probeHooked) {
        chart.__probeHooked = true;
        chart.on('finished', function () { window.__probe[pair[1]] += 1; });
      }
    });
    return ok;
  }
  var timer = setInterval(function () { if (hook()) { clearInterval(timer); } }, 4);
  function sample() {
    var list = document.getAnimations ? document.getAnimations() : [];
    for (var i = 0; i < list.length; i++) {
      var a = list[i];
      var t = a.effect && a.effect.getTiming ? a.effect.getTiming() : null;
      if (!t) { continue; }
      var name = a.animationName || a.transitionProperty || '';
      var declared = name === 'rise' || name === 'background-color' || name === 'color'
        || /^border-(top|right|bottom|left)-color$/.test(name);
      if (!declared) { continue; }
      var easing = t.easing;
      if (a.animationName && a.effect.getKeyframes) {
        easing = a.effect.getKeyframes().map(function (k) { return k.easing; }).join(' > ');
      }
      var declared = t.duration;
      var target = a.effect && a.effect.target ? a.effect.target : null;
      if (target) {
        var cs = getComputedStyle(target);
        if (a.animationName) {
          declared = parseFloat(cs.animationDuration) * 1000;
        } else {
          var props = cs.transitionProperty.split(',').map(function (x) { return x.trim(); });
          var durs = cs.transitionDuration.split(',').map(function (x) { return parseFloat(x) * 1000; });
          var at = props.indexOf(name);
          if (at >= 0) { declared = durs[at % durs.length]; }
        }
      }
      var key = name + '|' + t.duration + '|' + declared + '|' + easing;
      if (window.__animLog.indexOf(key) < 0) { window.__animLog.push(key); }
    }
    requestAnimationFrame(sample);
  }
  requestAnimationFrame(sample);
})();
"""

JS_LIB = r"""
const SVG_NS = 'http://www.w3.org/2000/svg';
const parseColor = (s) => {
  if (!s) { return null; }
  s = String(s).trim();
  if (s === 'transparent' || s === 'none') { return null; }
  let m = s.match(/^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/);
  if (m) {
    let h = m[1];
    if (h.length === 3) { h = h.split('').map((c) => c + c).join(''); }
    return { r: parseInt(h.slice(0, 2), 16), g: parseInt(h.slice(2, 4), 16), b: parseInt(h.slice(4, 6), 16), a: 1 };
  }
  m = s.match(/^rgba?\(([^)]+)\)$/);
  if (m) {
    const p = m[1].split(/[ ,\/]+/).filter((x) => x.length).map(parseFloat);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  }
  return null;
};
const lum = (c) => {
  const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
};
const over = (fg, bg) => ({
  r: fg.r * fg.a + bg.r * (1 - fg.a),
  g: fg.g * fg.a + bg.g * (1 - fg.a),
  b: fg.b * fg.a + bg.b * (1 - fg.a),
  a: 1
});
const contrast = (a, b) => {
  const l1 = lum(a), l2 = lum(b);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
};
const bgOf = (el) => {
  const layers = [];
  let cur = el;
  while (cur && cur.nodeType === 1) {
    const c = parseColor(getComputedStyle(cur).backgroundColor);
    if (c && c.a > 0) { layers.push(c); }
    cur = cur.parentElement;
  }
  let base = { r: 255, g: 255, b: 255, a: 1 };
  for (let i = layers.length - 1; i >= 0; i--) { base = over(layers[i], base); }
  return base;
};
const satOf = (c) => { const mx = Math.max(c.r, c.g, c.b), mn = Math.min(c.r, c.g, c.b); return mx > 0 ? (mx - mn) / mx : 0; };
const sameRgb = (a, b) => Math.abs(a.r - b.r) + Math.abs(a.g - b.g) + Math.abs(a.b - b.b) <= 2;
const describe = (el) => el.tagName.toLowerCase() + (el.getAttribute('class') ? '.' + el.getAttribute('class') : '');
const rendered = (el) => {
  const cs = getComputedStyle(el);
  if (cs.display === 'none' || cs.visibility === 'hidden') { return false; }
  if (el.namespaceURI === SVG_NS) {
    const r = el.getBoundingClientRect();
    return r.width + r.height > 0;
  }
  return el.getClientRects().length > 0;
};
const cssColor = (el, prop) => {
  const cs = getComputedStyle(el);
  const c = parseColor(cs[prop]);
  return c && c.a > 0 ? c : null;
};
"""

JS_SNAP = r"""
() => {
  const q = (s) => document.querySelector(s);
  const txt = (id) => { const e = document.getElementById(id); return e ? e.textContent.trim() : null; };
  const pressed = (gid, attr) => Array.from(document.querySelectorAll('#' + gid + ' button.chip'))
    .map((b) => [b.getAttribute(attr), b.getAttribute('aria-pressed')]);
  const hidden = (id) => { const e = document.getElementById(id); return !e || e.hidden || getComputedStyle(e).display === 'none'; };
  const rectOf = (s) => {
    const e = q(s);
    if (!e) { return null; }
    const r = e.getBoundingClientRect();
    const cs = getComputedStyle(e);
    return { x: r.left, y: r.top, w: r.width, h: r.height,
             visible: cs.display !== 'none' && cs.visibility === 'visible' && r.width > 0 && r.height > 0 };
  };
  return {
    vw: window.innerWidth, vh: window.innerHeight,
    sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth,
    sh: document.documentElement.scrollHeight, ch: document.documentElement.clientHeight,
    blocks: ['#filters', '#cards', '#panel-line', '#panel-bar'].map(rectOf),
    cards: { net: txt('val-net'), orders: txt('val-orders'), aov: txt('val-aov'), refund: txt('val-refund') },
    units: Array.from(document.querySelectorAll('.card .unit')).map((e) => e.textContent.trim()),
    scope: txt('scope-line'),
    range: pressed('range-group', 'data-days'),
    cities: pressed('city-group', 'data-city'),
    channels: pressed('channel-group', 'data-channel'),
    chartHidden: { line: hidden('chart-line'), bar: hidden('chart-bar') },
    empty: { line: hidden('empty-line'), bar: hidden('empty-bar'), lineText: txt('empty-line'), barText: txt('empty-bar') },
    dataRows: window.SALES_DATA ? window.SALES_DATA.rows.length : null
  };
}
"""

JS_TEXT_AUDIT = JS_LIB + r"""
() => {
  const vw = window.innerWidth, vh = window.innerHeight;
  const texts = [];
  let texture = 0;
  let minFont = Infinity, minFontText = '';
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const text = node.nodeValue.replace(/\s+/g, ' ').trim();
    if (!text) { continue; }
    const el = node.parentElement;
    if (!el) { continue; }
    if (el.closest('[aria-hidden="true"], [data-bleed]')) { texture += 1; continue; }
    let op = 1, cur = el, hidden = false;
    while (cur && cur.nodeType === 1) {
      const cs = getComputedStyle(cur);
      if (cs.visibility !== 'visible' || cs.display === 'none') { hidden = true; break; }
      op *= parseFloat(cs.opacity);
      cur = cur.parentElement;
    }
    if (hidden || op < 0.55) { continue; }
    const range = document.createRange();
    range.selectNodeContents(node);
    const rects = Array.from(range.getClientRects()).filter((r) => r.width > 0 && r.height > 0);
    if (!rects.length) { continue; }
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const r of rects) {
      x0 = Math.min(x0, r.left); y0 = Math.min(y0, r.top);
      x1 = Math.max(x1, r.right); y1 = Math.max(y1, r.bottom);
    }
    const isSvg = el.namespaceURI === SVG_NS;
    const fg = parseColor(getComputedStyle(el)[isSvg ? 'fill' : 'color']);
    const bg = bgOf(el);
    const cs = getComputedStyle(el);
    const size = parseFloat(cs.fontSize);
    if (size < minFont) { minFont = size; minFontText = text.slice(0, 32); }
    const weight = parseInt(cs.fontWeight, 10) || 400;
    const need = (size >= 24 || (size >= 18.66 && weight >= 700)) ? 3.0 : 4.5;
    const ratio = fg ? contrast(over(fg, bg), bg) : 0;
    texts.push({ text: text.slice(0, 32), x0, y0, x1, y1, el, ratio, need, size });
  }
  let minEdge = Infinity, minEdgeText = '';
  for (const t of texts) {
    const d = Math.min(t.x0, t.y0, vw - t.x1, vh - t.y1);
    if (d < minEdge) { minEdge = d; minEdgeText = t.text; }
  }
  let maxOv = 0, worst = '';
  for (let i = 0; i < texts.length; i++) {
    for (let j = i + 1; j < texts.length; j++) {
      const a = texts[i], b = texts[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) { continue; }
      const iw = Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0));
      const ih = Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));
      const inter = iw * ih;
      if (inter <= 0) { continue; }
      const ratio = inter / Math.min((a.x1 - a.x0) * (a.y1 - a.y0), (b.x1 - b.x0) * (b.y1 - b.y0));
      if (ratio > maxOv) { maxOv = ratio; worst = a.text + ' × ' + b.text; }
    }
  }
  let minRatio = Infinity, minRatioText = '', fails = 0;
  for (const t of texts) {
    if (t.ratio < t.need) { fails += 1; }
    if (t.ratio < minRatio) { minRatio = t.ratio; minRatioText = t.text; }
  }
  return { count: texts.length, texture, minEdge, minEdgeText, maxOv, worst,
           minRatio, minRatioText, contrastFails: fails, minFont, minFontText };
}
"""

JS_PALETTE = JS_LIB + r"""
(names) => {
  const root = getComputedStyle(document.documentElement);
  const vars = {};
  const palette = [];
  for (const n of names) {
    const raw = root.getPropertyValue(n).trim();
    vars[n] = raw;
    const c = parseColor(raw);
    if (c) { palette.push(c); }
  }
  const accent = parseColor(root.getPropertyValue('--accent').trim());
  const offenders = [];
  const accentBad = [];
  let checked = 0, accentCount = 0;
  const all = document.querySelectorAll('*');
  for (const el of all) {
    if (!rendered(el)) { continue; }
    const cs = getComputedStyle(el);
    const props = [];
    if (el.namespaceURI === SVG_NS) {
      props.push('fill', 'stroke');
    } else {
      props.push('color', 'backgroundColor');
      if (parseFloat(cs.borderTopWidth) > 0) { props.push('borderTopColor'); }
      if (parseFloat(cs.borderRightWidth) > 0) { props.push('borderRightColor'); }
      if (parseFloat(cs.borderBottomWidth) > 0) { props.push('borderBottomColor'); }
      if (parseFloat(cs.borderLeftWidth) > 0) { props.push('borderLeftColor'); }
      if (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0) { props.push('outlineColor'); }
    }
    for (const p of props) {
      const c = parseColor(cs[p]);
      if (!c || c.a <= 0) { continue; }
      checked += 1;
      const inPalette = palette.some((q) => sameRgb(c, q));
      if (!inPalette && satOf(c) > 0.20 && offenders.length < 6) {
        offenders.push(describe(el) + ' ' + p + '=' + cs[p]);
      }
      if (accent && sameRgb(c, accent)) {
        accentCount += 1;
        const inChart = el.namespaceURI === SVG_NS && el.closest('#chart-line, #chart-bar');
        const okChip = el.matches('.chip[aria-pressed="true"], .chip[aria-pressed="true"] .dot');
        if (!inChart && !okChip && accentBad.length < 6) {
          accentBad.push(describe(el) + ' ' + p);
        }
      }
    }
  }
  const chartAccent = { line: 0, bar: 0 };
  [['chart-line', 'line'], ['chart-bar', 'bar']].forEach(function (pair) {
    Array.from(document.querySelectorAll('#' + pair[0] + ' svg path')).forEach(function (p) {
      const r = p.getBoundingClientRect();
      const c = parseColor(getComputedStyle(p).fill);
      if (c && accent && sameRgb(c, accent) && r.width > 1 && r.height > 1) { chartAccent[pair[1]] += 1; }
    });
  });
  return { vars, offenders, checked, accentCount, accentBad, chartAccent };
}
"""

JS_LADDER = JS_LIB + r"""
(sels) => sels.map((sel) => {
  const els = Array.from(document.querySelectorAll(sel));
  if (!els.length) { return { sel, n: 0, items: [], clip: null, bg: null }; }
  const out = { sel, n: els.length, items: [], clip: null, bg: null };
  els.forEach((el, idx) => {
    const cs = getComputedStyle(el);
    const item = { fs: cs.fontSize, lh: cs.lineHeight, fw: cs.fontWeight, rects: [] };
    if (sel !== 'body') {
      const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let n;
      while ((n = w.nextNode())) {
        if (!n.nodeValue.trim()) { continue; }
        const rg = document.createRange();
        rg.selectNodeContents(n);
        const rs = Array.from(rg.getClientRects()).filter((r) => r.width > 0 && r.height > 0);
        for (const r of rs) { item.rects.push(r.height); }
        if (idx === 0 && !out.clip && rs.length) {
          out.clip = { x: rs[0].left, y: rs[0].top, w: rs[0].width, h: rs[0].height };
          const b = bgOf(el);
          out.bg = [Math.round(b.r), Math.round(b.g), Math.round(b.b)];
        }
      }
    }
    out.items.push(item);
  });
  return out;
})
"""

JS_STYLES = JS_LIB + r"""
() => {
  const g = (sel, prop) => { const e = document.querySelector(sel); return e ? getComputedStyle(e)[prop] : null; };
  const root = getComputedStyle(document.documentElement);
  const vars = {};
  for (const n of ['--bg', '--surface', '--ink', '--ink-2', '--line', '--grid', '--accent', '--on-accent']) {
    vars[n] = root.getPropertyValue(n).trim();
  }
  const styles = {};
  const splitFns = (s) => s.split(/,(?![^(]*\))/).map((x) => x.trim()).filter((x) => x.length);
  for (const el of document.querySelectorAll('*')) {
    const cs = getComputedStyle(el);
    const durs = cs.transitionDuration.split(',').map((s) => parseFloat(s) * 1000);
    if (durs.some((d) => d > 0)) {
      const fns = splitFns(cs.transitionTimingFunction);
      fns.forEach((fn, i) => {
        if (durs[i % durs.length] > 0 && fn === 'linear') { styles.linearTransition = describe(el); }
      });
      durs.forEach((d) => {
        if (d > 0 && (d < 120 || d > 280)) { styles.badTransitionDuration = describe(el) + ' ' + d; }
      });
    }
    if (cs.animationName !== 'none') {
      const ad = parseFloat(cs.animationDuration) * 1000;
      if (cs.animationTimingFunction.trim() === 'linear') { styles.linearAnimation = describe(el); }
      if (ad < 120 || ad > 280) { styles.badAnimationDuration = describe(el) + ' ' + ad; }
    }
  }
  return {
    vars,
    bodyBg: g('body', 'backgroundColor'),
    chipTransitionDuration: g('.chip', 'transitionDuration'),
    chipTransitionTiming: g('.chip', 'transitionTimingFunction'),
    cardAnimationDuration: g('.card', 'animationDuration'),
    cardAnimationTiming: g('.card', 'animationTimingFunction'),
    svgTextSizes: Array.from(new Set(Array.from(document.querySelectorAll('#chart-line svg text, #chart-bar svg text'))
      .map((x) => getComputedStyle(x).fontSize))),
    violations: styles
  };
}
"""

JS_ECHARTS = JS_LIB + r"""
() => {
  const ec = window.echarts;
  const out = { version: ec ? ec.version : null,
                svg: document.querySelectorAll('#chart-line svg, #chart-bar svg').length,
                canvas: document.querySelectorAll('canvas').length,
                textLine: document.querySelectorAll('#chart-line svg text').length,
                textBar: document.querySelectorAll('#chart-bar svg text').length };
  const grab = (id) => {
    const el = document.getElementById(id);
    const chart = ec.getInstanceByDom(el);
    if (!chart) { return null; }
    const o = chart.getOption();
    if (!o || !o.series || !o.series.length || !o.xAxis) { return { empty: true, paths: [] }; }
    const box = el.getBoundingClientRect();
    const res = { empty: false, top: box.top, left: box.left, w: box.width, h: box.height,
                  anim: [o.animationDuration, o.animationEasing, o.animationDurationUpdate, o.animationEasingUpdate],
                  cats: o.xAxis[0].data,
                  axisLabelSizes: [o.yAxis[0].axisLabel.fontSize, o.xAxis[0].axisLabel.fontSize],
                  axisLineWidth: o.xAxis[0].axisLine.lineStyle.width,
                  splitLineWidth: o.yAxis[0].splitLine.lineStyle.width,
                  zero: chart.convertToPixel({ yAxisIndex: 0 }, 0),
                  series: o.series.map((s) => ({
                    name: s.name, type: s.type,
                    data: s.data.map((d) => (d && typeof d === 'object' ? d.value : d)),
                    lineWidth: s.lineStyle ? s.lineStyle.width : null,
                    markLineWidth: s.markLine ? s.markLine.lineStyle.width : null,
                    markLineType: s.markLine ? s.markLine.lineStyle.type : null
                  })),
                  paths: [] };
    const first = res.series[0].data;
    res.px = first.map((v, i) => chart.convertToPixel({ xAxisIndex: 0, yAxisIndex: 0 }, [i, v]));
    res.texts = Array.from(el.querySelectorAll('svg text')).map((x) => {
      const r = x.getBoundingClientRect();
      return { x: r.left + r.width / 2 - box.left, y: r.top + r.height / 2 - box.top, text: x.textContent.trim() };
    });
    res.paths = Array.from(el.querySelectorAll('svg path')).map((p) => {
      const r = p.getBoundingClientRect();
      const cs = getComputedStyle(p);
      return { x: r.left, y: r.top, w: r.width, h: r.height, fill: cs.fill, stroke: cs.stroke, d: p.getAttribute('d') || '' };
    });
    return res;
  };
  out.line = grab('chart-line');
  out.bar = grab('chart-bar');
  return out;
}
"""

JS_STYLE_ALL = r"""
(pairs) => pairs.map((pair) => {
  const els = Array.from(document.querySelectorAll(pair[0]));
  return { sel: pair[0], prop: pair[1], values: els.map((el) => getComputedStyle(el)[pair[1]]) };
})
"""

JS_TIP = r"""
(args) => {
  const chart = window.echarts.getInstanceByDom(document.getElementById(args.id));
  chart.dispatchAction({ type: 'showTip', seriesIndex: 0, dataIndex: args.index });
  return new Promise((resolve) => {
    requestAnimationFrame(() => requestAnimationFrame(() => {
      const tip = Array.from(document.getElementById(args.id).children).filter((d) => d.tagName === 'DIV').pop();
      const cs = tip ? getComputedStyle(tip) : null;
      const text = tip ? tip.textContent.replace(/\s+/g, ' ').trim() : '';
      const out = { text, radius: cs ? cs.borderTopLeftRadius : null, fontSize: cs ? cs.fontSize : null,
                    color: cs ? cs.color : null, bg: cs ? cs.backgroundColor : null };
      chart.dispatchAction({ type: 'hideTip' });
      resolve(out);
    }));
  });
}
"""

JS_TIP_HIDDEN = r"""
(id) => Array.from(document.getElementById(id).children).filter((d) => d.tagName === 'DIV')
  .every((d, i) => i === 0 || getComputedStyle(d).visibility === 'hidden' || getComputedStyle(d).display === 'none')
"""

JS_FOCUS = r"""
() => {
  const el = document.activeElement;
  if (!el || el === document.body) { return null; }
  const cs = getComputedStyle(el);
  return { cls: el.getAttribute('class'), text: el.textContent.trim(),
           style: cs.outlineStyle, width: cs.outlineWidth, color: cs.outlineColor };
}
"""

JS_IDLE = "() => document.getAnimations().filter((a) => a.playState === 'running').length === 0"
JS_READY = "() => window.__probe && window.__probe.line > 0 && window.__probe.bar > 0"
JS_PROBE = "() => ({ line: window.__probe.line, bar: window.__probe.bar })"
JS_ANIMLOG = "() => window.__animLog.slice()"

SETTLE_JS = r"""
(args) => {
  const h = (s) => {
    let x = 2166136261;
    for (let i = 0; i < s.length; i++) { x ^= s.charCodeAt(i); x = Math.imul(x, 16777619); }
    return (x >>> 0).toString(16) + ':' + s.length;
  };
  const sig = args.sels.map((s) => { const el = document.querySelector(s); return el ? h(el.innerHTML) : 'missing'; }).join('|');
  const now = performance.now();
  if (!window.__settle || window.__settle.sig !== sig) { window.__settle = { sig: sig, since: now }; }
  return (now - window.__settle.since) >= args.quiet;
}
"""


def parse_rgb(text):
    m = re.match(r"^rgba?\(([^)]+)\)$", (text or "").strip())
    if not m:
        return None
    parts = [float(x) for x in re.split(r"[ ,/]+", m.group(1).strip()) if x]
    return (parts[0], parts[1], parts[2])


def hex_to_rgb(value):
    h = value.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def wait_idle(page, timeout=10000):
    page.wait_for_function(JS_IDLE, polling=30, timeout=timeout)


def park(page):
    page.mouse.move(3, 3)
    page.evaluate("() => { if (document.activeElement && document.activeElement !== document.body) { document.activeElement.blur(); } }")
    wait_idle(page)


def wait_ready(page, timeout=20000):
    page.wait_for_function(JS_READY, polling=20, timeout=timeout)
    wait_idle(page)
    page.wait_for_timeout(120)


def click_and_wait(page, selector, timeout=12000):
    before = page.evaluate(JS_PROBE)
    page.click(selector)
    wait_idle(page)
    park(page)
    try:
        page.wait_for_function("b => window.__probe.line > b.line && window.__probe.bar > b.bar",
                               arg=before, polling=20, timeout=timeout)
    except Exception:
        page.wait_for_function(SETTLE_JS, arg={"sels": ["#chart-line", "#chart-bar"], "quiet": 500},
                               polling=50, timeout=timeout)
    wait_idle(page)
    page.wait_for_timeout(120)


def normalize(page, width, height):
    """截图前把视口高度加 1px 再恢复，让浏览器按最终布局重新栅格化，
    消除入场动画与之前状态留下的栅格差异，再做逐像素比对。"""
    page.set_viewport_size({"width": width, "height": height + 1})
    page.wait_for_timeout(80)
    page.set_viewport_size({"width": width, "height": height})
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    wait_idle(page)
    page.wait_for_timeout(150)


def click_empty(page, selector, group):
    """点完等这一组筛选按钮全部变为未选中（点击的直接结果），不依赖被测的空状态本身。"""
    page.click(selector)
    wait_idle(page)
    park(page)
    page.wait_for_function(
        "(g) => Array.from(document.querySelectorAll('#' + g + ' button.chip'))"
        ".every((b) => b.getAttribute('aria-pressed') === 'false')",
        arg=group, polling=20, timeout=8000)
    wait_idle(page)
    page.wait_for_timeout(120)


def small_shot(page, width=320):
    cdp = page.context.new_cdp_session(page)
    try:
        vw, vh = page.evaluate("() => [window.innerWidth, window.innerHeight]")
        scale = width / float(vw)
        res = cdp.send("Page.captureScreenshot", {
            "format": "png",
            "clip": {"x": 0, "y": 0, "width": vw, "height": vh, "scale": scale},
        })
        return base64.b64decode(res["data"])
    finally:
        cdp.detach()


def open_page(context, url):
    page = context.new_page()
    errors, requests = [], []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("request", lambda r: requests.append(r.url))
    page.add_init_script(INIT_SCRIPT)
    PAGE_ERRORS.append(errors)
    page.goto(url)
    page.wait_for_load_state("load")
    return page, errors, requests


def external_requests(requests, base):
    return [u for u in requests if not u.startswith(base) and not u.startswith("data:")]


# ------------------------------------------------------------------ A1–A6：验收条款自检

def check_a1():
    all_files = repo_files(False)
    files = sorted(str(p.relative_to(TASK)).replace(os.sep, "/") for p in all_files if TASK in p.parents)
    outside = sorted(str(p.relative_to(REPO)).replace(os.sep, "/") for p in all_files if TASK not in p.parents)
    missing = [f for f in FILE_LIST if f not in files]
    extra = [f for f in files if f not in FILE_LIST]
    root_extra = [f for f in outside if f != ".gitattributes"]
    ga = REPO / ".gitattributes"
    ga_ok = ga.is_file() and "* text=auto eol=lf" in ga.read_text(encoding="utf-8").splitlines()
    dirs = ["01-brief", "02-inputs", "03-reference", "04-rubric", "05-licenses", "tools"]
    dirs_ok = all((TASK / d).is_dir() for d in dirs)
    note = (" 已排除判定脚本自己的输出文件: " + " ".join(SKIPPED_OWN)) if SKIPPED_OWN else ""
    add("A1", "文件清单逐字", not missing and not extra and not root_extra and ga_ok and dirs_ok,
        "files=%d missing=%d extra=%d rootExtra=%d gitattributes=%d%s" % (
            len(files), len(missing), len(extra), len(root_extra), int(ga_ok), note))
    if missing:
        add("A1", "缺文件", False, " ".join(missing))
    if extra:
        add("A1", "多文件", False, " ".join(extra))
    if root_extra:
        add("A1", "仓库根目录只有 .gitattributes 与 task/", False,
            "rootExtra=%d %s" % (len(root_extra), " ".join(root_extra)))


def check_a2(brief, rubric):
    r_ids = brief["r_ids"]
    items = rubric["items"]
    groups = rubric["groups"]
    ok_groups = groups == [("视觉", 4), ("功能", 6), ("定量", 4)]
    ids = [it["id"] for it in items]
    ok_ids = ids == ["V1", "V2", "V3", "V4", "F1", "F2", "F3", "F4", "F5", "F6", "Q1", "Q2", "Q3", "Q4"]
    referenced = set()
    for it in items:
        referenced.update(it["refs"])
    ok_r = (r_ids == ["R%d" % i for i in range(1, 10)] and referenced == set(r_ids)
            and all(it["refs"] and all(r in r_ids for r in it["refs"]) for it in items))
    ok_fields = all(it["how"] and it["yes"] and it["no"] for it in items)
    add("A2", "R1–R9 与 rubric 双向对应",
        ok_groups and ok_ids and ok_r and ok_fields,
        "R=%d items=%d groups=%s Rcovered=%d fields=%d" % (
            len(r_ids), len(items), "/".join(str(g[1]) for g in groups), len(referenced & set(r_ids)),
            sum(1 for it in items if it["how"] and it["yes"] and it["no"])))


def check_a3():
    text = read_text(README_PATH) if README_PATH.is_file() else ""
    ok = True
    found = 0
    for cwd, command, path in README_COMMANDS:
        base = TASK if cwd == "task" else REPO
        exists = (base / path).exists()
        present = command in text
        found += int(present and exists)
        ok = ok and present and exists
    summary = "SUMMARY  total=%d pass=%d fail=0" % (len(ORDER), len(ORDER))
    ok = ok and summary in text
    add("A3", "README 指令在两种工作目录下都成立", ok,
        "commands=%d/%d summary=%d" % (found, len(README_COMMANDS), int(summary in text)))


def check_a4():
    text = read_text(LICENSE_PATH) if LICENSE_PATH.is_file() else ""
    readme = read_text(README_PATH) if README_PATH.is_file() else ""
    vendor_files = sorted(p for p in VENDOR.iterdir() if p.is_file()) if VENDOR.is_dir() else []
    ok = bool(vendor_files)
    details = []
    bundle = b""
    for p in vendor_files:
        raw = p.read_bytes()
        digest = hashlib.sha256(raw).hexdigest().upper()
        bundle = raw
        name_ok = p.name in text
        lic_ok = "Apache-2.0" in text and "Apache-2.0" in readme
        hash_ok = digest == ECHARTS_SHA256 and digest in text
        good = name_ok and lic_ok and hash_ok
        ok = ok and good
        details.append("%s name=%d lic=%d sha=%d" % (p.name, name_ok, lic_ok, hash_ok))
    echarts_vers = set(re.findall(r"ECharts (\d+\.\d+\.\d+)", text)) | set(re.findall(r"ECharts (\d+\.\d+\.\d+)", readme))
    zrender_vers = set(re.findall(r"zrender (\d+\.\d+\.\d+)", text))
    bundle_ok = (b'version="%s"' % ECHARTS_VERSION.encode() in bundle
                 and b'zrender:"%s"' % ZRENDER_VERSION.encode() in bundle)
    ver_ok = echarts_vers == {ECHARTS_VERSION} and zrender_vers == {ZRENDER_VERSION} and bundle_ok
    ok = ok and ver_ok

    def section_hash(start, end):
        m = re.search(re.escape(start) + r"\n\n(.*?)\n\n" + re.escape(end), text, re.S)
        return hashlib.sha256(m.group(1).rstrip("\n").encode("utf-8")).hexdigest().upper() if m else ""

    apache = section_hash("以下为 ECharts 5.5.1 随附的许可证全文。", "以下为 d3 衍生代码")
    d3 = section_hash("以下为 d3 衍生代码（力导向布局）的许可证全文。", "以下为 zrender 的许可证全文。")
    zr = section_hash("以下为 zrender 的许可证全文。", "## 6. 授权")
    full_ok = apache == APACHE_SHA256 and d3 == D3_SHA256 and zr == ZRENDER_SHA256
    ok = ok and full_ok
    add("A4", "vendor 每个外部文件有来源、版本与许可证", ok,
        "vendor=%d %s versions=%d apacheText=%d d3Text=%d zrenderText=%d" % (
            len(vendor_files), " ".join(details), int(ver_ok), int(apache == APACHE_SHA256),
            int(d3 == D3_SHA256), int(zr == ZRENDER_SHA256)))


def check_a5():
    brief = read_text(BRIEF_PATH) if BRIEF_PATH.is_file() else ""
    html = read_text(INDEX) if INDEX.is_file() else ""
    title = re.search(r"<title>(.*?)</title>", html, re.S)
    title = title.group(1).strip() if title else ""
    h1 = re.search(r"<h1>(.*?)</h1>", html, re.S)
    h1 = h1.group(1).strip() if h1 else ""
    topic = re.search(r"## 1\. 选题(.*?)## 2\.", brief, re.S)
    topic = topic.group(1) if topic else ""
    keys = ["销售分析", "Visual Coding 数据看板", "困难"]
    ok_topic = all(k in topic for k in keys)
    ok_title = all(k in title for k in keys)
    ok_h1 = h1 == "门店销售分析看板"
    add("A5", "选题段与页面标题的场景、题型、难度吻合", ok_topic and ok_title and ok_h1,
        "brief=%d title=%d h1=%d" % (int(ok_topic), int(ok_title), int(ok_h1)))


def check_a6(header, rows):
    ok = True
    notes = []
    dates = all_dates(rows)
    cities = city_order(rows)
    channels = channel_order(rows)
    keys = {(r["date"], r["city"], r["channel"]) for r in rows}
    shape_ok = (header == CSV_HEADER and len(rows) == 810 and len(dates) == 45 and len(cities) == 6
                and len(channels) == 3 and len(keys) == 810
                and all(len([1 for r in rows if r["date"] == d]) == 18 for d in dates))
    ok = ok and shape_ok
    notes.append("rows=%d dates=%d cities=%d channels=%d" % (len(rows), len(dates), len(cities), len(channels)))
    o_min, o_max = min(r["orders"] for r in rows), max(r["orders"] for r in rows)
    g_min, g_max = min(r["gross"] for r in rows), max(r["gross"] for r in rows)
    range_ok = 8 <= o_min and o_max <= 260 and 150000 <= g_min and g_max <= 8500000
    ok = ok and range_ok
    notes.append("orders=%d-%d gross=%d-%d" % (o_min, o_max, g_min, g_max))
    over = [r for r in rows if r["refund"] > 0.08 * r["gross"]]
    over_dates = {}
    for r in over:
        over_dates[r["date"]] = over_dates.get(r["date"], 0) + 1
    neg = [r for r in rows if net_cents(r) < 0]
    batch_ok = (over_dates == BATCH_DATES and all(r["channel"] == "团购" for r in over)
                and len(neg) == len(over))
    ok = ok and batch_ok
    notes.append("refund>8%%=%d neg=%d" % (len(over), len(neg)))
    lic = read_text(LICENSE_PATH) if LICENSE_PATH.is_file() else ""
    doc_ok = ("orders 实际 %d–%d" % (o_min, o_max)) in lic and ("gross_cents 实际 %d–%d" % (g_min, g_max)) in lic
    ok = ok and doc_ok
    notes.append("doc=%d" % int(doc_ok))
    # 子进程固定 UTF-8 输出、禁止写字节码；读完再解码，stderr 必须为空
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.Popen([sys.executable, str(TASK / "tools" / "build_sales.py"), "--check"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    out_b, err_b = proc.communicate(timeout=120)
    out_t = out_b.decode("utf-8", "replace")
    err_t = err_b.decode("utf-8", "replace")
    gen_ok = proc.returncode == 0 and not err_t.strip() and "OK" in out_t
    ok = ok and gen_ok
    notes.append("gen=%d" % int(gen_ok))
    bad = []
    for p in repo_files(True):
        rel = str(p.relative_to(REPO)).replace(os.sep, "/")
        raw = p.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf") or b"\r" in raw:
            bad.append(rel + " 编码")
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            bad.append(rel + " 编码")
            continue
        if rel == "task/04-rubric/check.py":
            continue
        for pat in TEXT_BAD_PATTERNS:
            if re.search(pat, text):
                bad.append(rel + " 命中 " + pat)
                break
    ok = ok and not bad
    notes.append("textBad=%d" % len(bad))
    add("A6", "数据区间、生成物同步与文本卫生", ok, " ".join(notes))
    if bad:
        add("A6", "文本问题", False, " ".join(bad[:6]))


# ------------------------------------------------------------------ 浏览器判据

class Browser:
    def __init__(self, pw, rows):
        self.pw = pw
        self.rows = rows
        try:
            self.browser = pw.chromium.launch()
        except Exception as exc:
            raise Skip("浏览器无法启动（%s）：playwright install chromium" % type(exc).__name__)
        self.cities = city_order(rows)
        self.channels = channel_order(rows)

    def close(self):
        self.browser.close()

    def context(self, w, h):
        return self.browser.new_context(viewport={"width": w, "height": h})

    # ---- 视觉

    def layout(self, page, label):
        snap = page.evaluate(JS_SNAP)
        blocks = snap["blocks"]
        vw, vh = snap["vw"], snap["vh"]
        inside = sum(1 for b in blocks if b and b["visible"] and b["x"] >= -0.01 and b["y"] >= -0.01
                     and b["x"] + b["w"] <= vw + 0.01 and b["y"] + b["h"] <= vh + 0.01)
        overlaps = 0
        for i in range(len(blocks)):
            for j in range(i + 1, len(blocks)):
                a, b = blocks[i], blocks[j]
                if not a or not b:
                    continue
                iw = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
                ih = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
                if iw > 0.01 and ih > 0.01:
                    overlaps += 1
        ok = snap["sw"] <= snap["cw"] and inside == len(BLOCKS) and overlaps == 0
        add("V1", label, ok, "sw=%d cw=%d inside=%d/%d overlap=%d" % (
            snap["sw"], snap["cw"], inside, len(BLOCKS), overlaps))
        return snap

    def reference(self, snap, ref):
        rects = ref["rects"]
        ids = [i for i in REF_IDS if i in rects]
        sel = {"filters": 0, "cards": 1, "panel-line": 2, "panel-bar": 3,
               "card-net": None, "card-orders": None, "card-aov": None, "card-refund": None}
        max_diff = 0.0
        matched = 0
        for i in ids:
            rx, ry, rw, rh = rects[i]
            if sel[i] is not None:
                b = snap["blocks"][sel[i]]
                bx, by, bw, bh = b["x"], b["y"], b["w"], b["h"]
            else:
                idx = ["card-net", "card-orders", "card-aov", "card-refund"].index(i)
                bx = snap["cards_x"][idx]
                by, bw, bh = snap["cards_y"], snap["cards_w"], snap["cards_h"]
            diff = max(abs(bx - rx), abs(by - ry), abs(bw - rw), abs(bh - rh))
            max_diff = max(max_diff, diff)
            matched += int(diff <= 1.0)
        exp = expected_cards(select(self.rows, 45))
        samples = [fmt_cents(exp["net"]), fmt_int(exp["orders"]),
                   fmt_aov(exp["aov_cents"]), fmt_rate(exp["ratio"])]
        sample_ok = all(s in ref["texts"] for s in samples)
        ok = matched == len(REF_IDS) and len(ids) == len(REF_IDS) and sample_ok and ref["viewBox"] == "0 0 1440 900"
        add("V1", "参考图", ok, "rects=%d/%d maxDiff=%.2f samples=%d/4" % (
            matched, len(REF_IDS), max_diff, sum(1 for s in samples if s in ref["texts"])))
        # 参考图自洽：折线在零线下方有拐点，负净额红点落在折线上
        dot = ref["dots"][0] if len(ref["dots"]) == 1 else None
        zero_y = ref["zero_y"]
        on_line = bool(dot) and any(abs(px - dot[0]) <= 1.0 and abs(py - dot[1]) <= 1.0
                                   for px, py in ref["polyline"])
        below = zero_y is not None and any(py > zero_y for _px, py in ref["polyline"])
        add("V1", "参考图自洽", on_line and below, "dot=%s onLine=%d belowZero=%d" % (
            ("%.0f,%.0f" % dot) if dot else "-", int(on_line), int(below)))

    def text_audit(self, page, label, brief, marks, full=False, first=False):
        a = page.evaluate(JS_TEXT_AUDIT)
        small = small_shot(page)
        _w, _h, std, blue = image_stats(small)
        ok = a["minEdge"] >= 14.0 and a["maxOv"] <= 0.32 and std >= 4.5 and a["count"] > 0
        add("V2", label, ok, "texts=%d minEdge=%.1f maxOverlap=%.3f std=%.2f" % (
            a["count"], a["minEdge"], a["maxOv"], std))
        if first:
            aux = brief["ladder"].get("辅助文字", {}).get("fs", 13)
            add("V3", "文字两态", a["texture"] == 0 and a["minFont"] >= aux,
                "texture=%d minFont=%.0fpx" % (a["texture"], a["minFont"]))
        add("V4", label, blue < 0.12 and a["contrastFails"] == 0,
            "bluePurple=%.4f minContrast=%.2f contrastFails=%d" % (blue, a["minRatio"], a["contrastFails"]))
        p = page.evaluate(JS_PALETTE, [v for _k, v in COLOR_VARS])
        ca = p["chartAccent"]
        add("V4", label + " 强调色标记", (ca["line"], ca["bar"]) == marks,
            "line=%d/%d bar=%d/%d" % (ca["line"], marks[0], ca["bar"], marks[1]))
        if full:
            kv = brief["kv"]
            var_ok = all((p["vars"].get(var) or "").lower() == (kv.get(key) or "").lower() for key, var in COLOR_VARS)
            ok_p = var_ok and not p["offenders"] and not p["accentBad"]
            add("V4", label + " 配色", ok_p, "checked=%d offenders=%d accent=%d accentBad=%d" % (
                p["checked"], len(p["offenders"]), p["accentCount"], len(p["accentBad"])))
        if first:
            kv = brief["kv"]
            page.keyboard.press("Tab")
            page.wait_for_timeout(80)
            f = page.evaluate(JS_FOCUS)
            page.evaluate("() => document.activeElement && document.activeElement.blur()")
            wait_idle(page)
            focus_ok = (bool(f) and f["cls"] == "chip" and f["style"] == kv.get("焦点框线型")
                        and f["width"] == kv.get("焦点框宽度")
                        and f["color"] == "rgb(%d, %d, %d)" % hex_to_rgb(kv.get("焦点框颜色", "#000000")))
            add("V4", "键盘焦点框", focus_ok,
                "style=%s width=%s color=%s" % (f["style"] if f else "-", f["width"] if f else "-",
                                                f["color"] if f else "-"))
        return a

    def styles(self, page, label, brief):
        kv = brief["kv"]
        ladder = brief["ladder"]
        sels = []
        for _level, group in TYPE_LEVELS:
            sels.extend(group)
        measured = page.evaluate(JS_LADDER, sels)
        by_sel = {m["sel"]: m for m in measured}
        problems = []
        min_ratio = 9.0
        counted = 0
        for level, group in TYPE_LEVELS:
            spec = ladder.get(level)
            if not spec:
                problems.append(level + " 缺规范")
                continue
            for sel in group:
                m = by_sel.get(sel)
                if not m or not m.get("n"):
                    problems.append(sel + " 缺元素")
                    continue
                for item in m["items"]:
                    counted += 1
                    if (item["fs"] != "%dpx" % spec["fs"] or item["lh"] != "%dpx" % spec["lh"]
                            or item["fw"] != spec["fw"]):
                        problems.append("%s %s/%s/%s" % (sel, item["fs"], item["lh"], item["fw"]))
                    for h in item["rects"]:
                        min_ratio = min(min_ratio, h / float(spec["fs"]))
                        if h < 0.98 * spec["fs"]:
                            problems.append("%s 字高 %.1f" % (sel, h))
        st = page.evaluate(JS_STYLES)
        want_fs = "%dpx" % ladder.get("辅助文字", {}).get("fs", 0)
        if st["svgTextSizes"] != [want_fs]:
            problems.append("坐标轴标签字号 %s" % "/".join(st["svgTextSizes"]))
        measured_styles = page.evaluate(JS_STYLE_ALL, [[sel, prop] for _key, sel, prop in STYLE_CHECKS])
        style_count = 0
        for (key, sel, prop), m in zip(STYLE_CHECKS, measured_styles):
            want = kv.get(key)
            style_count += len(m["values"])
            bad = [v for v in m["values"] if v != want]
            if bad or not m["values"]:
                problems.append("%s %s=%s(应为 %s, %d/%d 个不符)" % (
                    sel, prop, bad[0] if bad else "无元素", want, len(bad), len(m["values"])))
        for key, var in COLOR_VARS:
            if (st["vars"].get(var) or "").lower() != (kv.get(key) or "").lower():
                problems.append("%s=%s" % (var, st["vars"].get(var)))
        if st["bodyBg"] != "rgb(%d, %d, %d)" % hex_to_rgb(kv.get("页面底色", "#000000")):
            problems.append("body 背景 " + str(st["bodyBg"]))
        for key in st["violations"]:
            problems.append(key + " " + str(st["violations"][key]))
        motion = []
        for key, sel, dur_prop, fn_prop in (("状态过渡", ".chip", "chipTransitionDuration", "chipTransitionTiming"),
                                           ("入场动画", ".card", "cardAnimationDuration", "cardAnimationTiming")):
            want = kv.get(key, "")
            m = re.match(r"^(\d+)ms (.+)$", want)
            if not m:
                problems.append(key + " 规范写法")
                continue
            want_ms, want_fn = int(m.group(1)), m.group(2)
            durs = [float(x.strip().rstrip("s")) * 1000 for x in (st[dur_prop] or "").split(",") if x.strip()]
            fns = [x.strip() for x in re.split(r",(?![^(]*\))", st[fn_prop] or "") if x.strip()]
            if durs != [float(want_ms)] * len(durs) or fns != [want_fn] * len(fns):
                problems.append("%s %s %s" % (key, st[dur_prop], st[fn_prop]))
            motion.append("%s=%dms" % (key, want_ms))
        add("V3", label + " 计算样式", not problems,
            "levels=%d elements=%d styleValues=%d minHeightRatio=%.3f %s problems=%d%s" % (
                len(ladder), counted, style_count, min_ratio if min_ratio < 9 else 0.0, " ".join(motion),
                len(problems), (" " + " ".join(problems[:4])) if problems else ""))
        ink = page.evaluate(JS_LADDER, INK_TARGETS)
        ink_notes = []
        ink_ok = True
        for m in ink:
            spec = None
            for level, group in TYPE_LEVELS:
                if m["sel"] in group:
                    spec = ladder.get(level)
            if not m.get("clip") or not spec:
                ink_ok = False
                ink_notes.append(m["sel"] + " 缺")
                continue
            c = m["clip"]
            clip = {"x": max(0, math.floor(c["x"]) - 2), "y": max(0, math.floor(c["y"]) - 2),
                    "width": math.ceil(c["w"]) + 4, "height": math.ceil(c["h"]) + 4}
            png = page.screenshot(clip=clip, type="png")
            ih = ink_height(png, m["bg"])
            ratio = ih / float(spec["fs"])
            ink_notes.append("%s=%d(%.2f)" % (m["sel"].split()[-1], ih, ratio))
            if ratio < 0.60:
                ink_ok = False
        add("V3", label + " 像素字墨", ink_ok, " ".join(ink_notes))
        return st

    def echarts(self, page):
        return page.evaluate(JS_ECHARTS)

    def line_points(self, ec):
        ink = "rgb(%d, %d, %d)" % hex_to_rgb("#1C1917")
        for p in ec["line"]["paths"]:
            if p["stroke"] == ink and p["fill"] == "rgba(0, 0, 0, 0)" and p["d"].count("L") >= 2:
                return [(float(x), float(y)) for _c, x, y in re.findall(r"([ML])\s*(-?[\d.]+)\s+(-?[\d.]+)", p["d"])]
        return []

    # ---- 定量

    def cards_against(self, snap, exp, label):
        """四张指标卡与 CSV 重算值逐字比对（客单价、退款率按与页面相同的四舍五入规则先算成字符串）。"""
        c = snap["cards"]
        net_ok = c["net"] == fmt_cents(exp["net"])
        orders_ok = c["orders"] == fmt_int(exp["orders"])
        aov_ok = c["aov"] == fmt_aov(exp["aov_cents"])
        rate_ok = c["refund"] == fmt_rate(exp["ratio"])
        units_ok = snap["units"] == ["元", "单", "元", "%"]
        add("Q1", label, net_ok and units_ok, "page=%s csv=%s" % (c["net"], fmt_cents(exp["net"])))
        add("Q2", label, orders_ok and aov_ok, "orders page=%s csv=%s | aov page=%s csv=%s" % (
            c["orders"], fmt_int(exp["orders"]), c["aov"], fmt_aov(exp["aov_cents"])))
        add("Q3", label, rate_ok, "rate page=%s csv=%s" % (c["refund"], fmt_rate(exp["ratio"])))
        return net_ok and orders_ok and aov_ok and rate_ok and units_ok

    def line_points(self, ec):
        ink = "rgb(%d, %d, %d)" % hex_to_rgb("#1C1917")
        for p in ec["line"]["paths"]:
            if p["stroke"] == ink and p["fill"] == "rgba(0, 0, 0, 0)" and p["d"].count("L") >= 2:
                return [(float(x), float(y)) for _c, x, y in re.findall(r"([ML])\s*(-?[\d.]+)\s+(-?[\d.]+)", p["d"])]
        return []

    def values_against(self, chart, expected, label, cid):
        """把图里的取值与 CSV 重算值逐点比对（折线给 (日期, 分) 列表，柱状图给 (城市, 分) 列表）。"""
        if chart.get("empty"):
            add(cid, label, False, "图为空")
            return False
        vals = chart["series"][0]["data"]
        diffs = [abs(v - c / 100.0) for v, (_k, c) in zip(vals, expected)] if len(vals) == len(expected) else [9.9]
        max_diff = max(diffs)
        ok = len(vals) == len(expected) and max_diff <= 0.005
        add(cid, label, ok, "points=%d maxDiff=%.4f" % (len(vals), max_diff))
        return ok

    def line_against(self, ec, exp_daily, label, ids=("Q3",)):
        line = ec["line"]
        if line.get("empty"):
            add(ids[0], label, False, "折线为空")
            return False
        vals = line["series"][0]["data"]
        cats = line["cats"]
        n_ok = len(vals) == len(exp_daily) and len(cats) == len(exp_daily)
        cat_ok = n_ok and all(c == d[5:] for c, (d, _cents) in zip(cats, exp_daily))
        diffs = [abs(v - c / 100.0) for v, (_d, c) in zip(vals, exp_daily)] if n_ok else [9.9]
        max_diff = max(diffs)
        ok = n_ok and cat_ok and max_diff <= 0.005
        add(ids[0], label, ok, "points=%d cats=%d maxDiff=%.4f" % (len(vals), len(cats), max_diff))
        if ids[0] == "Q3":
            want = [d[5:] for d, _cents in exp_daily]
            got = [x["text"] for x in sorted([x for x in (line.get("texts") or [])
                                              if x["y"] > line["h"] - 30 and x["x"] >= 70], key=lambda x: x["x"])]
            idx = [want.index(g) for g in got if g in want]
            labels_ok = (bool(got) and len(idx) == len(got) and idx == sorted(set(idx))
                         and idx[0] == 0 and idx[-1] == len(want) - 1)
            add("Q3", "轴标签", labels_ok, "labels=%d first=%s last=%s" % (
                len(got), got[0] if got else "-", got[-1] if got else "-"))
        return ok

    def bar_against(self, ec, exp_cities, label):
        bar = ec["bar"]
        if bar.get("empty"):
            add("Q4", label, False, "柱状图为空")
            return False
        cats = bar["cats"]
        vals = bar["series"][0]["data"]
        ok = cats == [c for c, _v in exp_cities]
        diffs = [abs(v - x / 100.0) for v, (_c, x) in zip(vals, exp_cities)] if len(vals) == len(exp_cities) else [9.9]
        max_diff = max(diffs)
        ok = ok and max_diff <= 0.005
        add("Q4", label, ok, "cats=%s maxDiff=%.4f" % ("/".join(cats), max_diff))
        got = [x["text"] for x in sorted([x for x in (bar.get("texts") or [])
                                          if x["y"] > bar["h"] - 30 and x["x"] >= 70], key=lambda x: x["x"])]
        add("Q4", label + " 类目标签", got == [c for c, _v in exp_cities], "labels=%s" % "/".join(got))
        return ok


# ------------------------------------------------------------------ 主流程

def run_browser_checks(pw, rows, brief, ref):
    b = Browser(pw, rows)
    try:
        # ---------------- 页面 A：file://，1440×900
        ctx = b.context(1440, 900)
        page, errors, requests = open_page(ctx, INDEX.resolve().as_uri())
        wait_ready(page)
        base_file = REF.resolve().as_uri()
        snap = b.layout(page, "1440x900")
        add("V2", "PNG 解码自检", png_selftest(), "五种滤波器往返=%d" % int(png_selftest()))
        snap["cards_x"] = page.evaluate("() => Array.from(document.querySelectorAll('.card')).map(e => e.getBoundingClientRect().left)")
        snap["cards_y"] = page.evaluate("() => document.querySelector('.card').getBoundingClientRect().top")
        snap["cards_w"] = page.evaluate("() => document.querySelector('.card').getBoundingClientRect().width")
        snap["cards_h"] = page.evaluate("() => document.querySelector('.card').getBoundingClientRect().height")
        b.reference(snap, ref)
        b.text_audit(page, "1440x900 初始", brief, expected_neg_marks(rows, 45), full=True, first=True)
        b.styles(page, "1440x900", brief)
        normalize(page, 1440, 900)
        shot0 = page.screenshot(type="png")
        ec = b.echarts(page)

        ext = external_requests(requests, base_file)
        f1_file = (not errors and not ext and ec["version"] == ECHARTS_VERSION and ec["svg"] == 2 and ec["canvas"] == 0
                   and ec["textLine"] > 0 and ec["textBar"] > 0 and snap["dataRows"] == len(rows))
        add("F1", "file://", f1_file, "errors=%d external=%d echarts=%s svg=%d canvas=%d text=%d/%d rows=%d" % (
            len(errors), len(ext), ec["version"], ec["svg"], ec["canvas"], ec["textLine"], ec["textBar"], snap["dataRows"]))

        # 默认状态：定量
        sel = select(rows, 45)
        b.cards_against(snap, expected_cards(sel), "默认")
        exp_daily = expected_daily(rows, 45, sel)
        b.line_against(ec, exp_daily, "默认")
        exp_cities = expected_cities(rows, 45, sel)
        b.bar_against(ec, exp_cities, "默认")

        # 折线渲染位置：首点、负净额点、末点
        pts = b.line_points(ec)
        neg_idx = [i for i, (_d, c) in enumerate(exp_daily) if c < 0]
        sample_idx = sorted({0, len(exp_daily) - 1} | set(neg_idx[:1]))
        worst = 0.0
        ok_pts = len(pts) == len(exp_daily)
        if ok_pts:
            for i in sample_idx:
                px = ec["line"]["px"][i]
                worst = max(worst, abs(pts[i][0] - px[0]), abs(pts[i][1] - px[1]))
        add("Q3", "渲染位置", ok_pts and worst <= 1.5,
            "pathPoints=%d sampled=%s maxDiff=%.2f" % (len(pts), "/".join(str(i) for i in sample_idx), worst))

        # 提示框
        tip_ok = False
        tip_note = "无负净额点"
        if neg_idx:
            i = neg_idx[0]
            tip = page.evaluate(JS_TIP, {"id": "chart-line", "index": i})
            want = exp_daily[i][0] + "净销售额 " + fmt_cents(exp_daily[i][1]) + " 元"
            tip_style_ok = (tip["radius"] == brief["kv"].get("提示框圆角") and tip["fontSize"] == "13px"
                            and tip["color"] == "rgb(%d, %d, %d)" % hex_to_rgb(brief["kv"]["墨色"])
                            and tip["bg"] == "rgb(%d, %d, %d)" % hex_to_rgb(brief["kv"]["面板底色"]))
            tip_ok = tip["text"] == want and tip_style_ok
            tip_note = "tip=%s csv=%s style=%d" % (tip["text"], want, int(tip_style_ok))
            page.wait_for_function(JS_TIP_HIDDEN, arg="chart-line", polling=30, timeout=5000)
            wait_idle(page)
            page.wait_for_timeout(120)
        add("Q3", "提示框", tip_ok, tip_note)

        # 负净额：折线
        line = ec["line"]
        accent = "rgb(%d, %d, %d)" % hex_to_rgb(brief["kv"]["强调色"])
        ink = "rgb(%d, %d, %d)" % hex_to_rgb(brief["kv"]["墨色"])
        ink2 = "rgb(%d, %d, %d)" % hex_to_rgb(brief["kv"]["次级文字"])
        markers = [p for p in line["paths"] if p["fill"] == accent and 1 < p["w"] <= 14 and 1 < p["h"] <= 14]
        neg_vals = [c / 100.0 for _d, c in exp_daily if c < 0]
        ok_neg = len(markers) == len(neg_vals) and len(neg_vals) > 0
        worst = 0.0
        for m, i in zip(markers, neg_idx):
            px = line["px"][i]
            cx, cy = m["x"] + m["w"] / 2.0, m["y"] + m["h"] / 2.0
            worst = max(worst, abs(cx - (line["left"] + px[0])), abs(cy - (line["top"] + px[1])))
        below = 0.0
        if pts and neg_vals:
            below = max(p[1] for p in pts) - line["zero"]
        zero_lines = [p for p in line["paths"] if p["stroke"] == ink2 and p["h"] <= 1.5 and p["w"] > 100
                      and abs((p["y"] - line["top"]) - line["zero"]) <= 1.5]
        zero_labels = [x for x in (line.get("texts") or []) if x["text"] == "0" and x["x"] < 76]
        zero_ok = (len(zero_lines) == 1 and len(zero_labels) == 1
                   and abs(zero_labels[0]["y"] - line["zero"]) <= 4.0
                   and line["series"][0]["markLineType"] == brief["kv"].get("零线样式"))
        add("F6", "折线负净额", ok_neg and worst <= 1.5 and below > 0 and zero_ok,
            "negDays=%d markers=%d maxDiff=%.2f belowZero=%.1f zeroLine=%d zeroLabel=%d type=%s" % (
                len(neg_vals), len(markers), worst, below, len(zero_lines), len(zero_labels),
                line["series"][0]["markLineType"]))

        # F2：时间范围（每个档位都比折线与柱状图取值）
        seq = []
        ok_range = True
        for days in (7, 14, 30, 45):
            click_and_wait(page, '#range-group button[data-days="%d"]' % days)
            s = page.evaluate(JS_SNAP)
            e = b.echarts(page)
            want_dates = window_dates(rows, days)
            got = e["line"]["cats"] if not e["line"].get("empty") else []
            pressed = [d for d, p in s["range"] if p == "true"]
            sel_d = select(rows, days)
            ok_range = ok_range and (len(got) == days and got[0] == want_dates[0][5:]
                                     and got[-1] == want_dates[-1][5:] and pressed == [str(days)])
            ok_range = b.values_against(e["line"], expected_daily(rows, days, sel_d),
                                        "%d天折线" % days, "F2") and ok_range
            ok_range = b.values_against(e["bar"], expected_cities(rows, days, sel_d),
                                        "%d天柱状图" % days, "F2") and ok_range
            seq.append("%d->%d" % (days, len(got)))
            if days == 7:
                b.text_audit(page, "1440x900 近7天", brief, expected_neg_marks(rows, 7), full=True)
        add("F2", "时间范围切档", ok_range, " ".join(seq))

        # F3：城市多选（指标卡、折线取值、柱状图取值一起比）
        f3_ok = True
        notes = []
        unchecked = set()
        for off in (["蓁湾市"], ["葳湾市", "葳岭市", "汀霭市"]):
            for city in off:
                click_and_wait(page, '#city-group button[data-city="%s"]' % city)
            unchecked.update(off)
            s = page.evaluate(JS_SNAP)
            e = b.echarts(page)
            left = [c for c in b.cities if c not in unchecked]
            sel_c = select(rows, 45, cities=left)
            exp_c = expected_cards(sel_c)
            cat = e["bar"]["cats"]
            ok_cards = (s["cards"]["net"] == fmt_cents(exp_c["net"]) and s["cards"]["orders"] == fmt_int(exp_c["orders"])
                        and s["cards"]["aov"] == fmt_aov(exp_c["aov_cents"])
                        and s["cards"]["refund"] == fmt_rate(exp_c["ratio"]))
            ok_line = b.values_against(e["line"], expected_daily(rows, 45, sel_c), "%d城折线" % len(left), "F3")
            ok_bar = (b.values_against(e["bar"], expected_cities(rows, 45, sel_c), "%d城柱状图" % len(left), "F3")
                      and all(c not in cat for c in off))
            m = re.search(r"· (\d+) 个城市 · (\d+) 条渠道", s["scope"])
            ok_scope = bool(m) and (int(m.group(1)), int(m.group(2))) == (len(left), 3)
            ok_pressed = sorted(c for c, p in s["cities"] if p == "true") == sorted(left)
            f3_ok = f3_ok and ok_cards and ok_bar and ok_line and ok_scope and ok_pressed
            notes.append("%d城 net=%s bars=%d" % (len(left), s["cards"]["net"], len(cat)))
        add("F3", "城市多选联动", f3_ok, " ".join(notes))

        # 回到六城，只留线上，再切 14 天
        click_and_wait(page, "#city-all")
        click_and_wait(page, '#channel-group button[data-channel="门店"]')
        click_and_wait(page, '#channel-group button[data-channel="团购"]')
        s = page.evaluate(JS_SNAP)
        e = b.echarts(page)
        sel_o = select(rows, 45, channels=["线上"])
        exp_o = expected_cards(sel_o)
        only_online = (s["cards"]["net"] == fmt_cents(exp_o["net"]) and s["cards"]["orders"] == fmt_int(exp_o["orders"])
                       and s["cards"]["aov"] == fmt_aov(exp_o["aov_cents"])
                       and s["cards"]["refund"] == fmt_rate(exp_o["ratio"])
                       and [c for c, p in s["channels"] if p == "true"] == ["线上"])
        line_ok = b.line_against(e, expected_daily(rows, 45, sel_o), "只留线上", ids=("F4",))
        bar_ok = b.values_against(e["bar"], expected_cities(rows, 45, sel_o), "只留线上柱状图", "F4")
        add("F4", "只留线上", only_online and line_ok and bar_ok,
            "net=%s csv=%s bars=%d" % (s["cards"]["net"], fmt_cents(exp_o["net"]), len(e["bar"]["cats"])))
        click_and_wait(page, '#range-group button[data-days="14"]')
        e = b.echarts(page)
        s = page.evaluate(JS_SNAP)
        sel_o14 = select(rows, 14, channels=["线上"])
        f4_14 = (len(e["line"]["cats"]) == 14
                 and b.line_against(e, expected_daily(rows, 14, sel_o14), "线上14天", ids=("F4",))
                 and b.values_against(e["bar"], expected_cities(rows, 14, sel_o14), "线上14天柱状图", "F4")
                 and s["scope"].startswith(window_dates(rows, 14)[0]))
        add("F4", "线上且近14天", f4_14, "points=%d scope=%s" % (len(e["line"]["cats"]), s["scope"]))
        b.text_audit(page, "1440x900 线上14天", brief, expected_neg_marks(rows, 14, channels=["线上"]), full=True)

        # F5：清空城市 → 空状态 → 全选回到初始
        click_empty(page, "#city-none", "city-group")
        s = page.evaluate(JS_SNAP)
        e = b.echarts(page)
        empty_text_ok = s["empty"]["lineText"] == EMPTY_TEXT and s["empty"]["lineText"] == s["empty"]["barText"]
        empty_ok = (all(v == "—" for v in s["cards"].values()) and s["chartHidden"]["line"] and s["chartHidden"]["bar"]
                    and not s["empty"]["line"] and not s["empty"]["bar"] and empty_text_ok
                    and s["scope"] == "未选择城市或渠道" and all(p == "false" for _c, p in s["cities"])
                    and e["line"].get("empty") and e["bar"].get("empty"))
        add("F5", "清空城市", empty_ok, "cards=%s hidden=%s/%s empty=%s/%s data=%s/%s" % (
            "/".join(s["cards"].values()), int(s["chartHidden"]["line"]), int(s["chartHidden"]["bar"]),
            int(not s["empty"]["line"]), int(not s["empty"]["bar"]),
            int(bool(e["line"].get("empty"))), int(bool(e["bar"].get("empty")))))
        b.text_audit(page, "1440x900 清空", brief, (0, 0), full=True)

        click_and_wait(page, "#city-all")
        click_and_wait(page, '#range-group button[data-days="45"]')
        click_and_wait(page, '#channel-group button[data-channel="门店"]')
        click_and_wait(page, '#channel-group button[data-channel="团购"]')
        park(page)
        normalize(page, 1440, 900)
        shot_back = page.screenshot(type="png")
        same_back, diff_back = frames_match(shot0, shot_back)
        add("F5", "返回初始", same_back, "mismatch=%.6f" % diff_back)

        # F5：取消全部渠道 → 空状态 → 再选回三条渠道
        for ch in b.channels[:-1]:
            click_and_wait(page, '#channel-group button[data-channel="%s"]' % ch)
        click_empty(page, '#channel-group button[data-channel="%s"]' % b.channels[-1], "channel-group")
        s = page.evaluate(JS_SNAP)
        e = b.echarts(page)
        ch_empty_ok = (all(v == "—" for v in s["cards"].values()) and s["chartHidden"]["line"]
                       and s["chartHidden"]["bar"] and not s["empty"]["line"] and not s["empty"]["bar"]
                       and s["empty"]["lineText"] == EMPTY_TEXT and s["empty"]["barText"] == EMPTY_TEXT
                       and s["scope"] == "未选择城市或渠道" and all(p == "false" for _c, p in s["channels"])
                       and e["line"].get("empty") and e["bar"].get("empty"))
        add("F5", "清空渠道", ch_empty_ok, "cards=%s hidden=%s/%s empty=%s/%s data=%s/%s" % (
            "/".join(s["cards"].values()), int(s["chartHidden"]["line"]), int(s["chartHidden"]["bar"]),
            int(not s["empty"]["line"]), int(not s["empty"]["bar"]),
            int(bool(e["line"].get("empty"))), int(bool(e["bar"].get("empty")))))
        b.text_audit(page, "1440x900 清空渠道", brief, (0, 0), full=True)
        for ch in b.channels:
            click_and_wait(page, '#channel-group button[data-channel="%s"]' % ch)

        # F6：近 7 天只留团购 → 负值柱与四张卡
        click_and_wait(page, '#range-group button[data-days="7"]')
        click_and_wait(page, '#channel-group button[data-channel="线上"]')
        click_and_wait(page, '#channel-group button[data-channel="门店"]')
        e = b.echarts(page)
        s = page.evaluate(JS_SNAP)
        sel_g = select(rows, 7, channels=["团购"])
        exp_g = expected_cities(rows, 7, sel_g)
        b.cards_against(s, expected_cards(sel_g), "近7天只留团购")
        b.bar_against(e, exp_g, "近7天只留团购")
        bar = e["bar"]
        bars = sorted([p for p in bar["paths"] if 10 <= p["w"] <= 80 and p["h"] > 1], key=lambda p: p["x"])
        bar_ok = len(bars) == len(exp_g)
        worst = 0.0
        color_ok = True
        neg_bars = 0
        for idx, (p, (city, cents)) in enumerate(zip(bars, exp_g)):
            v = cents / 100.0
            far = bar["top"] + bar["px"][idx][1]
            near = bar["top"] + bar["zero"]
            if v >= 0:
                worst = max(worst, abs(p["y"] - far), abs(p["y"] + p["h"] - near))
                color_ok = color_ok and p["fill"] == ink
            else:
                neg_bars += 1
                worst = max(worst, abs(p["y"] + p["h"] - far), abs(p["y"] - near))
                color_ok = color_ok and p["fill"] == accent
        zero_lines = [p for p in bar["paths"] if p["stroke"] == ink2 and p["h"] <= 1.5 and p["w"] > 100
                      and abs((p["y"] - bar["top"]) - bar["zero"]) <= 1.5]
        zero_labels = [x for x in (bar.get("texts") or []) if x["text"] == "0" and x["x"] < 76]
        f6_bar = (bar_ok and worst <= 1.5 and color_ok and neg_bars > 0 and len(zero_lines) == 1
                  and len(zero_labels) == 1 and abs(zero_labels[0]["y"] - bar["zero"]) <= 4.0
                  and bar["series"][0]["markLineWidth"] == 1
                  and bar["series"][0]["markLineType"] == brief["kv"].get("零线样式"))
        add("F6", "柱状图负净额", f6_bar, "bars=%d negBars=%d maxDiff=%.2f zeroLine=%d zeroLabel=%d" % (
            len(bars), neg_bars, worst, len(zero_lines), len(zero_labels)))
        b.text_audit(page, "1440x900 团购7天", brief, expected_neg_marks(rows, 7, channels=["团购"]), full=True)

        # 重播：刷新后与初始画面一致
        anim_log_a = page.evaluate(JS_ANIMLOG)
        page.reload()
        page.wait_for_load_state("load")
        wait_ready(page)
        park(page)
        normalize(page, 1440, 900)
        shot_reload = page.screenshot(type="png")
        same_reload, diff_reload = frames_match(shot0, shot_reload)
        add("F5", "刷新重播", same_reload, "mismatch=%.6f" % diff_reload)

        anim_log = []
        for entry in anim_log_a + page.evaluate(JS_ANIMLOG):
            if entry not in anim_log:
                anim_log.append(entry)
        add("V3", "真实动画", bool(anim_log) and not bad_anim(anim_log),
            "records=%d bad=%d" % (len(anim_log), len(bad_anim(anim_log))))
        ec2 = b.echarts(page)
        anim = ec2["line"]["anim"]
        want_anim = re.match(r"^(\d+)ms (\S+)$", brief["kv"].get("图表动画", ""))
        chart_anim_ok = bool(want_anim) and (
            anim[0] == int(want_anim.group(1)) and anim[2] == int(want_anim.group(1))
            and anim[1] == want_anim.group(2) and anim[3] == want_anim.group(2))
        widths = (ec2["line"]["series"][0]["lineWidth"], ec2["line"]["axisLineWidth"], ec2["line"]["splitLineWidth"],
                  ec2["line"]["series"][0]["markLineWidth"], ec2["bar"]["axisLineWidth"], ec2["bar"]["splitLineWidth"])
        want_w = (brief["kv"].get("折线宽度"), brief["kv"].get("坐标轴线宽度"), brief["kv"].get("网格线宽度"),
                  brief["kv"].get("零线宽度"), brief["kv"].get("坐标轴线宽度"), brief["kv"].get("网格线宽度"))
        lines_ok = all(str(g) == str(w).replace("px", "") for g, w in zip(widths, want_w) if g is not None)
        aux_fs = str(brief["ladder"].get("辅助文字", {}).get("fs", 0))
        axis_sizes = ec2["line"]["axisLabelSizes"] + ec2["bar"]["axisLabelSizes"]
        axis_ok = all(str(v) == aux_fs for v in axis_sizes)
        add("V3", "图表动画与线宽", chart_anim_ok and lines_ok and axis_ok,
            "anim=%s/%s widths=%s axisFont=%s" % ("/".join(str(x) for x in anim), brief["kv"].get("图表动画"),
                                                  "/".join(str(x) for x in widths),
                                                  "/".join(str(x) for x in axis_sizes)))
        ctx.close()

        # ---------------- 页面 B：file://，1920×1080
        ctx = b.context(1920, 1080)
        page, errors_b, requests_b = open_page(ctx, INDEX.resolve().as_uri())
        wait_ready(page)
        b.layout(page, "1920x1080")
        b.text_audit(page, "1920x1080 初始", brief, expected_neg_marks(rows, 45), full=True)
        b.styles(page, "1920x1080", brief)
        ext_b = external_requests(requests_b, base_file)
        add("F1", "1920x1080", not errors_b and not ext_b, "errors=%d external=%d" % (len(errors_b), len(ext_b)))
        click_empty(page, "#city-none", "city-group")
        b.text_audit(page, "1920x1080 清空", brief, (0, 0), full=True)
        ctx.close()

        # ---------------- 页面 C：本地静态服务
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

        httpd = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Quiet, directory=str(REF)))
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            ctx = b.context(1440, 900)
            http_base = "http://127.0.0.1:%d/" % port
            page, errors_c, requests_c = open_page(ctx, http_base + "index.html")
            wait_ready(page)
            ec_c = b.echarts(page)
            snap_c = page.evaluate(JS_SNAP)
            ext_c = external_requests(requests_c, http_base)
            ok_http = (not errors_c and not ext_c and ec_c["version"] == ECHARTS_VERSION and ec_c["svg"] == 2
                       and ec_c["canvas"] == 0 and ec_c["textLine"] > 0 and ec_c["textBar"] > 0
                       and snap_c["dataRows"] == len(rows))
            add("F1", "http", ok_http, "errors=%d external=%d echarts=%s svg=%d canvas=%d text=%d/%d rows=%d" % (
                len(errors_c), len(ext_c), ec_c["version"], ec_c["svg"], ec_c["canvas"], ec_c["textLine"],
                ec_c["textBar"], snap_c["dataRows"]))
            ctx.close()
        finally:
            httpd.shutdown()
            httpd.server_close()
    finally:
        b.close()


def mark_unreached(reason):
    detail = ""
    for errs in PAGE_ERRORS:
        if errs:
            detail = "；页面报错：" + errs[0][:80]
            break
    for cid in ["V1", "V2", "V3", "V4", "F1", "F2", "F3", "F4", "F5", "F6", "Q1", "Q2", "Q3", "Q4"]:
        add(cid, "未执行", False, reason + detail)


def bad_anim(anim_log):
    bad = []
    for entry in anim_log:
        _name, _effective, declared, fn = entry.split("|", 3)
        parts = [x.strip() for x in fn.split(">")]
        if not (120 <= float(declared) <= 280) or not parts or not all(x.startswith("cubic-bezier(") for x in parts):
            bad.append(entry)
    return bad


class Skip(Exception):
    pass


def main():
    _force_utf8_stdout()
    print(HEADER)
    sys.stdout.flush()
    try:
        if not sys.stderr.isatty():
            sys.stderr.write(HEADER + "\n")
            sys.stderr.flush()
    except Exception:
        pass
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP  缺少 Playwright：pip install playwright && playwright install chromium")
        return 2
    if not INDEX.is_file():
        print("SKIP  页面文件缺失：03-reference/index.html")
        return 2

    header, rows = load_rows()
    brief = parse_brief()
    rubric = parse_rubric()
    ref = parse_reference_svg()

    for it in rubric["items"]:
        NAMES[it["id"]] = it["name"]
    for cid, name in (("A1", "文件清单逐字"), ("A2", "R1–R9 与 rubric 双向对应"), ("A3", "README 指令两种写法"),
                      ("A4", "vendor 来源与许可证"), ("A5", "选题三处吻合"), ("A6", "数据区间、生成物与文本卫生")):
        NAMES[cid] = name

    check_a2(brief, rubric)
    check_a3()
    check_a4()
    check_a5()

    try:
        with sync_playwright() as pw:
            try:
                run_browser_checks(pw, rows, brief, ref)
            except Skip as exc:
                print("SKIP  %s" % exc)
                return 2
            except Exception as exc:
                mark_unreached("页面未就绪或脚本出错（%s）" % type(exc).__name__)
    except Exception as exc:
        print("SKIP  Playwright 运行失败（%s）" % type(exc).__name__)
        return 2

    # 收尾：先认出判定脚本自己的输出文件，再做文件清单与文本卫生
    check_a1()
    check_a6(header, rows)

    # rubric 条目与断言双向覆盖
    rubric_ids = [it["id"] for it in rubric["items"]]
    asserted = [cid for cid in rubric_ids if cid in PARTS]
    missing = [i for i in rubric_ids if i not in asserted]
    add("A2", "rubric 条目都有断言", not missing and len(asserted) == len(rubric_ids),
        "rubric=%d asserted=%d missing=%d" % (len(rubric_ids), len(asserted), len(missing)))

    fails = 0
    for cid in ORDER:
        parts = PARTS.get(cid)
        if not parts:
            print("FAIL  %s  %s  未实现" % (cid, NAMES.get(cid, "")))
            fails += 1
            continue
        ok = all(p[1] for p in parts)
        if not ok:
            fails += 1
        name = NAMES.get(cid, "")
        value = " | ".join(("%s%s%s" % ("" if p[1] else "!", (p[0] + ": ") if p[0] != name else "", p[2]))
                           for p in parts)
        print("%s  %s  %s  %s" % ("PASS" if ok else "FAIL", cid, name, value))
    total = len(ORDER)
    print("SUMMARY  total=%d pass=%d fail=%d" % (total, total - fails, fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
