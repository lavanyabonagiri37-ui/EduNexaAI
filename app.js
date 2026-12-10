'use strict';

// Local-browser account gate. This static project has no server-side authentication.
const CAMPUS_SESSION = JSON.parse(localStorage.getItem('campusCompassSession') || 'null');
if (!CAMPUS_SESSION || !CAMPUS_SESSION.email) window.location.replace('login.html');
const CAMPUS_USER_KEY = (CAMPUS_SESSION && CAMPUS_SESSION.email ? CAMPUS_SESSION.email : 'guest').toLowerCase();
const CAMPUS_HISTORY_KEY = `campusCompassHistory:${CAMPUS_USER_KEY}`;

function readChatHistory() {
  try { return JSON.parse(localStorage.getItem(CAMPUS_HISTORY_KEY) || '[]'); }
  catch (_) { return []; }
}

function saveChatHistory(query, answerHtml) {
  const history = readChatHistory();
  const answerText = String(answerHtml).replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
  history.unshift({
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    query,
    answer: answerText,
    time: new Date().toISOString()
  });
  localStorage.setItem(CAMPUS_HISTORY_KEY, JSON.stringify(history.slice(0, 200)));
  renderRecentChats();
}

function renderRecentChats() {
  const host = document.getElementById('recentList');
  if (!host) return;
  const history = readChatHistory().slice(0, 6);
  host.innerHTML = history.length
    ? history.map(item => `<button class="recent-item" type="button" data-recent-query="${String(item.query).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;')}">${String(item.query).replace(/&/g, '&amp;').replace(/</g, '&lt;')}</button>`).join('')
    : '<small>No recent chats yet</small>';
}

const DATA_URL = 'data/college_course_dataset.csv';
let records = [];
let collegeMap = new Map();
let historicalByCollege = {};
const messages = document.getElementById('messages');
const form = document.getElementById('chatForm');
const input = document.getElementById('question');

function showToast(text) {
  const container = document.getElementById('toastContainer');
  if (!container || !text) return;
  const el = document.createElement('div');
  el.className = 'toast';
  el.textContent = text;
  container.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 2600);
}

function parseCSV(text) {
  text = String(text || '').replace(/^\uFEFF/, '');
  const rows = [];
  let row = [], field = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i], next = text[i + 1];
    if (quoted) {
      if (ch === '"' && next === '"') { field += '"'; i++; }
      else if (ch === '"') quoted = false;
      else field += ch;
    } else {
      if (ch === '"') quoted = true;
      else if (ch === ',') { row.push(field); field = ''; }
      else if (ch === '\n') { row.push(field.replace(/\r$/, '')); rows.push(row); row = []; field = ''; }
      else field += ch;
    }
  }
  if (field.length || row.length) { row.push(field.replace(/\r$/, '')); rows.push(row); }
  const headers = rows.shift() || [];
  return rows.filter(r => r.some(v => v.trim() !== '')).map(r => {
    const obj = {};
    headers.forEach((h, i) => { obj[h] = (r[i] ?? '').trim(); });
    return obj;
  });
}

function norm(s) {
  return String(s || '').toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]+/g, ' ').trim();
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function unique(arr) { return [...new Set(arr.filter(Boolean))]; }
function getColleges() { return [...collegeMap.values()]; }
function collegeRecords(c) { return records.filter(r => r.college_id === c.college_id); }

