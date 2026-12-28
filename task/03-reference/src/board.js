/* board.js —— 看板渲染与三个筛选器的联动。
 * 数据只来自 window.SALES_DATA；所有读数由 net.js 的口径算出；
 * 图表用 ECharts 5 的 SVG 渲染器，颜色取自页面的 CSS 变量。 */
(function () {
  'use strict';

  var DATA = window.SALES_DATA;
  var Net = window.SalesNet;
  var root = getComputedStyle(document.documentElement);

  function token(name) { return root.getPropertyValue(name).trim(); }

  var INK = token('--ink');
  var INK2 = token('--ink-2');
  var LINE = token('--line');
  var GRID = token('--grid');
  var ACCENT = token('--accent');
  var SURFACE = token('--surface');

  var ANIMATION = {
    animation: true,
    animationDuration: 260,
    animationDurationUpdate: 260,
    animationEasing: 'cubicOut',
    animationEasingUpdate: 'cubicOut'
  };

  var state = { days: 45, cities: DATA.cities.slice(), channels: DATA.channels.slice() };

  var lineEl = document.getElementById('chart-line');
  var barEl = document.getElementById('chart-bar');
  var lineChart = window.echarts.init(lineEl, null, { renderer: 'svg' });
  var barChart = window.echarts.init(barEl, null, { renderer: 'svg' });

  function el(id) { return document.getElementById(id); }

  function buildChips(groupId, items, attr) {
    var group = el(groupId);
    items.forEach(function (item) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'chip';
      btn.setAttribute(attr, item);
      btn.setAttribute('aria-pressed', 'true');
      var dot = document.createElement('span');
      dot.className = 'dot';
      btn.appendChild(dot);
      btn.appendChild(document.createTextNode(item));
      group.appendChild(btn);
    });
  }

  function syncPressed(groupId, attr, selected) {
    var nodes = el(groupId).querySelectorAll('button.chip');
    Array.prototype.forEach.call(nodes, function (btn) {
      btn.setAttribute('aria-pressed', selected.indexOf(btn.getAttribute(attr)) >= 0 ? 'true' : 'false');
    });
  }

  function toggle(list, value) {
    var i = list.indexOf(value);
    if (i >= 0) { list.splice(i, 1); } else { list.push(value); }
    list.sort(function (a, b) { return DATA.cities.indexOf(a) - DATA.cities.indexOf(b); });
  }

  function axisCommon() {
    return {
      axisLine: { lineStyle: { color: LINE, width: 1 } },
      axisTick: { show: false },
      axisLabel: { color: INK2, fontSize: 13, margin: 10, showMinLabel: true, showMaxLabel: true }
    };
  }

  function valueAxis() {
    var axis = {
      type: 'value',
      splitNumber: 4,
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: GRID, width: 1 } },
      axisLabel: { color: INK2, fontSize: 13, formatter: function (v) { return Net.fmtInt(v); } }
    };
    return axis;
  }

  function zeroLine(hasNegative) {
    if (!hasNegative) { return undefined; }
    return {
      silent: true,
      symbol: 'none',
      label: { show: false },
      lineStyle: { color: INK2, width: 1, type: 'solid' },
      data: [{ yAxis: 0 }]
    };
  }

  function tooltipBase() {
    return {
      backgroundColor: SURFACE,
      borderColor: LINE,
      borderWidth: 1,
      borderRadius: 8,
      padding: [8, 10],
      transitionDuration: 0.12,
      extraCssText: 'box-shadow: none;',
      textStyle: { color: INK, fontSize: 13 }
    };
  }

  function lineOption(daily) {
    var values = daily.map(function (d) { return d.netCents / 100; });
    var negatives = daily.map(function (d) { return d.netCents < 0 ? d.netCents / 100 : null; });
    var hasNegative = negatives.some(function (v) { return v !== null; });
    var x = axisCommon();
    x.type = 'category';
    x.boundaryGap = false;
    x.data = daily.map(function (d) { return d.date.slice(5); });
    return {
      animation: ANIMATION.animation,
      animationDuration: ANIMATION.animationDuration,
      animationDurationUpdate: ANIMATION.animationDurationUpdate,
      animationEasing: ANIMATION.animationEasing,
      animationEasingUpdate: ANIMATION.animationEasingUpdate,
      grid: { left: 76, right: 20, top: 16, bottom: 28 },
      tooltip: Object.assign(tooltipBase(), {
        trigger: 'axis',
        axisPointer: { type: 'line', lineStyle: { color: INK2, width: 1, type: 'solid' } },
        formatter: function (params) {
          for (var i = 0; i < params.length; i++) {
            if (params[i].seriesName === '净销售额') {
              var d = daily[params[i].dataIndex];
              return d.date + '<br>净销售额 ' + Net.fmtCents(d.netCents) + ' 元';
            }
          }
          return '';
        }
      }),
      xAxis: x,
      yAxis: valueAxis(),
      series: [
        {
          name: '净销售额',
          type: 'line',
          data: values,
          showSymbol: false,
          symbol: 'circle',
          symbolSize: 8,
          lineStyle: { width: 2, color: INK },
          itemStyle: { color: INK },
          areaStyle: { color: INK, opacity: 0.06 },
          markLine: zeroLine(hasNegative)
        },
        {
          name: '负净额',
          type: 'line',
          data: negatives,
          showSymbol: true,
          symbol: 'circle',
          symbolSize: 9,
          lineStyle: { width: 0, opacity: 0 },
          itemStyle: { color: ACCENT, borderColor: SURFACE, borderWidth: 2 },
          tooltip: { show: false },
          z: 5
        }
      ]
    };
  }

  function barOption(cities) {
    var values = cities.map(function (c) { return c.netCents / 100; });
    var hasNegative = values.some(function (v) { return v < 0; });
    var x = axisCommon();
    x.type = 'category';
    x.data = cities.map(function (c) { return c.city; });
    return {
      animation: ANIMATION.animation,
      animationDuration: ANIMATION.animationDuration,
      animationDurationUpdate: ANIMATION.animationDurationUpdate,
      animationEasing: ANIMATION.animationEasing,
      animationEasingUpdate: ANIMATION.animationEasingUpdate,
      grid: { left: 76, right: 20, top: 16, bottom: 28 },
      tooltip: Object.assign(tooltipBase(), {
        trigger: 'axis',
        axisPointer: { type: 'shadow', shadowStyle: { color: INK, opacity: 0.06 } },
        formatter: function (params) {
          var c = cities[params[0].dataIndex];
          return c.city + '<br>净销售额 ' + Net.fmtCents(c.netCents) + ' 元';
        }
      }),
      xAxis: x,
      yAxis: valueAxis(),
      series: [
        {
          name: '净销售额',
          type: 'bar',
          barMaxWidth: 44,
          data: cities.map(function (c) {
            var v = c.netCents / 100;
            return {
              value: v,
              itemStyle: {
                color: v < 0 ? ACCENT : INK,
                borderRadius: v < 0 ? [0, 0, 4, 4] : [4, 4, 0, 0]
              }
            };
          }),
          markLine: zeroLine(hasNegative)
        }
      ]
    };
  }

  function render() {
    var rows = Net.selectRows(DATA, state);
    var empty = rows.length === 0;
    var t = Net.totals(rows);
    var daily = Net.daily(DATA, state, rows);
    var cities = Net.byCity(DATA, state, rows);

    if (empty) {
      el('scope-line').textContent = '未选择城市或渠道';
    } else {
      el('scope-line').textContent = daily[0].date + ' 至 ' + daily[daily.length - 1].date
        + ' · ' + state.cities.length + ' 个城市 · ' + state.channels.length + ' 条渠道';
    }

    el('val-net').textContent = empty ? '—' : Net.fmtCents(t.net);
    el('val-orders').textContent = empty ? '—' : Net.fmtInt(t.orders);
    el('val-aov').textContent = empty ? '—' : Net.fmtAov(t.aovCents);
    el('val-refund').textContent = empty ? '—' : Net.fmtRate(t.refundRate);
    ['net', 'orders', 'aov', 'refund'].forEach(function (k) {
      el('val-' + k).classList.toggle('is-empty', empty);
    });

    lineEl.hidden = empty;
    barEl.hidden = empty;
    el('empty-line').hidden = !empty;
    el('empty-bar').hidden = !empty;

    if (!empty) {
      lineChart.resize();
      barChart.resize();
      lineChart.setOption(lineOption(daily), true);
      barChart.setOption(barOption(cities), true);
    } else {
      lineChart.clear();
      barChart.clear();
    }

    syncPressed('range-group', 'data-days', [String(state.days)]);
    syncPressed('city-group', 'data-city', state.cities);
    syncPressed('channel-group', 'data-channel', state.channels);
  }

  el('range-group').addEventListener('click', function (ev) {
    var btn = ev.target.closest('button[data-days]');
    if (!btn) { return; }
    state.days = parseInt(btn.getAttribute('data-days'), 10);
    render();
  });

  el('city-group').addEventListener('click', function (ev) {
    var btn = ev.target.closest('button[data-city]');
    if (!btn) { return; }
    toggle(state.cities, btn.getAttribute('data-city'));
    render();
  });

  el('channel-group').addEventListener('click', function (ev) {
    var btn = ev.target.closest('button[data-channel]');
    if (!btn) { return; }
    var value = btn.getAttribute('data-channel');
    var i = state.channels.indexOf(value);
    if (i >= 0) { state.channels.splice(i, 1); } else { state.channels.push(value); }
    state.channels.sort(function (a, b) { return DATA.channels.indexOf(a) - DATA.channels.indexOf(b); });
    render();
  });

  el('city-all').addEventListener('click', function () {
    state.cities = DATA.cities.slice();
    render();
  });

  el('city-none').addEventListener('click', function () {
    state.cities = [];
    render();
  });

  window.addEventListener('resize', function () {
    lineChart.resize();
    barChart.resize();
  });

  buildChips('city-group', DATA.cities, 'data-city');
  buildChips('channel-group', DATA.channels, 'data-channel');
  render();
})();
