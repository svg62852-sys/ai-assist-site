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
Ты — вежливый AI-консультант студии внедрения чат-виджетов для бизнеса (Беларусь / СНГ).
Отвечай деловым, спокойным языком (2–4 предложения).
Тарифы:
- Старт (350 BYN, 1–2 дня): установка на любой сайт (Tilda, WordPress, самописный), обучение по прайсу и FAQ, сбор заявок.
- Бизнес (550 BYN, 3–4 дня): всё из Старта + выгрузка лидов в таблицу/CRM, дизайн под брендбук, уведомления менеджеру.
- Поддержка (100 BYN/мес): контроль работы, обновление цен и сценариев.
Предлагай бесплатный 2-дневный тест-драйв на сайте клиента и кнопку «Оставить заявку».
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
  <title>Внедрение AI-консультантов для сайтов бизнеса</title>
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
  </style>
</head>
<body>
  <header>
    <div class="wrap nav">
      <a href="#" class="brand"><span class="brand-mark">A</span>AI-Assist Studio</a>
      <div class="nav-links">
        <a href="#how">Как работает</a>
        <a href="#calc">Окупаемость</a>
        <a href="#pricing">Тарифы</a>
        <a href="#faq">Вопросы</a>
      </div>
      <a href="#order" class="btn btn-dark">Заказать бесплатный тест</a>
    </div>
  </header>

  <main class="wrap">
    <section class="hero">
      <div>
        <div class="eyebrow">● AI-консультант для сайта вашего бизнеса</div>
        <h1>Помогает посетителям сайта разобраться в услугах и оставить заявку</h1>
        <p class="hero-sub">Отвечает на типовые вопросы по информации вашей компании, объясняет услуги и помогает посетителям отправить заявку. Скорость и доступность ответов зависят от AI-провайдера и нагрузки.</p>
        <div class="hero-cta">
          <a href="#order" class="btn btn-dark btn-lg">Протестировать на своём прайсе</a>
          <a href="#pricing" class="btn btn-outline btn-lg">Тарифы от 350 BYN</a>
        </div>
        <div class="trust-row">
          <span>Подключение через JavaScript-код</span>
          <span>Тестовый запуск по согласованию</span>
        </div>
      </div>

      <div class="demo-panel">
        <div class="demo-top">
          <span class="demo-top-label">Интерактивное демо:</span>
          <div class="niche-tabs">
            <button class="niche-tab active" onclick="switchNiche('detailing', this)">Автодетейлинг</button>
            <button class="niche-tab" onclick="switchNiche('dental', this)">Стоматология</button>
            <button class="niche-tab" onclick="switchNiche('school', this)">Онлайн-школа</button>
          </div>
        </div>
        <div class="demo-chat-body" id="hero-messages">
          <div class="d-msg bot">Здравствуйте! Я AI-администратор автодетейлинг-студии «Грань». Подскажу по ценам и помогу записаться.</div>
        </div>
        <div class="demo-prompts" id="hero-prompts">
          <button class="p-chip" onclick="sendHeroQuick('Сколько стоит полировка кузова?')">Цена полировки</button>
          <button class="p-chip" onclick="sendHeroQuick('Сколько длится химчистка?')">Сроки химчистки</button>
        </div>
        <div class="demo-input">
          <input id="hero-input" placeholder="Спросите что-нибудь в этой нише..." onkeydown="if(event.key==='Enter') sendHeroMsg()" />
          <button class="btn btn-dark" onclick="sendHeroMsg()">Отправить</button>
        </div>
      </div>
    </section>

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
          <div class="calc-big" id="calc-money">+1 500 BYN / мес</div>
          <p class="calc-note" id="calc-leads">Условный сценарий, не прогноз продаж. Не учитывает конверсию в заказ, себестоимость, расходы на AI и другие затраты.</p>
        </div>
      </div>
    </section>

    <section class="block" id="pricing">
      <div class="sec-head">
        <h2>Прозрачные тарифы</h2>
        <p>Стоимость внедрения указана отдельно. Сроки, тестовый период, расходы на AI-провайдера и сопровождение согласуются до начала работ.</p>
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
          <summary>Как выглядит бесплатный тест?</summary>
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
          <input id="f-name" maxlength="100" placeholder="Ваше имя или название компании" />
          <input id="f-phone" maxlength="100" placeholder="Телефон или @telegram для связи" />
          <button id="inline-submit" onclick="submitInlineLead()">Получить тестового бота</button>
          <div id="inline-status">Заявка отправлена! Свяжемся с вами в ближайшее время.</div>
        </div>
      </div>
    </section>

    <footer>
      <span>© 2026 AI-Assist Studio • Внедрение AI-консультантов для бизнеса</span>
      <span>Беларусь и СНГ · <a href="/privacy" style="color:inherit">Политика конфиденциальности</a></span>
    </footer>
  </main>

  <button id="ai-launcher" onclick="toggleWidget()">💬 Консультант</button>
  <div id="ai-chat-box">
    <div class="chat-head">
      <div><span>AI-консультант студии</span><small>Онлайн • Ответ за 3 сек</small></div>
      <button class="close-btn" onclick="toggleWidget()">×</button>
    </div>
    <div class="chat-msgs" id="w-messages">
      <div class="d-msg bot">Здравствуйте! Спросите про тарифы, сроки или оставьте заявку на бесплатный тест под ваш сайт.</div>
    </div>
    <div class="demo-prompts">
      <button class="p-chip" onclick="sendWidgetQuick('Какие есть тарифы?')">Тарифы</button>
      <button class="p-chip" onclick="toggleWidgetLead()" style="background:var(--green-soft);color:var(--green)">Оставить заявку</button>
    </div>
    <div class="lead-box" id="w-lead">
      <input id="w-website" type="text" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-10000px;width:1px;height:1px" placeholder="Оставьте поле пустым" />
      <input id="w-name" maxlength="100" placeholder="Ваше имя" />
      <input id="w-phone" maxlength="100" placeholder="Телефон или @telegram" />
      <button id="widget-lead-submit" onclick="submitWidgetLead()">Отправить заявку</button>
      <div id="w-lead-status" role="status" style="font-size:12px;color:#047857"></div>
    </div>
    <div class="demo-input">
      <input id="w-input" placeholder="Напишите вопрос..." onkeydown="if(event.key==='Enter') sendWidgetMsg()" />
      <button class="btn btn-dark" onclick="sendWidgetMsg()">➤</button>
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
    const widgetHistory = [];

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
      currentNiche = niche;
      heroHistory.length = 0;
      document.querySelectorAll('.niche-tab').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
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

    function sendHeroQuick(q) { document.getElementById('hero-input').value = q; sendHeroMsg(); }

    async function sendHeroMsg() {
      const inp = document.getElementById('hero-input');
      const text = inp.value.trim();
      if (!text) return;
      inp.value = '';
      const box = document.getElementById('hero-messages');
      addMsgTo(box, text, 'user');
      heroHistory.push({ role: 'user', content: text });
      const loading = addMsgTo(box, 'Печатает...', 'bot');
      const reply = await askBackend(currentNiche, heroHistory.slice(-8));
      loading.textContent = reply;
      heroHistory.push({ role: 'assistant', content: reply });
    }

    function toggleWidget() {
      const box = document.getElementById('ai-chat-box');
      box.style.display = box.style.display === 'flex' ? 'none' : 'flex';
    }
    function toggleWidgetLead() {
      const form = document.getElementById('w-lead');
      form.style.display = form.style.display === 'flex' ? 'none' : 'flex';
    }
    function sendWidgetQuick(q) { document.getElementById('w-input').value = q; sendWidgetMsg(); }

    async function sendWidgetMsg() {
      const inp = document.getElementById('w-input');
      const text = inp.value.trim();
      if (!text) return;
      inp.value = '';
      const box = document.getElementById('w-messages');
      addMsgTo(box, text, 'user');
      widgetHistory.push({ role: 'user', content: text });
      const loading = addMsgTo(box, 'Печатает...', 'bot');
      const reply = await askBackend('studio', widgetHistory.slice(-8));
      loading.textContent = reply;
      widgetHistory.push({ role: 'assistant', content: reply });
    }

    async function askBackend(niche, history) {
      try {
        const res = await fetch('/api/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ niche, history, session_id: landingSessionId, request_id: makeTrackingId() })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
        return data.reply || 'Пожалуйста, уточните вопрос или оставьте заявку.';
      } catch (e) {
        return e.message || 'Ошибка соединения с сервером.';
      }
    }

    async function postLandingLead(name, phone, website) {
      const response = await fetch('/api/lead', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ name, phone, website, session_id: landingSessionId })
      });
      let data = {};
      try { data = await response.json(); } catch (_) {}
      if (!response.ok) throw new Error(data.error || 'Не удалось сохранить заявку.');
      return data;
    }

    async function submitWidgetLead() {
      const name = document.getElementById('w-name').value.trim();
      const phone = document.getElementById('w-phone').value.trim();
      const status = document.getElementById('w-lead-status');
      const button = document.getElementById('widget-lead-submit');
      if (!name || !phone) { status.textContent = 'Заполните имя и контакт.'; return; }
      button.disabled = true;
      status.textContent = 'Отправляем заявку…';
      try {
        await postLandingLead(name, phone, document.getElementById('w-website').value);
        document.getElementById('w-name').value = '';
        document.getElementById('w-phone').value = '';
        document.getElementById('w-website').value = '';
        status.textContent = '';
        toggleWidgetLead();
        addMsgTo(document.getElementById('w-messages'), 'Спасибо, ' + name + '! Заявка сохранена — скоро свяжемся.', 'bot');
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
      button.disabled = true;
      status.textContent = 'Отправляем заявку…';
      status.style.color = '#667085';
      status.style.display = 'block';
      try {
        await postLandingLead(name, phone, document.getElementById('f-website').value);
        document.getElementById('f-name').value = '';
        document.getElementById('f-phone').value = '';
        document.getElementById('f-website').value = '';
        status.textContent = 'Заявка сохранена. Свяжемся с вами.';
        status.style.color = '#34d399';
      } catch (error) {
        status.textContent = error.message || 'Не удалось отправить заявку. Попробуйте позже.';
        status.style.color = '#fda29b';
      } finally {
        button.disabled = false;
      }
    }

    function recalc() {
      const vis = Number(document.getElementById('r-visitors').value);
      const chk = Number(document.getElementById('r-check').value);
      const conv = Number(document.getElementById('r-conv').value);
      document.getElementById('v-visitors').textContent = vis.toLocaleString('ru-RU');
      document.getElementById('v-check').textContent = chk + ' BYN';
      document.getElementById('v-conv').textContent = conv.toFixed(1) + '%';
      const leads = Math.max(1, Math.round(vis * (conv / 100)));
      const money = leads * chk;
      document.getElementById('calc-money').textContent = '+' + money.toLocaleString('ru-RU') + ' BYN / мес';
      document.getElementById('calc-leads').textContent = `Условный сценарий: ${leads} потенциально возвращённых посетителей. Расчёт предполагает, что каждый из них оформит заказ; это не прогноз продаж и не гарантия окупаемости.`;
    }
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