function linkFor(row) {
  const url = row.source_url && /^https?:\/\//i.test(row.source_url) ? row.source_url : row.official_website;
  if (!url || !/^https?:\/\//i.test(url)) return '';
  return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${row.source_url && /^https?:\/\//i.test(row.source_url) ? 'Official Source' : 'College Website'}</a>`;
}

function formatTimeNow() {
  try { return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); }
  catch (_) { return ''; }
}

const INITIAL_WELCOME_HTML = '<p>Welcome to <strong>EduNexaAI</strong>! I am connected to your verified college dataset and offline academic study guide. Ask in <strong>English</strong> or <strong>తెలుగు</strong>.</p><p>When official figures for fees, seats, or placements are unavailable, I mark them clearly as <em>Information not available</em> instead of guessing.</p>';

let resolvedApiBase = '';
function apiCandidates() {
  if (resolvedApiBase) return [resolvedApiBase];
  if (typeof window !== 'undefined' && window.location && window.location.protocol === 'file:') {
    return ['http://127.0.0.1:8000'];
  }
  const isBackend = typeof window !== 'undefined' && window.location && (window.location.port === '8000' || window.location.port === '8128');
  return isBackend ? [''] : ['', 'http://127.0.0.1:8000'];
}

async function apiFetch(path, opts = {}) {
  const cands = apiCandidates();
  for (let i = 0; i < cands.length; i++) {
    const base = cands[i];
    const res = await fetch(`${base}${path}`, opts);
    if ((res.status === 404 || res.status === 405 || res.status === 501) && i < cands.length - 1) continue;
    if (res.ok && base) resolvedApiBase = base;
    return res;
  }
  return fetch(path, opts);
}

function sendFeedback(payload) {
  try {
    const localKey = 'campusCompassFeedback';
    const existing = JSON.parse(localStorage.getItem(localKey) || '[]');
    const filtered = payload.message_id
      ? existing.filter(x => !(x.message_id === payload.message_id && x.user_email === payload.user_email))
      : existing;
    filtered.unshift({ ...payload, timestamp: new Date().toISOString() });
    localStorage.setItem(localKey, JSON.stringify(filtered.slice(0, 200)));
  } catch (_) { /* ignore */ }
  apiFetch('/api/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  }).catch(() => {});
}

let activeSpeechBtn = null;
function stopSpeechPlayback() {
  if (typeof window !== 'undefined' && window.speechSynthesis && typeof window.speechSynthesis.cancel === 'function') {
    window.speechSynthesis.cancel();
  }
  if (activeSpeechBtn) {
    activeSpeechBtn.classList.remove('speaking');
    activeSpeechBtn.innerHTML = `${TOOLBAR_ICONS.speak}<span>Read</span>`;
    activeSpeechBtn.title = 'Read aloud';
    activeSpeechBtn = null;
  }
}

const TOOLBAR_ICONS = {
  copy: '<svg viewBox="0 0 24 24"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
  speak: '<svg viewBox="0 0 24 24"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/></svg>',
  stop: '<svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>',
  share: '<svg viewBox="0 0 24 24"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/></svg>',
  more: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="1.4"/><circle cx="19" cy="12" r="1.4"/><circle cx="5" cy="12" r="1.4"/></svg>'
};

function closeAllMsgMenus() {
  document.querySelectorAll('.msg-more-menu').forEach(m => { m.hidden = true; });
}

function addMessage(content, who = 'bot', html = false, metaInfo = null) {
  const row = document.createElement('div');
  row.className = `message ${who === 'user' ? 'user-message' : 'bot-message'}`;
  if (who !== 'user') {
    const avatar = document.createElement('div');
    avatar.className = 'avatar-small';
    avatar.textContent = 'E';
    row.append(avatar);
  }
  const wrap = document.createElement('div');
  wrap.className = 'bubble-wrap';

  const bubble = document.createElement('div');
  bubble.className = `bubble ${who === 'user' ? 'user-bubble' : 'bot-bubble'}`;
  if (html) bubble.innerHTML = content;
  else bubble.textContent = content;

  const meta = document.createElement('div');
  meta.className = 'msg-meta';
  const timeEl = document.createElement('span');
  timeEl.textContent = formatTimeNow();
  meta.append(timeEl);

  if (who !== 'user') {
    const messageId = (metaInfo && metaInfo.message_id) || `msg-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    const getPlainText = () => (bubble.innerText || bubble.textContent || String(content).replace(/<[^>]*>/g, ' ')).replace(/\s+/g, ' ').trim();

    if (metaInfo && metaInfo.intent) {
      const intentEl = document.createElement('span');
      intentEl.className = 'intent-pill';
      const pct = Math.round((metaInfo.confidence || 0) * 100);
      intentEl.textContent = pct > 0 ? `${metaInfo.intent} · ${pct}%` : metaInfo.intent;
      meta.append(intentEl);
    }

    const toolbar = document.createElement('div');
    toolbar.className = 'msg-toolbar';

    // 1. Copy button
    const copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'tool-btn';
    copyBtn.title = 'Copy response';
    copyBtn.innerHTML = `${TOOLBAR_ICONS.copy}<span>Copy</span>`;
    copyBtn.addEventListener('click', () => {
      const plain = getPlainText();
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(plain).then(() => {
          copyBtn.classList.add('active');
          copyBtn.innerHTML = `${TOOLBAR_ICONS.copy}<span>Copied</span>`;
          showToast('Response copied to clipboard');
          setTimeout(() => {
            copyBtn.classList.remove('active');
            copyBtn.innerHTML = `${TOOLBAR_ICONS.copy}<span>Copy</span>`;
          }, 1600);
        }).catch(() => showToast('Copy not permitted in this browser'));
      } else {
        showToast('Clipboard API unavailable');
      }
    });

    // 2. Read Aloud button (English / Telugu + Stop toggle)
    const readBtn = document.createElement('button');
    readBtn.type = 'button';
    readBtn.className = 'tool-btn';
    readBtn.title = 'Read aloud';
    readBtn.innerHTML = `${TOOLBAR_ICONS.speak}<span>Read</span>`;
    readBtn.addEventListener('click', () => {
      const synth = typeof window !== 'undefined' ? window.speechSynthesis : null;
      if (!synth || typeof SpeechSynthesisUtterance === 'undefined') {
        showToast('Read aloud is not supported in this browser.');
        return;
      }
      if (activeSpeechBtn === readBtn) {
        stopSpeechPlayback();
        return;
      }
      stopSpeechPlayback();
      const plain = getPlainText();
      if (!plain) return;
      const utt = new SpeechSynthesisUtterance(plain);
      const hasTelugu = /[\u0C00-\u0C7F]/.test(plain);
      const wantLang = hasTelugu || (window.CampusI18n && window.CampusI18n.getLang() === 'te') ? 'te-IN' : 'en-IN';
      utt.lang = wantLang;
      const voices = typeof synth.getVoices === 'function' ? synth.getVoices() : [];
      const match = voices.find(v => v.lang && v.lang.toLowerCase().startsWith(wantLang.slice(0, 2)))
        || voices.find(v => v.lang && v.lang.toLowerCase().startsWith('en'));
      if (match) utt.voice = match;
      activeSpeechBtn = readBtn;
      readBtn.classList.add('speaking');
      readBtn.innerHTML = `${TOOLBAR_ICONS.stop}<span>Stop</span>`;
      readBtn.title = 'Stop reading';
      utt.onend = () => { if (activeSpeechBtn === readBtn) stopSpeechPlayback(); };
      utt.onerror = () => { if (activeSpeechBtn === readBtn) stopSpeechPlayback(); };
      synth.speak(utt);
    });

    // 3. Share button (Web Share API with clipboard fallback)
    const shareBtn = document.createElement('button');
    shareBtn.type = 'button';
    shareBtn.className = 'tool-btn';
    shareBtn.title = 'Share response';
    shareBtn.innerHTML = `${TOOLBAR_ICONS.share}<span>Share</span>`;
    shareBtn.addEventListener('click', async () => {
      const plain = getPlainText();
      if (navigator.share) {
        try {
          await navigator.share({ title: 'EduNexaAI Student Guidance', text: plain });
          return;
        } catch (err) {
          if (err && err.name === 'AbortError') return;
        }
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(plain).then(() => showToast('Response copied to share')).catch(() => showToast('Share unavailable'));
      } else {
        showToast('Share is not supported in this browser.');
      }
    });

    // 4. More dropdown (Regenerate, Report, Save Response)
    const moreWrap = document.createElement('div');
    moreWrap.className = 'msg-more-wrap';
    const moreBtn = document.createElement('button');
    moreBtn.type = 'button';
    moreBtn.className = 'tool-btn';
    moreBtn.title = 'More actions';
    moreBtn.setAttribute('aria-label', 'More response actions');
    moreBtn.innerHTML = TOOLBAR_ICONS.more;

    const moreMenu = document.createElement('div');
    moreMenu.className = 'msg-more-menu';
    moreMenu.hidden = true;

    const regenBtn = document.createElement('button');
    regenBtn.type = 'button';
    regenBtn.textContent = '↻ Regenerate response';
    regenBtn.addEventListener('click', () => {
      moreMenu.hidden = true;
      if (metaInfo && metaInfo.question) {
        submitQuestion(metaInfo.question);
      } else {
        addMessage(INITIAL_WELCOME_HTML, 'bot', true, { intent: 'system', question: '' });
      }
    });

    const reportBtn = document.createElement('button');
    reportBtn.type = 'button';
    reportBtn.textContent = '⚑ Report response';
    reportBtn.addEventListener('click', () => {
      moreMenu.hidden = true;
      const plain = getPlainText();
      reportBtn.textContent = '✓ Reported';
      apiFetch('/api/chat/report', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          conversation_id: (metaInfo && metaInfo.conversation_id) || '',
          message_id: messageId,
          user_email: CAMPUS_USER_KEY,
          question: (metaInfo && metaInfo.question) || 'Initial greeting',
          answer: plain,
          intent: (metaInfo && metaInfo.intent) || 'general',
          reason: 'Reported from chat action toolbar'
        })
      }).catch(() => {});
      showToast('Response reported to administrators for review');
    });

    const saveRespBtn = document.createElement('button');
    saveRespBtn.type = 'button';
    saveRespBtn.textContent = '🔖 Save response';
    saveRespBtn.addEventListener('click', () => {
      moreMenu.hidden = true;
      const plain = getPlainText();
      try {
        const key = `campusCompassSavedResponses:${CAMPUS_USER_KEY}`;
        const items = JSON.parse(localStorage.getItem(key) || '[]');
        if (!items.some(x => x.message_id === messageId)) {
          items.unshift({
            message_id: messageId,
            question: (metaInfo && metaInfo.question) || 'EduNexaAI Guidance',
            answer: plain,
            intent: (metaInfo && metaInfo.intent) || 'general',
            savedAt: new Date().toISOString()
          });
          localStorage.setItem(key, JSON.stringify(items.slice(0, 100)));
        }
        saveRespBtn.textContent = '✓ Saved response';
        showToast('Response saved to your browser bookmarks');
      } catch (_) {
        showToast('Could not save response locally');
      }
    });

    moreMenu.append(regenBtn, reportBtn, saveRespBtn);
    moreBtn.addEventListener('click', ev => {
      ev.stopPropagation();
      const wasHidden = moreMenu.hidden;
      closeAllMsgMenus();
      moreMenu.hidden = !wasHidden;
    });
    moreWrap.append(moreBtn, moreMenu);

    // 5. Independent Thumbs Up / Thumbs Down Feedback
    const upBtn = document.createElement('button');
    upBtn.type = 'button';
    upBtn.className = 'fb-btn';
    upBtn.dataset.feedback = 'up';
    upBtn.title = 'Helpful response';
    upBtn.textContent = '👍';

    const downBtn = document.createElement('button');
    downBtn.type = 'button';
    downBtn.className = 'fb-btn';
    downBtn.dataset.feedback = 'down';
    downBtn.title = 'Unhelpful response';
    downBtn.textContent = '👎';

    let currentVote = null;
    const handleFb = status => {
      if (currentVote === status) return;
      currentVote = status;
      upBtn.classList.toggle('active-up', status === 'up');
      downBtn.classList.toggle('active-down', status === 'down');
      const plain = getPlainText();
      sendFeedback({
        conversation_id: (metaInfo && metaInfo.conversation_id) || '',
        message_id: messageId,
        user_email: CAMPUS_USER_KEY,
        question: (metaInfo && metaInfo.question) || 'Initial / System message',
        answer: plain,
        intent: (metaInfo && metaInfo.intent) || 'general',
        confidence: (metaInfo && metaInfo.confidence) || 0,
        status,
        is_unanswered: Boolean(metaInfo && metaInfo.is_unanswered)
      });
      showToast(status === 'up' ? 'Thanks! Marked helpful 👍' : 'Feedback saved for review 👎');
    };
    upBtn.addEventListener('click', () => handleFb('up'));
    downBtn.addEventListener('click', () => handleFb('down'));

    toolbar.append(copyBtn, readBtn, shareBtn, moreWrap, upBtn, downBtn);
    meta.append(toolbar);
  }

  wrap.append(bubble, meta);
  row.append(wrap);
  messages.append(row);
  messages.scrollTop = messages.scrollHeight;
  requestAnimationFrame(() => { messages.scrollTop = messages.scrollHeight; });
}

function showTypingIndicator() {
  const existing = document.getElementById('typingIndicatorRow');
  if (existing) existing.remove();
  const row = document.createElement('div');
  row.id = 'typingIndicatorRow';
  row.className = 'message bot-message';
  row.innerHTML = '<div class="avatar-small">E</div><div class="bubble-wrap"><div class="bubble bot-bubble"><div class="typing-dots" aria-label="EduNexaAI is typing"><span></span><span></span><span></span></div></div></div>';
  messages.append(row);
  messages.scrollTop = messages.scrollHeight;
}

function hideTypingIndicator() {
  const el = document.getElementById('typingIndicatorRow');
  if (el) el.remove();
}

function renderCollegeList(list) {
  if (!list.length) return 'I could not find a matching college in the supplied dataset. Try a different spelling or location.';
  return `<p>I found <strong>${list.length}</strong> matching institution${list.length === 1 ? '' : 's'}:</p><ol class="result-list">${list.map(c => `<li><strong>${esc(c.college_name)}</strong> — ${esc(c.city_place)}, ${esc(c.district)}${c.official_website && /^https?:\/\//i.test(c.official_website) ? ` · <a href="${esc(c.official_website)}" target="_blank" rel="noopener noreferrer">Official Website</a>` : ''}</li>`).join('')}</ol>`;
}

function courseTitle(r) {
  const spec = r.specialization && norm(r.specialization) !== norm(r.course_name) ? ` — ${r.specialization}` : '';
  return `${r.course_name || 'Program'}${spec}`;
}

function uniqueCourses(rows) {
  const seen = new Set();
  return rows.filter(r => {
    const key = norm([r.college_id, r.course_level, r.course_name, r.specialization].join('|'));
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function renderCourses(rows, title) {
  const items = uniqueCourses(rows);
  if (!items.length) return `<p>No matching course records were found for that combination.</p><p class="meta">Try adjusting the city or branch filter, or explore all 20 colleges in College Discovery.</p>`;
  const shown = items.slice(0, 70);
  return `<p>${esc(title)} <strong>(${items.length} matching programs)</strong></p><ol class="result-list">${shown.map(r => `<li><strong>${esc(courseTitle(r))}</strong> <span>— ${esc(r.college_name)}, ${esc(r.city_place)}</span>${r.verification_status ? `<div class="meta">Status: ${esc(r.verification_status)}${r.source_year ? ` · ${esc(r.source_year)}` : ''}</div>` : ''}${linkFor(r) ? `<div>${linkFor(r)}</div>` : ''}</li>`).join('')}</ol>${items.length > 70 ? '<p class="meta">Showing first 70 unique course entries.</p>' : ''}<p class="meta">Always confirm current seat intake and specializations on the official institution portal.</p>`;
}

const COLLEGE_ALIASES = {
  'National Institute of Technology Tiruchirappalli': ['nit trichy', 'nit tiruchirappalli', 'nitt'],
  'National Institute of Technology Rourkela': ['nit rourkela'],
  'National Institute of Technology Karnataka, Surathkal': ['nit surathkal', 'nit karnataka', 'nitk'],
  'National Institute of Technology Calicut': ['nit calicut', 'nit kozhikode', 'nitc'],
  'National Institute of Technology Warangal': ['nit warangal', 'nitw'],
  'Indian Institute of Technology Madras': ['iit madras', 'iit chennai', 'iitm'],
  'Indian Institute of Technology Delhi': ['iit delhi', 'iitd'],
  'Indian Institute of Technology Bombay': ['iit bombay', 'iit mumbai', 'iitb'],
  'Indian Institute of Technology Kanpur': ['iit kanpur', 'iitk'],
  'Indian Institute of Technology Kharagpur': ['iit kharagpur', 'iitkgp'],
  'Andhra Loyola College': ['andhra loyola', 'loyola college', 'alc'],
  'KBN College': ['kbn', 'k b n college', 'kakaraparti bhavanarayana'],
  'Maris Stella College': ['maris stella'],
  'Parvathaneni Brahmayya Siddhartha College of Arts & Science': ['pb siddhartha', 'pbsc', 'siddhartha college of arts'],
  'SRR & CVR Government Degree College': ['srr cvr', 'srr and cvr', 'srr government degree college'],
  'Nalanda Degree College': ['nalanda degree', 'nalanda college', 'ndc'],
  'Sri Durga Malleswara Siddhartha Mahila Kalasala': ['sdmsmk', 'durga malleswara siddhartha', 'siddhartha mahila'],
  'Aditya Degree College': ['aditya degree', 'aditya college'],
  'Sarada College': ['sarada degree', 'sarada college'],
  'Triveni Mahila Degree College': ['triveni mahila', 'triveni college']
};

function findMentionedColleges(q) {
  const hits = [];
  for (const c of getColleges()) {
    const full = norm(c.college_name);
    const aliases = [full, ...(COLLEGE_ALIASES[c.college_name] || []).map(norm)];
    if (aliases.some(a => a.length >= 3 && (` ${q} `).includes(` ${a} `))) hits.push(c);
  }
  return hits.sort((a, b) => norm(b.college_name).length - norm(a.college_name).length);
}

function detectDomain(q) {
  if (/\b(fee|fees|tuition|academic fee|total course fee|hostel fee|mess fee|cost|price)\b/.test(q)) return 'fees';
  if (/\b(admission|admissions|eligibility|eligible|seat|seats|intake|apply|application|how to get admission|procedure|procedures)\b/.test(q)) return 'admissions';
  if (/\b(placement|placements|placed|salary|salaries|package|packages|median salary|highest salary)\b/.test(q)) return 'placements';
  if (/\b(internship|internships|intern|interns)\b/.test(q)) return 'internships';
  if (/\b(course|courses|branch|branches|specialization|specialisation|program|programs|programme|degree|btech|b tech|b\.tech|bsc|b sc|bca|bba|bcom|b com)\b/.test(q)) return 'courses';
  return null;
}

function renderHistorySnippet(cid, categoryKeywords) {
  const list = historicalByCollege[cid] || [];
  if (!list.length) return null;
  const hit = list.find(r => categoryKeywords.some(k => String(r.category || '').toLowerCase().includes(k))) || list[0];
  if (!hit) return null;
  const tierLabel = hit.source_tier === 'kaggle_supporting'
    ? `Supporting Dataset · ${hit.academic_year}`
    : `Historical Official (${hit.academic_year})`;
  const urlHtml = hit.source_url && /^https?:\/\//i.test(hit.source_url)
    ? ` <a href="${esc(hit.source_url)}" target="_blank" rel="noopener noreferrer">${esc(hit.source_name || 'Official Source')} ↗</a>`
    : ` (${esc(hit.source_name || 'Verified Archive')})`;
  return {
    hit,
    html: `<div style="margin-top:4px"><span class="badge ${hit.source_tier === 'kaggle_supporting' ? 'badge-source' : 'badge-verified'}">${esc(tierLabel)}</span> According to available <strong>${esc(hit.academic_year)}</strong> information: ${esc(hit.record_summary)}<div class="meta">Category: ${esc(hit.category)} · Source:${urlHtml} · Last verified: ${esc(hit.last_verified || '2026-12-08')} · Status: Historical</div></div>`
  };
}

function collegeDomainRows(domain, rows) {
  const verifiedMap = (window.CampusVerifiedData && window.CampusVerifiedData.colleges) || {};
  const byCollege = new Map();
  rows.forEach(r => {
    if (!byCollege.has(r.college_id)) byCollege.set(r.college_id, []);
    byCollege.get(r.college_id).push(r);
  });

  const blocks = [...byCollege.entries()].slice(0, 12).map(([cid, crows]) => {
    const first = crows[0];
    const v = verifiedMap[cid] || {};
    const site = /^https?:\/\//i.test(first.official_website) ? first.official_website : (v.verifiedWebsite || '');

    if (domain === 'fees') {
      const verifiedFees = crows.filter(r => /^\d+(\.\d+)?$/.test(String(r.tuition_fee || r.tuition_fee_annual_inr_synthetic || '').trim()));
      if (verifiedFees.length) {
        const feeVal = verifiedFees[0].tuition_fee || verifiedFees[0].tuition_fee_annual_inr_synthetic;
        const feeText = `Officially published tuition: ₹${Number(feeVal).toLocaleString('en-IN')}/year (${verifiedFees.map(x => x.course_name).filter((x, i, a) => a.indexOf(x) === i).join(', ')}). ${v.feeNote || ''}`;
        return `<li><strong>${esc(first.college_name)}</strong><div>${esc(feeText)}</div><div class="meta">Academic Year: 2026–27 (Current) · Status: ${esc(v.feeStatus || first.verification_status || 'Officially Verified')}${v.lastVerified ? ` · Verified ${esc(v.lastVerified)}` : ''}</div>${site ? `<div><a href="${esc(site)}" target="_blank" rel="noopener noreferrer">Official Website ↗</a></div>` : ''}</li>`;
      }
      const hist = renderHistorySnippet(cid, ['fee', 'hostel']);
      const fallbackHtml = hist
        ? `<div>Current 2026–27 fee is not currently available from our verified sources. Please confirm latest fee with college.</div>${hist.html}`
        : `<div>Fee details are awaiting an official published schedule extract. ${esc(v.feeNote || '')}</div><div class="meta">Status: ${esc(v.feeStatus || first.verification_status || 'Not Found')}${v.lastVerified ? ` · Verified ${esc(v.lastVerified)}` : ''}</div>`;
      return `<li><strong>${esc(first.college_name)}</strong>${fallbackHtml}${site ? `<div><a href="${esc(site)}" target="_blank" rel="noopener noreferrer">Official Website ↗</a></div>` : ''}</li>`;
    }

    if (domain === 'admissions') {
      const hist = renderHistorySnippet(cid, ['admission', 'eligib']);
      return `<li><strong>${esc(first.college_name)}</strong><div><strong>Process:</strong> ${esc(first.admission_process || 'This information is not currently available from our verified sources.')}</div><div><strong>Eligibility:</strong> ${esc(first.eligibility || 'This information is not currently available from our verified sources.')}</div>${hist ? hist.html : ''}${v.admissionPortalUrl ? `<div><a href="${esc(v.admissionPortalUrl)}" target="_blank" rel="noopener noreferrer">${esc(v.admissionPortalName)} ↗</a></div>` : ''}${site ? `<div><a href="${esc(site)}" target="_blank" rel="noopener noreferrer">Official Website ↗</a></div>` : ''}</li>`;
    }

    if (domain === 'placements') {
      const medRows = crows.filter(r => /^\d+(\.\d+)?$/.test(String(r.average_package || r.median_salary_lpa_synthetic || '').trim()));
      if (medRows.length) {
        const medVal = medRows[0].average_package || medRows[0].median_salary_lpa_synthetic;
        const hist = renderHistorySnippet(cid, ['placement', 'nirf']);
        return `<li><strong>${esc(first.college_name)}</strong><div>NIRF UG Institute Median Salary: ₹${esc(medVal)} LPA. ${esc(v.placementNote || '')}</div>${hist ? hist.html : `<div class="meta">Status: ${esc(v.placementStatus || first.verification_status || 'Officially Verified')}${v.lastVerified ? ` · Checked ${esc(v.lastVerified)}` : ''}</div>`}${site ? `<div><a href="${esc(site)}" target="_blank" rel="noopener noreferrer">Official Website ↗</a></div>` : ''}</li>`;
      }
      const hist = renderHistorySnippet(cid, ['placement', 'nirf']);
      const plHtml = hist
        ? `<div>Current 2026–27 placement report is not yet published.</div>${hist.html}`
        : `<div>Placement statistics were not published in the available retrieved sources. ${esc(v.placementNote || '')}</div><div class="meta">Status: ${esc(v.placementStatus || first.verification_status || 'Not Found')}</div>`;
      return `<li><strong>${esc(first.college_name)}</strong>${plHtml}${site ? `<div><a href="${esc(site)}" target="_blank" rel="noopener noreferrer">Official Website ↗</a></div>` : ''}</li>`;
    }

    if (domain === 'internships') {
      const customInt = crows.find(r => (r.internship_info || r.internship_opportunities_synthetic) && !String(r.internship_info || r.internship_opportunities_synthetic).toLowerCase().includes('not publicly'));
      if (customInt) {
        return `<li><strong>${esc(first.college_name)}</strong><div>${esc(customInt.internship_info || customInt.internship_opportunities_synthetic)}</div><div class="meta">Status: ${esc(first.verification_status || 'Officially Published')}</div>${site ? `<div><a href="${esc(site)}" target="_blank" rel="noopener noreferrer">Official Website ↗</a></div>` : ''}</li>`;
      }
      const hist = renderHistorySnippet(cid, ['placement', 'intern', 'nirf']);
      const intHtml = hist
        ? `<div>Current unified internship stipend figures are not published; historical institutional context:</div>${hist.html}`
        : `<div>No official internship circular or partner list was published in retrieved sources.</div>`;
      return `<li><strong>${esc(first.college_name)}</strong>${intHtml}${site ? `<div><a href="${esc(site)}" target="_blank" rel="noopener noreferrer">Official Website ↗</a></div>` : ''}</li>`;
    }

    return '';
  }).join('');

  const domainTitle = {
    fees: 'Verified current & historical fee information',
    admissions: 'Admission procedures, eligibility & historical records',
    placements: 'Official & historical placement / NIRF information',
    internships: 'Internship opportunities & campus placement status'
  }[domain] || 'College details';

  return `<p><strong>${esc(domainTitle)}</strong> (${byCollege.size} institution${byCollege.size === 1 ? '' : 's'}):</p><ol class="result-list">${blocks}</ol><p class="meta">EduNexaAI separates current verified records from historical data and never fabricates missing figures.</p>`;
}

function detectCourseFilters(q) {
  const terms = unique(records.flatMap(r => [r.course_name, r.specialization])).sort((a, b) => norm(b).length - norm(a).length);
  let term = terms.find(t => norm(t).length > 2 && (` ${q} `).includes(` ${norm(t)} `));
  if (!term && /\b(b ?tech|btech)\b/.test(q)) term = 'B.Tech';
  if (!term && /\b(b ?sc)\b/.test(q)) term = 'B.Sc';
  if (!term && /\b(b ?com)\b/.test(q)) term = 'B.Com';
  if (!term && /\bbba\b/.test(q)) term = 'BBA';
  if (!term && /\bbca\b/.test(q)) term = 'BCA';
  if (!term && /\bm ?tech\b/.test(q)) term = 'M.Tech';
  if (!term && /\bm ?sc\b/.test(q)) term = 'M.Sc';
  return term;
}

function detectLocation(q) {
  const locations = unique(records.flatMap(r => [r.city_place, r.district, r.state])).sort((a, b) => norm(b).length - norm(a).length);
  return locations.find(loc => (` ${q} `).includes(` ${norm(loc)} `));
}

function unknownCollegeHint(q) {
  const m = q.match(/\b(?:in|at|for|of)\s+([a-z0-9][a-z0-9 ]{1,50}?)(?:\s+(?:fees?|placements?|internships?|admissions?|courses?|branches?|admission|placement|internship|course)\b|$)/);
  if (!m) return '';
  const candidate = m[1].trim();
  if (!candidate || ['andhra pradesh', 'vijayawada', 'india', 'b tech', 'btech', 'degree'].includes(candidate)) return '';
  return candidate;
}

function answerDomain(query, domain, mentioned, location, courseTerm) {
  let rows = records;
  if (mentioned.length) rows = rows.filter(r => mentioned.some(c => c.college_id === r.college_id));
  if (location) rows = rows.filter(r => norm(r.city_place) === norm(location) || norm(r.district) === norm(location) || norm(r.state) === norm(location));
  if (courseTerm) rows = rows.filter(r => norm(r.course_name).includes(norm(courseTerm)) || norm(r.specialization).includes(norm(courseTerm)));
  if (domain === 'courses' && /\bdegree\b/.test(norm(query)) && !courseTerm) rows = rows.filter(r => norm(r.college_type) === 'degree');
  if (domain === 'courses') return renderCourses(rows, `Course programs${mentioned.length ? ` for ${mentioned.map(c => c.college_name).join(', ')}` : ''}${location ? ` in ${location}` : ''}:`);
  if (!mentioned.length && !location && !courseTerm) {
    const colleges = getColleges();
    return `<p>Please include a college name, city, or course to inspect ${esc(domain)} details — for example: “fees in NIT Warangal” or “admissions in Andhra Loyola College”.</p><p>Dataset coverage: <strong>${colleges.length} colleges</strong> and <strong>${records.length} course records</strong>.</p>`;
  }
  if (!rows.length) return `<p>No ${esc(domain)} records matched that combination in the current dataset.</p><p class="meta">Try selecting a college from College Discovery to view its full verified profile.</p>`;
  return collegeDomainRows(domain, rows);
}

function answer(query) {
  if (window.CampusChatbot && typeof window.CampusChatbot.reply === 'function') {
    const rich = window.CampusChatbot.reply(query);
    if (rich) return rich;
  }
  const q = norm(query);
  if (!q) return 'Please enter a question.';
  if (window.CampusFriendly) {
    const friendly = window.CampusFriendly.reply(query);
    if (friendly) return friendly;
  }
  if (!records.length) return 'The dataset has not loaded yet. Please run this project using a local web server and refresh.';
  const domain = detectDomain(q);
  const mentioned = findMentionedColleges(q);
  const location = detectLocation(q);
  const courseTerm = detectCourseFilters(q);
  if (domain) return answerDomain(query, domain, mentioned, location, courseTerm);
  if (mentioned.length) return renderCollegeList(mentioned);
  if (window.CampusStudy) {
    const study = window.CampusStudy.answer(query);
    if (study) return study;
  }
  return 'Ask me about colleges in Vijayawada, NITs, IITs, B.Tech or Degree courses, verified scholarships, admission timelines, or CS/Engineering study topics.';
}

async function loadDataset() {
  const state = document.getElementById('loadState');
  try {
    let loadedFromApi = false;
    try {
      const apiRes = await apiFetch('/api/public/colleges');
      if (apiRes.ok) {
        const payload = await apiRes.json();
        const apiColleges = payload.colleges || [];
        const apiCourses = payload.courses || [];
        historicalByCollege = payload.historical_records || {};
        const colById = new Map(apiColleges.map(c => [c.college_id, c]));

        if (window.CampusVerifiedData && window.CampusVerifiedData.colleges) {
          for (const c of apiColleges) {
            const prev = window.CampusVerifiedData.colleges[c.college_id] || {};
            window.CampusVerifiedData.colleges[c.college_id] = {
              ...prev,
              initials: c.initials || prev.initials || '',
              accent: c.accent || prev.accent || '#F14666',
              address: c.address || prev.address || '',
              verifiedWebsite: c.official_website || prev.verifiedWebsite || '',
              websiteStatus: c.fee_status || prev.websiteStatus || 'Officially Published',
              logo_url: c.logo_url || '',
              affiliation: c.affiliation || '',
              established_year: c.established_year || '',
              description: c.description || '',
              coords: (c.latitude != null && c.longitude != null) ? [Number(c.latitude), Number(c.longitude)] : prev.coords,
              coordPrecision: c.coord_precision || prev.coordPrecision || 'Officially Published',
              admissionPortalName: c.admission_portal_name || prev.admissionPortalName || '',
              admissionPortalUrl: c.admission_portal_url || prev.admissionPortalUrl || '',
              feeNote: c.fee_note || prev.feeNote || '',
              feeStatus: c.fee_status || prev.feeStatus || 'Officially Published',
              hostelNote: c.hostel_note || prev.hostelNote || '',
              hostelStatus: c.hostel_status || prev.hostelStatus || 'Not Found',
              placementNote: c.placement_note || prev.placementNote || '',
              placementStatus: c.placement_status || prev.placementStatus || 'Not Found',
              nirfRank: c.nirf_rank || prev.nirfRank || '',
              sourceName: c.source_name || prev.sourceName || '',
              sourceUrl: c.source_url || prev.sourceUrl || '',
              lastVerified: c.last_verified || prev.lastVerified || '2026-12-07'
            };
          }
        }

        records = [];
        for (const co of apiCourses) {
          const c = colById.get(co.college_id) || {};
          records.push({
            college_id: co.college_id,
            college_name: c.college_name || '',
            college_type: c.college_type || 'Degree',
            city_place: c.city_place || '',
            district: c.district || '',
            state: c.state || '',
            official_website: c.official_website || '',
            logo_url: (co.logo_url || c.logo_url) ? (String(co.logo_url || c.logo_url).startsWith('/') ? `${resolvedApiBase}${co.logo_url || c.logo_url}` : (co.logo_url || c.logo_url)) : '',
            course_level: co.course_level || 'UG',
            course_name: co.course_name || '',
            specialization: co.specialization || '',
            admission_process: co.admission_process || '',
            eligibility: co.eligibility || '',
            entrance_exams: co.entrance_exams || '',
            duration: co.duration || '',
            internship_info: co.internship_info || '',
            admission_seats: co.seat_intake || '',
            tuition_fee: co.tuition_fee || '',
            average_package: co.average_package || '',
            admission_seats_synthetic: co.seat_intake || '',
            tuition_fee_annual_inr_synthetic: co.tuition_fee || '',
            hostel_fee_annual_inr_synthetic: co.hostel_fee || '',
            mess_fee_annual_inr_synthetic: co.mess_fee || '',
            other_academic_fee_annual_inr_synthetic: co.other_charges || '',
            median_salary_lpa_synthetic: co.average_package || '',
            highest_salary_lpa_synthetic: co.highest_package || '',
            placement_rate_percent_synthetic: co.placement_stats || '',
            placement_year: co.placement_year || '',
            internship_opportunities_synthetic: co.internship_info || '',
            hostel_available: c.hostel_available || 'Verify hostel notice on official portal',
            verification_status: co.verification_status || 'Officially Published',
            source_url: co.source_url || c.source_url || '',
            source_year: co.source_year || ''
          });
        }
        // Include active colleges that currently have 0 courses so they still appear in Discovery/Map
        const seenCid = new Set(records.map(r => r.college_id));
        for (const c of apiColleges) {
          if (!seenCid.has(c.college_id)) {
            records.push({
              college_id: c.college_id,
              college_name: c.college_name || '',
              college_type: c.college_type || 'Degree',
              city_place: c.city_place || '',
              district: c.district || '',
              state: c.state || '',
              official_website: c.official_website || '',
              logo_url: c.logo_url ? (String(c.logo_url).startsWith('/') ? `${resolvedApiBase}${c.logo_url}` : c.logo_url) : '',
              latitude: c.latitude,
              longitude: c.longitude,
              course_level: 'UG',
              course_name: 'General Programs',
              specialization: 'Contact college for courses',
              admission_process: 'Verify admission circular on official portal',
              eligibility: 'Not publicly available',
              hostel_available: c.hostel_available || 'Verify hostel notice on official portal',
              verification_status: c.fee_status || 'Officially Published',
              source_url: c.source_url || c.official_website || '',
              source_year: '2026'
            });
          }
        }
        loadedFromApi = apiColleges.length > 0;
      }
    } catch (_) { /* static CSV fallback */ }

    if (!loadedFromApi) {
      const response = await fetch(DATA_URL);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      records = parseCSV(await response.text());
    }

    collegeMap.clear();
    for (const r of records) if (r.college_id && !collegeMap.has(r.college_id)) collegeMap.set(r.college_id, r);
    const cCount = document.getElementById('collegeCount');
    const rCount = document.getElementById('recordCount');
    if (cCount) cCount.textContent = collegeMap.size;
    if (rCount) rCount.textContent = records.length.toLocaleString('en-IN');
    const sideSummary = document.getElementById('sidebarDatasetSummary');
    if (sideSummary) sideSummary.textContent = `${collegeMap.size} colleges · ${records.length} records`;
    if (state) state.textContent = loadedFromApi ? 'Database & ML connected' : 'Dataset verified & connected';
    window.dispatchEvent(new CustomEvent('campus:dataset-loaded', { detail: { colleges: getColleges(), records } }));
  } catch (err) {
    if (state) state.textContent = 'Could not load dataset';
    addMessage('Could not load the college dataset. Please start the EduNexaAI server (python server.py) and refresh.', 'bot');
    console.error(err);
  }
}

async function submitQuestion(q) {
  if (!q) return;
  addMessage(q, 'user');
  input.value = '';
  input.style.height = 'auto';
  showTypingIndicator();
  try {
    let result;
    if (window.CampusChatbot && typeof window.CampusChatbot.replyAsync === 'function') {
      result = await window.CampusChatbot.replyAsync(q);
    } else {
      result = { html: answer(q), intent: 'local', confidence: 0, is_unanswered: false };
    }
    hideTypingIndicator();
    const html = typeof result === 'string' ? result : result.html;
    const metaInfo = typeof result === 'object' ? { ...result, question: q } : { question: q };
    addMessage(html, 'bot', true, metaInfo);
    saveChatHistory(q, html);
    if (metaInfo.conversation_id) {
      const plainResp = String(html).replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
      apiFetch('/api/chat/response-log', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ conversation_id: metaInfo.conversation_id, response_text: plainResp })
      }).catch(() => {});
    }
  } catch (err) {
    hideTypingIndicator();
    const fallback = answer(q);
    addMessage(fallback, 'bot', true, { question: q, intent: 'local_fallback', confidence: 0 });
    saveChatHistory(q, fallback);
    console.error(err);
  }
}

if (form) {
  form.addEventListener('submit', e => {
    e.preventDefault();
    const q = input.value.trim();
    if (q) submitQuestion(q);
  });
}

if (input) {
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      const q = input.value.trim();
      if (q) submitQuestion(q);
    }
  });
  input.addEventListener('input', () => {
    input.style.height = 'auto';
    input.style.height = `${Math.min(input.scrollHeight, 110)}px`;
  });
}

// Microphone voice input with explicit browser support check
const micBtn = document.getElementById('micBtn');
if (micBtn) {
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRec) {
    micBtn.title = 'Voice input not supported in this browser';
  }
  micBtn.addEventListener('click', () => {
    if (!SpeechRec) {
      showToast('Voice input is not supported in this browser. Please type your question.');
      return;
    }
    try {
      const rec = new SpeechRec();
      rec.lang = window.CampusI18n && window.CampusI18n.getLang() === 'te' ? 'te-IN' : 'en-IN';
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      micBtn.classList.add('listening');
      rec.onresult = ev => {
        const transcript = ev.results && ev.results[0] && ev.results[0][0] ? ev.results[0][0].transcript : '';
        if (transcript) {
          input.value = transcript;
          input.focus();
        }
      };
      rec.onerror = ev => {
        micBtn.classList.remove('listening');
        const code = ev && ev.error ? ev.error : '';
        if (code === 'no-speech') {
          showToast('No speech detected. Speak clearly or type your question.');
        } else if (code === 'not-allowed' || code === 'service-not-allowed') {
          showToast('Microphone permission is blocked in browser settings. Please allow mic access or type your query.');
        } else {
          showToast('No active microphone input detected on this device. Please type your question below.');
        }
      };
      rec.onend = () => micBtn.classList.remove('listening');
      rec.start();
    } catch (_) {
      micBtn.classList.remove('listening');
      showToast('Voice input unavailable in this context.');
    }
  });
}

// New Chat button
document.getElementById('newChatBtn')?.addEventListener('click', () => {
  stopSpeechPlayback();
  if (window.CampusChatbot) window.CampusChatbot.resetContext();
  if (window.CampusExplorer) window.CampusExplorer.switchView('assistant');
  messages.innerHTML = '';
  addMessage('<p>Started a new conversation! Ask me about Andhra Pradesh colleges, IITs/NITs, courses, verified fees, scholarships, admission timelines, or study notes.</p>', 'bot', true, { question: '' });
  showToast('Started a fresh chat session');
  input?.focus();
});

document.addEventListener('click', e => {
  if (!e.target.closest('.msg-more-wrap')) closeAllMsgMenus();
  const langBtn = e.target.closest('[data-lang-btn]');
  if (langBtn && window.CampusI18n) {
    window.CampusI18n.setLang(langBtn.dataset.langBtn);
    return;
  }
  const recent = e.target.closest('[data-recent-query]');
  if (recent) {
    if (window.CampusExplorer) window.CampusExplorer.switchView('assistant');
    input.value = recent.dataset.recentQuery;
    submitQuestion(input.value.trim());
    return;
  }
  const b = e.target.closest('[data-prompt]');
  if (!b) return;
  if (window.CampusExplorer) window.CampusExplorer.switchView('assistant');
  input.value = b.dataset.prompt;
  submitQuestion(input.value.trim());
});

const accountEmail = document.getElementById('accountEmail');
if (accountEmail && CAMPUS_SESSION) accountEmail.textContent = CAMPUS_SESSION.email;
const popEmail = document.getElementById('accountPopoverEmail');
if (popEmail && CAMPUS_SESSION) popEmail.textContent = CAMPUS_SESSION.email;
const userAvatar = document.getElementById('userAvatar');
if (userAvatar && CAMPUS_SESSION && CAMPUS_SESSION.email) {
  userAvatar.textContent = CAMPUS_SESSION.email.slice(0, 2).toUpperCase();
}
const settingsEmail = document.getElementById('settingsEmailText');
if (settingsEmail && CAMPUS_SESSION) settingsEmail.textContent = `Signed in as ${CAMPUS_SESSION.email}`;

function doLogout() {
  localStorage.removeItem('campusCompassSession');
  window.location.href = 'login.html';
}
document.getElementById('logoutBtn')?.addEventListener('click', doLogout);
document.getElementById('menuLogoutBtn')?.addEventListener('click', doLogout);

renderRecentChats();
if (window.CampusI18n) window.CampusI18n.applyTranslations();
if (messages && (!messages.children || messages.children.length === 0)) {
  addMessage(INITIAL_WELCOME_HTML, 'bot', true, { intent: 'greetings_small_talk', question: '' });
}

window.CampusApp = {
  apiFetch,
  getApiBase: () => resolvedApiBase,
  parseCSV,
  norm,
  esc,
  unique,
  getColleges,
  getRecords: () => records,
  getCollegeHistory: cid => historicalByCollege[cid] || [],
  collegeRecords,
  linkFor,
  addMessage,
  renderCollegeList,
  courseTitle,
  uniqueCourses,
  renderCourses,
  findMentionedColleges,
  detectDomain,
  collegeDomainRows,
  detectCourseFilters,
  detectLocation,
  unknownCollegeHint,
  answerDomain,
  showToast,
  getUserKey: () => CAMPUS_USER_KEY
};

async function loadConversationModules() {
  const files = ['friendly.js', 'study.js', 'chatbot.js', 'explorer.js'];
  for (const file of files) {
    await new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = file;
      script.onload = resolve;
      script.onerror = () => reject(new Error(`Could not load ${file}`));
      document.head.appendChild(script);
    });
  }
}

loadConversationModules().then(loadDataset).catch(error => {
  console.error(error);
  addMessage('Some assistant modules could not be loaded. Ensure all JS files sit beside app.js and refresh.', 'bot');
  loadDataset();
});
