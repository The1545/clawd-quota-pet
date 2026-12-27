(() => {
  'use strict';

  const PROVIDER_META = {
    claude: { name: 'Claude', logo: '/assets/claude.svg', wide: false },
    codex: { name: 'Codex', logo: '/assets/codex-icon.png', wide: false },
    antigravity: { name: 'Antigravity', logo: '/assets/antigravity.svg', wide: false },
  };

  const ATTENTION_KIND = {
    permission: 'İzin bekliyor',
    question: 'Sana bir sorusu var',
    notice: 'Yeni bildirim var',
  };

  const STATUS_TEXT = {
    auth: 'Bilgisayarda yeniden giriş gerekiyor.',
    offline: 'Bağlantı kesildi.',
    renewing: 'Bilgisayardaki oturum yenilenmeyi bekliyor.',
    unavailable: 'Bu hizmet şu an kota bilgisi paylaşmıyor.',
    loading: 'Bağlantı kontrol ediliyor…',
    error: 'Kota bilgisi alınamadı.',
  };

  const $ = (id) => document.getElementById(id);

  const views = {
    loading: $('loading-view'),
    pair: $('pair-view'),
    app: $('app-view'),
  };

  const CACHE_KEY = 'clawd-last-status';

  const TRANSITIONS = {
    'night-owl': [600, 600],
    'thinking': [600, 600],
    'ask': [700, 600],
    'permission': [600, 600],
    'offline': [600, 600],
    'idle-doze': [3600, 1200],
    'idle-yawn': [600, 600],
    'idle-coffee': [600, 600],
    'idle-book': [600, 600],
    'idle-look': [600, 600],
    'idle-heart': [1000, 1000],
    'idle-juggle': [600, 600],
    'idle-swag': [2100, 2100],
    'hello': [600, 600],
    'limit-5h': [600, 600],
    'limit-7d': [600, 600],
    'celebrate': [600, 600],
    'writing': [600, 600],
    'reading': [600, 600],
    'bash': [600, 600],
    'git': [600, 600],
    'git-commit': [600, 600],
    'git-push': [600, 600],
    'git-pr': [600, 600],
    'search': [600, 600],
    'web-fetch': [600, 600],
    'browser': [600, 600],
    'testing': [600, 600],
    'build': [600, 600],
    'deploy': [600, 600],
    'database': [600, 600],
    'debug': [600, 600],
    'agent': [1000, 1000],
    'tool-failure': [600, 600],
    'done': [600, 600],
  };

  const CLIP_LABELS = {
    'idle-doze': 'Uyukluyor',
    'idle-yawn': 'Esniyor',
    'collapse': 'Yatıyor…',
    'lying-sleep': 'Uyuyor',
    'sleep-sequence': 'Esniyor',
    'wake': 'Uyanıyor!',
    'idle-coffee': 'Kahve molası',
    'idle-book': 'Kitap okuyor',
    'idle-look': 'Etrafa bakıyor',
    'idle-heart': 'Keyfi yerinde',
    'idle-juggle': 'Hokkabazlık',
    'idle-swag': 'Tarz takılıyor',
    'hello': 'Selam!',
    'night-owl': 'Gece kuşu',
    'limit-5h': '5 saatlik limit',
    'limit-7d': 'Haftalık limit',
    'celebrate': 'Kutlama!',
    'thinking': 'AI çalışıyor',
    'writing': 'Kod yazıyor',
    'reading': 'Dosya okuyor',
    'bash': 'Terminalde',
    'git': 'Git işlemi',
    'git-commit': 'Commit atıyor',
    'git-push': 'Push gönderiyor',
    'git-pr': 'PR işlemi',
    'search': 'Web arıyor',
    'web-fetch': 'Sayfa getiriyor',
    'browser': 'Tarayıcıda',
    'testing': 'Test çalıştırıyor',
    'build': 'Derliyor',
    'deploy': 'Deploy ediyor',
    'database': 'Veritabanında',
    'debug': 'Hata ayıklıyor',
    'agent': 'Alt ajan çalışıyor',
    'tool-failure': 'Araç hatası',
    'done': 'Tamamlandı!',
    'ask': 'Sana bir sorusu var',
    'permission': 'Onay bekliyor',
    'offline': 'Çevrimdışı',
    'idle': 'Hazır',
  };

  function baseClip(name) {
    return String(name || 'idle-doze').replace(/-(enter|exit)$/, '');
  }

  function labelForClip(name) {
    const base = baseClip(name);
    return CLIP_LABELS[base] || 'Dinleniyor';
  }

  // Single-element seamless transition queue: always plays exit -> enter -> loop locally with exact durations.
  let shownClip = 'idle-doze';
  let shownBase = 'idle-doze';
  let stageQueue = [];
  let stageTimer = null;
  let initializedSprite = false;

  function applySprite(name) {
    shownClip = name;
    const img = $('pet-sprite');
    // Some clips use the right half of the frame for a tool or an alert.
    $('pet-visual').classList.toggle('solo', /^(idle($|-)|sleep-sequence|lying-sleep|collapse|wake)/.test(name));
    const wanted = `/assets/${name}.gif`;
    if (img.getAttribute('src') !== wanted) {
      img.setAttribute('src', wanted);
    }
  }

  function clearStageQueue() {
    if (stageTimer) {
      clearTimeout(stageTimer);
      stageTimer = null;
    }
    stageQueue = [];
  }

  function pumpStageQueue(targetBase) {
    if (stageQueue.length === 0) {
      stageTimer = null;
      shownBase = targetBase;
      applySprite(targetBase);
      return;
    }
    const [nextClip, ms] = stageQueue.shift();
    applySprite(nextClip);
    stageTimer = setTimeout(() => pumpStageQueue(targetBase), ms);
  }

  function transitionToClip(targetClip, direct = false) {
    const targetBase = baseClip(targetClip);
    if (direct) {
      clearStageQueue();
      shownBase = targetBase;
      applySprite(targetClip);
      initializedSprite = true;
      return;
    }
    // On first render, show target base clip immediately without exit/enter lag.
    if (!initializedSprite) {
      initializedSprite = true;
      shownBase = targetBase;
      applySprite(targetBase);
      return;
    }
    // Never let server-side -enter/-exit repeat for a whole 10s poll window!
    if (targetBase === shownBase) {
      if (stageQueue.length === 0 && !stageTimer && shownClip !== targetBase) {
        applySprite(targetBase);
      }
      return;
    }
    clearStageQueue();
    if (TRANSITIONS[shownBase]) {
      stageQueue.push([`${shownBase}-exit`, TRANSITIONS[shownBase][1]]);
    }
    if (TRANSITIONS[targetBase]) {
      stageQueue.push([`${targetBase}-enter`, TRANSITIONS[targetBase][0]]);
    }
    shownBase = targetBase;
    pumpStageQueue(targetBase);
  }

  let latestData = null;
  let pollTimer = null;
  let lastEvent = 0;
  let nextCheck = 0;
  let failures = 0;
  let revision = 0;
  let clockTimer = null;
  let cooldownTimer = null;
  let approvalTimer = null;
  let eventSource = null;
  let lastRefreshPushAt = 0;
  let refreshNotice = null;
  let inFlight = null;
  let offlineSource = '';
  let localClipOverride = null;
  let localLabelOverride = null;
  let waitingForServerClip = null;
  let sequenceTimers = [];
  let tapTimer = null;
  let lastTapAt = 0;

  function clearSequence() {
    for (const id of sequenceTimers) {
      clearTimeout(id);
    }
    sequenceTimers = [];
    localClipOverride = null;
    localLabelOverride = null;
    waitingForServerClip = null;
  }

  async function request(url, options = {}) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 9000);
    try {
      const res = await fetch(url, { ...options, signal: controller.signal });
      const body = await res.json();
      return { res, body };
    } finally {
      clearTimeout(timeout);
    }
  }

  async function sendPetAction(action) {
    if (!latestData || offlineSource === 'phone') return;
    try {
      const { res } = await request('/api/pet/action', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action }),
      });
      if (!res.ok) throw new Error();
      return true;
    } catch {
      if (latestData) setConnError('İstek bilgisayara ulaşmadı. Tekrar dene.');
      return false;
    }
  }

  function routineClipNow() {
    const hour = new Date().getHours();
    if (hour >= 22 || hour < 6) return 'night-owl';
    if (hour >= 6 && hour < 12) return 'idle-coffee';
    return 'idle-book';
  }

  function triggerWake() {
    if (!latestData || !latestData.online || latestData.state !== 'sleeping') return;
    const currentShown = baseClip(localClipOverride || shownBase || latestData.clip);
    const wasLying = currentShown === 'lying-sleep' || currentShown === 'collapse';
    const wasDozing = currentShown === 'idle-doze';
    clearSequence();
    clearStageQueue();
    const target = routineClipNow();
    sendPetAction('wake');
    const steps = [];
    if (wasLying) {
      steps.push(['wake', 1150]);
    } else if (wasDozing) {
      steps.push(['idle-doze-exit', TRANSITIONS['idle-doze'][1]]);
    } else if (TRANSITIONS[currentShown] && currentShown !== target) {
      steps.push([`${currentShown}-exit`, TRANSITIONS[currentShown][1]]);
    }
    if (TRANSITIONS[target] && (wasLying || wasDozing || currentShown !== target)) {
      steps.push([`${target}-enter`, TRANSITIONS[target][0]]);
    }
    let elapsed = 0;
    const runStep = (idx) => {
      if (idx >= steps.length) {
        localClipOverride = target;
        waitingForServerClip = target;
        shownBase = target;
        if (latestData) render(latestData);
        sequenceTimers.push(setTimeout(() => {
          if (waitingForServerClip === target) {
            clearSequence();
            if (latestData) render(latestData);
          }
        }, 12000));
        return;
      }
      const [clip, ms] = steps[idx];
      localClipOverride = clip;
      if (latestData) render(latestData);
      sequenceTimers.push(setTimeout(() => runStep(idx + 1), ms));
    };
    runStep(elapsed);
  }

  function triggerSleep() {
    if (!latestData || !latestData.online || latestData.state !== 'sleeping') return;
    const currentShown = baseClip(localClipOverride || shownBase || latestData.clip);
    clearSequence();
    clearStageQueue();
    sendPetAction('sleep');
    const startMovie = () => {
      // Single uninterrupted 12.2s play-once GIF: yawn-enter -> yawn(2x) -> yawn-exit -> doze-enter -> doze -> collapse.
      localClipOverride = 'sleep-sequence';
      localLabelOverride = 'Esniyor';
      if (latestData) render(latestData);
      sequenceTimers.push(setTimeout(() => {
        localLabelOverride = 'Uyukluyor';
        if (latestData) render(latestData);
      }, 3600));
      sequenceTimers.push(setTimeout(() => {
        localLabelOverride = 'Yatıyor…';
        if (latestData) render(latestData);
      }, 10800));
      sequenceTimers.push(setTimeout(() => {
        localLabelOverride = null;
        localClipOverride = 'lying-sleep';
        waitingForServerClip = 'lying-sleep';
        shownBase = 'lying-sleep';
        if (latestData) render(latestData);
        sequenceTimers.push(setTimeout(() => {
          if (waitingForServerClip === 'lying-sleep') {
            clearSequence();
            if (latestData) render(latestData);
          }
        }, 30000));
      }, 12250));
    };
    if (TRANSITIONS[currentShown] && currentShown !== 'idle-yawn' && currentShown !== 'sleep-sequence') {
      localClipOverride = `${currentShown}-exit`;
      localLabelOverride = labelForClip(currentShown);
      if (latestData) render(latestData);
      sequenceTimers.push(setTimeout(startMovie, TRANSITIONS[currentShown][1]));
    } else {
      startMovie();
    }
  }

  function saveCachedStatus(data) {
    try {
      localStorage.setItem(CACHE_KEY, JSON.stringify(data));
    } catch {
      // Ignore storage quota errors in restricted browsing modes.
    }
  }

  function loadCachedStatus() {
    try {
      const raw = localStorage.getItem(CACHE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return (parsed && typeof parsed === 'object' && Array.isArray(parsed.providers)) ? parsed : null;
    } catch {
      return null;
    }
  }

  function clearCachedStatus() {
    try {
      localStorage.removeItem(CACHE_KEY);
    } catch {
      // Ignore storage errors.
    }
  }

  function showView(name) {
    for (const [key, node] of Object.entries(views)) {
      node.classList.toggle('hidden', key !== name);
    }
  }

  function formatCountdown(resetAt) {
    if (typeof resetAt !== 'number' || !Number.isFinite(resetAt) || resetAt <= 0) {
      return '';
    }
    const seconds = resetAt - Date.now() / 1000;
    if (seconds <= 0) {
      return 'Yenilenme doğrulanıyor…';
    }
    let minutes = Math.ceil(seconds / 60);
    const days = Math.floor(minutes / 1440);
    minutes %= 1440;
    const hours = Math.floor(minutes / 60);
    minutes %= 60;
    if (days > 0) return `${days} gün ${hours} sa · ${formatResetStamp(resetAt)}`;
    if (hours > 0) return `${hours} sa ${minutes} dk · ${formatClock(resetAt)}`;
    return `${minutes} dk · ${formatClock(resetAt)}`;
  }

  function formatResetStamp(epoch) {
    if (typeof epoch !== 'number' || !Number.isFinite(epoch) || epoch <= 0) {
      return '';
    }
    const d = new Date(epoch * 1000);
    const day = d.toLocaleDateString('tr-TR', { weekday: 'short' });
    const hm = d.toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
    return `${day} ${hm}`;
  }

  function formatClock(epoch) {
    if (typeof epoch !== 'number' || !Number.isFinite(epoch) || epoch <= 0) {
      return '';
    }
    return new Date(epoch * 1000).toLocaleTimeString('tr-TR', {
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function activeClipFor(state, attention, serverClip) {
    if (localClipOverride) return localClipOverride;
    if (state === 'offline') return 'offline';
    if (state === 'attention') {
      return (attention && attention.kind === 'permission') ? 'permission' : 'ask';
    }
    if (serverClip && CLIP_LABELS[baseClip(serverClip)]) return serverClip;
    if (state === 'idle') return 'thinking';
    return 'idle-doze';
  }

  function quotaColors(remaining) {
    if (remaining <= 15) return { bar: '#ff8587', text: '#ff9ea0' };
    if (remaining <= 40) return { bar: '#ffb077', text: '#ffbc8c' };
    return { bar: '#6bd8bc', text: '#f7f6fc' };
  }

  function orderWindows(rows) {
    const period = (q) => String(q.label || '').split('·').pop().trim().toLocaleLowerCase('tr');
    // Keep model-specific sets together, only swap a matching pair.
    if (rows.length === 2 && period(rows[0]) === 'haftalık' && /^5 saat(lik)?$/.test(period(rows[1]))) {
      return [rows[1], rows[0]];
    }
    return rows;
  }

  const cardRefs = new Map();

  function ensureCard(id) {
    if (cardRefs.has(id)) {
      return cardRefs.get(id);
    }
    const meta = PROVIDER_META[id];
    const card = el('article', 'card');
    const header = el('div', 'card-header');
    const ident = el('div', 'provider-id');
    const logo = document.createElement('img');
    logo.src = meta.logo;
    logo.alt = '';
    logo.decoding = 'async';
    logo.className = meta.wide ? 'provider-logo-wide' : 'provider-logo';
    ident.appendChild(logo);
    if (!meta.wide) {
      ident.appendChild(el('h3', 'provider-name', meta.name));
    }
    header.appendChild(ident);

    const badges = el('div', 'card-badges');
    const live = el('span', 'live-badge hidden');
    badges.appendChild(live);
    const plan = el('span', 'plan-badge hidden');
    badges.appendChild(plan);
    header.appendChild(badges);
    card.appendChild(header);

    const grid = el('div', 'quota-grid hidden');
    card.appendChild(grid);

    const note = el('p', 'card-note hidden');
    card.appendChild(note);

    const ref = { card, live, plan, grid, note, rows: [] };
    cardRefs.set(id, ref);
    $('cards').appendChild(card);
    return ref;
  }

  function updateText(node, text) {
    if (node.textContent !== text) {
      node.textContent = text;
    }
  }

  function ensureQuotaRow(ref, index) {
    if (ref.rows[index]) {
      return ref.rows[index];
    }
    const item = el('div', 'quota-item');
    const label = el('div', 'quota-label');
    const valueRow = el('div', 'quota-value-row');
    const percent = el('span', 'quota-percent');
    valueRow.appendChild(percent);
    const bar = document.createElement('progress');
    bar.className = 'bar';
    bar.max = 100;
    bar.value = 0;
    const reset = el('div', 'quota-reset');
    item.appendChild(label);
    item.appendChild(valueRow);
    item.appendChild(bar);
    item.appendChild(reset);
    ref.grid.appendChild(item);
    const row = { item, label, percent, bar, reset };
    ref.rows[index] = row;
    return row;
  }

  function render(data) {
    latestData = data;
    const online = Boolean(data.online);
    const state = online ? (data.state || 'sleeping') : 'offline';
    if (!online || state !== 'sleeping') {
      clearSequence();
    } else if (waitingForServerClip && baseClip(data.clip) === waitingForServerClip) {
      clearSequence();
    }

    const clipName = activeClipFor(state, online ? data.attention : null, data.clip);
    const clipLabel = labelForClip(clipName);
    transitionToClip(clipName, Boolean(localClipOverride));

    const dot = $('state-dot');
    const wantedDot = !online ? 'dot offline' : state === 'attention' ? 'dot waiting' : 'dot';
    if (dot.className !== wantedDot) {
      dot.className = wantedDot;
    }
    const label = $('state-label');
    const sub = $('state-sub');

    const count = Number(data.active_count) || 0;
    const providerName = PROVIDER_META[data.active_provider]?.name;
    updateText(sub, !online ? 'Çevrimdışı' : count > 1 ? `${count} AI aktif` : 'Canlı');
    if (!online) {
      updateText(label, offlineSource === 'phone' ? 'İnternet yok' :
        offlineSource === 'retry' ? 'Yeniden bağlanıyor…' : 'Bilgisayar çevrimdışı');
    } else if (localClipOverride) {
      updateText(label, localLabelOverride || clipLabel);
    } else {
      updateText(label, state === 'idle' && providerName ? `${providerName} · ${clipLabel}` : clipLabel);
    }

    const providers = Array.isArray(data.providers) ? data.providers : [];
    const latestFetched = providers.reduce((max, p) => Math.max(max, Number(p.fetched_at) || 0), 0);
    if (!refreshNotice || !online) updateText($('freshness'), latestFetched ? `Son ölçüm · ${formatClock(latestFetched)}` : '');

    const attentionBanner = $('attention-banner');
    if (online && data.attention && PROVIDER_META[data.attention.provider] && ATTENTION_KIND[data.attention.kind]) {
      updateText($('attention-title'), PROVIDER_META[data.attention.provider].name);
      updateText($('attention-desc'), ATTENTION_KIND[data.attention.kind]);
      attentionBanner.classList.remove('hidden');
    } else {
      attentionBanner.classList.add('hidden');
    }

    const offlineBanner = $('offline-banner');
    if (!online) {
      const stamp = data.updated_at ? formatResetStamp(data.updated_at) : '';
      updateText(offlineBanner, stamp ? `Son kayıt gösteriliyor · ${stamp}` : 'Yeni ölçüm için bağlantı bekleniyor.');
      offlineBanner.classList.remove('hidden');
    } else {
      offlineBanner.classList.add('hidden');
    }

    const byId = new Map(providers.map((p) => [p.provider, p]));
    const activeMap = (online && data.active_providers && typeof data.active_providers === 'object') ? data.active_providers : {};
    const order = ['claude', 'codex', 'antigravity'];
    const now = Date.now() / 1000;

    for (const id of order) {
      const p = byId.get(id) || { provider: id, status: 'loading', plan: '', fetched_at: 0, retry_at: 0, quotas: [] };
      const ref = ensureCard(id);
      const act = activeMap[id];
      if (act && CLIP_LABELS[baseClip(act)]) {
        ref.card.classList.add('is-active');
        updateText(ref.live, CLIP_LABELS[baseClip(act)]);
        ref.live.classList.remove('hidden');
      } else {
        ref.card.classList.remove('is-active');
        ref.live.classList.add('hidden');
      }

      const planText = p.plan ? String(p.plan).replace(/_/g, ' ').toUpperCase() : '';
      if (planText) {
        updateText(ref.plan, planText);
        ref.plan.classList.remove('hidden');
      } else {
        ref.plan.classList.add('hidden');
      }

      const isStale = !online || (p.status !== 'ok' && p.status !== 'cached') || (now - (Number(p.fetched_at) || 0)) > 900;
      const quotas = Array.isArray(p.quotas) ? orderWindows(p.quotas) : [];

      if (quotas.length > 0) {
        const blocking = quotas.find((item) =>
          item.remaining === 0 && !item.disabled && !(typeof item.resets_at === 'number' && item.resets_at > 0 && item.resets_at <= now)
        );
        ref.grid.classList.remove('hidden');
        for (let i = 0; i < quotas.length; i += 1) {
          const q = quotas[i];
          const row = ensureQuotaRow(ref, i);
          row.item.classList.remove('hidden');
          const qLabel = q.label || 'Kota';
          updateText(row.label, qLabel);

          const remaining = (typeof q.remaining === 'number' && Number.isFinite(q.remaining)) ? q.remaining : null;
          const expired = typeof q.resets_at === 'number' && q.resets_at > 0 && q.resets_at <= now;
          const disabled = Boolean(q.disabled);
          const showVal = remaining !== null && !expired && !disabled;

          updateText(row.percent, showVal ? `%${Math.round(remaining)}` : '—');

          const blocked = blocking && blocking !== q && !q.resets_at;
          if (!isStale && showVal && !blocked) {
            const colors = quotaColors(remaining);
            if (row.percent.className !== 'quota-percent') {
              row.percent.className = 'quota-percent';
            }
            row.percent.style.color = colors.text;
            if (row.bar.className !== 'bar') {
              row.bar.className = 'bar';
            }
            row.bar.style.setProperty('--fill-color', colors.bar);
          } else {
            if (row.percent.className !== 'quota-percent stale') {
              row.percent.className = 'quota-percent stale';
            }
            row.percent.style.removeProperty('color');
            if (row.bar.className !== 'bar stale') {
              row.bar.className = 'bar stale';
            }
            row.bar.style.removeProperty('--fill-color');
          }
          const pct = showVal ? Math.max(0, Math.min(100, remaining)) : 0;
          if (row.bar.value !== pct) {
            row.bar.value = pct;
          }
          row.bar.setAttribute('aria-label', `${qLabel} kalan yüzde`);

          let resetText = '';
          if (disabled) {
            resetText = 'Geçici olarak pasif';
          } else if (typeof q.resets_at === 'number' && Number.isFinite(q.resets_at) && q.resets_at > 0) {
            resetText = formatCountdown(q.resets_at);
          } else if (blocking && blocking !== q) {
            resetText = String(blocking.label || '').toLowerCase().includes('hafta') ? 'Haftalık limit dolu' : 'Üst limiti bekliyor';
          } else if (remaining === 100) {
            resetText = 'Kullanım başlamadı';
          }
          if (row.reset.dataset.value !== resetText) {
            row.reset.dataset.value = resetText;
            const [duration, stamp] = resetText.split(' · ');
            row.reset.replaceChildren(duration);
            if (stamp) {
              row.reset.append(el('span', 'stamp', stamp));
              row.reset.setAttribute('aria-label', `Sıfırlanma: ${duration} sonra, ${stamp}`);
            } else {
              row.reset.removeAttribute('aria-label');
            }
          }
          row.reset.classList.toggle('hidden', !resetText);
        }
        for (let i = quotas.length; i < ref.rows.length; i += 1) {
          ref.rows[i].item.classList.add('hidden');
        }
      } else {
        ref.grid.classList.add('hidden');
      }

      let noteText = '';
      let noteWarn = false;
      if (p.status === 'ok') {
        if (isStale && online) {
          noteText = 'Eski ölçüm · yeniden kontrol ediliyor';
        }
      } else if (p.status === 'rate_limited') {
        const wait = formatCountdown(p.retry_at).replace('Yenilenme doğrulanıyor…', 'Şimdi yeniden kontrol ediliyor…');
        noteText = `Güncelleme bekliyor · ${wait}`;
        noteWarn = true;
      } else if (p.status === 'cached') {
        noteText = '';
      } else {
        noteText = STATUS_TEXT[p.status] || 'Güncelleme bekleniyor.';
        if (online && p.retry_at > now && ['offline', 'error', 'unavailable'].includes(p.status)) {
          noteText += ' ' + formatClock(p.retry_at) + ' itibarıyla tekrar denenecek.';
        }
      }

      if (noteText) {
        updateText(ref.note, noteText);
        const noteClass = noteWarn ? 'card-note warn' : 'card-note';
        if (ref.note.className !== noteClass) {
          ref.note.className = noteClass;
        }
        ref.note.classList.remove('hidden');
      } else {
        ref.note.classList.add('hidden');
      }
    }
  }

  function setConnError(message) {
    const footer = $('footer');
    const node = $('conn-error');
    if (message) {
      node.textContent = message;
      node.classList.remove('hidden');
      footer.classList.remove('hidden');
    } else {
      node.textContent = '';
      node.classList.add('hidden');
      footer.classList.add('hidden');
    }
  }

  function acceptStatus(data) {
    if (!Array.isArray(data?.providers) || typeof data.online !== 'boolean') throw new Error();
    failures = 0;
    nextCheck = Date.now() + 10000;
    offlineSource = data.online ? '' : 'pc';
    saveCachedStatus(data);
    setConnError('');
    render(data);
    revision++;
    showView('app');
    startTimers();
  }

  function forgetSession() {
    stopTimers();
    clearSequence();
    clearCachedStatus();
    clearTimeout(refreshNotice);
    refreshNotice = null;
    lastRefreshPushAt = 0;
    latestData = null;
    offlineSource = '';
    showPairError('');
    showView('pair');
  }

  async function fetchStatus(manual = false) {
    if (inFlight) return;
    const ticket = {};
    inFlight = ticket;
    const start = revision;
    const refreshBtn = $('refresh-btn');
    if (manual) refreshBtn.disabled = true;
    try {
      const { res, body } = await request('/api/status', {
        credentials: 'same-origin', cache: 'no-store',
      });
      if (ticket !== inFlight || start !== revision) return;
      if (res.status === 401 && body.code === 'unpaired') {
        forgetSession();
        return;
      }
      if (!res.ok) throw new Error();
      acceptStatus(body);
    } catch {
      if (ticket !== inFlight || start !== revision) return;
      closeEvents();
      nextCheck = Date.now() + Math.min(30000, 2500 * 2 ** Math.min(4, failures++));
      const cached = latestData || loadCachedStatus();
      if (cached) {
        offlineSource = navigator.onLine ? 'retry' : 'phone';
        render({ ...cached, online: false });
        setConnError('Son ölçüm gösteriliyor. Bağlantı otomatik denenecek.');
        showView('app');
      } else {
        showView('loading');
        views.loading.querySelector('p').textContent = 'Sunucuya ulaşılamadı. Yeniden bağlanıyor…';
      }
      startTimers();
    } finally {
      if (ticket === inFlight) {
        inFlight = null;
        refreshBtn.disabled = false;
      }
    }
  }

  function closeEvents() {
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
  }

  function connectEvents() {
    if (eventSource || typeof EventSource === 'undefined' || !navigator.onLine ||
        document.visibilityState !== 'visible' || views.app.classList.contains('hidden')) return;
    try {
      const es = new EventSource('/api/events', { withCredentials: true });
      eventSource = es;
      lastEvent = Date.now();
      es.onmessage = (event) => {
        if (es !== eventSource) return;
        try {
          acceptStatus(JSON.parse(event.data));
          lastEvent = Date.now();
        } catch {
          closeEvents();
        }
      };
      es.onerror = () => {
        if (es !== eventSource) return;
        closeEvents();
        nextCheck = Date.now() + 2500;
      };
    } catch {
      closeEvents();
    }
  }

  function startTimers() {
    if (!failures) connectEvents();
    if (!pollTimer) {
      pollTimer = setInterval(() => {
        if (document.visibilityState !== 'visible' || !navigator.onLine) return;
        if (eventSource && Date.now() - lastEvent < 22000) return;
        closeEvents();
        if (Date.now() >= nextCheck) fetchStatus();
      }, 1000);
    }
    if (!clockTimer) {
      clockTimer = setInterval(() => {
        if (latestData && document.visibilityState === 'visible' && !views.app.classList.contains('hidden')) {
          render(latestData);
        }
      }, 15000);
    }
  }

  function stopTimers() {
    revision++;
    inFlight = null;
    $('refresh-btn').disabled = false;
    closeEvents();
    clearInterval(pollTimer);
    clearInterval(clockTimer);
    pollTimer = clockTimer = null;
  }

  function showPairError(message) {
    const node = $('pair-error');
    if (message) {
      showPairInfo('');
      node.textContent = message;
      node.classList.remove('hidden');
    } else {
      node.textContent = '';
      node.classList.add('hidden');
    }
  }

  function showPairInfo(message) {
    const node = $('pair-info');
    if (message) {
      node.textContent = message;
      node.classList.remove('hidden');
    } else {
      node.textContent = '';
      node.classList.add('hidden');
    }
  }

  function stopApprovalPoll() {
    if (approvalTimer) {
      clearInterval(approvalTimer);
      approvalTimer = null;
    }
  }

  function startApprovalPoll(requestId) {
    stopApprovalPoll();
    if (!requestId) return;
    let checking = false;
    const timer = approvalTimer = setInterval(async () => {
      if (checking || !navigator.onLine || document.visibilityState !== 'visible') return;
      if (views.pair.classList.contains('hidden')) {
        stopApprovalPoll();
        return;
      }
      try {
        checking = true;
        const { res, body } = await request('/api/pair/poll', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ request_id: requestId }),
        });
        if (timer !== approvalTimer || res.status >= 500) return;
        if (res.ok && body.status === 'approved') {
          stopApprovalPoll();
          showPairInfo('');
          showPairError('');
          showView('loading');
          await fetchStatus(false);
          return;
        }
        if (body.status === 'pending') {
          return;
        }
        stopApprovalPoll();
        showPairInfo('');
        showPairError(body.error || 'İstek tamamlanamadı. Tekrar dene.');
      } catch {
        // Keep polling across transient mobile network hiccups.
      } finally {
        checking = false;
      }
    }, 1500);
  }

  function startCooldown(seconds) {
    const btn = $('request-code-btn');
    if (cooldownTimer) {
      clearInterval(cooldownTimer);
      cooldownTimer = null;
    }
    let left = Math.max(0, Math.ceil(seconds));
    if (left <= 0) {
      btn.disabled = false;
      btn.textContent = 'Bilgisayardan onay iste';
      return;
    }
    btn.disabled = true;
    btn.textContent = `Tekrar iste (${left} sn)`;
    cooldownTimer = setInterval(() => {
      left -= 1;
      if (left <= 0) {
        clearInterval(cooldownTimer);
        cooldownTimer = null;
        btn.disabled = false;
        btn.textContent = 'Bilgisayardan onay iste';
      } else {
        btn.textContent = `Tekrar iste (${left} sn)`;
      }
    }, 1000);
  }

  function setupEvents() {
    const codeInput = $('pair-code');
    const pairForm = $('pair-form');
    const pairSubmit = $('pair-submit');
    const requestBtn = $('request-code-btn');

    codeInput.addEventListener('input', () => {
      const digits = codeInput.value.replace(/\D/g, '').slice(0, 8);
      codeInput.value = digits.length > 4 ? `${digits.slice(0, 4)} ${digits.slice(4)}` : digits;
      showPairError('');
    });

    requestBtn.addEventListener('click', async () => {
      requestBtn.disabled = true;
      requestBtn.textContent = 'Gönderiliyor…';
      showPairError('');
      showPairInfo('');
      try {
        const { res, body } = await request('/api/pair/request', {
          method: 'POST',
          credentials: 'same-origin',
        });
        if (!res.ok) {
          showPairError(body.error || 'Kod istenemedi.');
          if (body.cooldown) {
            startCooldown(body.cooldown);
          } else {
            startCooldown(0);
          }
          return;
        }
        showPairInfo('Clawd’ın balonunda “Onayla”ya dokun veya gördüğün kodu buraya gir.');
        startCooldown(body.cooldown || 15);
        startApprovalPoll(body.request_id);
      } catch {
        showPairError('Bağlantı hatası. Tekrar dene.');
        startCooldown(0);
      }
    });

    pairForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const digits = codeInput.value.replace(/\D/g, '');
      if (digits.length !== 8) {
        showPairError('8 haneli eşleştirme kodunu gir.');
        codeInput.focus();
        return;
      }
      pairSubmit.disabled = true;
      pairSubmit.textContent = 'Kontrol ediliyor…';
      showPairError('');
      try {
        const { res, body } = await request('/api/pair', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ code: digits }),
        });
        if (!res.ok) {
          showPairError(body.error || 'Kod doğrulanamadı.');
          return;
        }
        codeInput.value = '';
        stopApprovalPoll();
        showPairInfo('');
        showView('loading');
        await fetchStatus(false);
      } catch {
        showPairError('Bağlantı hatası. Tekrar dene.');
      } finally {
        pairSubmit.disabled = false;
        pairSubmit.textContent = 'Eşleştir';
      }
    });

    async function triggerManualRefresh() {
      const now = Date.now();
      let notice = '';
      if (latestData?.online && !offlineSource) {
        const wait = Math.ceil((Math.max(lastRefreshPushAt + 30000, (latestData.refresh_at || 0) * 1000) - now) / 1000);
        if (wait > 0) {
          notice = wait < 60 ? `Yenileme · ${wait} sn sonra` : `Yenileme · ${Math.ceil(wait / 60)} dk sonra`;
        } else {
          lastRefreshPushAt = now;
          if (await sendPetAction('refresh')) notice = 'Yenileme istendi';
          else {
            lastRefreshPushAt = 0;
            return;
          }
        }
      }
      await fetchStatus(true);
      if (notice && latestData?.online) {
        clearTimeout(refreshNotice);
        updateText($('freshness'), notice);
        refreshNotice = setTimeout(() => {
          refreshNotice = null;
          if (latestData) render(latestData);
        }, 3000);
      }
    }

    $('refresh-btn').addEventListener('click', () => {
      triggerManualRefresh();
    });

    (function setupPullToRefresh() {
      const scroller = document.querySelector('.scroll-root');
      const shell = document.querySelector('.shell');
      const ptr = $('ptr');
      const ptrIcon = $('ptr-icon');
      if (!scroller || !shell || !ptr || !ptrIcon) return;

      const TRIGGER = 54;
      const MAX_PULL = 92;
      let startX = 0;
      let startY = 0;
      let tracking = false;
      let pulling = false;
      let refreshing = false;
      let dist = 0;

      function applyPull(y, animate) {
        shell.classList.toggle('ptr-anim', animate);
        ptr.classList.toggle('ptr-anim', animate);
        if (y <= 0) {
          shell.style.transform = '';
          ptr.style.transform = 'translate3d(-50%, -44px, 0) scale(0.85)';
          ptr.style.opacity = '0';
          ptr.classList.remove('armed');
          if (!refreshing) ptrIcon.style.transform = '';
          return;
        }
        const progress = Math.min(1, y / TRIGGER);
        const pillY = Math.min(12, -36 + y * 0.9);
        shell.style.transform = `translate3d(0, ${y.toFixed(1)}px, 0)`;
        ptr.style.transform = `translate3d(-50%, ${pillY.toFixed(1)}px, 0) scale(${(0.85 + 0.15 * progress).toFixed(3)})`;
        ptr.style.opacity = String(Math.min(1, progress * 1.15).toFixed(3));
        ptr.classList.toggle('armed', y >= TRIGGER);
        if (!refreshing) {
          ptrIcon.style.transform = `rotate(${Math.round(progress * 270)}deg)`;
        }
      }

      function finishReset() {
        tracking = false;
        pulling = false;
        dist = 0;
        applyPull(0, true);
      }

      scroller.addEventListener('touchstart', (event) => {
        if (refreshing || views.app.classList.contains('hidden')) return;
        if (event.touches.length !== 1 || scroller.scrollTop > 0) return;
        startX = event.touches[0].clientX;
        startY = event.touches[0].clientY;
        tracking = true;
        pulling = false;
        dist = 0;
      }, { passive: true });

      scroller.addEventListener('touchmove', (event) => {
        if (!tracking || refreshing || event.touches.length !== 1) return;
        const dx = event.touches[0].clientX - startX;
        const dy = event.touches[0].clientY - startY;
        if (!pulling) {
          if (dy < 0 || scroller.scrollTop > 0 || Math.abs(dx) > dy) {
            tracking = false;
            return;
          }
          if (dy <= 10) return;
          pulling = true;
        }
        dist = Math.min(MAX_PULL, (dy - 10) * 0.52);
        event.preventDefault();
        applyPull(dist, false);
      }, { passive: false });

      async function onRelease() {
        if (!tracking) return;
        if (!pulling) {
          tracking = false;
          return;
        }
        tracking = false;
        pulling = false;
        if (dist >= TRIGGER && !refreshing) {
          refreshing = true;
          ptr.classList.add('refreshing');
          ptrIcon.style.transform = '';
          applyPull(52, true);
          try {
            await Promise.all([
              triggerManualRefresh(),
              new Promise((resolve) => setTimeout(resolve, 450)),
            ]);
          } finally {
            refreshing = false;
            ptr.classList.remove('refreshing');
            finishReset();
          }
        } else {
          finishReset();
        }
      }

      scroller.addEventListener('touchend', onRelease, { passive: true });
      scroller.addEventListener('touchcancel', finishReset, { passive: true });
    })();

    const petVisual = $('pet-visual');
    petVisual.addEventListener('click', () => {
      if (!latestData) return;
      const now = Date.now();
      if (now - lastTapAt < 320) {
        if (tapTimer) {
          clearTimeout(tapTimer);
          tapTimer = null;
        }
        lastTapAt = 0;
        triggerSleep();
      } else {
        lastTapAt = now;
        tapTimer = setTimeout(() => {
          tapTimer = null;
          lastTapAt = 0;
          triggerWake();
        }, 320);
      }
    });
    petVisual.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        triggerWake();
      }
    });

    $('logout-btn').addEventListener('click', async () => {
      if (!window.confirm('Bu cihazın oturumunu kapatmak istiyor musun?')) {
        return;
      }
      try {
        stopTimers();
        const { res } = await request('/api/logout', {
          method: 'POST',
          credentials: 'same-origin',
        });
        if (!res.ok) throw new Error();
        forgetSession();
      } catch {
        setConnError('Oturum kapatılamadı. Bağlantını kontrol edip tekrar dene.');
        startTimers();
      }
    });

    function resume() {
      if (pollTimer && document.visibilityState === 'visible') fetchStatus();
    }
    window.addEventListener('online', resume);
    window.addEventListener('pageshow', (event) => {
      if (event.persisted) resume();
    });

    window.addEventListener('offline', () => {
      revision++;
      inFlight = null;
      $('refresh-btn').disabled = false;
      closeEvents();
      if (latestData && !views.app.classList.contains('hidden')) {
        offlineSource = 'phone';
        render({ ...latestData, online: false });
      }
    });

    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible') {
        resume();
      } else if (document.visibilityState === 'hidden') {
        closeEvents();
      }
    });
  }

  function registerServiceWorker() {
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/sw.js').catch(() => undefined);
    }
  }

  setupEvents();
  registerServiceWorker();
  // Preload critical transition GIFs so enter/exit/yawn/collapse/wake play immediately.
  for (const name of [
    'sleep-sequence', 'collapse', 'lying-sleep', 'wake',
    'idle-doze-enter', 'idle-doze', 'idle-doze-exit',
    'night-owl-enter', 'night-owl', 'night-owl-exit',
    'offline-enter', 'offline', 'offline-exit',
  ]) {
    const img = new Image();
    img.src = `/assets/${name}.gif`;
  }
  const bootCached = loadCachedStatus();
  if (bootCached) {
    offlineSource = navigator.onLine ? 'retry' : 'phone';
    render({ ...bootCached, online: false });
    showView('app');
  }
  fetchStatus(false);
})();
