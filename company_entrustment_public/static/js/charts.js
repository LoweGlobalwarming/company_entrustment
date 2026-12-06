/* 图表封装：动态加载 ECharts，失败时降级提示 */
(function () {
  // 优先本地文件（离线可用），本地缺失再走 CDN
  var SOURCES = ['/static/js/echarts.min.js',
    'https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js'];
  var state = null; // null | 'loading' | 'loaded' | 'failed'
  var queue = [];
  var charts = [];
  var srcIndex = 0;

  function ensureEcharts(cb) {
    if (window.echarts) { cb(window.echarts); return; }
    if (state === 'failed') { cb(null); return; }
    queue.push(cb);
    if (state === 'loading') return;
    state = 'loading';
    tryLoad();
  }

  function tryLoad() {
    if (srcIndex >= SOURCES.length) {
      state = 'failed';
      var q0 = queue; queue = [];
      q0.forEach(function (fn) { fn(null); });
      return;
    }
    var s = document.createElement('script');
    s.src = SOURCES[srcIndex];
    s.onload = function () {
      state = 'loaded';
      var q = queue; queue = [];
      q.forEach(function (fn) { fn(window.echarts); });
    };
    s.onerror = function () {
      srcIndex += 1;
      tryLoad();
    };
    document.head.appendChild(s);
  }

  function fail(el) {
    if (!el) return;
    el.innerHTML = '<div class="chart-fail">图表组件加载失败，请检查网络后刷新页面</div>';
  }

  function renderChart(el, ec, option) {
    if (!el) return null;
    if (!el.style.height || el.style.height === 'auto') { el.style.height = '300px'; }
    if (ec.getInstanceByDom && ec.getInstanceByDom(el)) { ec.getInstanceByDom(el).dispose(); }
    var chart = ec.init(el);
    chart.setOption(option);
    charts.push(chart);
    return chart;
  }

  window.addEventListener('resize', function () {
    charts.forEach(function (c) { try { c.resize(); } catch (e) {} });
  });

  window.initBarChart = function (el, labels, values) {
    ensureEcharts(function (ec) {
      if (!ec) { fail(el); return; }
      renderChart(el, ec, {
        tooltip: { trigger: 'axis' },
        grid: { left: 44, right: 16, top: 30, bottom: 30 },
        xAxis: { type: 'category', data: labels, axisLabel: { rotate: labels.length > 12 ? 45 : 0 } },
        yAxis: { type: 'value' },
        series: [{ type: 'bar', data: values, itemStyle: { color: '#2563eb', borderRadius: [4, 4, 0, 0] }, barMaxWidth: 32 }]
      });
    });
  };

  window.initPieChart = function (el, data) {
    ensureEcharts(function (ec) {
      if (!ec) { fail(el); return; }
      renderChart(el, ec, {
        tooltip: { trigger: 'item', formatter: '{b}: {c} 个' },
        legend: { bottom: 0 },
        series: [{
          type: 'pie', radius: ['38%', '62%'], center: ['50%', '45%'],
          data: data, label: { formatter: '{b}: {c}' }
        }]
      });
    });
  };

  window.initGroupBar = function (el, categories, series) {
    ensureEcharts(function (ec) {
      if (!ec) { fail(el); return; }
      renderChart(el, ec, {
        tooltip: { trigger: 'axis' },
        legend: { top: 0 },
        grid: { left: 44, right: 16, top: 36, bottom: 30 },
        xAxis: { type: 'category', data: categories, axisLabel: { rotate: categories.length > 6 ? 30 : 0 } },
        yAxis: { type: 'value' },
        series: series.map(function (s) {
          return { name: s.name, type: 'bar', data: s.data, barMaxWidth: 28 };
        })
      });
    });
  };

  function fmt(d) {
    var m = d.getMonth() + 1, day = d.getDate();
    return d.getFullYear() + '-' + (m < 10 ? '0' + m : m) + '-' + (day < 10 ? '0' + day : day);
  }

  window.initHeatmapCalendar = function (el, data) {
    ensureEcharts(function (ec) {
      if (!ec) { fail(el); return; }
      var values = data.map(function (d) { return d[1]; });
      var max = values.length ? Math.max.apply(null, values) : 1;
      var range;
      if (data.length) {
        var dates = data.map(function (d) { return d[0]; }).sort();
        range = [dates[0], dates[dates.length - 1]];
      } else {
        var now = new Date(), start = new Date();
        start.setDate(start.getDate() - 29);
        range = [fmt(start), fmt(now)];
      }
      renderChart(el, ec, {
        tooltip: { formatter: function (p) { return p.data[0] + '<br/>工时：' + p.data[1] + ' 小时'; } },
        visualMap: {
          min: 0, max: max, type: 'piecewise', orient: 'horizontal', left: 'center', bottom: 0,
          inRange: { color: ['#ebf4ff', '#2563eb'] }
        },
        calendar: {
          top: 60, left: 40, right: 20, range: range,
          cellSize: ['auto', 16], itemStyle: { borderWidth: 2, borderColor: '#fff' },
          yearLabel: { show: true }
        },
        series: [{ type: 'heatmap', coordinateSystem: 'calendar', data: data }]
      });
    });
  };
})();
