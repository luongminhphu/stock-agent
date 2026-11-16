// /app login: exchanges DASHBOARD_API_KEY for an HttpOnly session cookie, then opens /app.
// Classic script (not a module) so the page works before the app bundle loads.
(function () {
  'use strict';
  const form = document.getElementById('login');
  const input = document.getElementById('key');
  const err = document.getElementById('err');
  const btn = form.querySelector('button');
  const MESSAGES = {
    401: 'Khoá truy cập không đúng.',
    409: 'Máy chủ chưa đặt DASHBOARD_API_KEY — mở ứng dụng từ chính máy chủ (localhost) hoặc cấu hình khoá.',
  };
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const key = input.value.trim();
    if (!key) { err.textContent = 'Nhập khoá truy cập.'; input.focus(); return; }
    btn.disabled = true;
    err.textContent = '';
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ key }),
      });
      if (res.status === 204) { location.replace('/app'); return; }
      err.textContent = MESSAGES[res.status] || 'Không đăng nhập được (mã ' + res.status + '). Thử lại sau.';
    } catch (_) {
      err.textContent = 'Không kết nối được máy chủ. Thử lại sau.';
    } finally {
      btn.disabled = false;
    }
  });
})();
