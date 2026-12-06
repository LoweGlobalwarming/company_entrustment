/* 通用前端工具：toast / loading / fetch JSON 封装 */
(function () {
  function toast(msg, type) {
    if (!msg) return;
    var c = document.getElementById('toast-container');
    if (!c) {
      c = document.createElement('div');
      c.id = 'toast-container';
      document.body.appendChild(c);
    }
    var t = document.createElement('div');
    t.className = 'toast toast-' + (type || 'info');
    t.textContent = msg;
    c.appendChild(t);
    requestAnimationFrame(function () { t.classList.add('show'); });
    setTimeout(function () {
      t.classList.remove('show');
      setTimeout(function () { if (t.parentNode) t.parentNode.removeChild(t); }, 300);
    }, 3200);
  }

  function showLoading(msg) {
    var o = document.getElementById('loading-overlay');
    if (!o) return;
    var text = document.getElementById('loading-text');
    if (text && msg) text.textContent = msg;
    o.classList.remove('hidden');
  }

  function hideLoading() {
    var o = document.getElementById('loading-overlay');
    if (o) o.classList.add('hidden');
  }

  function fetchJSON(url, options) {
    options = options || {};
    var headers = Object.assign({}, options.headers || {});
    headers['X-Requested-With'] = 'XMLHttpRequest';
    var init = {
      method: options.method || ((options.body !== undefined) ? 'POST' : 'GET'),
      headers: headers,
      credentials: 'same-origin'
    };
    if (options.body !== undefined) {
      if (typeof options.body === 'string') {
        init.body = options.body;
        if (!('Content-Type' in headers)) headers['Content-Type'] = 'application/json';
      } else if (options.body instanceof FormData) {
        init.body = options.body;
      } else {
        init.body = JSON.stringify(options.body);
        if (!('Content-Type' in headers)) headers['Content-Type'] = 'application/json';
      }
    }
    return fetch(url, init).then(function (resp) {
      return resp.json().then(function (data) {
        return { status: resp.status, data: data };
      }).catch(function () {
        return { status: resp.status, data: null };
      });
    }).then(function (r) {
      if (!r.data) {
        if (r.status === 401 || r.status === 403) {
          window.location.href = '/auth/login';
          throw new Error('请重新登录');
        }
        throw new Error('服务器响应异常（' + r.status + '）');
      }
      if (r.data.ok === false) {
        throw new Error(r.data.message || '操作失败');
      }
      if (r.data.message && r.data.message !== 'ok') {
        toast(r.data.message, 'success');
      }
      return r.data;
    }).catch(function (e) {
      toast(e && e.message ? e.message : '网络请求失败，请重试', 'error');
      throw e;
    });
  }

  // 表单提交时自动 loading
  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (form && form.tagName === 'FORM' && !form.hasAttribute('data-no-loading')) {
      showLoading();
    }
  }, true);

  // 退出登录确认
  document.addEventListener('click', function (e) {
    var el = e.target;
    while (el && el !== document) {
      if (el.id === 'logout-link') {
        if (!window.confirm('确定要退出登录吗？')) { e.preventDefault(); return; }
      }
      el = el.parentNode;
    }
  });

  // 渲染 flash toast
  document.addEventListener('DOMContentLoaded', function () {
    var flashes = window.__flashes || [];
    flashes.forEach(function (f) { toast(f[1], f[0] === 'warn' ? 'warn' : f[0]); });
  });

  // 消息提醒：铃铛角标轮询 + 新消息 toast/桌面通知
  function initNotifPolling() {
    var badge = document.getElementById('notif-badge');
    if (!badge) return;
    var lastCount = -1;
    function poll() {
      fetch('/api/notifications/unread', {
        headers: { 'X-Requested-With': 'XMLHttpRequest' }, credentials: 'same-origin'
      }).then(function (r) { return r.json(); }).then(function (data) {
        if (!data || data.ok === false) return;
        var count = data.data.count;
        if (count > 0) {
          badge.textContent = count > 99 ? '99+' : count;
          badge.classList.remove('hidden');
        } else {
          badge.classList.add('hidden');
        }
        if (lastCount !== -1 && count > lastCount && data.data.latest) {
          toast('新消息：' + data.data.latest.content, 'info');
          if (window.Notification && Notification.permission === 'granted') {
            try { new Notification('企业AI决策助手', { body: data.data.latest.content }); } catch (e) {}
          }
        }
        lastCount = count;
      }).catch(function () {});
    }
    poll();
    setInterval(poll, 30000);
    // 首次点击页面时询问是否开启桌面提醒
    if (window.Notification && Notification.permission === 'default') {
      document.addEventListener('click', function askOnce() {
        try { Notification.requestPermission(); } catch (e) {}
        document.removeEventListener('click', askOnce);
      });
    }
  }
  document.addEventListener('DOMContentLoaded', initNotifPolling);

  window.toast = toast;
  window.showLoading = showLoading;
  window.hideLoading = hideLoading;
  window.fetchJSON = fetchJSON;
})();
