"""
Продающий B2B-сайт (чистый минималистичный стиль без неона) с живым AI-консультантом,
переключателем ниш, калькулятором окупаемости, FAQ-аккордеоном и сбором заявок.
Работает на стандартном Python 3 без установки сторонних библиотек.
"""

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# --- НАСТРОЙКИ (вставьте ваш ключ OpenRouter вместо текста в кавычках) ---
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "openrouter/free")
PORT = int(os.getenv("PORT", "8000"))

NICHE_PROMPTS = {
    "studio": """
Ты — демонстрационный AI-консультант платформы AI-Assist. Отвечай деловым, спокойным языком в 2–4 предложениях.
AI-Assist предоставляет настраиваемый чат-виджет для сайта, использующий инструкции и материалы конкретной компании. В административной панели доступны настройки компаний, разрешённых доменов, лимитов, заявок, статусов и CSV-экспорт.
На публичной странице указаны примеры тарифов: «Старт» — 350 BYN разово, «Бизнес» — 550 BYN разово, «Поддержка» — 100 BYN/мес. Расходы на AI-провайдера могут оплачиваться отдельно. Объём работ, сроки, тестирование и сопровождение согласуются после проверки сайта и материалов.
Не обещай фиксированную скорость ответа, работу без перебоев, гарантированный рост продаж, бесплатный тест или интеграции, которых нет в описании. Не выдумывай условия. Если не знаешь ответ — предложи оставить заявку.
""".strip(),
    "detailing": """
Ты — AI-администратор автодетейлинг-студии «Грань» (Минск). Отвечай кратко и по делу (2–3 предложения).
Прайс: комплексная мойка — от 90 BYN (1.5 ч), химчистка салона — от 260 BYN (6 ч), полировка кузова — от 400 BYN (1 день), керамика — от 600 BYN.
Не выдумывай акции. Для записи предлагай оставить контакт через форму заявки.
""".strip(),
    "dental": """
Ты — AI-администратор стоматологии «ДентаПро». Отвечай спокойно, заботливо и кратко (2–3 предложения).
Прайс: консультация и осмотр — 45 BYN, профгигиена (ультразвук + AirFlow) — 160 BYN, лечение кариеса — от 190 BYN, отбеливание — от 450 BYN.
Точный план лечения называет врач на очном осмотре. Предлагай записаться на удобное время через форму заявки.
""".strip(),
    "school": """
Ты — AI-куратор онлайн-школы английского языка «SpeakUp». Отвечай дружелюбно и чётко (2–3 предложения).
Условия: индивидуальные уроки — 45 BYN / 50 мин, мини-группы — 280 BYN / мес (8 занятий). Первый пробный урок с определением уровня — бесплатно.
Предлагай записаться на бесплатный пробный урок через форму заявки.
""".strip(),
}

