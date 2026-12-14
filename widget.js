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
      #ai-assist-widget-root,#ai-assist-widget-root *{box-sizing:border-box;font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
      #aaw-launcher{position:fixed;right:22px;bottom:22px;z-index:2147483000;border:1px solid rgba(255,255,255,.32);border-radius:999px;padding:14px 20px;color:#fff;background:linear-gradient(115deg,var(--aaw-color,#6256d9),#7665f2 58%,#279bd1);font-size:13px;font-weight:750;letter-spacing:-.01em;cursor:pointer;box-shadow:0 14px 34px rgba(33,28,90,.32),inset 0 1px rgba(255,255,255,.24);transition:transform .2s,box-shadow .2s}
      #aaw-launcher:hover{transform:translateY(-3px);box-shadow:0 18px 42px rgba(33,28,90,.42),inset 0 1px rgba(255,255,255,.24)}
      #aaw-panel{position:fixed;right:22px;bottom:84px;z-index:2147483000;width:370px;max-width:calc(100vw - 28px);height:520px;max-height:calc(100vh - 110px);display:none;flex-direction:column;overflow:hidden;border:1px solid rgba(173,190,223,.24);border-radius:22px;background:#0d162b;box-shadow:0 30px 90px rgba(4,8,24,.52),inset 0 1px rgba(255,255,255,.08);opacity:0;transform:translateY(12px) scale(.985);transform-origin:bottom right;transition:opacity .2s ease,transform .25s cubic-bezier(.2,.8,.2,1)}
      #aaw-panel.aaw-visible{opacity:1;transform:translateY(0) scale(1)}
      #aaw-header{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:17px 18px;color:#fff;background:linear-gradient(120deg,var(--aaw-color,#6256d9),#303d7d 67%,#14547c);border-bottom:1px solid rgba(255,255,255,.12)}
      #aaw-title{font-size:14px;font-weight:800;letter-spacing:-.02em}#aaw-subtitle{margin-top:4px;color:#d6def3;font-size:11px}
      #aaw-close{border:1px solid rgba(255,255,255,.16);width:34px;height:34px;border-radius:10px;color:#fff;background:rgba(255,255,255,.08);font-size:21px;cursor:pointer}
      #aaw-messages{flex:1;display:flex;flex-direction:column;gap:10px;overflow-y:auto;padding:16px;background:radial-gradient(circle at 88% 0,rgba(103,84,225,.12),transparent 36%),#0a1122;overscroll-behavior:contain}
      .aaw-msg{max-width:88%;padding:11px 13px;border-radius:15px;font-size:13px;line-height:1.5;white-space:pre-wrap;overflow-wrap:anywhere;box-shadow:0 6px 18px rgba(0,0,0,.12)}
      .aaw-bot{align-self:flex-start;color:#eaf0ff;background:#172540;border:1px solid rgba(173,190,223,.1);border-top-left-radius:6px}
      .aaw-user{align-self:flex-end;color:#fff;background:linear-gradient(125deg,var(--aaw-color,#6256d9),#397bd4);border:1px solid rgba(255,255,255,.13);border-top-right-radius:6px}
      #aaw-tools{display:flex;gap:8px;padding:10px 12px;border-top:1px solid rgba(173,190,223,.13);background:#0d172c}
      #aaw-tools button{flex:1;min-height:39px;border:1px solid rgba(173,190,223,.19);border-radius:10px;padding:8px 9px;color:#d9e1f4;background:rgba(255,255,255,.045);font-size:12px;font-weight:650;cursor:pointer}
      #aaw-tools button:hover{background:rgba(255,255,255,.1)}
      #aaw-input-row{display:flex;gap:8px;padding:11px 12px;border-top:1px solid rgba(173,190,223,.12);background:#0d172c}
      #aaw-input{min-width:0;flex:1;min-height:42px;border:1px solid rgba(173,190,223,.2);border-radius:11px;padding:10px 12px;color:#f5f7ff;background:#111f39;font-size:13px}
      #aaw-input::placeholder{color:#8392ae}
      #aaw-send{min-width:44px;border:0;border-radius:11px;padding:0 13px;color:#fff;background:linear-gradient(125deg,var(--aaw-color,#6256d9),#357fce);font-weight:800;cursor:pointer}
      #aaw-send:disabled,#aaw-lead button:disabled{opacity:.55;cursor:wait}
      #aaw-lead{display:none;flex-direction:column;gap:8px;padding:11px 12px;border-top:1px solid rgba(173,190,223,.12);background:#111d34}
      #aaw-lead input{width:100%;min-height:42px;border:1px solid rgba(173,190,223,.18);border-radius:10px;padding:10px 11px;color:#f5f7ff;background:#0a1428;font-size:13px}
      #aaw-lead input::placeholder{color:#8492ad}
      #aaw-lead .aaw-hp{position:absolute!important;left:-10000px!important;width:1px!important;height:1px!important;opacity:0!important;pointer-events:none!important}
      #aaw-sr{position:absolute!important;width:1px!important;height:1px!important;padding:0!important;margin:-1px!important;overflow:hidden!important;clip:rect(0,0,0,0)!important;white-space:nowrap!important;border:0!important}
      #aaw-privacy-note{padding:7px 10px 10px;color:#8592aa;background:#0d172c;font-size:10px;line-height:1.5;text-align:center}
      #aaw-privacy-note a{color:#c4b5fd;text-decoration:underline;text-underline-offset:2px}
      #aaw-lead button{border:0;border-radius:10px;min-height:42px;padding:10px;color:#fff;background:linear-gradient(120deg,#0eaa8a,#148b9d);font-weight:750;cursor:pointer}
      #aaw-status{min-height:16px;color:#7ee8c8;font-size:11px}
      #ai-assist-widget-root button:focus-visible,#ai-assist-widget-root input:focus-visible{outline:3px solid rgba(167,139,250,.8);outline-offset:3px}
      @media(max-width:480px){#aaw-panel{right:10px;bottom:76px;width:calc(100vw - 20px);height:min(540px,calc(100dvh - 96px));max-height:calc(100dvh - 96px);border-radius:19px}#aaw-launcher{right:12px;bottom:12px}}
      @media(prefers-reduced-motion:reduce){#aaw-launcher,#aaw-panel{transition:none!important}#aaw-launcher:hover{transform:none}}
    
/* Client widget: neutral canvas, clear messages and simple controls. */
#ai-assist-widget-root{--aaw-paper:#fffdf8;--aaw-ink:#20251f;--aaw-muted:#5d685e;--aaw-green:#315b43;--aaw-orange:#a8442e;color-scheme:light}
#aaw-launcher{color:#fffdf8;background:var(--aaw-color,#315b43);border:1px solid rgba(32,37,31,.12);border-radius:10px;padding:13px 17px;box-shadow:0 6px 18px rgba(32,37,31,.18);letter-spacing:-.01em;transition:transform .18s ease,background .18s ease,box-shadow .18s ease}
#aaw-launcher:hover{transform:translateY(-2px);box-shadow:0 9px 22px rgba(32,37,31,.2)}
#aaw-panel{color:var(--aaw-ink);border:1px solid #d6d9cf;border-radius:14px;background:var(--aaw-paper);box-shadow:0 20px 55px rgba(32,37,31,.2)}
#aaw-header{color:#fffdf8;background:var(--aaw-color,#315b43);border-bottom:0;padding:16px 17px}
#aaw-title{color:#fffdf8;font-size:14px;font-weight:800}
#aaw-subtitle{color:#e3eadf;font-size:11px}
#aaw-close{color:#fffdf8;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.28);border-radius:8px}
#aaw-messages{background:#f4f1e8}
.aaw-msg{border-radius:12px;font-size:13px;line-height:1.6;box-shadow:none}
.aaw-bot{color:#20251f;background:#fffdf8;border:1px solid #e0e1d9}
.aaw-user{color:#fff;background:var(--aaw-color,#315b43);border:1px solid var(--aaw-color,#315b43)}
#aaw-tools,#aaw-input-row{background:#fffdf8;border-top-color:#e3e4dc}
#aaw-tools button{color:#315b43;background:#f2f2eb;border:1px solid #d8ddd3;border-radius:8px}
#aaw-tools button:hover{background:#e7eee6}
#aaw-input{color:#20251f;background:#fff;border:1px solid #cfd5ca;border-radius:8px}
#aaw-input::placeholder{color:#687368}
#aaw-send{color:#fff;background:var(--aaw-color,#315b43);border-radius:8px}
#aaw-lead{background:#f1efe7;border-top-color:#e0e1d9}
#aaw-lead input{color:#20251f;background:#fffdf8;border:1px solid #cfd5ca;border-radius:8px}
#aaw-lead input::placeholder{color:#687368}
#aaw-lead button{color:#fff;background:#a8442e;border-radius:8px}
#aaw-status{color:#315b43}
#aaw-privacy-note{color:#687368;background:#fffdf8}
#aaw-privacy-note a{color:#315b43}
#ai-assist-widget-root button:focus-visible,#ai-assist-widget-root input:focus-visible{outline:3px solid #315b43;outline-offset:3px}
@media(prefers-reduced-motion:reduce){#aaw-launcher,#aaw-panel{transition:none!important}#aaw-launcher:hover{transform:none}}


/* Client-facing widget: warm paper, deep green, a small terracotta signal. */
#ai-assist-widget-root{--aaw-paper:#fffdf8;--aaw-ink:#20251f;--aaw-muted:#626a60;--aaw-green:#315b43;--aaw-rust:#a8442e;color-scheme:light}
#aaw-launcher{min-height:50px;right:clamp(12px,2vw,22px);bottom:calc(14px + env(safe-area-inset-bottom,0px));padding:13px 18px;border-radius:10px;color:#fffdf8;background:var(--aaw-color,var(--aaw-green));border:1px solid rgba(32,37,31,.14);box-shadow:0 7px 20px rgba(32,37,31,.2);font-size:13px;letter-spacing:-.01em}
#aaw-launcher:hover{transform:translateY(-2px);box-shadow:0 10px 24px rgba(32,37,31,.22)}
#aaw-panel{right:clamp(12px,2vw,22px);bottom:calc(78px + env(safe-area-inset-bottom,0px));width:min(390px,calc(100vw - 24px));height:min(620px,calc(100dvh - 112px - env(safe-area-inset-bottom,0px)));max-height:calc(100dvh - 112px - env(safe-area-inset-bottom,0px));border:1px solid #cfd5ca;border-radius:15px;background:var(--aaw-paper);box-shadow:0 22px 64px rgba(32,37,31,.22),8px 8px 0 rgba(216,217,207,.8);transform:translateY(10px);transition:opacity .2s ease,transform .22s ease}
#aaw-panel.aaw-visible{opacity:1;transform:translateY(0)}
#aaw-header{min-height:72px;padding:14px 16px;color:#fffdf8;background:var(--aaw-color,var(--aaw-green));border-bottom:3px solid var(--aaw-rust)}
#aaw-title{color:#fffdf8;font-family:Georgia,"Times New Roman",serif;font-size:17px;font-weight:500;letter-spacing:-.025em}
#aaw-subtitle{color:#e4ebe2;font-size:11px}
#aaw-close{display:grid;place-items:center;width:44px;height:44px;flex:0 0 44px;border:1px solid rgba(255,255,255,.3);border-radius:8px;color:#fffdf8;background:rgba(255,255,255,.1);font-size:22px}
#aaw-messages{gap:11px;padding:17px 15px;background:#f4f1e8;scrollbar-width:thin;scrollbar-color:#c8cec2 transparent}
.aaw-msg{max-width:88%;padding:11px 13px;border-radius:11px;font-size:13px;line-height:1.62;overflow-wrap:anywhere;animation:aaw-message-in .22s ease both}
.aaw-bot{color:#20251f;background:#fffdf8;border:1px solid #e0e1d9;border-top-left-radius:4px}
.aaw-user{color:#fffdf8;background:var(--aaw-color,var(--aaw-green));border:1px solid var(--aaw-color,var(--aaw-green));border-top-right-radius:4px}
#aaw-tools{gap:8px;padding:10px 12px;background:#fffdf8;border-top:1px solid #e3e4dc}
#aaw-tools button{min-height:44px;color:#315b43;background:#f0f1e9;border:1px solid #d8ddd3;border-radius:8px;font-size:12px}
#aaw-input-row{padding:10px 12px;background:#fffdf8;border-top:1px solid #e3e4dc}
#aaw-input{min-height:46px;color:#20251f;background:#fff;border:1px solid #cfd5ca;border-radius:8px;font-size:13px}
#aaw-input::placeholder{color:#687368}
#aaw-send{min-width:46px;min-height:46px;color:#fffdf8;background:var(--aaw-color,var(--aaw-green));border-radius:8px}
#aaw-lead{gap:9px;padding:12px;background:#f0eee7;border-top:1px solid #e0e1d9;animation:aaw-form-in .18s ease both}
#aaw-lead input{min-height:46px;color:#20251f;background:#fffdf8;border:1px solid #cfd5ca;border-radius:8px;font-size:13px}
#aaw-lead button{min-height:46px;color:#fffdf8;background:var(--aaw-rust);border-radius:8px}
#aaw-status{color:#315b43;line-height:1.45}
#aaw-privacy-note{padding:9px 12px calc(10px + env(safe-area-inset-bottom,0px));color:#626a60;background:#fffdf8;font-size:10px;line-height:1.55}
#aaw-privacy-note a{color:#315b43;text-underline-offset:2px}
.aaw-sr{position:absolute!important;width:1px!important;height:1px!important;padding:0!important;margin:-1px!important;overflow:hidden!important;clip:rect(0,0,0,0)!important;white-space:nowrap!important;border:0!important}
.aaw-typing::after{content:"";display:inline-block;width:18px;height:4px;margin-left:6px;vertical-align:middle;border-radius:5px;background:radial-gradient(circle,#8b9689 1.5px,transparent 2px) 0 0/6px 4px repeat-x;animation:aaw-typing-pulse .8s ease-in-out infinite}
#aaw-panel button:focus-visible,#aaw-panel input:focus-visible{outline:3px solid #a8442e;outline-offset:3px}
@keyframes aaw-message-in{from{opacity:0;translate:0 6px}to{opacity:1;translate:0 0}}
@keyframes aaw-form-in{from{opacity:0;translate:0 5px}to{opacity:1;translate:0 0}}
@keyframes aaw-typing-pulse{0%,100%{opacity:.35}50%{opacity:1}}
@media(max-width:480px){
  #aaw-launcher{right:12px;bottom:calc(12px + env(safe-area-inset-bottom,0px))}
  #aaw-panel{right:10px;bottom:calc(72px + env(safe-area-inset-bottom,0px));width:calc(100vw - 20px);height:calc(100dvh - 88px - env(safe-area-inset-bottom,0px));max-height:calc(100dvh - 88px - env(safe-area-inset-bottom,0px));border-radius:13px}
}
@media(prefers-reduced-motion:reduce){
  #aaw-panel,.aaw-msg,#aaw-lead{animation:none!important;transition:none!important}
  .aaw-typing::after{animation:none!important}
}
</style>
    <button id="aaw-launcher" type="button" aria-expanded="false" aria-controls="aaw-panel">✦ Задать вопрос</button>
    <section id="aaw-panel" role="dialog" aria-labelledby="aaw-title" aria-modal="false" aria-hidden="true">
      <header id="aaw-header"><div><div id="aaw-title">AI-консультант</div><div id="aaw-subtitle">Ответим на ваши вопросы</div></div><button id="aaw-close" type="button" aria-label="Закрыть чат">×</button></header>
      <div id="aaw-messages" role="log" aria-live="polite" aria-relevant="additions"><div class="aaw-msg aaw-bot">Здравствуйте! Чем могу помочь?</div></div>
      <div id="aaw-tools"><button id="aaw-lead-toggle" type="button" aria-controls="aaw-lead" aria-expanded="false">Оставить заявку</button></div>
      <form id="aaw-lead"><input id="aaw-website" class="aaw-hp" tabindex="-1" autocomplete="off" aria-hidden="true" placeholder="Оставьте это поле пустым"><label class="aaw-sr" for="aaw-name">Ваше имя</label><input id="aaw-name" autocomplete="name" maxlength="100" placeholder="Ваше имя" required><label class="aaw-sr" for="aaw-phone">Телефон или Telegram</label><input id="aaw-phone" autocomplete="tel" maxlength="80" placeholder="Телефон или Telegram" required><button id="aaw-lead-submit" type="submit">Отправить заявку</button><div id="aaw-status" role="status" aria-live="polite"></div></form>
      <div id="aaw-input-row"><input id="aaw-input" maxlength="1000" placeholder="Напишите вопрос..." aria-label="Ваш вопрос"><button id="aaw-send" type="button" aria-label="Отправить сообщение">➤</button></div>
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
  let leadBusy = false;
  let leadRequestId = "";
  let leadRequestSignature = "";

  function addMessage(text, who) {
    const node = document.createElement('div');
    node.className = 'aaw-msg ' + (who === 'user' ? 'aaw-user' : 'aaw-bot');
    if (who !== 'user' && text === 'Печатает…') {
      node.classList.add('aaw-typing');
      node.setAttribute('aria-label', 'Консультант формирует ответ');
    }
    node.textContent = String(text);
    $('aaw-messages').appendChild(node);
    $('aaw-messages').scrollTop = $('aaw-messages').scrollHeight;
    return node;
  }
  async function postJson(path, body) {
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), 30000);
    try {
      const response = await fetch(apiBase + path, {
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify(body),
        signal:controller.signal
      });
      let data = {}; try { data = await response.json(); } catch (_) {}
      if (!response.ok) {
        const error = new Error(data.error || ('HTTP ' + response.status));
        error.status = response.status;
        throw error;
      }
      return data;
    } catch (error) {
      if (error.name === 'AbortError') {
        const timeoutError = new Error('Превышено время ожидания ответа. Попробуйте ещё раз.');
        timeoutError.code = 'REQUEST_TIMEOUT';
        throw timeoutError;
      }
      throw error;
    } finally {
      window.clearTimeout(timeoutId);
    }
  }
  async function sendMessage() {
    const input = $('aaw-input');
    const question = input.value.trim();
    if (!question || busy) return;
    input.value = '';
    addMessage(question, 'user');
    history.push({role:'user', content:question});
    const pending = addMessage('Печатает…', 'bot');
    busy = true; $('aaw-send').disabled = true; $('aaw-input').disabled = true;
    try {
      const result = await postJson('/api/chat', {
        client_id:clientId,
        history:history.slice(-10),
        session_id:widgetSessionId,
        request_id:trackingId()
      });
      const answer = result.reply || 'Не удалось получить ответ. Попробуйте ещё раз.';
      pending.classList.remove('aaw-typing');
      pending.removeAttribute('aria-label');
      pending.textContent = answer;
      history.push({role:'assistant', content:answer});
    } catch (error) {
      pending.classList.remove('aaw-typing');
      pending.removeAttribute('aria-label');
      pending.textContent = error.status === 429
        ? error.message
        : 'Не удалось связаться с консультантом. Попробуйте позже или оставьте заявку.';
      console.error('AI-Assist chat error:', error);
    } finally {
      busy = false;
      $('aaw-send').disabled = false;
      $('aaw-input').disabled = false;
    }
  }
  let panelCloseTimer = 0;
  let panelOpenFrame = 0;
  function setPanelOpen(open) {
    const panel = $('aaw-panel');
    if (panelCloseTimer) window.clearTimeout(panelCloseTimer);
    if (panelOpenFrame) window.cancelAnimationFrame(panelOpenFrame);
    if (open) {
      panel.style.display = 'flex';
      panel.setAttribute('aria-hidden', 'false');
      panelOpenFrame = window.requestAnimationFrame(() => {
        panelOpenFrame = 0;
        if (panel.getAttribute('aria-hidden') === 'false') panel.classList.add('aaw-visible');
      });
    } else {
      panel.classList.remove('aaw-visible');
      panel.setAttribute('aria-hidden', 'true');
      panelCloseTimer = window.setTimeout(() => {
        if (!panel.classList.contains('aaw-visible')) panel.style.display = 'none';
      }, 230);
    }
    $('aaw-launcher').setAttribute('aria-expanded', String(open));
    $('aaw-launcher').textContent = open ? '✕ Закрыть' : '✦ Задать вопрос';
    if (open) $('aaw-input').focus();
    else $('aaw-launcher').focus();
  }
  $('aaw-launcher').addEventListener('click', () => setPanelOpen($('aaw-panel').style.display !== 'flex'));
  $('aaw-close').addEventListener('click', () => setPanelOpen(false));
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && $('aaw-panel').style.display === 'flex') setPanelOpen(false);
  });
  $('aaw-send').addEventListener('click', sendMessage);
  $('aaw-input').addEventListener('keydown', event => { if (event.key === 'Enter') sendMessage(); });
  $('aaw-lead-toggle').addEventListener('click', () => {
    const form = $('aaw-lead');
    const open = form.style.display !== 'flex';
    form.style.display = open ? 'flex' : 'none';
    $('aaw-lead-toggle').setAttribute('aria-expanded', String(open));
    $('aaw-lead-toggle').textContent = open ? 'Скрыть форму' : 'Оставить заявку';
    if (open) $('aaw-name').focus();
  });
  $('aaw-lead').addEventListener('submit', async event => {
    event.preventDefault();
    if (leadBusy) return;
    const name = $('aaw-name').value.trim(); const phone = $('aaw-phone').value.trim(); const status = $('aaw-status');
    const submit = $('aaw-lead-submit');
    if (!name || !phone) { status.textContent = 'Заполните оба поля.'; return; }
    const signature = JSON.stringify([name, phone]);
    if (signature !== leadRequestSignature) {
      leadRequestSignature = signature;
      leadRequestId = trackingId();
    }
    leadBusy = true;
    submit.disabled = true;
    submit.textContent = 'Отправляем…';
    status.textContent = 'Отправляем заявку…';
    try {
      const result = await postJson('/api/lead', {
        client_id:clientId,
        name,
        phone,
        website:$('aaw-website').value,
        session_id:widgetSessionId,
        request_id:leadRequestId
      });
      if (result.status !== 'ok') throw new Error('Сервер не подтвердил сохранение заявки.');
      status.textContent = result.duplicate ? 'Заявка уже принята ранее.' : 'Спасибо! Заявка принята.';
      leadRequestId = '';
      leadRequestSignature = '';
      $('aaw-name').value = ''; $('aaw-phone').value = ''; $('aaw-website').value = '';
    } catch (error) {
      status.textContent = error.status === 429
        ? error.message
        : 'Не удалось отправить заявку. Попробуйте позже.';
      console.error('AI-Assist lead error:', error);
    } finally {
      leadBusy = false;
      submit.disabled = false;
      submit.textContent = 'Отправить заявку';
    }
  });

  // Load per-company display settings with a bounded wait; defaults remain usable.
  const configController = new AbortController();
  const configTimeoutId = window.setTimeout(() => configController.abort(), 10000);
  fetch(apiBase + '/api/config?client_id=' + encodeURIComponent(clientId), { signal:configController.signal })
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
    .catch(error => console.error('AI-Assist config error:', error))
    .finally(() => window.clearTimeout(configTimeoutId));
})();
