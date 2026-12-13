(function () {
  'use strict';
  const script = document.currentScript;
  if (!script || !script.src) return;
  const scriptUrl = new URL(script.src, window.location.href);
  const apiBase = scriptUrl.origin;
  const clientId = scriptUrl.searchParams.get('client');
  if (!clientId) { console.error('AI-Assist: add ?client=YOUR_CLIENT_ID to the script URL'); return; }
  if (document.getElementById('ai-assist-widget-root')) return;

  const root = document.createElement('div');
  root.id = 'ai-assist-widget-root';
  root.innerHTML = `
    <style>
      #ai-assist-widget-root, #ai-assist-widget-root * { box-sizing:border-box; font-family:Arial,sans-serif; }
      #aaw-launcher { position:fixed; right:22px; bottom:22px; z-index:2147483000; border:0; border-radius:999px; padding:14px 19px; color:#fff; background:var(--aaw-color,#111827); font-size:14px; font-weight:700; cursor:pointer; box-shadow:0 8px 24px #0002; }
      #aaw-panel { position:fixed; right:22px; bottom:82px; z-index:2147483000; width:350px; max-width:calc(100vw - 28px); height:470px; max-height:calc(100vh - 110px); display:none; flex-direction:column; overflow:hidden; border:1px solid #e5e7eb; border-radius:14px; background:#fff; box-shadow:0 16px 48px #0003; }
      #aaw-header { display:flex; justify-content:space-between; align-items:center; gap:12px; padding:14px 16px; color:#fff; background:var(--aaw-color,#111827); }
      #aaw-title { font-size:14px; font-weight:700; } #aaw-subtitle { margin-top:3px; color:#d1d5db; font-size:11px; }
      #aaw-close { border:0; color:#fff; background:transparent; font-size:23px; cursor:pointer; }
      #aaw-messages { flex:1; display:flex; flex-direction:column; gap:9px; overflow-y:auto; padding:14px; background:#f9fafb; }
      .aaw-msg { max-width:88%; padding:10px 12px; border-radius:11px; font-size:13px; line-height:1.45; white-space:pre-wrap; overflow-wrap:anywhere; }
      .aaw-bot { align-self:flex-start; color:#111827; background:#e5e7eb; } .aaw-user { align-self:flex-end; color:#fff; background:var(--aaw-color,#111827); }
      #aaw-tools { display:flex; gap:7px; padding:9px 12px; border-top:1px solid #e5e7eb; }
      #aaw-tools button { flex:1; border:1px solid #e5e7eb; border-radius:7px; padding:8px 6px; color:#111827; background:#fff; font-size:12px; cursor:pointer; }
      #aaw-input-row { display:flex; gap:7px; padding:10px; border-top:1px solid #e5e7eb; background:#fff; }
      #aaw-input { min-width:0; flex:1; border:1px solid #d1d5db; border-radius:8px; padding:10px; color:#111827; font-size:13px; }
      #aaw-send { border:0; border-radius:8px; padding:0 13px; color:#fff; background:var(--aaw-color,#111827); font-weight:700; cursor:pointer; }
      #aaw-lead { display:none; flex-direction:column; gap:7px; padding:10px 12px; border-top:1px solid #e5e7eb; background:#f3f4f6; }
      #aaw-lead input { width:100%; border:1px solid #d1d5db; border-radius:7px; padding:9px; font-size:13px; }
      #aaw-lead .aaw-hp { position:absolute!important; left:-10000px!important; width:1px!important; height:1px!important; opacity:0!important; pointer-events:none!important; }
      #aaw-privacy-note { padding:6px 10px 9px; color:#667085; background:#fff; font-size:10px; line-height:1.4; text-align:center; }
      #aaw-privacy-note a { color:#475467; text-decoration:underline; }
      #aaw-lead button { border:0; border-radius:7px; padding:9px; color:#fff; background:#059669; font-weight:700; cursor:pointer; }
      #aaw-status { min-height:15px; color:#047857; font-size:11px; }
      @media(max-width:480px) { #aaw-panel { right:10px; bottom:76px; width:calc(100vw - 20px); height:min(470px,calc(100vh - 100px)); } #aaw-launcher { right:12px; bottom:12px; } }
    </style>
    <button id="aaw-launcher" type="button">💬 Задать вопрос</button>
    <section id="aaw-panel" aria-label="AI-консультант" aria-live="polite">
      <header id="aaw-header"><div><div id="aaw-title">AI-консультант</div><div id="aaw-subtitle">Ответим на ваши вопросы</div></div><button id="aaw-close" type="button" aria-label="Закрыть чат">×</button></header>
      <div id="aaw-messages"><div class="aaw-msg aaw-bot">Здравствуйте! Чем могу помочь?</div></div>
      <div id="aaw-tools"><button id="aaw-lead-toggle" type="button">Оставить заявку</button></div>
      <form id="aaw-lead"><input id="aaw-website" class="aaw-hp" tabindex="-1" autocomplete="off" aria-hidden="true" placeholder="Оставьте это поле пустым"><input id="aaw-name" autocomplete="name" maxlength="100" placeholder="Ваше имя" required><input id="aaw-phone" autocomplete="tel" maxlength="80" placeholder="Телефон или Telegram" required><button type="submit">Отправить заявку</button><div id="aaw-status" role="status"></div></form>
      <div id="aaw-input-row"><input id="aaw-input" maxlength="1000" placeholder="Напишите вопрос..." aria-label="Ваш вопрос"><button id="aaw-send" type="button">➤</button></div>
      <div id="aaw-privacy-note">Не отправляйте платёжные или другие чувствительные данные.<br><a id="aaw-privacy-link" href="${apiBase}/privacy" target="_blank" rel="noopener noreferrer">Политика конфиденциальности AI-Assist</a><span id="aaw-company-privacy" hidden> · <a id="aaw-company-privacy-link" href="#" target="_blank" rel="noopener noreferrer">Политика компании</a></span></div>
    </section>`;
  document.body.appendChild(root);
  const $ = id => root.querySelector('#' + id);
  const history = [];
  function trackingId() {
    if (window.crypto && typeof window.crypto.randomUUID === 'function') return window.crypto.randomUUID();
    return 'aaw_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2,14);
  }
  const widgetSessionId = trackingId();
  let busy = false;

  function addMessage(text, who) {
    const node = document.createElement('div');
    node.className = 'aaw-msg ' + (who === 'user' ? 'aaw-user' : 'aaw-bot');
    node.textContent = String(text);
    $('aaw-messages').appendChild(node);
    $('aaw-messages').scrollTop = $('aaw-messages').scrollHeight;
    return node;
  }
  async function postJson(path, body) {
    const response = await fetch(apiBase + path, { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body) });
    let data = {}; try { data = await response.json(); } catch (_) {}
    if (!response.ok) {
      const error = new Error(data.error || ('HTTP ' + response.status));
      error.status = response.status;
      throw error;
    }
    return data;
  }
  async function sendMessage() {
    const input = $('aaw-input');
    const question = input.value.trim();
    if (!question || busy) return;
    input.value = '';
    addMessage(question, 'user');
    history.push({role:'user', content:question});
    const pending = addMessage('Печатает…', 'bot');
    busy = true; $('aaw-send').disabled = true;
    try {
      const result = await postJson('/api/chat', {
        client_id:clientId,
        history:history.slice(-10),
        session_id:widgetSessionId,
        request_id:trackingId()
      });
      const answer = result.reply || 'Не удалось получить ответ. Попробуйте ещё раз.';
      pending.textContent = answer; history.push({role:'assistant', content:answer});
    } catch (error) {
      pending.textContent = error.status === 429
        ? error.message
        : 'Не удалось связаться с консультантом. Попробуйте позже или оставьте заявку.';
      console.error('AI-Assist chat error:', error);
    } finally { busy = false; $('aaw-send').disabled = false; }
  }
  $('aaw-launcher').addEventListener('click', () => {
    const panel = $('aaw-panel'); const open = panel.style.display !== 'flex';
    panel.style.display = open ? 'flex' : 'none'; $('aaw-launcher').textContent = open ? '✕ Закрыть' : '💬 Задать вопрос';
    if (open) $('aaw-input').focus();
  });
  $('aaw-close').addEventListener('click', () => { $('aaw-panel').style.display = 'none'; $('aaw-launcher').textContent = '💬 Задать вопрос'; });
  $('aaw-send').addEventListener('click', sendMessage);
  $('aaw-input').addEventListener('keydown', event => { if (event.key === 'Enter') sendMessage(); });
  $('aaw-lead-toggle').addEventListener('click', () => {
    const form = $('aaw-lead'); form.style.display = form.style.display === 'flex' ? 'none' : 'flex';
  });
  $('aaw-lead').addEventListener('submit', async event => {
    event.preventDefault();
    const name = $('aaw-name').value.trim(); const phone = $('aaw-phone').value.trim(); const status = $('aaw-status');
    if (!name || !phone) { status.textContent = 'Заполните оба поля.'; return; }
    status.textContent = 'Отправляем…';
    try {
      await postJson('/api/lead', {
        client_id:clientId,
        name,
        phone,
        website:$('aaw-website').value,
        session_id:widgetSessionId
      });
      status.textContent = 'Спасибо! Заявка отправлена.';
      $('aaw-name').value = ''; $('aaw-phone').value = ''; $('aaw-website').value = '';
    } catch (error) {
      status.textContent = error.status === 429
        ? error.message
        : 'Не удалось отправить заявку. Попробуйте позже.';
      console.error('AI-Assist lead error:', error);
    }
  });

  // Load per-company name, greeting and theme from the backend.
  fetch(apiBase + '/api/config?client_id=' + encodeURIComponent(clientId))
    .then(response => { if (!response.ok) throw new Error('Config HTTP ' + response.status); return response.json(); })
    .then(config => {
      if (config.theme_color) root.style.setProperty('--aaw-color', config.theme_color);
      if (config.name) $('aaw-title').textContent = config.name;
      if (config.subtitle) $('aaw-subtitle').textContent = config.subtitle;
      if (config.greeting) $('aaw-messages').firstElementChild.textContent = config.greeting;
      if (config.privacy_url) {
        $('aaw-company-privacy-link').href = config.privacy_url;
        $('aaw-company-privacy').hidden = false;
      }
    })
    .catch(error => console.error('AI-Assist config error:', error));
})();