HTML_PAGE = """<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AI-Assist — AI-консультант и сбор заявок для сайта бизнеса</title>
  <meta name="description" content="AI-Assist — настраиваемый AI-виджет для сайта бизнеса: ответы по материалам компании, сбор заявок, контроль обращений и лимитов в административной панели.">
  <meta name="theme-color" content="#f4f1e8">
  <meta property="og:type" content="website">
  <meta property="og:title" content="AI-Assist — AI-консультант для сайта бизнеса">
  <meta property="og:description" content="Настраиваемый AI-виджет, который помогает отвечать на вопросы посетителей и собирать обращения в одной панели.">
  <meta property="og:locale" content="ru_BY">
  <meta name="robots" content="index,follow">
  <style>
    :root {
      --bg: #fafafa;
      --surface: #ffffff;
      --surface-muted: #f3f4f6;
      --ink: #111827;
      --ink-secondary: #4b5563;
      --ink-muted: #6b7280;
      --border: #e5e7eb;
      --accent: #1d4ed8;
      --accent-soft: #eff6ff;
      --green: #059669;
      --green-soft: #ecfdf5;
    }
    * { box-sizing: border-box; font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    html { scroll-behavior: smooth; }
    body { margin: 0; background: var(--bg); color: var(--ink); line-height: 1.55; -webkit-font-smoothing: antialiased; }
    .wrap { max-width: 1120px; margin: 0 auto; padding: 0 24px; }

    /* Навигация */
    header {
      position: sticky; top: 0; z-index: 50; background: rgba(250, 250, 250, 0.9);
      backdrop-filter: blur(8px); border-bottom: 1px solid var(--border);
    }
    .nav { display: flex; justify-content: space-between; align-items: center; height: 68px; }
    .brand { font-weight: 700; font-size: 16px; letter-spacing: -0.02em; color: var(--ink); text-decoration: none; display: flex; align-items: center; gap: 8px; }
    .brand-mark { width: 22px; height: 22px; border-radius: 6px; background: var(--ink); color: #fff; display: grid; place-items: center; font-size: 12px; font-weight: 700; }
    .nav-links { display: flex; gap: 28px; align-items: center; }
    .nav-links a { color: var(--ink-secondary); text-decoration: none; font-size: 14px; font-weight: 500; }
    .nav-links a:hover { color: var(--ink); }
    .btn {
      display: inline-flex; align-items: center; justify-content: center; gap: 8px;
      border-radius: 8px; font-size: 14px; font-weight: 600; cursor: pointer;
      transition: background 0.15s, border-color 0.15s; text-decoration: none; border: 1px solid transparent;
    }
    .btn-dark { background: var(--ink); color: #fff; padding: 10px 18px; }
    .btn-dark:hover { background: #1f2937; }
    .btn-outline { background: var(--surface); color: var(--ink); border-color: var(--border); padding: 10px 18px; }
    .btn-outline:hover { background: var(--surface-muted); }
    .btn-lg { padding: 13px 22px; font-size: 15px; }

    /* Hero Split */
    .hero { padding: 64px 0 72px; display: grid; grid-template-columns: 1.05fr 0.95fr; gap: 48px; align-items: center; }
    .eyebrow {
      display: inline-flex; align-items: center; gap: 8px; font-size: 12px; font-weight: 600;
      color: var(--green); background: var(--green-soft); padding: 5px 11px; border-radius: 999px;
      margin-bottom: 18px; letter-spacing: 0.01em;
    }
    h1 { font-size: clamp(32px, 4vw, 46px); line-height: 1.12; letter-spacing: -0.03em; margin: 0 0 18px; font-weight: 700; }
    .hero-sub { font-size: 17px; color: var(--ink-secondary); margin: 0 0 28px; max-width: 520px; }
    .hero-cta { display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 24px; }
    .trust-row { display: flex; gap: 20px; flex-wrap: wrap; font-size: 13px; color: var(--ink-muted); }
    .trust-row span::before { content: "✓ "; color: var(--green); font-weight: 700; }

    /* Встроенный интерактивный стенд в Hero */
    .demo-panel {
      background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
      box-shadow: 0 12px 32px rgba(17, 24, 39, 0.06); overflow: hidden;
    }
    .demo-top {
      padding: 12px 16px; border-bottom: 1px solid var(--border); background: var(--surface-muted);
      display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
    }
    .demo-top-label { font-size: 12px; font-weight: 600; color: var(--ink-secondary); }
    .niche-tabs { display: flex; gap: 6px; flex-wrap: wrap; }
    .niche-tab {
      background: var(--surface); border: 1px solid var(--border); border-radius: 6px;
      padding: 5px 10px; font-size: 12px; font-weight: 500; color: var(--ink-secondary); cursor: pointer;
    }
    .niche-tab.active { background: var(--ink); color: #fff; border-color: var(--ink); }
    .demo-chat-body { height: 280px; overflow-y: auto; padding: 16px; display: flex; flex-direction: column; gap: 10px; }
    .d-msg { max-width: 85%; padding: 10px 13px; border-radius: 10px; font-size: 13.5px; line-height: 1.45; white-space: pre-wrap; }
    .d-msg.bot { background: var(--surface-muted); color: var(--ink); align-self: flex-start; }
    .d-msg.user { background: var(--ink); color: #fff; align-self: flex-end; }
    .demo-prompts { padding: 8px 16px; border-top: 1px solid var(--border); display: flex; gap: 6px; flex-wrap: wrap; }
    .p-chip {
      background: var(--accent-soft); color: var(--accent); border: none; border-radius: 6px;
      padding: 5px 10px; font-size: 12px; font-weight: 500; cursor: pointer;
    }
    .demo-input { display: flex; border-top: 1px solid var(--border); padding: 10px 12px; gap: 8px; }
    .demo-input input { flex: 1; border: 1px solid var(--border); border-radius: 8px; padding: 8px 12px; font-size: 13.5px; outline: none; }
    .demo-input input:focus { border-color: var(--ink); }

    /* Секции */
    section.block { padding: 64px 0; border-top: 1px solid var(--border); }
    .sec-head { max-width: 620px; margin-bottom: 36px; }
    .sec-head h2 { font-size: 28px; letter-spacing: -0.02em; margin: 0 0 10px; }
    .sec-head p { color: var(--ink-secondary); margin: 0; font-size: 15.5px; }

    /* Сравнение До / После */
    .compare-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
    .card { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 24px; }
    .card.highlight { border-color: var(--ink); box-shadow: 0 8px 24px rgba(17, 24, 39, 0.05); }
    .card h3 { margin: 0 0 14px; font-size: 17px; display: flex; align-items: center; gap: 8px; }
    .clean-list { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 10px; font-size: 14.5px; color: var(--ink-secondary); }
    .clean-list li { padding-left: 22px; position: relative; }
    .bad li::before { content: "×"; color: #dc2626; font-weight: 700; position: absolute; left: 0; }
    .good li::before { content: "✓"; color: var(--green); font-weight: 700; position: absolute; left: 0; }

    /* 3 шага */
    .steps-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 20px; }
    .step-num { font-size: 12px; font-weight: 700; color: var(--accent); margin-bottom: 10px; letter-spacing: 0.04em; }
    .card p.small { margin: 8px 0 0; font-size: 14px; color: var(--ink-secondary); }

    /* Калькулятор окупаемости */
    .calc-box {
      background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 28px;
      display: grid; grid-template-columns: 1.1fr 0.9fr; gap: 32px; align-items: center;
    }
    .slider-group { margin-bottom: 18px; }
    .slider-label { display: flex; justify-content: space-between; font-size: 14px; font-weight: 500; margin-bottom: 6px; }
    input[type="range"] { width: 100%; accent-color: var(--ink); cursor: pointer; }
    .calc-result { background: var(--surface-muted); border-radius: 10px; padding: 22px; }
    .calc-big { font-size: 32px; font-weight: 700; letter-spacing: -0.02em; margin: 6px 0; color: var(--ink); }
    .calc-note { font-size: 13px; color: var(--ink-muted); margin: 0; }

    /* Тарифы */
    .pricing-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 20px; }
    .price-val { font-size: 30px; font-weight: 700; letter-spacing: -0.02em; margin: 12px 0 4px; }
    .price-val span { font-size: 14px; font-weight: 500; color: var(--ink-muted); }
    .price-desc { font-size: 13.5px; color: var(--ink-secondary); margin: 0 0 18px; min-height: 40px; }
    .pricing-3 .card { display: flex; flex-direction: column; }
    .pricing-3 .clean-list { flex: 1; margin-bottom: 22px; }

    /* FAQ */
    .faq-list { display: flex; flex-direction: column; gap: 10px; max-width: 780px; }
    details.faq-item { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 16px 20px; }
    details.faq-item summary { font-weight: 600; font-size: 15px; cursor: pointer; list-style: none; display: flex; justify-content: space-between; align-items: center; }
    details.faq-item summary::after { content: "+"; font-size: 18px; color: var(--ink-muted); }
    details.faq-item[open] summary::after { content: "−"; }
    details.faq-item p { margin: 12px 0 0; font-size: 14px; color: var(--ink-secondary); }

    /* Форма заявки внизу */
    .cta-banner {
      background: var(--ink); color: #fff; border-radius: 16px; padding: 40px;
      display: grid; grid-template-columns: 1fr 1fr; gap: 32px; align-items: center;
    }
    .cta-banner h2 { margin: 0 0 10px; font-size: 26px; }
    .cta-banner p { margin: 0; color: #d1d5db; font-size: 15px; }
    .inline-form { display: flex; flex-direction: column; gap: 10px; }
    .inline-form input {
      padding: 12px 14px; border-radius: 8px; border: 1px solid #374151;
      background: #1f2937; color: #fff; font-size: 14px; outline: none;
    }
    .inline-form button {
      padding: 12px 18px; border-radius: 8px; border: none; background: #fff; color: var(--ink);
      font-weight: 700; font-size: 14px; cursor: pointer;
    }
    #inline-status { font-size: 13px; color: #34d399; display: none; }

    footer { padding: 32px 0 48px; border-top: 1px solid var(--border); font-size: 13px; color: var(--ink-muted); display: flex; justify-content: space-between; flex-wrap: wrap; gap: 12px; }

    /* Плавающий виджет */
    #ai-launcher {
      position: fixed; right: 24px; bottom: 24px; z-index: 999;
      background: var(--ink); color: #fff; border: none; border-radius: 999px;
      padding: 13px 20px; font-size: 14px; font-weight: 600; cursor: pointer;
      box-shadow: 0 10px 25px rgba(17, 24, 39, 0.22);
    }
    #ai-chat-box {
      position: fixed; right: 24px; bottom: 82px; width: 370px; max-width: calc(100vw - 24px);
      height: 500px; max-height: calc(100vh - 105px); background: var(--surface);
      border: 1px solid var(--border); border-radius: 14px; box-shadow: 0 20px 50px rgba(17, 24, 39, 0.16);
      display: none; flex-direction: column; overflow: hidden; z-index: 999;
    }
    .chat-head {
      background: var(--ink); color: #fff; padding: 14px 16px;
      display: flex; justify-content: space-between; align-items: center;
    }
    .chat-head span { font-weight: 600; font-size: 14px; }
    .chat-head small { display: block; color: #9ca3af; font-size: 12px; }
    .close-btn { background: none; border: none; color: #9ca3af; font-size: 20px; cursor: pointer; }
    .chat-msgs { flex: 1; padding: 14px; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; background: var(--bg); }
    .lead-box { display: none; padding: 12px; border-top: 1px solid var(--border); background: var(--surface-muted); flex-direction: column; gap: 8px; }
    .lead-box input { padding: 8px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; }
    .lead-box button { background: var(--green); color: #fff; border: none; border-radius: 6px; padding: 9px; font-weight: 600; cursor: pointer; }

    @media (max-width: 860px) {
      .hero, .compare-grid, .steps-3, .calc-box, .pricing-3, .cta-banner { grid-template-columns: 1fr; }
      .nav-links { display: none; }
    }

    /* Premium AI-Assist visual system: 3D depth, accessible motion, responsive layout. */
    :root { --bg:#070b18; --surface:#10182b; --surface-muted:#151f35; --ink:#f5f7ff; --ink-secondary:#b7c2d8; --ink-muted:#8391ac; --border:rgba(173,190,223,.17); --accent:#a78bfa; --accent-soft:rgba(139,92,246,.14); --green:#52e4bd; --green-soft:rgba(82,228,189,.12); }
    html { scroll-padding-top:92px; }
    body { color:var(--ink); background:radial-gradient(ellipse at 15% 8%,rgba(64,72,180,.18),transparent 34%),radial-gradient(ellipse at 88% 28%,rgba(90,56,169,.14),transparent 30%),#070b18; overflow-x:hidden; }
    body::before { content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;opacity:.18;background-image:linear-gradient(rgba(173,190,223,.08) 1px,transparent 1px),linear-gradient(90deg,rgba(173,190,223,.08) 1px,transparent 1px);background-size:64px 64px;mask-image:linear-gradient(to bottom,black,transparent 78%); }
    .wrap { max-width:1440px;width:min(100% - 48px,1440px);padding:0; }
    header { background:rgba(7,11,24,.76);border-bottom:1px solid rgba(173,190,223,.12);backdrop-filter:blur(22px) saturate(150%);-webkit-backdrop-filter:blur(22px) saturate(150%); }
    .nav { min-height:78px;height:auto;gap:22px; }
    .brand { color:#f5f7ff;font-size:17px;letter-spacing:-.04em; }
    .brand-mark { width:34px;height:34px;border-radius:11px;background:linear-gradient(145deg,#a78bfa,#4f46e5 58%,#22d3ee);box-shadow:0 8px 26px rgba(107,87,255,.35);font-size:16px; }
    .nav-links { gap:clamp(14px,2.2vw,32px); }
    .nav-links a { color:#b7c2d8;font-size:13px;transition:color .2s ease; }
    .nav-links a:hover { color:#fff; }
    .btn { border-radius:13px;min-height:44px;padding:11px 17px;transition:transform .22s ease,box-shadow .22s ease,border-color .22s ease,background .22s ease; }
    .btn:hover { transform:translateY(-2px); }
    .btn-dark { color:#fff;border:1px solid rgba(196,181,253,.4);background:linear-gradient(115deg,#6d5dfc,#8b5cf6 48%,#2d9cf0);box-shadow:0 12px 28px rgba(94,75,230,.27),inset 0 1px rgba(255,255,255,.22); }
    .btn-dark:hover { background:linear-gradient(115deg,#8175ff,#9b6cff 48%,#46b0ff);box-shadow:0 16px 34px rgba(94,75,230,.38); }
    .btn-outline { color:#edf1ff;border-color:rgba(173,190,223,.27);background:rgba(255,255,255,.035); }
    .btn-outline:hover { background:rgba(255,255,255,.09);border-color:rgba(196,181,253,.55); }
    .btn-lg { min-height:52px;padding:14px 23px;font-size:14px; }
    .nav-toggle { display:none;border:1px solid rgba(173,190,223,.22);background:rgba(255,255,255,.05);color:#fff;border-radius:12px;width:44px;height:44px;font-size:19px;cursor:pointer; }
    .hero { position:relative;isolation:isolate;min-height:680px;padding:clamp(70px,8vw,126px) 0 clamp(70px,8vw,120px);grid-template-columns:minmax(0,1.02fr) minmax(430px,.98fr);gap:clamp(30px,5vw,76px);perspective:1500px; }
    .hero::before { content:"";position:absolute;z-index:-1;width:520px;height:520px;right:2%;top:2%;border-radius:50%;background:radial-gradient(circle at 34% 28%,rgba(34,211,238,.2),rgba(139,92,246,.18) 35%,rgba(79,70,229,.05) 62%,transparent 72%);filter:blur(14px);animation:orb-drift 13s ease-in-out infinite alternate; }
    .hero::after { content:"";position:absolute;z-index:-1;width:280px;height:280px;left:-150px;bottom:10%;border-radius:50%;border:1px solid rgba(167,139,250,.22);box-shadow:0 0 80px rgba(99,102,241,.18),inset 0 0 60px rgba(99,102,241,.1);transform:rotateX(65deg) rotateZ(-22deg);animation:orbit-slow 20s linear infinite; }
    .hero > div:first-child { position:relative;z-index:1; }
    .eyebrow { color:#8df0d6;background:rgba(44,190,163,.1);border:1px solid rgba(82,228,189,.25);padding:8px 13px;border-radius:999px;letter-spacing:.03em;font-size:11px;box-shadow:inset 0 1px rgba(255,255,255,.06); }
    .eyebrow-pulse { width:7px;height:7px;border-radius:50%;background:#52e4bd;box-shadow:0 0 0 5px rgba(82,228,189,.12),0 0 18px #52e4bd; }
    h1 { max-width:760px;font-size:clamp(43px,5.3vw,76px);line-height:1.015;letter-spacing:-.065em;font-weight:760;color:#f5f7ff;text-wrap:balance; }
    .gradient-word { background:linear-gradient(95deg,#c4b5fd 0%,#8b9cff 45%,#6ee7f9 100%);color:transparent;-webkit-background-clip:text;background-clip:text; }
    .hero-sub { max-width:610px;color:#aebbd3;font-size:clamp(16px,1.35vw,19px);line-height:1.75; }
    .trust-row { gap:12px 22px;color:#91a0bc;font-size:12px; }
    .trust-row span::before { color:#52e4bd; }
    .demo-panel { position:relative;z-index:2;transform:perspective(1500px) rotateX(var(--tilt-x,0deg)) rotateY(var(--tilt-y,0deg)) rotateY(-4deg) rotateX(2deg);transform-style:preserve-3d;border:1px solid rgba(184,197,232,.24);border-radius:26px;background:linear-gradient(145deg,rgba(27,37,65,.97),rgba(11,17,34,.98) 58%,rgba(19,24,54,.98));box-shadow:0 38px 100px rgba(0,0,0,.45),0 0 0 1px rgba(255,255,255,.035),inset 0 1px rgba(255,255,255,.12);transition:transform .3s ease,box-shadow .3s ease; }
    .demo-panel::before { content:"";position:absolute;inset:0;pointer-events:none;border-radius:inherit;background:linear-gradient(130deg,rgba(167,139,250,.1),transparent 32%,transparent 70%,rgba(34,211,238,.09)); }
    .demo-panel::after { content:"";position:absolute;z-index:-1;left:9%;right:9%;bottom:-24px;height:44px;border-radius:50%;background:rgba(99,102,241,.27);filter:blur(28px); }
    .demo-top { background:rgba(255,255,255,.035);border-bottom-color:rgba(173,190,223,.13);padding:15px 17px; }
    .demo-top-label { color:#c9d2e5;font-size:11px; }
    .niche-tab { color:#bdc8dd;background:rgba(255,255,255,.04);border-color:rgba(173,190,223,.16);border-radius:9px;padding:7px 10px; }
    .niche-tab.active { background:linear-gradient(120deg,#6659e8,#4b8de8);border-color:rgba(196,181,253,.5);color:#fff;box-shadow:0 7px 18px rgba(81,87,218,.3); }
    .demo-chat-body { height:310px;padding:20px; }
    .d-msg { border-radius:16px;padding:12px 15px;font-size:13px;box-shadow:0 5px 18px rgba(0,0,0,.13); }
    .d-msg.bot { background:rgba(255,255,255,.075);color:#e9edfa;border:1px solid rgba(173,190,223,.1); }
    .d-msg.user { background:linear-gradient(120deg,#6659e8,#397fe0);color:#fff; }
    .demo-prompts { border-top-color:rgba(173,190,223,.12); }
    .p-chip { border:1px solid rgba(139,92,246,.25);background:rgba(139,92,246,.13);color:#c9c1ff;border-radius:999px;padding:7px 12px;transition:background .2s,transform .2s; }
    .p-chip:hover { background:rgba(139,92,246,.24);transform:translateY(-1px); }
    .demo-input { border-top-color:rgba(173,190,223,.12); }
    .demo-input input { color:#f5f7ff;background:rgba(255,255,255,.055);border-color:rgba(173,190,223,.2);border-radius:11px;min-height:44px; }
    .demo-input input::placeholder { color:#8291ad; }
    .demo-input input:focus { border-color:#9b8aff;box-shadow:0 0 0 3px rgba(139,92,246,.16); }
    .demo-disclaimer { margin:18px 6px 0;color:#8391ac;font-size:11px;line-height:1.5;text-align:center; }
    .sr-only { position:absolute!important;width:1px!important;height:1px!important;padding:0!important;margin:-1px!important;overflow:hidden!important;clip:rect(0,0,0,0)!important;white-space:nowrap!important;border:0!important; }
    section.block { position:relative;padding:clamp(68px,7vw,104px) 0;border-top:1px solid rgba(173,190,223,.1); }
    .sec-head { max-width:760px;margin-bottom:38px; }
    .section-kicker { margin-bottom:12px;color:#8c85ff;font-size:10px;font-weight:800;letter-spacing:.18em; }
    .sec-head h2 { color:#f3f6ff;font-size:clamp(30px,3.3vw,46px);line-height:1.1;letter-spacing:-.05em; }
    .sec-head p { color:#9eabc4;font-size:15px;line-height:1.75; }
    .card,.feature-card { position:relative;overflow:hidden;border:1px solid rgba(173,190,223,.16);border-radius:22px;background:linear-gradient(145deg,rgba(21,31,55,.94),rgba(12,19,37,.98));color:#eef2ff;box-shadow:0 20px 46px rgba(0,0,0,.18),inset 0 1px rgba(255,255,255,.055);transition:transform .28s ease,border-color .28s ease,box-shadow .28s ease; }
    .card:hover,.feature-card:hover { transform:translateY(-6px);border-color:rgba(167,139,250,.42);box-shadow:0 28px 60px rgba(0,0,0,.28),0 0 28px rgba(111,91,235,.09); }
    .card.highlight { border-color:rgba(167,139,250,.55);background:linear-gradient(145deg,rgba(39,40,83,.96),rgba(14,22,43,.98));box-shadow:0 22px 60px rgba(75,64,175,.16),inset 0 1px rgba(255,255,255,.08); }
    .card h3 { color:#f4f6ff; }
    .clean-list { color:#acb8cf; }
    .bad li::before { color:#fb7185; }
    .good li::before { color:#52e4bd; }
    .step-num { color:#a99bff; }
    .card p.small { color:#aab6ce;line-height:1.7; }
    .calc-box { border:1px solid rgba(173,190,223,.18);border-radius:26px;padding:clamp(22px,3vw,38px);background:linear-gradient(145deg,rgba(18,27,49,.98),rgba(10,16,31,.98));box-shadow:0 24px 70px rgba(0,0,0,.22); }
    .slider-label { color:#dce3f3; }
    input[type="range"] { accent-color:#9d8cff; }
    .calc-result { border:1px solid rgba(139,92,246,.24);background:linear-gradient(140deg,rgba(110,86,230,.16),rgba(34,211,238,.07));border-radius:18px; }
    .calc-result > div:first-child { color:#bdc8df!important; }
    .calc-big { color:#e9e8ff;font-size:clamp(28px,3vw,40px); }
    .calc-note { color:#95a3bd; }
    .pricing-3 .card { min-height:100%; }
    .price-val { color:#fff; }
    .price-val span { color:#a9b5cb; }
    .price-desc { color:#a9b5cb;line-height:1.6; }
    .faq-list { gap:12px; }
    details.faq-item { background:linear-gradient(145deg,rgba(19,29,51,.96),rgba(11,18,35,.98));border-color:rgba(173,190,223,.16);border-radius:16px;color:#eef2ff; }
    details.faq-item summary { color:#edf1ff;min-height:30px; }
    details.faq-item summary::after { color:#a99bff; }
    details.faq-item p { color:#aab6ce;line-height:1.7; }
    .cta-banner { position:relative;overflow:hidden;isolation:isolate;border:1px solid rgba(167,139,250,.32);border-radius:28px;padding:clamp(26px,4vw,48px);background:radial-gradient(circle at 90% 20%,rgba(34,211,238,.2),transparent 32%),linear-gradient(125deg,#242052,#111c3b 58%,#0a142d);box-shadow:0 30px 85px rgba(0,0,0,.32),inset 0 1px rgba(255,255,255,.08); }
    .cta-banner h2 { color:#fff;font-size:clamp(27px,3vw,38px);letter-spacing:-.04em; }
    .cta-banner p { color:#c0c9df;line-height:1.7; }
    .inline-form input { border-color:rgba(173,190,223,.26);background:rgba(6,10,24,.42);border-radius:12px;min-height:48px;color:#fff; }
    .inline-form input::placeholder { color:#8997b3; }
    .inline-form input:focus { outline:3px solid rgba(139,92,246,.26);border-color:#a99bff; }
    .inline-form button { border-radius:12px;min-height:48px;color:#fff;background:linear-gradient(115deg,#7967f4,#4f8bea);box-shadow:0 10px 24px rgba(75,90,220,.28); }
    .inline-form button:hover { transform:translateY(-2px); }
    .form-note { margin:0;color:#9eabc4!important;font-size:11px!important; }
    #inline-status { color:#70e6c5; }
    footer { color:#8492ad;border-top-color:rgba(173,190,223,.12); }
    footer a { color:#c4b5fd!important; }
    #ai-launcher { color:#fff;background:linear-gradient(120deg,#6d5dfc,#8b5cf6 55%,#278fe9);border:1px solid rgba(255,255,255,.25);box-shadow:0 14px 34px rgba(89,76,223,.38);transition:transform .2s,box-shadow .2s; }
    #ai-launcher:hover { transform:translateY(-3px);box-shadow:0 18px 42px rgba(89,76,223,.48); }
    #ai-chat-box { background:#0e172c;border-color:rgba(173,190,223,.2);border-radius:20px;box-shadow:0 28px 90px rgba(0,0,0,.55); }
    .chat-head { background:linear-gradient(120deg,#5143bd,#27366f 65%,#1b527e); }
    .chat-head small { color:#c5d1ec; }
    .chat-msgs { background:#0a1122; }
    .d-msg.bot { background:#17243d;color:#eaf0ff; }
    .d-msg.user { background:linear-gradient(120deg,#6659e8,#397fe0); }
    .lead-box { background:#101c32;border-top-color:rgba(173,190,223,.13); }
    .lead-box input { min-height:43px;background:#0b1428;color:#f2f5ff;border-color:rgba(173,190,223,.2); }
    .lead-box input::placeholder { color:#8c9ab4; }
    .lead-box button { background:linear-gradient(120deg,#13a887,#0e8e9b);min-height:44px; }
    .demo-input input:focus-visible,.btn:focus-visible,.p-chip:focus-visible,.niche-tab:focus-visible,button:focus-visible,a:focus-visible,input:focus-visible,summary:focus-visible { outline:3px solid rgba(139,92,246,.72);outline-offset:3px; }
    .feature-grid { display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px; }
    .feature-card { min-height:260px;padding:25px 23px; }
    .feature-card::after { content:"";position:absolute;width:170px;height:170px;right:-80px;top:-80px;border-radius:50%;background:radial-gradient(circle,rgba(139,92,246,.22),transparent 70%);pointer-events:none; }
    .feature-icon { display:grid;place-items:center;width:48px;height:48px;margin-bottom:24px;border-radius:15px;color:#d7ceff;font-size:24px;background:linear-gradient(145deg,rgba(139,92,246,.24),rgba(34,211,238,.11));border:1px solid rgba(167,139,250,.22);box-shadow:inset 0 1px rgba(255,255,255,.1); }
    .feature-card h3 { color:#f2f4ff;font-size:17px;line-height:1.3;letter-spacing:-.025em;margin:0 0 12px; }
    .feature-card p { color:#a6b2ca;font-size:13px;line-height:1.7;margin:0 0 20px; }
    .feature-tag { color:#b9aaff;font-size:10px;font-weight:800;letter-spacing:.08em;text-transform:uppercase; }
    .nav-toggle { flex:none; }
    @keyframes orb-drift { from{transform:translate3d(0,0,0) scale(.94)}to{transform:translate3d(-28px,20px,0) scale(1.04)} }
    @keyframes orbit-slow { from{transform:rotateX(65deg) rotateZ(-22deg)}to{transform:rotateX(65deg) rotateZ(338deg)} }
    @media(max-width:1080px) { .hero{grid-template-columns:minmax(0,1fr) minmax(360px,.92fr);gap:30px}.feature-grid{grid-template-columns:repeat(2,minmax(0,1fr))} }
    @media(max-width:860px) {
      .wrap{width:min(100% - 36px,700px)}.nav{min-height:70px;flex-wrap:wrap}
      .nav-toggle{display:inline-grid;place-items:center;margin-left:auto}.nav-cta{display:none}
      .nav-links{display:none;position:absolute;top:70px;left:0;right:0;padding:16px 20px 20px;background:rgba(8,12,26,.97);border-bottom:1px solid rgba(173,190,223,.15);box-shadow:0 20px 34px rgba(0,0,0,.24)}
      .nav-links.is-open{display:flex;flex-direction:column;align-items:stretch;gap:0}.nav-links a{padding:13px 8px;border-bottom:1px solid rgba(173,190,223,.1)}
      .hero{min-height:auto;padding:68px 0 72px;grid-template-columns:1fr}.hero::before{width:380px;height:380px;right:-12%;top:24%}
      .demo-panel{transform:none}.compare-grid,.steps-3,.calc-box,.pricing-3,.cta-banner{grid-template-columns:1fr}.feature-grid{grid-template-columns:1fr 1fr}
    }
    @media(max-width:560px) {
      .wrap{width:min(100% - 28px,480px)}.hero{padding:52px 0 60px}h1{font-size:clamp(40px,12vw,56px)}
      .hero-cta{display:grid;grid-template-columns:1fr}.hero-cta .btn{width:100%}
      .demo-panel{border-radius:20px}.demo-top{align-items:flex-start}.niche-tabs{width:100%}
      .niche-tab{flex:1;padding:7px 6px;font-size:10px}.demo-chat-body{height:280px;padding:14px}
      .feature-grid{grid-template-columns:1fr}.feature-card{min-height:0}.cta-banner{padding:23px 19px;border-radius:22px}
      #ai-chat-box{right:10px;bottom:78px;width:calc(100vw - 20px);max-width:none}#ai-launcher{right:13px;bottom:13px}
    }
    @media(prefers-reduced-motion:reduce) {
      *,*::before,*::after{scroll-behavior:auto!important;animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important}
      .demo-panel,.card,.feature-card,.btn{transform:none!important}
    }

/* Editorial brand system: warm paper, direct typography, restrained interactions. */
:root{color-scheme:light;--bg:#f4f1e8;--surface:#fffdf8;--surface-muted:#ebe8de;--ink:#20251f;--ink-secondary:#505c52;--ink-muted:#626a60;--border:#dcded4;--accent:#a8442e;--accent-soft:#f7e5dc;--green:#315b43;--green-soft:#e7eee6}
html{scroll-behavior:smooth;scroll-padding-top:92px;background:var(--bg)}
body{background:var(--bg);color:var(--ink);overflow-x:clip}
body::before{display:none!important}
.wrap{width:min(100% - 64px,1280px);max-width:1280px}
header{background:rgba(248,246,239,.94);border-bottom:1px solid #d8d9cf;backdrop-filter:blur(14px)}
.nav{min-height:76px;height:auto;gap:24px}
.brand{color:var(--ink);font-size:16px;font-weight:800;letter-spacing:-.045em}
.brand-mark{width:34px;height:34px;border-radius:8px;background:var(--green);color:#fffdf8;box-shadow:none;font-size:15px}
.nav-links{gap:clamp(16px,2.3vw,32px)}
.nav-links a{color:#566056;font-size:13px;font-weight:650;text-decoration-thickness:1px;text-underline-offset:5px}
.nav-links a:hover{color:var(--accent)}
.btn{min-height:46px;padding:11px 17px;border-radius:9px;font-size:13px;letter-spacing:-.01em;transition:background .18s ease,color .18s ease,border-color .18s ease,transform .18s ease}
.btn:hover{transform:translateY(-2px)}
.btn-dark{color:#fffdf8;background:var(--accent);border:1px solid var(--accent);box-shadow:0 5px 0 rgba(96,45,31,.13)}
.btn-dark:hover{color:#fff;background:#913923;border-color:#913923;box-shadow:0 7px 0 rgba(96,45,31,.15)}
.btn-outline{color:var(--ink);background:transparent;border:1px solid #bfc5b8}
.btn-outline:hover{background:var(--green-soft);border-color:var(--green)}
.btn-lg{min-height:54px;padding:14px 22px;font-size:14px}
.nav-toggle{border:1px solid var(--border);background:var(--surface);color:var(--ink);border-radius:9px}
.hero{position:relative;isolation:isolate;min-height:0;padding:clamp(76px,9vw,130px) 0 clamp(76px,8vw,112px);grid-template-columns:minmax(0,1fr) minmax(390px,.92fr);gap:clamp(36px,6vw,86px);perspective:none}
.hero::before,.hero::after{display:none!important}
.hero>div:first-child{max-width:680px}
.eyebrow{color:var(--green);background:transparent;border:0;border-left:3px solid var(--accent);border-radius:0;padding:4px 0 4px 11px;box-shadow:none;font-size:11px;font-weight:800;letter-spacing:.075em;text-transform:uppercase}
.eyebrow-pulse{width:7px;height:7px;background:var(--accent);border-radius:50%;box-shadow:none}
h1{max-width:760px;margin:0 0 23px;color:var(--ink);font-family:Georgia,"Times New Roman",serif;font-size:clamp(48px,6.3vw,82px);font-weight:500;line-height:.99;letter-spacing:-.065em;text-wrap:balance}
.gradient-word{color:var(--accent);background:none;-webkit-background-clip:initial;background-clip:initial;text-decoration:underline;text-decoration-color:#e8a18b;text-decoration-thickness:3px;text-underline-offset:7px}
.hero-sub{max-width:590px;margin-bottom:30px;color:var(--ink-secondary);font-size:clamp(16px,1.3vw,18px);line-height:1.75}
.hero-cta{gap:13px;margin-bottom:28px}
.trust-row{gap:11px 22px;color:var(--ink-muted);font-size:12px}
.trust-row span::before{color:var(--green)}
.demo-panel{position:relative;z-index:2;transform:none!important;transform-style:flat;border:1px solid #cfd3c9;border-radius:13px;background:var(--surface);box-shadow:9px 9px 0 #ded9cb;transition:box-shadow .2s ease,transform .2s ease}
.demo-panel:hover{transform:translate(-2px,-2px)!important;box-shadow:12px 12px 0 #ded9cb}
.demo-panel::before,.demo-panel::after{display:none!important}
.demo-top{background:#f1eee5;border-bottom-color:var(--border);padding:15px 17px}
.demo-top-label{color:#5b665a;font-size:11px;font-weight:750}
.niche-tabs{gap:6px}
.niche-tab{color:#526055;background:#fffdf8;border:1px solid #d6d9cf;border-radius:7px;padding:7px 9px;font-size:11px}
.niche-tab:hover{border-color:var(--green)}
.niche-tab.active{color:#fff;background:var(--green);border-color:var(--green);box-shadow:none}
.demo-chat-body{height:310px;padding:20px;background:#fffdf8}
.d-msg{border-radius:12px;padding:12px 15px;font-size:13px;line-height:1.55;box-shadow:none}
.d-msg.bot{color:var(--ink);background:#f0eee7;border:1px solid #e5e2d8}
.d-msg.user{color:#fff;background:var(--green)}
.demo-prompts{border-top-color:#e7e4db;background:#fffdf8}
.p-chip{color:#8f402c;background:var(--accent-soft);border:1px solid #eed0c3;border-radius:7px;padding:7px 11px;transition:background .18s ease,border-color .18s ease}
.p-chip:hover{color:#73321f;background:#f3d7ca;border-color:#e7b7a5;transform:none}
.demo-input{background:#fffdf8;border-top-color:#e7e4db}
.demo-input input{color:var(--ink);background:#fff;border-color:#d7dacf;border-radius:8px;min-height:44px}
.demo-input input::placeholder{color:#626a60}
.demo-input input:focus{border-color:var(--green);box-shadow:0 0 0 3px rgba(49,91,67,.12)}
.demo-disclaimer{color:#626a60;font-size:11px}
section.block{padding:clamp(66px,7vw,100px) 0;border-top:1px solid #d8d9cf}
.sec-head{max-width:740px;margin-bottom:34px}
.section-kicker{color:var(--accent);font-size:10px;font-weight:850;letter-spacing:.16em}
.sec-head h2{color:var(--ink);font-family:Georgia,"Times New Roman",serif;font-size:clamp(31px,3.7vw,48px);font-weight:500;line-height:1.08;letter-spacing:-.05em}
.sec-head p{color:var(--ink-secondary);font-size:15px;line-height:1.75}
.compare-grid,.steps-3,.pricing-3{gap:16px}
.card,.feature-card{color:var(--ink);background:var(--surface);border:1px solid #dcded4;border-radius:11px;box-shadow:none;transition:transform .2s ease,border-color .2s ease,box-shadow .2s ease}
.card:hover,.feature-card:hover{transform:translateY(-3px);border-color:#aeb9aa;box-shadow:0 10px 24px rgba(39,50,39,.07)}
.card.highlight{background:#eaf0e8;border-color:#a7b7a5;box-shadow:inset 4px 0 0 var(--green)}
.card h3,.feature-card h3{color:var(--ink);font-size:17px;line-height:1.3;letter-spacing:-.025em}
.clean-list{color:var(--ink-secondary);line-height:1.65}
.bad li::before{color:#b74d39}
.good li::before{color:var(--green)}
.step-num{color:var(--accent);font-size:11px;letter-spacing:.12em}
.card p.small{color:var(--ink-secondary);line-height:1.75}
.feature-grid{gap:14px}
.feature-card{min-height:250px;padding:24px}
.feature-card::after{display:none!important}
.feature-icon{width:46px;height:46px;margin-bottom:22px;border-radius:9px;color:#fff;background:var(--green);border:0;box-shadow:none;font-size:20px}
.feature-card p{color:var(--ink-secondary);font-size:13px;line-height:1.75}
.feature-tag{color:var(--accent);font-size:10px;letter-spacing:.1em}
.calc-box{background:var(--surface);border:1px solid #d4d8ce;border-radius:13px;padding:clamp(22px,3vw,36px);box-shadow:8px 8px 0 #e6e1d6}
.slider-label{color:var(--ink)}
input[type=range]{accent-color:var(--green)}
.calc-result{background:#f6e9df;border:1px solid #edcabb;border-radius:10px}
.calc-result>div:first-child{color:#5d534b!important}
.calc-big{color:#a3442e;font-family:Georgia,"Times New Roman",serif;font-size:clamp(30px,3vw,42px);font-weight:500}
.calc-note{color:#655e55;line-height:1.65}
.pricing-3 .card{min-height:100%;padding:25px}
.pricing-3 .card.highlight{background:#eaf0e8;border-color:#8fa68d;box-shadow:inset 0 4px 0 var(--green)}
.price-val{color:var(--ink);font-family:Georgia,"Times New Roman",serif;font-size:34px;font-weight:500}
.price-val span{color:var(--ink-muted);font-family:Arial,sans-serif;font-size:12px}
.price-desc{min-height:48px;color:var(--ink-secondary);line-height:1.7}
.pricing-3 .clean-list{margin-bottom:22px}
.pricing-3 .btn{align-self:flex-start}
.faq-list{max-width:850px;gap:0;border-top:1px solid #d8d9cf}
details.faq-item{padding:18px 4px;border:0;border-bottom:1px solid #d8d9cf;border-radius:0;background:transparent;color:var(--ink)}
details.faq-item summary{min-height:34px;color:var(--ink);font-size:15px;line-height:1.5}
details.faq-item summary::after{color:var(--accent);font-size:22px}
details.faq-item p{max-width:740px;color:var(--ink-secondary);font-size:14px;line-height:1.8}
.cta-banner{background:var(--green);border:0;border-radius:12px;padding:clamp(26px,4vw,48px);box-shadow:9px 9px 0 #d8d4c8}
.cta-banner h2{color:#fffdf8;font-family:Georgia,"Times New Roman",serif;font-size:clamp(28px,3.2vw,40px);font-weight:500}
.cta-banner p{color:#e3eadf;line-height:1.75}
.inline-form{gap:11px}
.inline-form input{min-height:48px;color:var(--ink);background:#fffdf8;border:1px solid #d5dacd;border-radius:8px}
.inline-form input::placeholder{color:#626a60}
.inline-form input:focus{outline:3px solid rgba(255,253,248,.35);border-color:#fffdf8}
.inline-form button{min-height:49px;color:#fff;background:var(--accent);border-radius:8px;box-shadow:none}
.inline-form button:hover{background:#913923;transform:translateY(-1px)}
.form-note{color:#e2e9df!important}
#inline-status{color:#fff3d4}
footer{padding:32px 0 44px;color:#677066;border-top-color:#d8d9cf}
footer a{color:var(--green)!important;text-underline-offset:3px}
#ai-launcher{color:#fffdf8;background:var(--green);border:1px solid var(--green);border-radius:10px;box-shadow:0 6px 18px rgba(35,61,43,.2)}
#ai-launcher:hover{background:#244b34;transform:translateY(-2px);box-shadow:0 9px 22px rgba(35,61,43,.22)}
#ai-chat-box{color:var(--ink);background:var(--surface);border:1px solid #cfd4c8;border-radius:13px;box-shadow:0 18px 48px rgba(32,37,31,.18)}
.chat-head{color:#fffdf8;background:var(--green)}
.chat-head small{color:#dfe8dd}
.close-btn{color:#f3efe5}
.chat-msgs{background:#f4f1e8}
.d-msg.bot{color:var(--ink);background:#fffdf8;border:1px solid #e0e1d9}
.d-msg.user{color:#fff;background:var(--green)}
.lead-box{background:#f0eee7;border-top-color:#dcded4}
.lead-box input{color:var(--ink);background:#fffdf8;border-color:#d1d7cc;border-radius:8px}
.lead-box input::placeholder{color:#626a60}
.lead-box button{color:#fff;background:var(--accent);border-radius:8px}
.demo-input input:focus-visible,.btn:focus-visible,.p-chip:focus-visible,.niche-tab:focus-visible,button:focus-visible,a:focus-visible,input:focus-visible,summary:focus-visible{outline:3px solid #315b43;outline-offset:3px}
@media(max-width:1080px){.hero{grid-template-columns:minmax(0,1fr) minmax(340px,.94fr);gap:28px}}
@media(max-width:860px){
.wrap{width:min(100% - 40px,720px)}.nav{min-height:70px}
.nav-links{background:#f8f6ef;border:1px solid #dcded4;border-radius:0 0 12px 12px;box-shadow:0 12px 25px rgba(32,37,31,.1)}
.nav-links.is-open{display:flex;flex-direction:column;align-items:stretch;gap:0}
.nav-links a{color:var(--ink);padding:14px 8px;border-bottom:1px solid #e1e2da}
.hero{min-height:0;padding:62px 0 68px;grid-template-columns:1fr;gap:32px}
.hero>div:first-child{max-width:760px}
.demo-panel{transform:none!important}
.compare-grid,.steps-3,.calc-box,.pricing-3,.cta-banner{grid-template-columns:1fr}
.feature-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media(max-width:560px){
.wrap{width:min(100% - 28px,480px)}
.hero{padding:48px 0 54px}
h1{font-size:clamp(43px,12vw,60px);line-height:1.01}
.hero-cta{display:grid;grid-template-columns:1fr}
.hero-cta .btn{width:100%}
.demo-panel{box-shadow:5px 5px 0 #ded9cb}
.demo-top{align-items:flex-start}
.niche-tabs{width:100%}
.niche-tab{flex:1;padding:8px 4px;font-size:10px}
.demo-chat-body{height:280px;padding:14px}
.feature-grid{grid-template-columns:1fr}
.feature-card{min-height:0}
.cta-banner{padding:23px 19px;box-shadow:5px 5px 0 #d8d4c8}
#ai-chat-box{right:10px;bottom:78px;width:calc(100vw - 20px);max-width:none}
#ai-launcher{right:13px;bottom:13px}
}
@media(prefers-reduced-motion:reduce){
html{scroll-behavior:auto!important}
*,*::before,*::after{animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important}
.demo-panel,.card,.feature-card,.btn{transform:none!important}
}

  
/* Studio 2026: expressive editorial layouts, tactile controls, and restrained motion. */
:root{--paper:#f4f1e8;--surface:#fffdf8;--ink:#20251f;--muted:#596459;--forest:#315b43;--rust:#a8442e;--rule:#d8d9cf;--scroll-progress:0%}
::selection{color:#fffdf8;background:#315b43}
.scroll-progress{position:fixed;inset:0 0 auto;z-index:1200;height:3px;pointer-events:none;background:transparent}
.scroll-progress span{display:block;width:var(--scroll-progress);height:100%;background:#a8442e;transition:width .08s linear}
.brand{gap:10px}
.brand-mark{position:relative;isolation:isolate}
.brand-mark::after{content:"";position:absolute;inset:-4px;border:1px solid #aeb9aa;border-radius:11px;z-index:-1}
.nav-links a{position:relative;padding:8px 0}
.nav-links a::after{content:"";position:absolute;left:0;right:100%;bottom:2px;height:1px;background:#a8442e;transition:right .2s ease}
.nav-links a:hover::after,.nav-links a[aria-current=location]::after{right:0}
.nav-links a[aria-current=location]{color:#20251f}
.nav-toggle{min-width:44px;min-height:44px}
.hero{padding-top:clamp(78px,9.5vw,142px);padding-bottom:clamp(76px,8vw,112px)}
.hero>div:first-child{position:relative}
.hero>div:first-child::before{content:"01 / ВСТРЕЧА С КЛИЕНТОМ";display:block;margin:0 0 20px;color:#7a8177;font-size:10px;font-weight:800;letter-spacing:.16em}
.hero .eyebrow{margin-bottom:20px}
h1{max-width:740px;font-size:clamp(49px,6.7vw,88px);line-height:.97;letter-spacing:-.071em}
.gradient-word{text-decoration-thickness:2px;text-underline-offset:9px}
.hero-sub{max-width:560px;font-size:clamp(16px,1.25vw,18px)}
.hero-cta{align-items:center}
.hero-cta .btn{min-width:196px}
.trust-row{padding-top:18px;border-top:1px solid var(--rule);max-width:580px}
.demo-panel{box-shadow:8px 8px 0 #ded9cb}
.demo-panel:hover{transform:translate(-2px,-2px)!important;box-shadow:11px 11px 0 #ded9cb}
.demo-top{gap:14px}
.demo-chat-body{scrollbar-width:thin;scrollbar-color:#c8cec2 transparent}
.d-msg{animation:studio-message-in .28s ease both}
.d-msg:nth-child(2){animation-delay:.035s}
.d-msg:nth-child(3){animation-delay:.07s}
.d-msg:nth-child(4){animation-delay:.105s}
.demo-input input{min-height:46px}
.demo-input button{min-height:46px;white-space:nowrap}
.demo-input button:disabled,.niche-tab:disabled{opacity:.58;cursor:wait}
.demo-disclaimer{grid-column:2;grid-row:2;max-width:470px;margin:-18px 0 0;color:#6a7168;font-size:11px;line-height:1.6}
.proof-rail{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0;margin:0 0 clamp(34px,5vw,62px);padding:23px 0;border-top:1px solid var(--rule);border-bottom:1px solid var(--rule)}
.proof-item{display:flex;gap:14px;align-items:flex-start;padding:3px clamp(12px,2vw,25px);border-right:1px solid var(--rule)}
.proof-item:first-child{padding-left:0}
.proof-item:last-child{padding-right:0;border-right:0}
.proof-index{color:#a8442e;font-family:Georgia,"Times New Roman",serif;font-size:22px;line-height:1}
.proof-item strong{display:block;color:#20251f;font-size:13px;line-height:1.35}
.proof-item small{display:block;margin-top:6px;color:#626a60;font-size:11px;line-height:1.55}
section.block{padding:clamp(72px,8vw,112px) 0}
.sec-head{display:grid;grid-template-columns:minmax(0,.9fr) minmax(220px,.55fr);column-gap:clamp(25px,7vw,110px);align-items:end;max-width:none;margin-bottom:34px}
.sec-head .section-kicker{grid-column:1/-1;margin-bottom:12px}
.sec-head h2{max-width:740px}
.sec-head p{max-width:420px;justify-self:end;margin:0 0 3px}
.compare-grid{gap:18px}
.compare-grid .card{padding:clamp(22px,3vw,32px);min-height:100%}
.compare-grid .card:first-child{background:#f0eee7}
.compare-grid .card.highlight{background:#eaf0e8}
.steps-3{gap:0;border-top:1px solid var(--rule);border-bottom:1px solid var(--rule)}
.steps-3 .card{position:relative;min-height:230px;padding:26px 25px;border:0;border-right:1px solid var(--rule);border-radius:0;background:transparent}
.steps-3 .card:first-child{padding-left:0}
.steps-3 .card:last-child{padding-right:0;border-right:0}
.steps-3 .card:hover{background:#eeece3;box-shadow:none;transform:translateY(-2px)}
.step-num{display:flex;align-items:center;gap:10px;margin-bottom:36px}
.step-num::after{content:"";width:34px;height:1px;background:#a8442e}
.feature-card{position:relative;min-height:275px;padding:clamp(22px,2.4vw,30px)}
.feature-card:nth-child(2){background:#eaf0e8}
.feature-card:nth-child(3){background:#f5e9e1}
.feature-card:nth-child(4){background:#efeee7}
.feature-icon{position:relative;width:44px;height:44px;margin-bottom:30px}
.feature-icon::after{content:"";position:absolute;inset:-5px;border:1px solid rgba(49,91,67,.3);border-radius:12px;transform:rotate(7deg)}
.feature-card h3{max-width:240px;font-family:Georgia,"Times New Roman",serif;font-weight:500;font-size:22px;letter-spacing:-.035em}
.feature-tag{display:inline-block;margin-top:14px;padding-top:9px;border-top:1px solid #d8d9cf;letter-spacing:.07em}
.calc-box{gap:clamp(25px,5vw,64px)}
.calc-result{position:relative;overflow:hidden;padding:clamp(23px,3vw,34px)}
.calc-result::after{content:"SCENARIO";position:absolute;right:19px;top:18px;color:#956b59;font-size:9px;font-weight:850;letter-spacing:.15em}
.calc-big{max-width:100%;overflow-wrap:anywhere}
.pricing-3{align-items:stretch}
.pricing-3 .card{position:relative;padding:clamp(22px,2.4vw,30px)}
.pricing-3 .card.highlight{outline:1px solid #8fa68d;outline-offset:3px}
.price-val{letter-spacing:-.055em}
.faq-list{border-top:1px solid #bfc5b8}
details.faq-item{transition:background .18s ease}
details.faq-item[open]{background:#eeece3}
details.faq-item summary{gap:20px}
details.faq-item summary::after{display:grid;place-items:center;flex:0 0 28px;width:28px;height:28px;border:1px solid #d8d9cf;border-radius:50%;line-height:1}
.cta-banner{position:relative;overflow:hidden;grid-template-columns:1fr .8fr}
.cta-banner::after{content:"AA";position:absolute;right:37%;bottom:-.42em;color:rgba(255,253,248,.07);font-family:Georgia,"Times New Roman",serif;font-size:clamp(130px,22vw,290px);line-height:1;pointer-events:none}
.cta-banner>div{position:relative;z-index:1}
.inline-form input,.inline-form button{min-height:48px}
.inline-form input:focus-visible,.inline-form button:focus-visible{outline:3px solid #f4d5c9;outline-offset:3px}
#ai-launcher{min-height:50px;padding:13px 18px;border-radius:10px}
#ai-chat-box{max-height:calc(100dvh - 110px)}
.chat-head{min-height:62px}
.close-btn{width:44px;height:44px;border-radius:8px}
.lead-box input,.lead-box button{min-height:44px}
.sr-only{position:absolute!important;width:1px!important;height:1px!important;padding:0!important;margin:-1px!important;overflow:hidden!important;clip:rect(0,0,0,0)!important;white-space:nowrap!important;border:0!important}
html.js-reveal .reveal{opacity:0;translate:0 18px;transition:opacity .55s ease,translate .55s cubic-bezier(.2,.7,.2,1);transition-delay:var(--reveal-delay,0ms)}
html.js-reveal .reveal.is-visible{opacity:1;translate:0 0}
@keyframes studio-message-in{from{opacity:0;translate:0 7px}to{opacity:1;translate:0 0}}
@media(max-width:860px){
  .demo-disclaimer{grid-column:1;grid-row:auto;margin:-18px 0 0}
  .sec-head{grid-template-columns:1fr;gap:10px}
  .sec-head p{justify-self:start;max-width:620px}
  .proof-rail{grid-template-columns:1fr;gap:0;padding:9px 0}
  .proof-item,.proof-item:first-child,.proof-item:last-child{padding:14px 0;border-right:0;border-bottom:1px solid var(--rule)}
  .proof-item:last-child{border-bottom:0}
  .steps-3{grid-template-columns:1fr}
  .steps-3 .card,.steps-3 .card:first-child,.steps-3 .card:last-child{min-height:0;padding:20px 0;border-right:0;border-bottom:1px solid var(--rule)}
  .steps-3 .card:last-child{border-bottom:0}
  .step-num{margin-bottom:15px}
  .cta-banner{grid-template-columns:1fr}
  .cta-banner::after{right:8%;bottom:-.32em}
}
@media(max-width:560px){
  .hero>div:first-child::before{margin-bottom:15px}
  h1{font-size:clamp(43px,12.4vw,60px)}
  .trust-row{display:grid;gap:8px}
  .demo-disclaimer{font-size:10px}
  .proof-item{gap:12px}
  .cta-banner::after{right:0;font-size:150px}
}
@media(prefers-reduced-motion:reduce){
  html.js-reveal .reveal{opacity:1!important;translate:none!important;transition:none!important}
  .scroll-progress span,.d-msg{animation:none!important;transition:none!important}
}

</style>
</head>
<body>
  <div class="scroll-progress" aria-hidden="true"><span></span></div>
  <header>
    <div class="wrap nav">
      <a href="#" class="brand"><span class="brand-mark">A</span>AI-Assist Studio</a>
      <button class="nav-toggle" id="nav-toggle" type="button" aria-label="Открыть меню" aria-expanded="false" aria-controls="nav-links">☰</button>
      <nav class="nav-links" id="nav-links" aria-label="Основная навигация">
        <a href="#how">Как работает</a>
        <a href="#features">Возможности</a>
        <a href="#pricing">Тарифы</a>
        <a href="#faq">Вопросы</a>
      </nav>
      <a href="#order" class="btn btn-dark nav-cta">Запросить демонстрацию</a>
    </div>
  </header>

  <main class="wrap">
    <section class="hero">
      <div>
        <div class="eyebrow"><span class="eyebrow-pulse"></span> AI-ассистент для сайтов компаний</div>
        <h1>Превратите вопросы посетителей сайта в <span class="gradient-word">понятные обращения</span></h1>
        <p class="hero-sub">Настраиваемый AI-виджет отвечает по материалам вашей компании, помогает разобраться в услугах и предлагает оставить заявку. Вы управляете настройками, доменами, лимитами и обращениями из одной панели.</p>
        <div class="hero-cta">
          <a href="#order" class="btn btn-dark btn-lg">Запросить демонстрацию <span aria-hidden="true">↗</span></a>
          <a href="#features" class="btn btn-outline btn-lg">Изучить возможности</a>
        </div>
        <div class="trust-row">
          <span>Отдельные настройки для каждой компании</span>
          <span>Заявки и лимиты в панели управления</span>
        </div>
      </div>

      <div class="demo-panel">
        <div class="demo-top">
          <span class="demo-top-label">Интерактивный пример · данные условные</span>
          <div class="niche-tabs" role="tablist" aria-label="Выберите пример компании">
            <button class="niche-tab active" type="button" role="tab" aria-selected="true" onclick="switchNiche('detailing', this)">Автодетейлинг</button>
            <button class="niche-tab" type="button" role="tab" aria-selected="false" onclick="switchNiche('dental', this)">Стоматология</button>
            <button class="niche-tab" type="button" role="tab" aria-selected="false" onclick="switchNiche('school', this)">Онлайн-школа</button>
          </div>
        </div>
        <div class="demo-chat-body" id="hero-messages" role="log" aria-live="polite" aria-relevant="additions text" aria-label="Демонстрационный диалог">
          <div class="d-msg bot">Здравствуйте! Я AI-администратор автодетейлинг-студии «Грань». Подскажу по ценам и помогу записаться.</div>
        </div>
        <div class="demo-prompts" id="hero-prompts">
          <button class="p-chip" onclick="sendHeroQuick('Сколько стоит полировка кузова?')">Цена полировки</button>
          <button class="p-chip" onclick="sendHeroQuick('Сколько длится химчистка?')">Сроки химчистки</button>
        </div>
        <div class="demo-input">
          <label class="sr-only" for="hero-input">Ваш вопрос демонстрационному консультанту</label>
          <input id="hero-input" maxlength="1000" aria-label="Ваш вопрос" placeholder="Задайте вопрос о примере..." onkeydown="if(event.key==='Enter') sendHeroMsg()" />
          <button class="btn btn-dark" type="button" onclick="sendHeroMsg()">Отправить</button>
        </div>
      </div>
      <p class="demo-disclaimer">Демонстрационные компании, названия и цены условные. Ответы в демо не являются предложением реальной организации.</p>
    </section>

    <div class="proof-rail" data-reveal aria-label="Ключевые возможности AI-Assist">
      <div class="proof-item"><span class="proof-index">01</span><div><strong>Отдельно для каждой компании</strong><small>Свой тон, инструкции, домены и оформление.</small></div></div>
      <div class="proof-item"><span class="proof-index">02</span><div><strong>Понятно посетителю сайта</strong><small>Ответы на вопросы и возможность оставить обращение.</small></div></div>
      <div class="proof-item"><span class="proof-index">03</span><div><strong>Прозрачно для команды</strong><small>Заявки, статусы, заметки и контроль лимитов.</small></div></div>
    </div>

    <section class="block">
      <div class="sec-head">
        <h2>Почему обычная форма «Оставьте телефон» теряет клиентов</h2>
        <p>Посетитель хочет узнать цену и сроки прямо сейчас. Если ему не отвечают в течение минуты, он уходит к следующему сайту в поиске.</p>
      </div>
      <div class="compare-grid">
        <div class="card">
          <h3>Без AI-консультанта</h3>
          <ul class="clean-list bad">
            <li>Вечерние и выходные заявки ждут ответа до утра</li>
            <li>Менеджер тратит часы на однотипные вопросы о ценах</li>
            <li>Часть клиентов уходит, не найдя нужную услугу на странице</li>
            <li>Приходится платить зарплату за дежурства на чате</li>
          </ul>
        </div>
        <div class="card highlight">
          <h3>С AI-виджетом на сайте</h3>
          <ul class="clean-list good">
            <li>Помогает отвечать на типовые вопросы вне рабочего времени</li>
            <li>Настраиваем ответы на основе информации и прайса компании</li>
            <li>Позволяет посетителю отправить заявку менеджеру</li>
            <li>Снижает объём повторяющихся вопросов для сотрудников</li>
          </ul>
        </div>
      </div>
    </section>

    <section class="block" id="how">
      <div class="sec-head">
        <h2>Как проходит подключение</h2>
        <p>Вам не нужно разбираться в программировании или настраивать нейросети самостоятельно.</p>
      </div>
      <div class="steps-3">
        <div class="card">
          <div class="step-num">ШАГ 01</div>
          <h3>Присылаете прайс и FAQ</h3>
          <p class="small">Достаточно ссылки на ваш сайт, таблицы с ценами и 5–10 частых вопросов от клиентов.</p>
        </div>
        <div class="card">
          <div class="step-num">ШАГ 02</div>
          <h3>Собираем и тестируем бота</h3>
          <p class="small">Настраиваем ответы, ограничения и форму заявки. Согласуем тестовый период, чтобы вы проверили работу на своих вопросах.</p>
        </div>
        <div class="card">
          <div class="step-num">ШАГ 03</div>
          <h3>Встраиваем на сайт</h3>
          <p class="small">После проверки добавляем скрипт на сайт и проверяем работу чата и формы заявки на выбранной странице.</p>
        </div>
      </div>
    </section>

    <section class="block" id="features">
      <div class="sec-head">
        <div class="section-kicker">ПАНЕЛЬ УПРАВЛЕНИЯ</div>
        <h2>Не просто чат. Рабочий инструмент для обращений.</h2>
        <p>Функции, которые уже предусмотрены в текущей версии AI-Assist. Состав интеграции уточняется для каждого сайта.</p>
      </div>
      <div class="feature-grid">
        <article class="feature-card"><div class="feature-icon">✦</div><h3>Ответы по материалам компании</h3><p>Отдельная инструкция, приветствие и оформление для каждой компании. Неподтверждённые цены и условия нужно проверять до запуска.</p><span class="feature-tag">Настройка под компанию</span></article>
        <article class="feature-card"><div class="feature-icon">↗</div><h3>Сбор и обработка заявок</h3><p>Обращения сохраняются в административной панели. Можно искать заявки, назначать статус, добавлять заметки и выгружать CSV.</p><span class="feature-tag">Встроенная CRM-панель</span></article>
        <article class="feature-card"><div class="feature-icon">◫</div><h3>Контроль использования</h3><p>Счётчики сообщений, месячные лимиты и отдельные настройки для каждой компании помогают контролировать нагрузку.</p><span class="feature-tag">Лимиты и аналитика</span></article>
        <article class="feature-card"><div class="feature-icon">◎</div><h3>Контроль установки</h3><p>Список разрешённых доменов и чек-лист подключения помогают проверять интеграцию до передачи её клиенту.</p><span class="feature-tag">Проверка внедрения</span></article>
      </div>
    </section>

    <section class="block" id="calc">
      <div class="sec-head">
        <h2>Сценарный калькулятор</h2>
        <p>Посмотрите пример возможного эффекта при разных исходных значениях. Расчёт не является прогнозом или гарантией результата.</p>
      </div>
      <div class="calc-box">
        <div>
          <div class="slider-group">
            <div class="slider-label"><span>Посетителей сайта в месяц</span><strong id="v-visitors">1 500</strong></div>
            <input type="range" id="r-visitors" min="300" max="10000" step="100" value="1500" oninput="recalc()" />
          </div>
          <div class="slider-group">
            <div class="slider-label"><span>Средний чек клиента (BYN)</span><strong id="v-check">200 BYN</strong></div>
            <input type="range" id="r-check" min="50" max="1500" step="25" value="200" oninput="recalc()" />
          </div>
          <div class="slider-group" style="margin-bottom:0">
            <div class="slider-label"><span>Доля ушедших без ответа, кого вернёт бот</span><strong id="v-conv">0.5%</strong></div>
            <input type="range" id="r-conv" min="0.2" max="2.0" step="0.1" value="0.5" oninput="recalc()" />
          </div>
        </div>
        <div class="calc-result">
          <div style="font-size:13px; color:var(--ink-secondary); font-weight:600;">Теоретическая выручка при условии покупки каждым возвращённым посетителем:</div>
          <div class="calc-big" id="calc-money">+1 600 BYN / мес</div>
          <p class="calc-note" id="calc-leads">Условный сценарий, не прогноз продаж. Не учитывает конверсию в заказ, себестоимость, расходы на AI и другие затраты.</p>
        </div>
      </div>
    </section>

    <section class="block" id="pricing">
      <div class="sec-head">
        <h2>Прозрачные тарифы</h2>
        <p>Текущие цены — на разовое внедрение и сопровождение. Доступ к платформе по подписке, лимиты AI и расходы на AI-провайдера согласуются отдельно. Автоматическая оплата и самостоятельное подключение через кабинет пока не реализованы.</p>
      </div>
      <div class="pricing-3">
        <div class="card">
          <h3>Старт</h3>
          <div class="price-val">350 BYN <span>/ разово</span></div>
          <p class="price-desc">Быстрый запуск AI-консультанта для малого бизнеса и частных мастеров.</p>
          <ul class="clean-list good">
            <li>Подключение через JavaScript, если сайт поддерживает сторонние скрипты</li>
            <li>Настройка по прайсу и частым вопросам</li>
            <li>Форма сбора заявок</li>
            <li>Тестовый запуск и проверка перед согласованием оплаты</li>
          </ul>
          <a href="#order" class="btn btn-outline">Выбрать Старт</a>
        </div>
        <div class="card highlight">
          <h3>Бизнес</h3>
          <div class="price-val">550 BYN <span>/ разово</span></div>
          <p class="price-desc">Полноценная интеграция под процессы компании и фирменный дизайн.</p>
          <ul class="clean-list good">
            <li>Всё из тарифа «Старт»</li>
            <li>Поиск, фильтрация и экспорт заявок в CSV из панели AI-Assist</li>
            <li>Настройка цветов и стиля под ваш бренд</li>
            <li>Срок запуска согласуется после проверки сайта и материалов</li>
          </ul>
          <a href="#order" class="btn btn-dark">Выбрать Бизнес</a>
        </div>
        <div class="card">
          <h3>Поддержка</h3>
          <div class="price-val">100 BYN <span>/ мес</span></div>
          <p class="price-desc">Согласованное сопровождение и актуализация информации о компании.</p>
          <ul class="clean-list good">
            <li>Проверка работоспособности по согласованному графику</li>
            <li>Обновление цен и информации по запросу</li>
            <li>Корректировка ответов на новые вопросы</li>
            <li>Связь по согласованному каналу</li>
          </ul>
          <a href="#order" class="btn btn-outline">Подключить</a>
        </div>
      </div>
    </section>

    <section class="block" id="faq">
      <div class="sec-head">
        <h2>Частые вопросы</h2>
      </div>
      <div class="faq-list">
        <details class="faq-item">
          <summary>А если нейросеть начнёт выдумывать цены или обещать лишние скидки?</summary>
          <p>Мы настраиваем инструкцию на основе вашего прайса и проверяем типовые вопросы. AI может ошибаться, поэтому важные цены и условия нужно тестировать; если информации недостаточно, консультант должен предложить уточнить детали у менеджера.</p>
        </details>
        <details class="faq-item">
          <summary>Подойдёт ли это для Tilda, WordPress или самописного сайта?</summary>
          <p>Виджет подключается JavaScript-кодом. Возможность установки зависит от того, позволяет ли конкретная платформа и тариф сайта добавлять сторонние скрипты. Перед запуском проверяем интеграцию на вашем сайте.</p>
        </details>
        <details class="faq-item">
          <summary>Есть ли скрытые ежемесячные расходы на саму нейросеть?</summary>
          <p>Использование AI-провайдера может иметь отдельную стоимость, которая зависит от выбранной модели и объёма сообщений. До запуска согласуем, кто оплачивает эти расходы, какие месячные лимиты действуют и как контролировать потребление. Бесплатные модели не гарантируют стабильную доступность.</p>
        </details>
        <details class="faq-item">
          <summary>Как выглядит тестовый запуск?</summary>
          <p>Вы отправляете ссылку на сайт, прайс и частые вопросы. Мы настраиваем тестовый вариант, проверяем ответы вместе с вами и согласуем дальнейшее подключение, если результат подходит.</p>
        </details>
      </div>
    </section>

    <section class="block" id="order">
      <div class="cta-banner">
        <div>
          <h2>Запросите демонстрацию под ваш прайс</h2>
          <p>Оставьте контакт и ссылку на сайт. Обсудим задачу, подготовим демонстрацию на ваших материалах и заранее согласуем объём и условия теста.</p>
        </div>
        <div class="inline-form">
          <input id="f-website" type="text" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-10000px;width:1px;height:1px" placeholder="Оставьте поле пустым" />
          <label class="sr-only" for="f-name">Ваше имя или название компании</label>
          <input id="f-name" type="text" maxlength="100" autocomplete="name" placeholder="Ваше имя или название компании" required />
          <label class="sr-only" for="f-phone">Телефон или Telegram для связи</label>
          <input id="f-phone" type="tel" maxlength="100" autocomplete="tel" placeholder="Телефон или @telegram для связи" required />
          <button id="inline-submit" type="button" onclick="submitInlineLead()">Запросить демонстрацию</button>
          <p class="form-note">Оставьте только контакт для ответа на ваш запрос. Не отправляйте пароли, документы или чувствительные сведения.</p>
          <div id="inline-status" role="status" aria-live="polite">Заявка отправлена! Свяжемся с вами.</div>
        </div>
      </div>
    </section>

    <footer>
      <span>© 2026 AI-Assist Studio • Внедрение AI-консультантов для бизнеса</span>
      <span>Беларусь и СНГ · <a href="/privacy" style="color:inherit">Политика конфиденциальности</a></span>
    </footer>
  </main>

  <button id="ai-launcher" type="button" aria-expanded="false" aria-controls="ai-chat-box" onclick="toggleWidget()">💬 Консультант</button>
  <div id="ai-chat-box" role="dialog" aria-modal="false" aria-labelledby="w-chat-title" aria-hidden="true">
    <div class="chat-head">
      <div><span id="w-chat-title">Демо-консультант AI-Assist</span><small>Пример диалога на сайте платформы</small></div>
      <button class="close-btn" type="button" aria-label="Закрыть демонстрационный чат" onclick="toggleWidget()">×</button>
    </div>
    <div class="chat-msgs" id="w-messages" role="log" aria-live="polite" aria-relevant="additions">
      <div class="d-msg bot">Здравствуйте! Спросите про тарифы, сроки или оставьте заявку на бесплатный тест под ваш сайт.</div>
    </div>
    <div class="demo-prompts">
      <button class="p-chip" onclick="sendWidgetQuick('Какие есть тарифы?')">Тарифы</button>
      <button class="p-chip" id="w-lead-toggle" type="button" aria-controls="w-lead" aria-expanded="false" onclick="toggleWidgetLead()" style="background:var(--green-soft);color:var(--green)">Оставить заявку</button>
    </div>
    <div class="lead-box" id="w-lead" aria-hidden="true">
      <input id="w-website" type="text" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-10000px;width:1px;height:1px" placeholder="Оставьте поле пустым" />
      <label class="sr-only" for="w-name">Ваше имя</label>
      <input id="w-name" type="text" maxlength="100" autocomplete="name" placeholder="Ваше имя" required />
      <label class="sr-only" for="w-phone">Телефон или Telegram</label>
      <input id="w-phone" type="tel" maxlength="100" autocomplete="tel" placeholder="Телефон или @telegram" required />
      <button id="widget-lead-submit" onclick="submitWidgetLead()">Отправить заявку</button>
      <div id="w-lead-status" role="status" style="font-size:12px;color:#047857"></div>
    </div>
    <div class="demo-input">
      <input id="w-input" aria-label="Ваш вопрос демонстрационному консультанту" placeholder="Напишите вопрос..." onkeydown="if(event.key==='Enter') sendWidgetMsg()" />
      <button id="w-send" class="btn btn-dark" type="button" aria-label="Отправить сообщение" onclick="sendWidgetMsg()">➤</button>
    </div>
  </div>

  <script>
    let currentNiche = 'detailing';
    function makeTrackingId() {
      if (window.crypto && typeof window.crypto.randomUUID === 'function') return window.crypto.randomUUID();
      return 'web_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2,14);
    }
    const landingSessionId = makeTrackingId();
    const heroHistory = [];
    let heroBusy = false;
    const widgetHistory = [];
    let widgetBusy = false;
    let widgetLeadSignature = '';
    let widgetLeadRequestId = '';
    let inlineLeadSignature = '';
    let inlineLeadRequestId = '';

    const nicheIntro = {
      detailing: {
        greet: 'Здравствуйте! Я AI-администратор автодетейлинг-студии «Грань». Подскажу по ценам и помогу записаться.',
        q1: ['Цена полировки', 'Сколько стоит полировка кузова?'],
        q2: ['Сроки химчистки', 'Сколько длится химчистка?']
      },
      dental: {
        greet: 'Здравствуйте! Я AI-администратор стоматологии «ДентаПро». Подскажу стоимость услуг и запишу на приём.',
        q1: ['Цена профгигиены', 'Сколько стоит профгигиена?'],
        q2: ['Лечение кариеса', 'Сколько стоит лечение кариеса?']
      },
      school: {
        greet: 'Привет! Я AI-куратор школы английского «SpeakUp». Расскажу про формат, цены и бесплатный пробный урок.',
        q1: ['Цены на уроки', 'Сколько стоят занятия?'],
        q2: ['Пробный урок', 'Как записаться на бесплатный пробный урок?']
      }
    };

    function switchNiche(niche, btn) {
      if (heroBusy) return;
      currentNiche = niche;
      heroHistory.length = 0;
      document.querySelectorAll('.niche-tab').forEach(b => {
        const active = b === btn;
        b.classList.toggle('active', active);
        b.setAttribute('aria-selected', String(active));
      });
      const box = document.getElementById('hero-messages');
      box.innerHTML = '';
      addMsgTo(box, nicheIntro[niche].greet, 'bot');
      const prompts = document.getElementById('hero-prompts');
      prompts.innerHTML =
        `<button class="p-chip" onclick="sendHeroQuick('${nicheIntro[niche].q1[1]}')">${nicheIntro[niche].q1[0]}</button>` +
        `<button class="p-chip" onclick="sendHeroQuick('${nicheIntro[niche].q2[1]}')">${nicheIntro[niche].q2[0]}</button>`;
    }

    function addMsgTo(container, text, who) {
      const div = document.createElement('div');
      div.className = 'd-msg ' + who;
      div.textContent = text;
      container.appendChild(div);
      container.scrollTop = container.scrollHeight;
      return div;
    }

    function sendHeroQuick(q) {
      if (heroBusy) return;
      document.getElementById('hero-input').value = q;
      sendHeroMsg();
    }

    async function sendHeroMsg() {
      const inp = document.getElementById('hero-input');
      const sendButton = document.querySelector('.demo-input button');
      const tabs = document.querySelectorAll('.niche-tab');
      const text = inp.value.trim();
      if (!text || heroBusy) return;
      heroBusy = true;
      inp.value = '';
      inp.disabled = true;
      inp.setAttribute('aria-busy', 'true');
      if (sendButton) sendButton.disabled = true;
      tabs.forEach(tab => { tab.disabled = true; });
      const box = document.getElementById('hero-messages');
      addMsgTo(box, text, 'user');
      heroHistory.push({ role: 'user', content: text });
      const loading = addMsgTo(box, 'Печатает…', 'bot');
      try {
        const reply = await askBackend(currentNiche, heroHistory.slice(-8));
        loading.textContent = reply;
        heroHistory.push({ role: 'assistant', content: reply });
      } finally {
        heroBusy = false;
        inp.disabled = false;
        inp.removeAttribute('aria-busy');
        if (sendButton) sendButton.disabled = false;
        tabs.forEach(tab => { tab.disabled = false; });
      }
    }

    function toggleWidget() {
      const box = document.getElementById('ai-chat-box');
      const launcher = document.getElementById('ai-launcher');
      const open = box.style.display !== 'flex';
      box.style.display = open ? 'flex' : 'none';
      box.setAttribute('aria-hidden', String(!open));
      launcher.setAttribute('aria-expanded', String(open));
      if (open) document.getElementById('w-input').focus();
      else launcher.focus();
    }
    function toggleWidgetLead() {
      const form = document.getElementById('w-lead');
      const button = document.getElementById('w-lead-toggle');
      const open = form.style.display !== 'flex';
      form.style.display = open ? 'flex' : 'none';
      form.setAttribute('aria-hidden', String(!open));
      button.setAttribute('aria-expanded', String(open));
      if (open) document.getElementById('w-name').focus();
    }
    function sendWidgetQuick(q) {
      if (widgetBusy) return;
      document.getElementById('w-input').value = q;
      sendWidgetMsg();
    }

    async function sendWidgetMsg() {
      const inp = document.getElementById('w-input');
      const sendButton = document.getElementById('w-send');
      const text = inp.value.trim();
      if (!text || widgetBusy) return;
      widgetBusy = true;
      inp.value = '';
      inp.disabled = true;
      inp.setAttribute('aria-busy', 'true');
      sendButton.disabled = true;
      const box = document.getElementById('w-messages');
      addMsgTo(box, text, 'user');
      widgetHistory.push({ role: 'user', content: text });
      const loading = addMsgTo(box, 'Печатает...', 'bot');
      try {
        const reply = await askBackend('studio', widgetHistory.slice(-8));
        loading.textContent = reply;
        widgetHistory.push({ role: 'assistant', content: reply });
      } finally {
        widgetBusy = false;
        inp.disabled = false;
        inp.removeAttribute('aria-busy');
        sendButton.disabled = false;
      }
    }

    async function askBackend(niche, history) {
      const controller = new AbortController();
      const timeoutId = window.setTimeout(() => controller.abort(), 28000);
      try {
        const res = await fetch('/api/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ niche, history, session_id: landingSessionId, request_id: makeTrackingId() }),
          signal: controller.signal
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
        return data.reply || 'Пожалуйста, уточните вопрос или оставьте заявку.';
      } catch (e) {
        return e.name === 'AbortError'
          ? 'Ответ занимает больше времени, чем обычно. Попробуйте отправить вопрос ещё раз.'
          : (e.message || 'Ошибка соединения с сервером.');
      } finally {
        window.clearTimeout(timeoutId);
      }
    }

    async function postLandingLead(name, phone, website, requestId) {
      const response = await fetch('/api/lead', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ name, phone, website, session_id: landingSessionId, request_id: requestId })
      });
      let data = {};
      try { data = await response.json(); } catch (_) {}
      if (!response.ok) throw new Error(data.error || 'Не удалось сохранить заявку.');
      if (data.status !== 'ok') throw new Error(data.error || 'Сервер не подтвердил сохранение заявки.');
      return data;
    }

    async function submitWidgetLead() {
      const name = document.getElementById('w-name').value.trim();
      const phone = document.getElementById('w-phone').value.trim();
      const status = document.getElementById('w-lead-status');
      const button = document.getElementById('widget-lead-submit');
      if (!name || !phone) { status.textContent = 'Заполните имя и контакт.'; return; }
      const signature = JSON.stringify([name, phone]);
      if (signature !== widgetLeadSignature) {
        widgetLeadSignature = signature;
        widgetLeadRequestId = makeTrackingId();
      }
      button.disabled = true;
      status.textContent = 'Отправляем заявку…';
      try {
        const result = await postLandingLead(name, phone, document.getElementById('w-website').value, widgetLeadRequestId);
        widgetLeadSignature = '';
        widgetLeadRequestId = '';
        document.getElementById('w-name').value = '';
        document.getElementById('w-phone').value = '';
        document.getElementById('w-website').value = '';
        status.textContent = '';
        toggleWidgetLead();
        addMsgTo(document.getElementById('w-messages'), result.duplicate ? 'Эта заявка уже была принята ранее.' : 'Спасибо, ' + name + '! Заявка сохранена — скоро свяжемся.', 'bot');
      } catch (error) {
        status.textContent = error.message;
      } finally {
        button.disabled = false;
      }
    }

    async function submitInlineLead() {
      const name = document.getElementById('f-name').value.trim();
      const phone = document.getElementById('f-phone').value.trim();
      const status = document.getElementById('inline-status');
      const button = document.getElementById('inline-submit');
      if (!name || !phone) {
        status.textContent = 'Укажите имя и контакт.';
        status.style.color = '#dc2626';
        status.style.display = 'block';
        return;
      }
      const signature = JSON.stringify([name, phone]);
      if (signature !== inlineLeadSignature) {
        inlineLeadSignature = signature;
        inlineLeadRequestId = makeTrackingId();
      }
      button.disabled = true;
      status.textContent = 'Отправляем заявку…';
      status.style.color = '#667085';
      status.style.display = 'block';
      try {
        const result = await postLandingLead(name, phone, document.getElementById('f-website').value, inlineLeadRequestId);
        inlineLeadSignature = '';
        inlineLeadRequestId = '';
        document.getElementById('f-name').value = '';
        document.getElementById('f-phone').value = '';
        document.getElementById('f-website').value = '';
        status.textContent = result.duplicate ? 'Эта заявка уже была принята ранее.' : 'Заявка сохранена. Свяжемся с вами.';
        status.style.color = '#34d399';
      } catch (error) {
        status.textContent = error.message || 'Не удалось отправить заявку. Попробуйте позже.';
        status.style.color = '#fda29b';
      } finally {
        button.disabled = false;
      }
    }

    // Mobile navigation and lightweight 3D interaction; no third-party scripts.
    const navToggle = document.getElementById('nav-toggle');
    const navLinks = document.getElementById('nav-links');
    if (navToggle && navLinks) {
      navToggle.addEventListener('click', () => {
        const isOpen = navToggle.getAttribute('aria-expanded') === 'true';
        navToggle.setAttribute('aria-expanded', String(!isOpen));
        navToggle.setAttribute('aria-label', isOpen ? 'Открыть меню' : 'Закрыть меню');
        navLinks.classList.toggle('is-open', !isOpen);
      });
      navLinks.querySelectorAll('a').forEach(link => link.addEventListener('click', () => {
        navToggle.setAttribute('aria-expanded', 'false');
        navToggle.setAttribute('aria-label', 'Открыть меню');
        navLinks.classList.remove('is-open');
      }));
      document.addEventListener('keydown', event => {
        if (event.key === 'Escape') {
          navToggle.setAttribute('aria-expanded', 'false');
          navToggle.setAttribute('aria-label', 'Открыть меню');
          navLinks.classList.remove('is-open');
        }
      });
    }
    function recalc() {
      const vis = Number(document.getElementById('r-visitors').value);
      const chk = Number(document.getElementById('r-check').value);
      const conv = Number(document.getElementById('r-conv').value);
      document.getElementById('v-visitors').textContent = vis.toLocaleString('ru-RU');
      document.getElementById('v-check').textContent = chk + ' BYN';
      document.getElementById('v-conv').textContent = conv.toFixed(1) + '%';
      const leads = Math.round(vis * (conv / 100));
      const money = leads * chk;
      document.getElementById('calc-money').textContent = '+' + money.toLocaleString('ru-RU') + ' BYN / мес';
      document.getElementById('calc-leads').textContent = `Условный сценарий: ${leads} потенциально возвращённых посетителей. Расчёт предполагает, что каждый из них оформит заказ; это не прогноз продаж и не гарантия окупаемости.`;
    }

    // Editorial motion: reveal content once, track reading progress, and mark the current section.
    (function setupStudioInteractions() {
      const doc = document.documentElement;
      const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const revealTargets = document.querySelectorAll(
        '.proof-rail,.sec-head,.compare-grid > .card,.steps-3 > .card,.feature-card,.calc-box,.pricing-3 > .card,.faq-item,.cta-banner'
      );
      if (!reduceMotion && 'IntersectionObserver' in window && revealTargets.length) {
        doc.classList.add('js-reveal');
        revealTargets.forEach((element, index) => {
          element.classList.add('reveal');
          element.style.setProperty('--reveal-delay', ((index % 4) * 65) + 'ms');
        });
        const revealObserver = new IntersectionObserver(entries => {
          entries.forEach(entry => {
            if (entry.isIntersecting) {
              entry.target.classList.add('is-visible');
              revealObserver.unobserve(entry.target);
            }
          });
        }, { threshold: 0.12, rootMargin: '0px 0px -5% 0px' });
        revealTargets.forEach(element => revealObserver.observe(element));
      }

      const progress = document.querySelector('.scroll-progress');
      let scheduled = false;
      function updateProgress() {
        const range = document.documentElement.scrollHeight - window.innerHeight;
        const value = range > 0 ? Math.min(100, Math.max(0, window.scrollY / range * 100)) : 0;
        doc.style.setProperty('--scroll-progress', value.toFixed(2) + '%');
        scheduled = false;
      }
      function scheduleProgress() {
        if (scheduled) return;
        scheduled = true;
        window.requestAnimationFrame(updateProgress);
      }
      if (progress) {
        updateProgress();
        window.addEventListener('scroll', scheduleProgress, { passive: true });
        window.addEventListener('resize', scheduleProgress);
      }

      const nav = document.getElementById('nav-links');
      const navItems = nav ? Array.from(nav.querySelectorAll('a[href^="#"]')) : [];
      const sections = navItems.map(link => document.querySelector(link.getAttribute('href'))).filter(Boolean);
      if ('IntersectionObserver' in window && sections.length) {
        const navObserver = new IntersectionObserver(entries => {
          entries.forEach(entry => {
            if (!entry.isIntersecting) return;
            navItems.forEach(link => {
              if (link.getAttribute('href') === '#' + entry.target.id) link.setAttribute('aria-current', 'location');
              else link.removeAttribute('aria-current');
            });
          });
        }, { rootMargin: '-24% 0px -66% 0px', threshold: 0 });
        sections.forEach(section => navObserver.observe(section));
      }
    })();
    recalc();
  </script>
</body>
</html>
"""


