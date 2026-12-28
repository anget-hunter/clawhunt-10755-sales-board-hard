#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/build_sales.py —— 生成销售样本数据（CSV）与页面用的数据文件（JS）。

输出两个文件（相对 task/ 目录）：
  02-inputs/sales_daily.csv        45 天 × 6 个城市 × 3 条渠道 = 810 行
  03-reference/src/sales_data.js   同一份数据的 JS 形态，页面只读这个文件

用法（仓库根目录或 task/ 目录都可以，路径按本文件位置解析）：
  python task/tools/build_sales.py          # 重新生成两个文件
  python task/tools/build_sales.py --check  # 只核对仓库里的两个文件是否与生成结果逐字节一致

口径（与 01-brief/需求原文.md 的 R5 一致）：
  净销售额 = gross_cents - discount_cents - refund_cents
  退款按到账日归集，不追溯到原销售日；所以团购批次集中退款日的 refund_cents
  可以远高于当日 gross_cents，这一行的净销售额就是负数。
全部数据由固定种子的线性同余发生器合成，不含真实订单、门店或金额。
"""
import argparse
import datetime as dt
import pathlib
import sys

TASK = pathlib.Path(__file__).resolve().parent.parent
CSV_PATH = TASK / "02-inputs" / "sales_daily.csv"
JS_PATH = TASK / "03-reference" / "src" / "sales_data.js"

SEED = 20261228
START = dt.date(2026, 11, 14)
DAYS = 45

CITIES = ["蓁湾市", "葳湾市", "葳岭市", "汀霭市", "蒹屿市", "蒹原市"]
CHANNELS = ["线上", "门店", "团购"]

# 每个城市三条渠道的日订单数中位数（周六日与趋势系数在生成时再乘上去）
BASE_ORDERS = {
    "蓁湾市": {"线上": 135, "门店": 190, "团购": 53},
    "葳湾市": {"线上": 100, "门店": 150, "团购": 39},
    "葳岭市": {"线上": 76, "门店": 115, "团购": 30},
    "汀霭市": {"线上": 56, "门店": 81, "团购": 24},
    "蒹屿市": {"线上": 38, "门店": 55, "团购": 20},
    "蒹原市": {"线上": 22, "门店": 33, "团购": 18},
}
# 客单价（分）
AOV_CENTS = {"线上": 19000, "门店": 30000, "团购": 11000}
# 星期系数（周一到周日）
WEEKDAY = {
    "线上": [0.98, 0.98, 1.00, 1.00, 1.04, 1.10, 1.12],
    "门店": [0.92, 0.94, 0.96, 0.98, 1.06, 1.22, 1.18],
    "团购": [1.05, 1.02, 1.00, 1.00, 0.98, 0.86, 0.84],
}
# 折扣率与退款率区间（占 gross_cents 的比例）
DISCOUNT = {"线上": (0.040, 0.090), "门店": (0.020, 0.050), "团购": (0.080, 0.140)}
REFUND = {"线上": (0.025, 0.060), "门店": (0.015, 0.040), "团购": (0.030, 0.075)}

ORDERS_MIN, ORDERS_MAX = 8, 260
GROSS_MIN, GROSS_MAX = 150000, 8500000

# 团购批次集中退款：{日期: {城市: 退款额（分）}}。退款按到账日归集，
# 所以这几行的 refund_cents 远高于当日 gross_cents，净销售额为负。
BATCH_REFUNDS = {
    "2026-12-24": {"蓁湾市": 12500000, "葳湾市": 9500000, "葳岭市": 8000000, "汀霭市": 6000000},
    "2026-12-09": {"蒹屿市": 2600000, "蒹原市": 1800000},
}

MASK = (1 << 64) - 1


class Lcg:
    """64 位线性同余发生器，只取高 31 位，结果与 Python 版本无关。"""

    def __init__(self, seed):
        self.state = seed & MASK

    def unit(self):
        self.state = (self.state * 6364136223846793005 + 1442695040888963407) & MASK
        return (self.state >> 33) / 2147483648.0

    def between(self, lo, hi):
        return lo + (hi - lo) * self.unit()


def clamp(value, lo, hi):
    return lo if value < lo else hi if value > hi else value


def build_rows():
    rng = Lcg(SEED)
    rows = []
    for day_index in range(DAYS):
        day = START + dt.timedelta(days=day_index)
        iso = day.isoformat()
        weekday = day.weekday()
        trend = 1.0 + 0.0035 * day_index
        for city in CITIES:
            for channel in CHANNELS:
                orders = BASE_ORDERS[city][channel] * WEEKDAY[channel][weekday] * trend
                orders = orders * rng.between(0.88, 1.12)
                orders = int(clamp(round(orders), ORDERS_MIN, ORDERS_MAX))
                gross = orders * AOV_CENTS[channel] * rng.between(0.94, 1.06)
                gross = int(clamp(round(gross), GROSS_MIN, GROSS_MAX))
                discount = int(round(gross * rng.between(*DISCOUNT[channel])))
                refund = int(round(gross * rng.between(*REFUND[channel])))
                batch = BATCH_REFUNDS.get(iso, {}).get(city)
                if batch is not None and channel == "团购":
                    refund = batch
                rows.append({
                    "sale_date": iso,
                    "city": city,
                    "channel": channel,
                    "orders": orders,
                    "gross_cents": gross,
                    "discount_cents": discount,
                    "refund_cents": refund,
                })
    return rows


def render_csv(rows):
    head = "sale_date,city,channel,orders,gross_cents,discount_cents,refund_cents"
    lines = [head]
    for r in rows:
        lines.append(",".join(str(r[k]) for k in (
            "sale_date", "city", "channel", "orders",
            "gross_cents", "discount_cents", "refund_cents")))
    return "\n".join(lines) + "\n"


def render_js(rows):
    import json

    dates = sorted({r["sale_date"] for r in rows})
    cols = ["sale_date", "city", "channel", "orders", "gross_cents", "discount_cents", "refund_cents"]
    data = [[r[k] for k in cols] for r in rows]
    body = json.dumps({
        "dates": dates,
        "cities": CITIES,
        "channels": CHANNELS,
        "columns": cols,
        "rows": data,
    }, ensure_ascii=False, indent=1)
    return (
        "/* 由 tools/build_sales.py 从 02-inputs/sales_daily.csv 生成，请勿手改。 */\n"
        "window.SALES_DATA = " + body + ";\n"
    )


def main():
    parser = argparse.ArgumentParser(description="生成或核对销售样本数据")
    parser.add_argument("--check", action="store_true", help="只核对，不写文件")
    args = parser.parse_args()

    rows = build_rows()
    csv_text = render_csv(rows)
    js_text = render_js(rows)

    if args.check:
        problems = []
        for path, text in ((CSV_PATH, csv_text), (JS_PATH, js_text)):
            if not path.exists():
                problems.append("缺少 %s" % path.name)
            elif path.read_bytes() != text.encode("utf-8"):
                problems.append("%s 与生成结果不一致" % path.name)
        if problems:
            for p in problems:
                print("FAIL  " + p)
            return 1
        print("OK  sales_daily.csv 与 sales_data.js 与生成结果逐字节一致（%d 行）" % len(rows))
        return 0

    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    JS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CSV_PATH.write_bytes(csv_text.encode("utf-8"))
    JS_PATH.write_bytes(js_text.encode("utf-8"))
    print("wrote %s (%d rows)" % (CSV_PATH.name, len(rows)))
    print("wrote %s" % JS_PATH.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
