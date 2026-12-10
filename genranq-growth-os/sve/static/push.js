// Browser alerts: registers /sw.js and saves a push subscription. Loaded only on the devices page (CSP allows it there).
(function () {
  var box = document.getElementById('push'), btn = document.getElementById('push-enable'), out = document.getElementById('push-status');
  if (!box || !btn) return;
  function say(t) { out.textContent = t; }
  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    btn.disabled = true; say('This browser does not support push notifications.'); return;
  }
  function key(b64) {
    var s = (b64 + '='.repeat((4 - b64.length % 4) % 4)).replace(/-/g, '+').replace(/_/g, '/'), raw = atob(s), a = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) a[i] = raw.charCodeAt(i);
    return a;
  }
  btn.addEventListener('click', function () {
    btn.disabled = true; say('Asking for permission…');
    Notification.requestPermission().then(function (p) {
      if (p !== 'granted') throw new Error('Permission was not granted. Allow notifications for this site in your browser settings.');
      return navigator.serviceWorker.register('/sw.js', { scope: '/' });
    }).then(function (reg) { return navigator.serviceWorker.ready.then(function () { return reg; }); })
    .then(function (reg) { return reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key(box.dataset.vapid) }); })
    .then(function (sub) {
      return fetch('/t/' + box.dataset.tenant + '/push/subscribe', { method: 'POST', credentials: 'same-origin',
        headers: { 'content-type': 'application/json', 'x-csrf-token': box.dataset.csrf }, body: JSON.stringify(sub.toJSON()) });
    }).then(function (r) {
      if (!r.ok) throw new Error('The server could not save this device (' + r.status + ').');
      say('Alerts are on for this device. Reloading…'); setTimeout(function () { location.reload(); }, 800);
    }).catch(function (e) { btn.disabled = false; say(e.message || String(e)); });
  });
})();