def call_openrouter(niche: str, messages: list) -> str:
    prompt = NICHE_PROMPTS.get(niche, NICHE_PROMPTS["studio"])
    full_messages = [{"role": "system", "content": prompt}] + messages
    req_body = json.dumps({
        "model": LLM_MODEL,
        "messages": full_messages,
        "temperature": 0.4,
        "max_tokens": 1000,
    }).encode("utf-8")

    for attempt in range(3):
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=req_body,
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                res_data = json.loads(resp.read().decode("utf-8"))
                choices = res_data.get("choices") or []
                if choices:
                    content = (choices[0].get("message", {}).get("content") or "").strip()
                    if content:
                        return content
        except urllib.error.HTTPError as err:
            if err.code in (401, 403):
                return f"Ошибка OpenRouter ({err.code}): проверьте API-ключ."
        except Exception as exc:
            print(f"Error (attempt {attempt + 1}):", exc)
        time.sleep(1)

    return "Сейчас высокая нагрузка на бесплатный сервер ИИ. Нажмите «Оставить заявку», и менеджер ответит вам лично!"


class WidgetHandler(BaseHTTPRequestHandler):
    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        data = json.loads(raw)

        if self.path == "/api/chat":
            if not OPENROUTER_API_KEY or "ВСТАВЬ_КЛЮЧ" in OPENROUTER_API_KEY:
                self._send_json(200, {"reply": "Укажите ваш ключ OPENROUTER_API_KEY в файле ai_widget_server.py!"})
                return

            niche = data.get("niche", "studio")
            reply = call_openrouter(niche, data.get("history", []))
            self._send_json(200, {"reply": reply})

        elif self.path == "/api/lead":
            name = data.get("name", "Без имени")
            phone = data.get("phone", "Не указан")
            line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M')}] Имя: {name} | Контакт: {phone}\n"
            with open("leads.txt", "a", encoding="utf-8") as f:
                f.write(line)
            print("🔥 НОВАЯ ЗАЯВКА:", line.strip())
            self._send_json(200, {"status": "ok"})
        else:
            self.send_error(404)


if __name__ == "__main__":
    print(f"Сервер запущен: http://localhost:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), WidgetHandler).serve_forever()
