(function () {
  const html = document.documentElement;

  // --- Font size controls ---
  let fs = parseFloat(localStorage.getItem('utrenya_fs') || '1.15');
  function applyFs(v) {
    fs = Math.max(0.9, Math.min(2.0, Math.round(v * 20) / 20));
    html.style.setProperty('--fs', fs + 'rem');
    localStorage.setItem('utrenya_fs', String(fs));
  }
  document.getElementById('fs-')?.addEventListener('click', () => applyFs(fs - 0.1));
  document.getElementById('fs+')?.addEventListener('click', () => applyFs(fs + 0.1));

  // --- Theme toggle ---
  function applyTheme(t) {
    html.setAttribute('data-theme', t);
    localStorage.setItem('utrenya_theme', t);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', t === 'dark' ? '#141210' : '#f6f1e7');
  }
  applyTheme(localStorage.getItem('utrenya_theme') || 'light');
  document.getElementById('theme')?.addEventListener('click', () => {
    const next = html.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    applyTheme(next);
  });

  // --- Cycle switcher (Annual / Biennial) ---
  function setCycle(c) {
    const val = c === '2' ? '2' : '1';
    html.setAttribute('data-cycle', val);
    localStorage.setItem('lgcycle', val);
    document.cookie = 'lgcycle=' + val + '; path=/; max-age=31536000; SameSite=Lax';
    document.querySelectorAll('[data-set-cyc]').forEach((btn) => {
      btn.setAttribute('aria-pressed', btn.getAttribute('data-set-cyc') === val ? 'true' : 'false');
    });
  }

  document.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-set-cyc]');
    if (btn) setCycle(btn.getAttribute('data-set-cyc'));
  });

  // --- Gentle chime via Web Audio API ---
  function playChime() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(528, ctx.currentTime);
      gain.gain.setValueAtTime(0.001, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.18, ctx.currentTime + 0.08);
      gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 2.5);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 2.6);
    } catch (_) {}
  }

  // --- Jesus Prayer 15-minute Timer ---
  function initTimer() {
    const box = document.getElementById('timer');
    if (!box) return;
    const totalSec = parseInt(box.getAttribute('data-min') || '15', 10) * 60;
    let remaining = totalSec;
    let interval = null;

    const face = document.getElementById('tm-left');
    const fill = document.getElementById('tm-fill');
    const startBtn = document.getElementById('tm-start');
    const resetBtn = document.getElementById('tm-reset');
    const doneMsg = document.getElementById('tm-done');

    function render() {
      const m = String(Math.floor(remaining / 60)).padStart(2, '0');
      const s = String(remaining % 60).padStart(2, '0');
      face.textContent = m + ':' + s;
      const pct = ((totalSec - remaining) / totalSec) * 100;
      fill.style.width = pct + '%';
    }

    startBtn?.addEventListener('click', () => {
      if (interval) {
        clearInterval(interval);
        interval = null;
        startBtn.textContent = 'Продовжити';
        return;
      }
      if (remaining <= 0) remaining = totalSec;
      if (doneMsg) doneMsg.hidden = true;
      if (resetBtn) resetBtn.hidden = false;
      startBtn.textContent = 'Пауза';
      interval = setInterval(() => {
        remaining -= 1;
        render();
        if (remaining <= 0) {
          clearInterval(interval);
          interval = null;
          startBtn.textContent = 'Почати 15 хвилин тиші';
          if (doneMsg) doneMsg.hidden = false;
          playChime();
        }
      }, 1000);
    });

    resetBtn?.addEventListener('click', () => {
      if (interval) clearInterval(interval);
      interval = null;
      remaining = totalSec;
      render();
      startBtn.textContent = 'Почати 15 хвилин тиші';
      if (resetBtn) resetBtn.hidden = true;
      if (doneMsg) doneMsg.hidden = true;
    });
  }

  function esc(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }

  function renderReadingBlock(id, kicker, h2Title, r) {
    if (!r || typeof r !== 'object') return '';
    return `
      <section class="block inserted" id="${id}">
        <p class="kicker">${esc(kicker)}</p>
        <h2>${esc(h2Title)}</h2>
        ${r.source ? `<p class="src">${esc(r.source)} ${r.ref ? `<span class="ref">${esc(r.ref)}</span>` : ''}</p>` : ''}
        ${r.title ? `<p class="ttl">${esc(r.title)}</p>` : ''}
        ${r.body_html || ''}
        ${r.responsory_html ? `<p class="rub">Респонсорій ${r.responsory_ref ? `<span class="ref">${esc(r.responsory_ref)}</span>` : ''}</p><p class="resp">${r.responsory_html}</p>` : ''}
        ${r.note ? `<p class="note">${esc(r.note)}</p>` : ''}
      </section>
    `;
  }

  function renderOffice(data) {
    document.title = 'Утреня — ' + (data.date_display || data.date || '');
    const dateEl = document.getElementById('lit-date');
    const titleEl = document.getElementById('lit-title');
    if (dateEl) dateEl.textContent = data.date_display || data.date || '';
    if (titleEl) titleEl.textContent = data.title || 'Літургія годин — Утреня';

    const cyc2Label = data.biennial_label || 'Дворічний';
    const topCyc2 = document.getElementById('cyc2-label-top');
    if (topCyc2) topCyc2.textContent = cyc2Label;

    const midSwitcher = `
      <div class="cycsw" role="group" aria-label="Цикл читань">
        <span class="cyclab">Цикл читань</span>
        <span class="seg">
          <button type="button" data-set-cyc="1" aria-pressed="true">Річний</button>
          <button type="button" data-set-cyc="2" aria-pressed="false">${esc(cyc2Label)}</button>
        </span>
      </div>
    `;

    const annualHtml = `
      <div class="cyc" data-cyc="1">
        ${renderReadingBlock('chytannia1', 'Година читань', 'І читання', data.readings?.annual?.first)}
        ${renderReadingBlock('chytannia2', 'Година читань', 'ІІ читання', data.readings?.annual?.second)}
      </div>
    `;

    const biennialHtml = `
      <div class="cyc" data-cyc="2">
        ${renderReadingBlock('chytannia1b', 'Година читань · ' + cyc2Label.toLowerCase(), 'І читання', data.readings?.biennial?.first)}
        ${renderReadingBlock('chytannia2b', 'Година читань · ' + cyc2Label.toLowerCase(), 'ІІ читання', data.readings?.biennial?.second)}
      </div>
    `;

    const gospel = data.gospel || {};
    const gospelHtml = `
      <section class="block inserted" id="yevanhelie">
        <p class="kicker">Зі Служби Божої дня</p>
        <h2>Євангеліє</h2>
        ${gospel.ref ? `<p class="src"><span class="ref" style="margin:0">${esc(gospel.ref)}</span></p>` : ''}
        ${gospel.body_html || '<p>Текст Євангелія дня.</p>'}
      </section>
    `;

    const comm = data.commentary || {};
    const commHtml = `
      <section class="block inserted comm" id="komentar">
        <p class="kicker">Коментар до Євангелія</p>
        <h2>${esc(comm.title || 'Роздуми над Словом')}</h2>
        ${comm.author ? `<p class="src">${esc(comm.author)}${comm.author_bio ? `, <span class="muted">${esc(comm.author_bio)}</span>` : ''}</p>` : ''}
        ${comm.body_html || ''}
        ${comm.work ? `<p class="note">${esc(comm.work)}</p>` : ''}
        <p class="note">Переклад з італійської (<a href="${esc(comm.url || 'https://vangelodelgiorno.org/IT/gospel')}" target="_blank" rel="noopener">vangelodelgiorno.org</a>).</p>
      </section>
    `;

    const meditationHtml = `
      <section class="block inserted medit" id="rozdumy">
        <p class="kicker">Тиша після Слова</p>
        <h2>Ісусова молитва</h2>
        <blockquote class="patr">
          <p>«Пам’ять Ісусова нехай з’єднається з твоїм диханням — і тоді пізнаєш користь безмовності.»</p>
          <cite>— Св. Іоан Ліствичник, «Ліствиця», Слово 27, 61.</cite>
        </blockquote>
        <div class="timer" id="timer" data-min="15">
          <div class="tm-face" aria-live="polite"><span id="tm-left">15:00</span></div>
          <div class="tm-bar"><span id="tm-fill" style="width: 0%;"></span></div>
          <div class="tm-btns">
            <button type="button" class="tm-main" id="tm-start">Почати 15 хвилин тиші</button>
            <button type="button" class="tm-sec" id="tm-reset" hidden>Скинути</button>
          </div>
          <p class="tm-done" id="tm-done" hidden>Час роздумів завершено. Продовжуймо Утреню піснею Захарії.</p>
        </div>
        <p class="jp">Господи Ісусе Христе, Сину Божий, помилуй мене, грішного.</p>
      </section>
    `;

    const officeEl = document.getElementById('office');
    if (officeEl) {
      officeEl.innerHTML =
        (data.utrenya_part1_html || '') +
        midSwitcher +
        annualHtml +
        biennialHtml +
        gospelHtml +
        commHtml +
        meditationHtml +
        (data.utrenya_part2_html || '');
    }

    setCycle(html.getAttribute('data-cycle') || '1');
    initTimer();

    const footerEl = document.getElementById('lit-footer');
    if (footerEl && data.sources_html) {
      footerEl.innerHTML =
        `<p>Джерела: ${data.sources_html}</p><p>Для особистої молитви. Тексти належать їхнім правовласникам.</p>`;
    }
  }

  async function loadArchive(currentDate) {
    try {
      const res = await fetch('./archive.json?t=' + Date.now());
      if (!res.ok) return;
      const list = await res.json();
      if (!Array.isArray(list) || !list.length) return;

      const idx = list.findIndex((item) => item.date === currentDate);
      const prevEl = document.getElementById('prev-day');
      const nextEl = document.getElementById('next-day');

      if (prevEl && idx >= 0 && idx + 1 < list.length) {
        const prev = list[idx + 1];
        prevEl.innerHTML = `<a href="?date=${prev.date}">← Попередній день</a>`;
      }
      if (nextEl && idx > 0) {
        const next = list[idx - 1];
        nextEl.innerHTML = `<a href="?date=${next.date}">Наступний день →</a>`;
      }

      const ul = document.getElementById('arch-list');
      if (ul) {
        ul.innerHTML = list
          .map(
            (item) =>
              `<li><a href="?date=${item.date}"><strong>${esc(item.date_display || item.date)}</strong><small>${esc(item.title || '')}</small></a></li>`
          )
          .join('');
      }
    } catch (_) {}
  }

  const dialog = document.getElementById('archive-dialog');
  document.getElementById('open-archive')?.addEventListener('click', () => dialog?.showModal());
  document.getElementById('close-archive')?.addEventListener('click', () => dialog?.close());
  dialog?.addEventListener('click', (e) => {
    if (e.target === dialog) dialog.close();
  });

  async function boot() {
    const params = new URLSearchParams(window.location.search);
    const reqDate = params.get('date');
    const url = reqDate ? `./d/${reqDate}.json` : './today.json';
    try {
      const res = await fetch(url + '?t=' + Date.now());
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const data = await res.json();
      renderOffice(data);
      loadArchive(data.date);
    } catch (err) {
      const officeEl = document.getElementById('office');
      if (officeEl) {
        officeEl.innerHTML =
          `<p class="loading">Не вдалося завантажити тексти (${esc(err.message)}). Запустіть workflow оновлення в GitHub Actions.</p>`;
      }
    }
  }

  boot();
})();
