/* net.js —— 净额口径与数字格式化。页面上的每个读数都从这里算出，
 * 原始数据只有 window.SALES_DATA（由 tools/build_sales.py 从 02-inputs/sales_daily.csv 生成）。
 *
 * 口径（与 01-brief/需求原文.md 的 R5 一致）：
 *   净销售额 = Σ(gross_cents − discount_cents − refund_cents)
 *   客单价   = 净销售额 ÷ 订单数
 *   退款率   = Σrefund_cents ÷ Σgross_cents
 * 金额一律用「分」做整数运算；退款按到账日归集，所以某一行可以净额为负。 */
(function (global) {
  'use strict';

  var COL = { date: 0, city: 1, channel: 2, orders: 3, gross: 4, discount: 5, refund: 6 };

  function netCents(row) {
    return row[COL.gross] - row[COL.discount] - row[COL.refund];
  }

  function pad2(n) { return (n < 10 ? '0' : '') + n; }

  function shiftDate(iso, deltaDays) {
    var p = iso.split('-');
    var t = Date.UTC(+p[0], +p[1] - 1, +p[2]) + deltaDays * 86400000;
    var d = new Date(t);
    return d.getUTCFullYear() + '-' + pad2(d.getUTCMonth() + 1) + '-' + pad2(d.getUTCDate());
  }

  /* 时间范围按数据里最后一天往回数 days 天，含最后一天。 */
  function cutoffDate(dates, days) {
    return shiftDate(dates[dates.length - 1], -(days - 1));
  }

  function windowDates(dates, days) {
    var cut = cutoffDate(dates, days);
    return dates.filter(function (d) { return d >= cut; });
  }

  function selectRows(data, state) {
    var cut = cutoffDate(data.dates, state.days);
    return data.rows.filter(function (row) {
      return row[COL.date] >= cut
        && state.cities.indexOf(row[COL.city]) >= 0
        && state.channels.indexOf(row[COL.channel]) >= 0;
    });
  }

  function totals(rows) {
    var t = { orders: 0, gross: 0, discount: 0, refund: 0, net: 0, aovCents: null, refundRate: null };
    rows.forEach(function (row) {
      t.orders += row[COL.orders];
      t.gross += row[COL.gross];
      t.discount += row[COL.discount];
      t.refund += row[COL.refund];
      t.net += netCents(row);
    });
    if (t.orders > 0) { t.aovCents = t.net / t.orders; }
    if (t.gross > 0) { t.refundRate = t.refund / t.gross; }
    return t;
  }

  /* 每日净销售额：窗口内每一天一条，没被选中的日期记 0（城市或渠道全空时没有日期）。 */
  function daily(data, state, rows) {
    if (rows.length === 0) { return []; }
    var acc = {};
    rows.forEach(function (row) {
      acc[row[COL.date]] = (acc[row[COL.date]] || 0) + netCents(row);
    });
    return windowDates(data.dates, state.days).map(function (d) {
      return { date: d, netCents: acc[d] || 0 };
    });
  }

  /* 城市净销售额：按金额降序；金额相同的按数据文件里的城市顺序。 */
  function byCity(data, state, rows) {
    if (rows.length === 0) { return []; }
    var acc = {};
    state.cities.forEach(function (c) { acc[c] = 0; });
    rows.forEach(function (row) { acc[row[COL.city]] += netCents(row); });
    return state.cities.map(function (c, i) {
      return { city: c, netCents: acc[c], order: i };
    }).sort(function (a, b) {
      return (b.netCents - a.netCents) || (a.order - b.order);
    }).map(function (item) {
      return { city: item.city, netCents: item.netCents };
    });
  }

  function fmtInt(n) {
    var s = String(Math.abs(Math.round(n)));
    var out = '';
    while (s.length > 3) {
      out = ',' + s.slice(-3) + out;
      s = s.slice(0, -3);
    }
    return (n < 0 ? '−' : '') + s + out;
  }

  /* 分 → 元，两位小数；负数用 U+2212。 */
  function fmtCents(cents) {
    var sign = cents < 0 ? '−' : '';
    var abs = Math.abs(Math.round(cents));
    var whole = Math.floor(abs / 100);
    var frac = abs - whole * 100;
    return sign + fmtInt(whole) + '.' + (frac < 10 ? '0' : '') + frac;
  }

  /* 客单价：净销售额（分）÷ 订单数 → 元，两位小数。 */
  function fmtAov(aovCents) {
    if (aovCents === null) { return '—'; }
    return fmtCents(Math.round(aovCents));
  }

  /* 退款率：比例 → 百分数，两位小数。 */
  function fmtRate(rate) {
    if (rate === null) { return '—'; }
    var s = (Math.round(rate * 10000) / 100).toFixed(2);
    return s === '-0.00' ? '0.00' : s;
  }

  global.SalesNet = {
    COL: COL,
    netCents: netCents,
    shiftDate: shiftDate,
    cutoffDate: cutoffDate,
    windowDates: windowDates,
    selectRows: selectRows,
    totals: totals,
    daily: daily,
    byCity: byCity,
    fmtInt: fmtInt,
    fmtCents: fmtCents,
    fmtAov: fmtAov,
    fmtRate: fmtRate
  };
})(window);
