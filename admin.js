/* EduNexaAI Administrator Control Center Controller
   Connects every dashboard module directly to FastAPI + SQLite endpoints (/api/admin/*). */
(function () {
  'use strict';

  const TOKEN_KEY = 'edunexaAdminToken';
  const EMAIL_KEY = 'edunexaAdminEmail';

  const state = {
    activeView: 'overview',
    colleges: [],
    courses: [],
    conversations: [],
    students: [],
    knowledge: [],
    dataset: { intents: [] },
    collegeViewMode: 'table', // 'table' | 'cards'
    collegePage: 1,
    collegePageSize: 8,
    pickerMap: null,
    pickerMarker: null,
    locationsMap: null,
    locationsLayer: null,
    pendingConfirm: null,
    pendingLogoFile: null,
    removeLogoFlag: false
  };

  function getToken() { try { return sessionStorage.getItem(TOKEN_KEY) || ''; } catch (_) { return ''; } }
  function setToken(t, email = '') {
    try {
      if (t) { sessionStorage.setItem(TOKEN_KEY, t); if (email) sessionStorage.setItem(EMAIL_KEY, email); }
      else { sessionStorage.removeItem(TOKEN_KEY); sessionStorage.removeItem(EMAIL_KEY); }
    } catch (_) { /* ignore */ }
  }
  function getAdminEmail() { try { return sessionStorage.getItem(EMAIL_KEY) || 'admin@edunexa.ai'; } catch (_) { return 'admin@edunexa.ai'; } }

  function esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function toast(msg) {
    const box = document.getElementById('toastContainer');
    if (!box || !msg) return;
    const el = document.createElement('div');
    el.className = 'toast';
    el.textContent = msg;
    box.appendChild(el);
    setTimeout(() => el.remove(), 3000);
  }

  let resolvedApiBase = '';
  function getApiCandidates() {
    if (resolvedApiBase) return [resolvedApiBase];
    if (window.location && window.location.protocol === 'file:') {
      return ['http://127.0.0.1:8000'];
    }
    const isBackendOrigin = window.location && (window.location.port === '8000' || window.location.port === '8128');
    return isBackendOrigin ? [''] : ['', 'http://127.0.0.1:8000'];
  }

  function absMediaUrl(path) {
    if (!path) return '';
    if (/^https?:\/\//i.test(path) || path.startsWith('data:')) return path;
    return `${resolvedApiBase}${path}`;
  }

  async function api(url, opts = {}) {
    const token = getToken();
    const baseHeaders = Object.assign({}, opts.headers || {});
    if (!(opts.body instanceof FormData) && !baseHeaders['Content-Type']) {
      baseHeaders['Content-Type'] = 'application/json';
    }
    if (token) baseHeaders.Authorization = `Bearer ${token}`;

    const candidates = getApiCandidates();
    let lastErr = null;
    for (let i = 0; i < candidates.length; i++) {
      const base = candidates[i];
      try {
        const res = await fetch(`${base}${url}`, { ...opts, headers: baseHeaders });
        // Retry against FastAPI default port if a static dev server (e.g. Live Server) rejected /api/*
        if ((res.status === 404 || res.status === 405 || res.status === 501) && i < candidates.length - 1) {
          continue;
        }
        const ct = res.headers.get('content-type') || '';
        const data = ct.includes('application/json') ? await res.json().catch(() => ({})) : await res.text();
        if (!res.ok) {
          const err = new Error((data && data.detail) || `HTTP ${res.status}`);
          err.status = res.status;
          throw err;
        }
        if (base) resolvedApiBase = base;
        return data;
      } catch (err) {
        lastErr = err;
        if (err && typeof err.status === 'number' && err.status !== 404 && err.status !== 405 && err.status !== 501) {
          throw err;
        }
      }
    }
    throw lastErr || new Error('Cannot reach EduNexaAI backend server. Start python server.py and retry.');
  }

  function showAuth(isSignedIn) {
    const gate = document.getElementById('adminAuthGate');
    const shell = document.getElementById('adminAppShell');
    if (gate) gate.hidden = isSignedIn;
    if (shell) shell.hidden = !isSignedIn;
    const pe = document.getElementById('adminProfileEmail');
    if (pe) pe.textContent = getAdminEmail();
  }

  const VIEW_TITLES = {
    overview: 'Overview',
    'live-intel': 'Live College Intelligence & Monitor',
    colleges: 'College Management',
    courses: 'Course Management',
    locations: 'Location Management',
    chatbot: 'Chatbot Control Center',
    intents: 'Intent Management',
    knowledge: 'Knowledge Base',
    datasets: 'Dataset Management & Historical Sources',
    training: 'ML Model Training',
    students: 'Student Accounts',
    conversations: 'Conversations',
    feedback: 'Response Feedback',
    unanswered: 'Unanswered Questions',
    analytics: 'Analytics & Reports',
    logs: 'Admin Activity Logs',
    settings: 'Settings',
    profile: 'Profile'
  };

  function switchView(view) {
    if (!VIEW_TITLES[view]) view = 'overview';
    state.activeView = view;
    document.querySelectorAll('.admin-panel').forEach(p => { p.hidden = p.id !== `panel-${view}`; });
    document.querySelectorAll('[data-admin-view]').forEach(b => b.classList.toggle('active', b.dataset.adminView === view));
    const titleEl = document.getElementById('adminPageTitle');
    if (titleEl) titleEl.textContent = VIEW_TITLES[view];
    closeMobileSidebar();
    loadActiveViewData(view);
  }

  async function loadActiveViewData(view) {
    try {
      if (view === 'overview') await loadOverview();
      else if (view === 'live-intel') await loadLiveIntelligence();
      else if (view === 'colleges') await loadColleges();
      else if (view === 'courses') await loadCourses();
      else if (view === 'locations') await loadLocations();
      else if (['chatbot', 'intents', 'training'].includes(view)) await loadAiManagement();
      else if (view === 'knowledge') await loadKnowledgeBase();
      else if (view === 'datasets') await loadDatasetsManagement();
      else if (view === 'students') await loadStudents();
      else if (view === 'conversations') await loadConversations();
      else if (view === 'feedback') await loadFeedbackAnalytics();
      else if (view === 'unanswered') await loadUnansweredQueue();
      else if (view === 'logs') await loadAdminLogs();
      else if (view === 'settings') await loadSystemStatus();
    } catch (err) {
      if (err.status === 401 || err.status === 403) {
        setToken('');
        showAuth(false);
        toast('Session expired. Please sign in again.');
      } else {
        toast(`Load error: ${err.message}`);
      }
    }
  }

  /* ---------- 1. Overview ---------- */
  function renderVerticalBars(elId, series) {
    const host = document.getElementById(elId);
    if (!host) return;
    const maxVal = Math.max(1, ...series.map(s => s.count));
    host.innerHTML = series.map(s => {
      const h = Math.max(6, Math.round((s.count / maxVal) * 110));
      return `
        <div class="chart-col">
          <span class="chart-val">${s.count}</span>
          <div class="chart-bar" style="height:${h}px" title="${esc(s.date)}: ${s.count}"></div>
          <span class="chart-lbl">${esc(s.date.slice(5))}</span>
        </div>
      `;
    }).join('');
  }

  function renderHorizontalBars(elId, items, labelKey, emptyText) {
    const host = document.getElementById(elId);
    if (!host) return;
    if (!items.length) { host.innerHTML = `<p class="muted">${esc(emptyText)}</p>`; return; }
    const max = Math.max(1, ...items.map(i => i.count));
    host.innerHTML = items.map(i => `
      <div class="h-bar-row">
        <div class="h-bar-head"><span>${esc(i[labelKey])}</span><span>${i.count}</span></div>
        <div class="h-bar-track"><div class="h-bar-fill" style="width:${Math.round((i.count / max) * 100)}%"></div></div>
      </div>
    `).join('');
  }

  async function loadOverview() {
    const data = await api('/api/admin/overview');
    const k = data.kpis || {};
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    set('kpiStudents', k.total_students ?? 0);
    set('kpiStudentsSub', `${k.active_students ?? 0} active accounts`);
    set('kpiColleges', k.total_colleges ?? 0);
    set('kpiCollegesSub', `${k.active_colleges ?? 0} active institutions`);
    set('kpiCourses', k.total_courses ?? 0);
    set('kpiConversations', k.total_conversations ?? 0);
    set('kpiResponses', k.total_responses ?? 0);
    set('kpiPosFb', k.positive_feedback ?? 0);
    set('kpiNegFb', k.negative_feedback ?? 0);
    set('kpiUnanswered', k.unanswered_questions ?? 0);

    renderVerticalBars('dailyUsageChart', data.daily_usage || []);
    renderVerticalBars('studentActivityChart', data.student_activity || []);
    renderHorizontalBars('mostSearchedColleges', data.most_searched_colleges || [], 'college_name', 'No college queries logged yet.');
    renderHorizontalBars('mostPopularCourses', data.most_popular_courses || [], 'course_name', 'No courses found.');

    const rq = document.getElementById('recentStudentQuestions');
    if (rq) {
      const list = data.recent_questions || [];
      rq.innerHTML = list.length
        ? list.map(q => `<div class="list-item"><div><strong>${esc(q.question)}</strong><div class="muted">${esc(q.student_email)} · ${esc(q.intent)} (${Math.round((q.confidence || 0) * 100)}%)</div></div><span class="badge badge-type">${esc(String(q.created_at).slice(0, 10))}</span></div>`).join('')
        : '<p class="muted">No recent student questions logged yet.</p>';
    }

    const al = document.getElementById('recentAdminLogs');
    if (al) {
      const logs = data.recent_admin_activities || [];
      al.innerHTML = logs.length
        ? logs.map(l => `<div class="list-item"><div><strong>${esc(l.action)}</strong> — ${esc(l.details)}<div class="muted">${esc(l.admin_email)}</div></div><span class="badge badge-active">${esc(String(l.created_at).slice(11, 16))}</span></div>`).join('')
        : '<p class="muted">No administrator activities recorded yet.</p>';
    }
  }

  /* ---------- 2. College Management ---------- */
  function logoHtml(col) {
    const bg = esc(col.accent || '#F14666');
    const init = esc(col.initials || col.college_name.slice(0, 2).toUpperCase());
    if (col.logo_url) {
      return `<div class="logo-box" style="background:${bg}"><img src="${esc(absMediaUrl(col.logo_url))}" alt="${esc(col.college_name)}" onerror="this.parentElement.textContent='${init}';this.remove()"></div>`;
    }
    return `<div class="logo-box" style="background:${bg}">${init}</div>`;
  }

  async function loadColleges() {
    const search = document.getElementById('colSearch')?.value || '';
    const ctype = document.getElementById('colTypeFilter')?.value || '';
    const status = document.getElementById('colStatusFilter')?.value || '';
    const qs = new URLSearchParams({ search, college_type: ctype, status }).toString();
    const res = await api(`/api/admin/colleges?${qs}`);
    state.colleges = res.colleges || [];
    renderCollegesDirectory();
  }

  function renderCollegesDirectory() {
    const sort = document.getElementById('colSortSelect')?.value || 'name_asc';
    const sorted = [...state.colleges].sort((a, b) => {
      if (sort === 'name_desc') return b.college_name.localeCompare(a.college_name);
      if (sort === 'courses_desc') return (b.course_count || 0) - (a.course_count || 0);
      return a.college_name.localeCompare(b.college_name);
    });

    const totalPages = Math.max(1, Math.ceil(sorted.length / state.collegePageSize));
    if (state.collegePage > totalPages) state.collegePage = totalPages;
    const start = (state.collegePage - 1) * state.collegePageSize;
    const slice = sorted.slice(start, start + state.collegePageSize);

    const tbody = document.getElementById('collegeTableBody');
    const cards = document.getElementById('collegeCardsView');
    const tableWrap = document.getElementById('collegeTableView');

    if (tableWrap) tableWrap.hidden = state.collegeViewMode !== 'table';
    if (cards) cards.hidden = state.collegeViewMode !== 'cards';

    if (tbody) {
      tbody.innerHTML = slice.length ? slice.map(c => `
        <tr>
          <td><div style="display:flex;align-items:center;gap:10px">${logoHtml(c)}<div><strong>${esc(c.college_name)}</strong></div></div></td>
          <td><code>${esc(c.college_id)}</code></td>
          <td>${esc(c.city_place)}, ${esc(c.district)}</td>
          <td><span class="badge badge-type">${esc(c.college_type)}</span></td>
          <td>${esc((c.courses_list || []).slice(0, 3).join(', ') || 'None')} (${c.course_count || 0})</td>
          <td>${c.official_website ? `<a href="${esc(c.official_website)}" target="_blank" rel="noopener">Website ↗</a>` : '—'}</td>
          <td><span class="badge ${c.status === 'active' ? 'badge-active' : 'badge-archived'}">${esc(c.status)}</span></td>
          <td>
            <div style="display:flex;gap:5px;flex-wrap:wrap">
              <button class="btn-secondary" type="button" data-view-col="${esc(c.college_id)}">View</button>
              <button class="btn-secondary" type="button" data-edit-col="${esc(c.college_id)}">Edit</button>
              <button class="btn-danger" type="button" data-del-col="${esc(c.college_id)}">${c.status === 'active' ? 'Archive' : 'Delete'}</button>
            </div>
          </td>
        </tr>
      `).join('') : '<tr><td colspan="8" class="muted">No colleges match your filter.</td></tr>';
    }

    if (cards) {
      cards.innerHTML = slice.map(c => `
        <article class="card">
          <div style="display:flex;align-items:center;gap:11px;margin-bottom:10px">
            ${logoHtml(c)}
            <div>
              <strong>${esc(c.college_name)}</strong>
              <div class="muted">${esc(c.college_id)} · ${esc(c.city_place)}, ${esc(c.district)}</div>
            </div>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px">
            <span class="badge badge-type">${esc(c.college_type)}</span>
            <span class="badge ${c.status === 'active' ? 'badge-active' : 'badge-archived'}">${esc(c.status)}</span>
            <span class="badge badge-type">${c.course_count || 0} courses</span>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            <button class="btn-secondary" type="button" data-view-col="${esc(c.college_id)}">View</button>
            <button class="btn-secondary" type="button" data-edit-col="${esc(c.college_id)}">Edit</button>
            <button class="btn-danger" type="button" data-del-col="${esc(c.college_id)}">${c.status === 'active' ? 'Archive' : 'Delete'}</button>
          </div>
        </article>
      `).join('');
    }

    const pag = document.getElementById('collegePagination');
    if (pag) {
      pag.innerHTML = `
        <span>Page ${state.collegePage} of ${totalPages} (${sorted.length} colleges)</span>
        <button class="btn-secondary" type="button" id="colPrevPage" ${state.collegePage <= 1 ? 'disabled' : ''}>← Prev</button>
        <button class="btn-secondary" type="button" id="colNextPage" ${state.collegePage >= totalPages ? 'disabled' : ''}>Next →</button>
      `;
      document.getElementById('colPrevPage')?.addEventListener('click', () => { state.collegePage--; renderCollegesDirectory(); });
      document.getElementById('colNextPage')?.addEventListener('click', () => { state.collegePage++; renderCollegesDirectory(); });
    }
  }

  function initPickerMap(lat = 16.5062, lng = 80.6480) {
    const el = document.getElementById('pickerMap');
    if (!el || typeof window.L === 'undefined') return;
    if (!state.pickerMap) {
      state.pickerMap = window.L.map(el).setView([lat, lng], 12);
      window.L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18 }).addTo(state.pickerMap);
      state.pickerMarker = window.L.marker([lat, lng], { draggable: true }).addTo(state.pickerMap);
      state.pickerMap.on('click', ev => {
        const { lat: nlat, lng: nlng } = ev.latlng;
        document.getElementById('cfLat').value = nlat.toFixed(6);
        document.getElementById('cfLng').value = nlng.toFixed(6);
        state.pickerMarker.setLatLng([nlat, nlng]);
      });
      state.pickerMarker.on('dragend', () => {
        const pos = state.pickerMarker.getLatLng();
        document.getElementById('cfLat').value = pos.lat.toFixed(6);
        document.getElementById('cfLng').value = pos.lng.toFixed(6);
      });
    } else {
      state.pickerMap.setView([lat, lng], 12);
      state.pickerMarker.setLatLng([lat, lng]);
    }
    setTimeout(() => state.pickerMap.invalidateSize(), 150);
  }

  async function openCollegeForm(mode, collegeId = '') {
    state.pendingLogoFile = null;
    state.removeLogoFlag = false;
    const form = document.getElementById('collegeForm');
    form.reset();
    document.getElementById('cfMode').value = mode;
    document.getElementById('cfId').readOnly = mode === 'edit';
    document.getElementById('collegeModalTitle').textContent = mode === 'edit' ? `Edit College (${collegeId})` : 'Add New College';
    document.getElementById('cfInitialCourseSection').hidden = mode === 'edit';

    const preview = document.getElementById('cfLogoPreview');
    let lat = 16.5062, lng = 80.6480;

    if (mode === 'edit' && collegeId) {
      const data = await api(`/api/admin/colleges/${encodeURIComponent(collegeId)}`);
      const c = data.college;
      document.getElementById('cfId').value = c.college_id;
      document.getElementById('cfName').value = c.college_name;
      document.getElementById('cfType').value = c.college_type || 'Degree';
      document.getElementById('cfAffiliation').value = c.affiliation || '';
      document.getElementById('cfEstYear').value = c.established_year || '';
      document.getElementById('cfWebsite').value = c.official_website || '';
      document.getElementById('cfDescription').value = c.description || '';
      document.getElementById('cfState').value = c.state || '';
      document.getElementById('cfDistrict').value = c.district || '';
      document.getElementById('cfCity').value = c.city_place || '';
      document.getElementById('cfAddress').value = c.address || '';
      if (c.latitude != null) { lat = Number(c.latitude); document.getElementById('cfLat').value = lat; }
      if (c.longitude != null) { lng = Number(c.longitude); document.getElementById('cfLng').value = lng; }
      document.getElementById('cfAdmPortalName').value = c.admission_portal_name || '';
      document.getElementById('cfAdmPortalUrl').value = c.admission_portal_url || '';
      document.getElementById('cfFeeNote').value = c.fee_note || '';
      document.getElementById('cfFeeStatus').value = (c.fee_status === 'Source Available' ? 'Officially Published' : (c.fee_status === 'Not Yet Verified' ? 'Not Found' : c.fee_status)) || 'Officially Published';
      document.getElementById('cfHostelAvailable').value = c.hostel_available || '';
      document.getElementById('cfHostelNote').value = c.hostel_note || '';
      document.getElementById('cfHostelStatus').value = (c.hostel_status === 'Source Available' ? 'Officially Published' : (c.hostel_status === 'Not Yet Verified' ? 'Not Found' : c.hostel_status)) || 'Not Found';
      document.getElementById('cfPlaceStatus').value = (c.placement_status === 'Source Available' ? 'Officially Published' : (c.placement_status === 'Not Yet Verified' ? 'Not Found' : c.placement_status)) || 'Not Found';
      document.getElementById('cfNirfRank').value = c.nirf_rank || '';
      document.getElementById('cfSourceName').value = c.source_name || '';
      document.getElementById('cfPlaceNote').value = c.placement_note || '';
      document.getElementById('cfSourceUrl').value = c.source_url || '';
      preview.innerHTML = c.logo_url ? `<img src="${esc(absMediaUrl(c.logo_url))}" alt="logo">` : esc(c.initials || 'CL');
    } else {
      preview.textContent = 'CL';
    }

    document.getElementById('collegeFormModal').hidden = false;
    initPickerMap(lat, lng);
  }

  async function openViewCollege(collegeId) {
    const data = await api(`/api/admin/colleges/${encodeURIComponent(collegeId)}`);
    const c = data.college;
    const courses = data.courses || [];
    document.getElementById('viewColTitle').textContent = `${c.college_name} (${c.college_id})`;
    document.getElementById('viewColBody').innerHTML = `
      <div style="display:flex;align-items:center;gap:14px">
        ${logoHtml(c)}
        <div>
          <strong>${esc(c.college_type)} · ${esc(c.affiliation || 'Affiliation not specified')}</strong>
          <div class="muted">${esc(c.address || `${c.city_place}, ${c.district}, ${c.state}`)}</div>
          <div>${c.official_website ? `<a href="${esc(c.official_website)}" target="_blank" rel="noopener">${esc(c.official_website)}</a>` : 'No website'}</div>
        </div>
      </div>
      <div class="form-section">
        <h4>Financial &amp; Placement Notes</h4>
        <p class="muted"><strong>Fees:</strong> ${esc(c.fee_note || 'Not publicly available')} (${esc(c.fee_status)})</p>
        <p class="muted"><strong>Hostel:</strong> ${esc(c.hostel_available)} — ${esc(c.hostel_note || '')}</p>
        <p class="muted"><strong>Placements:</strong> ${esc(c.placement_note || 'Not publicly available')}</p>
      </div>
      <div class="form-section">
        <h4>Courses (${courses.length})</h4>
        <div class="list-stack">
          ${courses.map(co => `<div class="list-item"><div><strong>${esc(co.course_name)} — ${esc(co.specialization)}</strong> (${esc(co.course_level)})<div class="muted">Tuition: ${esc(co.tuition_fee || 'N/A')} · Intake: ${esc(co.seat_intake || 'N/A')} · Avg Pkg: ${esc(co.average_package || 'N/A')}</div></div><span class="badge badge-type">${esc(co.verification_status)}</span></div>`).join('') || '<p class="muted">No courses recorded.</p>'}
        </div>
      </div>
    `;
    document.getElementById('viewCollegeModal').hidden = false;
  }

  /* ---------- 3. Course Management ---------- */
  async function loadCourses() {
    if (!state.colleges.length) {
      const colRes = await api('/api/admin/colleges');
      state.colleges = colRes.colleges || [];
    }
    const sel = document.getElementById('courseCollegeFilter');
    const crCol = document.getElementById('crCollege');
    const colOpts = state.colleges.map(c => `<option value="${esc(c.college_id)}">${esc(c.college_name)} (${esc(c.college_id)})</option>`).join('');
    if (sel) {
      const prev = sel.value;
      sel.innerHTML = `<option value="">All Colleges</option>${colOpts}`;
      sel.value = prev;
    }
    if (crCol) crCol.innerHTML = colOpts;

    const cid = sel ? sel.value : '';
    const res = await api(`/api/admin/courses${cid ? `?college_id=${encodeURIComponent(cid)}` : ''}`);
    state.courses = res.courses || [];
    renderCoursesTable();
  }

  function renderCoursesTable() {
    const q = (document.getElementById('courseSearchInput')?.value || '').toLowerCase().trim();
    const list = state.courses.filter(co => !q || `${co.college_name} ${co.course_name} ${co.specialization}`.toLowerCase().includes(q));
    const tbody = document.getElementById('courseTableBody');
    if (!tbody) return;
    tbody.innerHTML = list.length ? list.map(co => `
      <tr>
        <td><strong>${esc(co.college_name)}</strong></td>
        <td><span class="badge badge-type">${esc(co.course_level)}</span></td>
        <td><strong>${esc(co.course_name)}</strong><br><small class="muted">${esc(co.specialization)}</small></td>
        <td>${esc(co.duration || 'Not specified')}</td>
        <td>${esc(co.tuition_fee || 'Not set')}</td>
        <td>${esc(co.seat_intake || 'Not set')}</td>
        <td>${esc(co.average_package || 'Not set')}</td>
        <td><span class="badge badge-active">${esc(co.verification_status)}</span></td>
        <td>
          <div style="display:flex;gap:5px">
            <button class="btn-secondary" type="button" data-edit-course="${co.id}">Edit</button>
            <button class="btn-danger" type="button" data-del-course="${co.id}">Delete</button>
          </div>
        </td>
      </tr>
    `).join('') : '<tr><td colspan="9" class="muted">No courses match your filter.</td></tr>';
  }

  /* ---------- 4. Location Management ---------- */
  async function loadLocations() {
    const res = await api('/api/admin/colleges');
    state.colleges = res.colleges || [];
    const tbody = document.getElementById('locationsTableBody');
    if (tbody) {
      tbody.innerHTML = state.colleges.map(c => `
        <tr>
          <td><strong>${esc(c.college_name)}</strong></td>
          <td>${esc(c.state)}</td>
          <td>${esc(c.district)}</td>
          <td>${esc(c.city_place)}</td>
          <td>${c.latitude != null && c.longitude != null ? `${Number(c.latitude).toFixed(4)}, ${Number(c.longitude).toFixed(4)}` : 'Not set'}</td>
          <td><span class="badge badge-type">${esc((c.coord_precision === 'Source Available' ? 'Officially Published' : c.coord_precision) || 'Officially Published')}</span></td>
          <td><button class="btn-secondary" type="button" data-edit-col="${esc(c.college_id)}">Edit Location</button></td>
        </tr>
      `).join('');
    }
    const mapEl = document.getElementById('adminLocationsMap');
    if (mapEl && typeof window.L !== 'undefined') {
      if (!state.locationsMap) {
        state.locationsMap = window.L.map(mapEl).setView([16.508, 80.648], 6);
        window.L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18 }).addTo(state.locationsMap);
        state.locationsLayer = window.L.layerGroup().addTo(state.locationsMap);
      }
      state.locationsLayer.clearLayers();
      const bounds = [];
      state.colleges.forEach(c => {
        if (c.latitude != null && c.longitude != null) {
          bounds.push([c.latitude, c.longitude]);
          window.L.circleMarker([c.latitude, c.longitude], { radius: 8, color: '#fff', weight: 2, fillColor: c.accent || '#F14666', fillOpacity: 0.9 })
            .bindPopup(`<strong>${esc(c.college_name)}</strong><br>${esc(c.city_place)}, ${esc(c.state)}`)
            .addTo(state.locationsLayer);
        }
      });
      if (bounds.length) state.locationsMap.fitBounds(bounds, { padding: [30, 30] });
      setTimeout(() => state.locationsMap.invalidateSize(), 150);
    }
  }

  /* ---------- 5-8. AI Management, Intents, Knowledge Base, ML Training ---------- */
  async function loadAiManagement() {
    const [analytics, dataset, kb] = await Promise.all([
      api('/api/admin/analytics'),
      api('/api/admin/dataset'),
      api('/api/admin/knowledge')
    ]);
    state.dataset = dataset;
    state.knowledge = kb.entries || [];

    const m = analytics.model_info || {};
    const metrics = m.held_out_metrics || {};
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    set('cbModelVersion', m.model_version || '—');
    set('cbTrainStatus', `${m.status || 'Ready'} · ${m.trained_at ? new Date(m.trained_at).toLocaleDateString() : ''}`);
    set('cbAccuracy', metrics.accuracy != null ? `${(metrics.accuracy * 100).toFixed(2)}%` : '—');
    set('cbMacroF1', `Macro F1: ${metrics.macro_f1 != null ? (metrics.macro_f1 * 100).toFixed(2) + '%' : '—'}`);
    set('cbKbCount', state.knowledge.length);
    set('cbIntentCount', (dataset.intents || []).length);

    const sel = document.getElementById('intentSelect');
    const kbSel = document.getElementById('kbIntent');
    const opts = (dataset.intents || []).map(i => `<option value="${esc(i.intent)}">${esc(i.intent)} (${i.pattern_count})</option>`).join('');
    if (sel) sel.innerHTML = opts;
    if (kbSel) kbSel.innerHTML = opts;

    const dir = document.getElementById('intentDirectoryList');
    if (dir) {
      dir.innerHTML = (dataset.intents || []).map(i => `
        <article class="card">
          <div class="card-head"><h3>${esc(i.intent)}</h3><span class="badge badge-type">${i.pattern_count} samples</span></div>
          <p class="muted" style="margin-bottom:8px">${esc(i.description)}</p>
          <small class="muted">Examples: ${esc((i.sample_patterns || []).slice(0, 3).join(' · '))}</small>
        </article>
      `).join('');
    }

    const box = document.getElementById('trainingMetricsBox');
    if (box) {
      const ds = m.dataset || {};
      const sp = m.split || {};
      const thr = m.confidence_thresholds || {};
      const tr = m.transformer_evaluation || {};
      box.innerHTML = `
        <p><strong>Active Model:</strong> ${esc(m.model_version || '—')} · <strong>Algorithm:</strong> ${esc(m.champion_algorithm || 'TF-IDF + Logistic Regression')} · <strong>Status:</strong> ${esc(m.status || 'Trained & Ready')}</p>
        <p><strong>Corpus &amp; Zero-Leakage Split:</strong> ${ds.total_samples ?? '—'} deduplicated utterances (${ds.unique_groups ?? '—'} groups) across ${ds.num_intents ?? '—'} intents — Train ${sp.train_samples ?? '—'} / Val ${sp.validation_samples ?? '—'} / Untouched Test ${sp.test_samples ?? '—'}</p>
        <p><strong>Held-Out Untouched Test:</strong> Accuracy <strong>${metrics.accuracy != null ? (metrics.accuracy * 100).toFixed(2) + '%' : '—'}</strong> · Macro P ${metrics.macro_precision ?? '—'} · Macro R ${metrics.macro_recall ?? '—'} · Macro F1 <strong>${metrics.macro_f1 ?? '—'}</strong> · 5-Fold CV ${m.cv_5fold ? `${m.cv_5fold.mean} ± ${m.cv_5fold.std}` : '—'}</p>
        <p><strong>Confidence Thresholds:</strong> High ≥ ${thr.high ?? 0.5} (Val Acc: ${thr.validation_accuracy_at_high != null ? (thr.validation_accuracy_at_high * 100).toFixed(1) + '%' : '—'}) · Medium ≥ ${thr.medium ?? 0.32} · Low ≥ ${thr.low ?? 0.22}</p>
        <p><strong>Architecture Note:</strong> ${esc(tr.reason || '')}</p>
      `;
    }

    const cmpWrap = document.getElementById('mlComparisonTableWrap');
    if (cmpWrap) {
      const cmp = Object.values(m.baseline_comparison || {});
      cmpWrap.innerHTML = cmp.length ? `
        <table>
          <thead><tr><th>Classifier Pipeline</th><th>Held-Out Acc</th><th>Macro F1</th><th>Weighted F1</th><th>Train ms</th><th>Infer ms/q</th></tr></thead>
          <tbody>
            ${cmp.map(r => `<tr>
              <td><strong>${esc(r.label)}</strong></td>
              <td><strong>${(r.accuracy * 100).toFixed(2)}%</strong></td>
              <td>${(r.macro_f1 * 100).toFixed(2)}%</td>
              <td>${(r.weighted_f1 * 100).toFixed(2)}%</td>
              <td>${r.train_time_ms} ms</td>
              <td>${r.avg_inference_ms} ms</td>
            </tr>`).join('')}
          </tbody>
        </table>` : '';
    }

    const chartsGrid = document.getElementById('mlChartsGrid');
    if (chartsGrid) {
      const urls = m.chart_urls || ['/ml/artifacts/charts/model_comparison.png', '/ml/artifacts/charts/confusion_matrix.png', '/ml/artifacts/charts/per_intent_f1.png', '/ml/artifacts/charts/dataset_distribution.png'];
      const labels = ['5-Model Benchmark', '26-Intent Confusion Matrix', 'Per-Intent F1 Scores', 'Corpus Distribution'];
      const base = apiBaseCandidate();
      chartsGrid.innerHTML = urls.map((u, idx) => `
        <article class="card">
          <div class="card-head"><h3>${esc(labels[idx] || 'Chart')}</h3></div>
          <img src="${esc(`${base}${u}?v=${encodeURIComponent(m.trained_at || '1')}`)}" alt="${esc(labels[idx] || 'ML Chart')}" style="width:100%;border-radius:10px;border:1px solid var(--line)" loading="lazy">
        </article>`).join('');
    }

    const candSel = document.getElementById('candIntentSelect');
    if (candSel) candSel.innerHTML = opts;
    try {
      const [cRes, vRes] = await Promise.all([api('/api/admin/training-candidates'), api('/api/admin/model/versions')]);
      const candHost = document.getElementById('trainingCandidatesList');
      if (candHost) {
        const cands = cRes.candidates || [];
        candHost.innerHTML = cands.length ? cands.map(c => `
          <div class="list-item">
            <div>
              <strong>${esc(c.query_text)}</strong> <span class="badge badge-type">${esc(c.suggested_intent)}</span>
              <div class="muted">Source: ${esc(c.source)} · Status: <strong>${esc(c.approval_status)}</strong></div>
            </div>
            <div style="display:flex;gap:6px;flex:none">
              <button type="button" class="btn-secondary" data-cand-status="${c.id}" data-val="approved">Approve</button>
              <button type="button" class="btn-danger" data-cand-status="${c.id}" data-val="rejected">Reject</button>
            </div>
          </div>`).join('') : '<p class="muted">No training candidates queued yet. Add phrasings above or review negative feedback.</p>';
      }
      const verBody = document.getElementById('modelVersionsBody');
      if (verBody) {
        const vers = vRes.versions || [];
        verBody.innerHTML = vers.length ? vers.map(v => `
          <tr>
            <td><strong>${esc(v.version_id)}</strong> ${v.is_active ? '<span class="badge badge-active">Active</span>' : ''}</td>
            <td>${esc(v.algorithm)}</td>
            <td>${v.held_out_accuracy != null ? (v.held_out_accuracy * 100).toFixed(2) + '%' : '—'}</td>
            <td>${esc(String(v.trained_at || '').slice(0, 10))}</td>
            <td>${v.is_active ? '<span class="muted">Current</span>' : `<button type="button" class="btn-secondary" data-rollback-ver="${esc(v.version_id)}">Rollback</button>`}</td>
          </tr>`).join('') : '<tr><td colspan="5" class="muted">No version snapshots yet.</td></tr>';
      }
    } catch (_) { /* ignore */ }
  }

  /* ---------- 2B. Live All-College Intelligence & Monitor ---------- */
  function intelBadgeHtml(rec) {
    if (!rec) return '<span class="badge badge-archived">Not Found</span>';
    const st = rec.verification_status || 'Not Found';
    const cls = st === 'Officially Verified' ? 'badge-active' : (st === 'Officially Published' ? 'badge-sage' : (st === 'Needs Review' ? 'badge-pink' : (st === 'Not Found' ? 'badge-archived' : 'badge-type')));
    const yr = rec.academic_year ? ` (${esc(rec.academic_year)})` : '';
    return `<span class="badge ${cls}" title="${esc(rec.summary_text || '')}">${esc(st)}${yr}</span>`;
  }

  function renderLiveIntelMatrix() {
    const q = (document.getElementById('liSearchInput')?.value || '').toLowerCase().trim();
    const tbody = document.getElementById('liMatrixBody');
    if (!tbody) return;
    const rows = (state.liveMatrix || []).filter(m => !q || `${m.college_name} ${m.college_id}`.toLowerCase().includes(q));
    tbody.innerHTML = rows.length ? rows.map(m => `
      <tr>
        <td><strong>${esc(m.college_name)}</strong><br><small class="muted">${esc(m.college_id)} · ${esc(m.college_type)} · ${m.sources_count} URLs</small></td>
        <td>${intelBadgeHtml(m.fees)}</td>
        <td>${intelBadgeHtml(m.hostel)}</td>
        <td>${intelBadgeHtml(m.admissions)}</td>
        <td>${intelBadgeHtml(m.internships)}</td>
        <td>${intelBadgeHtml(m.placements)}</td>
        <td><small>${esc(String(m.last_updated || '').slice(0, 16).replace('T', ' ') || '—')}</small></td>
        <td style="white-space:nowrap">
          <button type="button" class="btn-secondary" data-li-refresh-col="${esc(m.college_id)}">↻ Refresh</button>
          <button type="button" class="btn-secondary" data-li-inspect-col="${esc(m.college_id)}">Inspect</button>
        </td>
      </tr>`).join('') : '<tr><td colspan="8" class="muted">No colleges match filter.</td></tr>';
  }

  async function openLiveIntelInspector(collegeId) {
    const data = await api(`/api/public/college-latest/${encodeURIComponent(collegeId)}`);
    state.inspectedLiveCollegeId = collegeId;
    document.getElementById('liInspectTitle').textContent = `Live Intelligence — ${data.college.college_name} (${collegeId})`;
    document.getElementById('liSourceCid').value = collegeId;
    const intel = data.live_intel || [];
    const srcs = data.sources || [];
    document.getElementById('liInspectBody').innerHTML = `
      <div class="form-section">
        <h4>Tracked Official Sources (${srcs.length})</h4>
        <div class="list-stack" style="max-height:140px">
          ${srcs.map(s => `<div class="list-item"><div><span class="badge badge-type">${esc(s.category)}</span> <a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.url)}</a> <small class="muted">(${esc(s.last_status)} · p${s.priority})</small></div></div>`).join('') || '<p class="muted">No sources seeded yet.</p>'}
        </div>
      </div>
      <div class="form-section">
        <h4>Extracted Categories (${intel.length}) — Approve, Reject, or Edit</h4>
        <div class="list-stack" style="max-height:300px">
          ${intel.map(r => `
            <div class="list-item" style="align-items:flex-start">
              <div style="flex:1">
                <strong>${esc(r.category.toUpperCase())}</strong> <span class="badge badge-type">${esc(r.academic_year || 'No year')}</span> ${intelBadgeHtml(r)}
                <div class="muted" style="margin-top:4px">${esc(r.summary_text || 'Not Found')}</div>
                ${r.previous_value ? `<div class="muted" style="font-size:11.5px;margin-top:4px;color:var(--pink)"><strong>Previous snapshot:</strong> ${esc(r.previous_value.slice(0, 180))}</div>` : ''}
                ${r.conflict_note ? `<div class="muted" style="font-size:11.5px;color:var(--pink)"><strong>Conflict note:</strong> ${esc(r.conflict_note)}</div>` : ''}
                <div class="muted" style="font-size:11px;margin-top:3px">Pub Date: ${esc(r.publication_date || 'N/A')} · Checked: ${esc(String(r.last_checked || '').slice(0, 10))} · Source: ${r.source_url ? `<a href="${esc(r.source_url)}" target="_blank" rel="noopener">${esc(r.source_name || r.source_url)}</a>` : 'None'}</div>
              </div>
              <div style="display:flex;gap:5px;flex-wrap:wrap;flex:none">
                <button type="button" class="btn-secondary" data-li-act="approve" data-li-id="${r.id}">Approve</button>
                <button type="button" class="btn-secondary" data-li-act="mark_historical" data-li-id="${r.id}">Historical</button>
                <button type="button" class="btn-danger" data-li-act="reject" data-li-id="${r.id}">Reject</button>
              </div>
            </div>`).join('') || '<p class="muted">No records yet — click Refresh This College Now below.</p>'}
        </div>
      </div>
    `;
    document.getElementById('liveIntelInspectModal').hidden = false;
  }

  async function loadLiveIntelligence() {
    const [statusData, confData, logData] = await Promise.all([
      api('/api/admin/data-refresh-status'),
      api('/api/admin/data-conflicts'),
      api('/api/admin/data-refresh-logs?limit=60')
    ]);
    const k = statusData.kpis || {};
    state.liveMatrix = statusData.matrix || [];
    document.getElementById('liTotalColleges').textContent = k.total_colleges ?? 0;
    document.getElementById('liResearchedSub').textContent = `${k.researched_colleges ?? 0} colleges actively researched (${k.total_intel_records ?? 0} records)`;
    document.getElementById('liFeeHostelCount').textContent = `${k.fees_records ?? 0} / ${k.hostel_records ?? 0}`;
    document.getElementById('liInternPlaceSub').textContent = `${k.internship_records ?? 0} internship · ${k.placement_records ?? 0} placement`;
    document.getElementById('liHistReviewCount').textContent = `${k.historical_records ?? 0} / ${k.needs_review ?? 0}`;
    document.getElementById('liMissingFailedSub').textContent = `${k.missing_data ?? 0} missing · ${k.failed_source_checks ?? 0} failed source checks`;
    document.getElementById('liStaleMissingCount').textContent = `${k.stale_records ?? 0} / ${k.missing_data ?? 0}`;

    const schBar = document.getElementById('liSchedulesBar');
    if (schBar) {
      schBar.innerHTML = (statusData.schedules || []).map(s => `
        <div style="display:flex;align-items:center;gap:6px;background:var(--bg);border:1px solid var(--line);padding:6px 10px;border-radius:10px">
          <strong style="font-size:12px">${esc(s.category)}</strong>
          <select data-sch-cat="${esc(s.category)}" class="li-sch-sel" style="font-size:12px;padding:3px 6px">
            <option value="daily" ${s.frequency === 'daily' ? 'selected' : ''}>Daily</option>
            <option value="weekly" ${s.frequency === 'weekly' ? 'selected' : ''}>Weekly</option>
            <option value="monthly" ${s.frequency === 'monthly' ? 'selected' : ''}>Monthly</option>
          </select>
        </div>`).join('');
    }

    renderLiveIntelMatrix();

    const confs = confData.conflicts || [];
    document.getElementById('liConflictCountBadge').textContent = confs.length;
    const confHost = document.getElementById('liConflictsList');
    if (confHost) {
      confHost.innerHTML = confs.length ? confs.map(c => `
        <div class="list-item">
          <div>
            <strong>${esc(c.college_id)} · ${esc(c.category)}</strong> <span class="badge badge-type">${esc(c.academic_year || 'No year')}</span>
            <div class="muted">${esc(c.summary_text)}</div>
            <div class="muted" style="font-size:11.5px;color:var(--pink)">${esc(c.conflict_note || 'Conflicting figures across sources')}</div>
          </div>
          <div style="display:flex;gap:5px;flex:none">
            <button type="button" class="btn-secondary" data-li-act="approve" data-li-id="${c.id}">Approve</button>
            <button type="button" class="btn-danger" data-li-act="reject" data-li-id="${c.id}">Restore Prev</button>
          </div>
        </div>`).join('') : '<p class="muted">Zero unresolved data conflicts right now.</p>';
    }

    const logBody = document.getElementById('liLogsBody');
    if (logBody) {
      const logs = logData.logs || [];
      logBody.innerHTML = logs.length ? logs.map(l => `
        <tr>
          <td><strong>${esc(l.college_id)}</strong></td>
          <td style="max-width:220px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(l.source_url)}">${esc(l.source_url)}</td>
          <td><span class="badge ${(l.status === 'success' || l.status === 'succeeded') ? 'badge-active' : 'badge-archived'}">${esc(l.status)}</span></td>
          <td><small>${esc(l.details || `HTTP ${l.http_status}`)}</small></td>
        </tr>`).join('') : '<tr><td colspan="4" class="muted">No refresh logs yet.</td></tr>';
    }
  }

  async function loadKnowledgeBase() {
    if (!state.dataset.intents || !state.dataset.intents.length) {
      state.dataset = await api('/api/admin/dataset');
    }
    const kbSel = document.getElementById('kbIntent');
    if (kbSel && state.dataset.intents) {
      kbSel.innerHTML = state.dataset.intents.map(i => `<option value="${esc(i.intent)}">${esc(i.intent)}</option>`).join('');
    }
    const res = await api('/api/admin/knowledge');
    state.knowledge = res.entries || [];
    const list = document.getElementById('kbEntriesList');
    if (!list) return;
    list.innerHTML = state.knowledge.length ? state.knowledge.map(k => `
      <div class="list-item">
        <div>
          <strong>${esc(k.question_pattern)}</strong> <span class="badge badge-type">${esc(k.intent)}</span> <span class="badge badge-active">${esc(k.verification_status)}</span>
          <div class="muted" style="margin-top:4px"><strong>EN:</strong> ${esc(k.answer_en)}</div>
          ${k.answer_te ? `<div class="muted"><strong>TE:</strong> ${esc(k.answer_te)}</div>` : ''}
          ${k.source_url ? `<div><a href="${esc(k.source_url)}" target="_blank" rel="noopener">${esc(k.source_url)}</a></div>` : ''}
        </div>
        <div style="display:flex;gap:6px;flex:none">
          <button type="button" class="btn-secondary" data-edit-kb="${k.id}">Edit</button>
          <button type="button" class="btn-danger" data-del-kb="${k.id}">Delete</button>
        </div>
      </div>
    `).join('') : '<p class="muted">No custom knowledge entries yet. Add verified Q&amp;A above to enable instant chatbot answers.</p>';
  }

  /* ---------- 9-12. Students, Conversations, Feedback, Unanswered ---------- */
  async function loadStudents() {
    const search = document.getElementById('stuSearch')?.value || '';
    const status = document.getElementById('stuStatusFilter')?.value || '';
    const res = await api(`/api/admin/students?${new URLSearchParams({ search, status }).toString()}`);
    state.students = res.students || [];
    const tbody = document.getElementById('studentsTableBody');
    if (!tbody) return;
    tbody.innerHTML = state.students.length ? state.students.map(s => `
      <tr>
        <td><strong>${esc(s.email)}</strong></td>
        <td>${esc(s.full_name || '—')}</td>
        <td><span class="badge ${s.status === 'active' ? 'badge-active' : 'badge-archived'}">${esc(s.status)}</span></td>
        <td>${esc(String(s.registered_at || '').slice(0, 10))}</td>
        <td>${esc(s.last_login_at ? s.last_login_at.slice(0, 16).replace('T', ' ') : '—')}</td>
        <td>${s.conversation_count || 0}</td>
        <td>
          <button type="button" class="btn-secondary" data-toggle-stu="${esc(s.email)}" data-next-status="${s.status === 'active' ? 'inactive' : 'active'}">
            ${s.status === 'active' ? 'Deactivate' : 'Activate'}
          </button>
        </td>
      </tr>
    `).join('') : '<tr><td colspan="7" class="muted">No registered students match your filter.</td></tr>';
  }

  async function loadConversations() {
    if (!state.dataset.intents || !state.dataset.intents.length) {
      state.dataset = await api('/api/admin/dataset');
    }
    const intentSel = document.getElementById('convIntentFilter');
    if (intentSel && intentSel.options.length <= 1) {
      intentSel.innerHTML = '<option value="">All Intents</option>' + (state.dataset.intents || []).map(i => `<option value="${esc(i.intent)}">${esc(i.intent)}</option>`).join('');
    }
    const qs = new URLSearchParams({
      search: document.getElementById('convSearch')?.value || '',
      intent: intentSel?.value || '',
      date_from: document.getElementById('convDateFrom')?.value || '',
      feedback: document.getElementById('convFbFilter')?.value || '',
      unanswered: document.getElementById('convUnansweredOnly')?.checked ? '1' : ''
    }).toString();
    const res = await api(`/api/admin/conversations?${qs}`);
    state.conversations = res.conversations || [];
    const tbody = document.getElementById('conversationsTableBody');
    if (!tbody) return;
    tbody.innerHTML = state.conversations.length ? state.conversations.map(c => `
      <tr>
        <td>${esc(c.student_email)}</td>
        <td><strong>${esc(c.question)}</strong></td>
        <td>${esc((c.response_text || '—').slice(0, 140))}${c.response_text && c.response_text.length > 140 ? '…' : ''}</td>
        <td><span class="badge badge-type">${esc(c.intent)}</span><br><small class="muted">${Math.round((c.confidence || 0) * 100)}%</small></td>
        <td>${c.feedback_status === 'up' ? '👍' : (c.feedback_status === 'down' ? '👎' : '—')}</td>
        <td>${esc(String(c.created_at || '').slice(0, 16).replace('T', ' '))}</td>
      </tr>
    `).join('') : '<tr><td colspan="6" class="muted">No conversations found.</td></tr>';
  }

  async function loadFeedbackAnalytics() {
    const data = await api('/api/admin/feedback-analytics');
    document.getElementById('fbPosTotal').textContent = data.positive ?? 0;
    document.getElementById('fbNegTotal').textContent = data.negative ?? 0;
    document.getElementById('fbHelpfulPct').textContent = `${data.helpful_percentage ?? 0}%`;

    renderHorizontalBars('fbMisunderstoodChart', (data.misunderstood_intents || []).map(x => ({ intent: x.intent, count: x.negative_count })), 'intent', 'No negatively rated intents yet.');
    const negHost = document.getElementById('fbNegList');
    if (negHost) {
      const items = data.negatively_rated_questions || [];
      negHost.innerHTML = items.length ? items.map(f => `
        <div class="list-item">
          <div>
            <strong>👎 ${esc(f.question)}</strong>
            <div class="muted">Intent: ${esc(f.intent)} · Answer: ${esc(f.answer.slice(0, 110))}…</div>
          </div>
          <button type="button" class="btn-secondary" data-create-kb-from="${esc(f.question)}">Fix in KB</button>
        </div>
      `).join('') : '<p class="muted">No negative feedback recorded.</p>';
    }
  }

  async function loadUnansweredQueue() {
    const res = await api('/api/admin/conversations?unanswered=1');
    const host = document.getElementById('unansweredQueueList');
    if (!host) return;
    const list = res.conversations || [];
    host.innerHTML = list.length ? list.map(u => `
      <div class="list-item">
        <div>
          <strong>${esc(u.question)}</strong>
          <div class="muted">Student: ${esc(u.student_email)} · Predicted: ${esc(u.intent)} (${Math.round((u.confidence || 0) * 100)}%) · ${esc(String(u.created_at).slice(0, 16).replace('T', ' '))}</div>
        </div>
        <div style="display:flex;gap:6px;flex:none">
          <button type="button" class="btn-primary" data-create-kb-from="${esc(u.question)}">Add KB Answer</button>
          <button type="button" class="btn-secondary" data-promote-intent="${esc(u.question)}">Add Intent Pattern</button>
        </div>
      </div>
    `).join('') : '<p class="muted">No unanswered questions in queue.</p>';
  }

  async function loadAdminLogs() {
    const res = await api('/api/admin/logs');
    const tbody = document.getElementById('adminLogsBody');
    if (!tbody) return;
    const logs = res.logs || [];
    tbody.innerHTML = logs.length ? logs.map(l => `
      <tr>
        <td>${esc(String(l.created_at || '').slice(0, 19).replace('T', ' '))}</td>
        <td>${esc(l.admin_email)}</td>
        <td><span class="badge badge-type">${esc(l.action)}</span></td>
        <td>${esc(`${l.target_type}:${l.target_id}`)}</td>
        <td>${esc(l.details)}</td>
      </tr>
    `).join('') : '<tr><td colspan="5" class="muted">No activity logs yet.</td></tr>';
  }

  async function loadSystemStatus() {
    const box = document.getElementById('systemHealthBox');
    if (!box) return;
    try {
      const s = await api('/api/admin/system-status');
      const tc = s.table_counts || {};
      box.innerHTML = `
        <p><strong>Backend Status:</strong> <span class="badge badge-active">${esc(String(s.backend || 'ok').toUpperCase())}</span> · <strong>DB Size:</strong> ${Math.round((s.database_bytes || 0) / 1024)} KB</p>
        <p><strong>Records:</strong> ${tc.colleges ?? 0} Colleges · ${tc.courses ?? 0} Courses · ${tc.students ?? 0} Students · ${tc.conversations ?? 0} Conversations · ${tc.feedback ?? 0} Feedback · ${tc.reported_responses ?? 0} Reports · ${tc.knowledge_base ?? 0} KB Entries</p>
        <p><strong>ML Pipeline:</strong> ${esc(s.ml_model_version || 'Loaded')} (${s.ml_intents ?? 0} intents · Held-out Accuracy ${s.held_out_accuracy != null ? (s.held_out_accuracy * 100).toFixed(2) + '%' : '—'})</p>
        <p><strong>Logo Storage:</strong> ${s.logos_dir_ready ? 'Ready (uploads/logos/)' : 'Initializing'}</p>
      `;
    } catch (err) {
      box.textContent = `Could not inspect backend status: ${err.message}`;
    }
  }

  /* ---------- Dataset Management & Historical Validation ---------- */
  async function loadDatasetsManagement() {
    const res = await api('/api/admin/datasets');
    const sources = res.sources || [];
    const datasets = res.datasets || [];
    const logs = res.logs || [];
    const histSum = res.historical_summary || {};

    const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    set('dsCatalogCount', sources.length);
    set('dsCredStatus', res.kaggle_credentials_configured ? 'Kaggle API key detected' : 'Manual / UI upload ready (No Kaggle key)');
    set('dsImportedCount', datasets.length);
    set('dsApprovedHist', histSum.approved || 0);
    set('dsPendingHist', histSum.pending_review || 0);

    const srcHost = document.getElementById('dsKaggleSourcesList');
    if (srcHost) {
      srcHost.innerHTML = sources.length ? sources.map(s => `
        <div class="list-item">
          <div>
            <strong>${esc(s.name)}</strong> <span class="badge badge-type">${esc(s.license || 'Check License')}</span>
            <div class="muted">${esc(s.ap_relevance || '')}</div>
            <small class="muted">Updated: ${esc(String(s.last_updated || '').slice(0, 10))} · Status: <strong>${esc(s.download_status)}</strong> · <a href="${esc(s.url)}" target="_blank" rel="noopener">Kaggle ↗</a></small>
          </div>
          <button type="button" class="btn-secondary" data-kaggle-dl="${esc(s.slug)}">Download</button>
        </div>
      `).join('') : '<p class="muted">No cataloged Kaggle sources.</p>';
    }

    const dsHost = document.getElementById('dsImportedDatasetsList');
    if (dsHost) {
      dsHost.innerHTML = datasets.length ? datasets.map(d => `
        <div class="list-item">
          <div>
            <strong>${esc(d.dataset_name)}</strong> <span class="badge ${d.source_tier === 'official' ? 'badge-active' : 'badge-type'}">${esc(d.source_tier)}</span>
            <div class="muted">${esc(d.source_name)} · Imported: ${d.imported_rows} (${d.duplicate_rows} dup skipped) · Approved: ${d.approved_rows}</div>
          </div>
          <span class="badge badge-sage">${esc(String(d.imported_at || '').slice(0, 10))}</span>
        </div>
      `).join('') : '<p class="muted">No datasets imported yet.</p>';
    }

    const logHost = document.getElementById('dsImportLogsList');
    if (logHost) {
      logHost.innerHTML = logs.length ? logs.map(l => `
        <div class="list-item">
          <div><strong>${esc(l.action)}</strong> — ${esc(l.details)}</div>
          <small class="muted">${esc(String(l.created_at || '').slice(0, 16).replace('T', ' '))}</small>
        </div>
      `).join('') : '<p class="muted">No import logs yet.</p>';
    }

    await loadHistoricalRecordsTable();
  }

  async function loadHistoricalRecordsTable() {
    const qs = new URLSearchParams({
      search: document.getElementById('histSearch')?.value || '',
      approval_status: document.getElementById('histStatusFilter')?.value || '',
      category: document.getElementById('histCatFilter')?.value || ''
    }).toString();
    const res = await api(`/api/admin/historical-records?${qs}`);
    const tbody = document.getElementById('histRecordsBody');
    if (!tbody) return;
    const rows = res.records || [];
    tbody.innerHTML = rows.length ? rows.slice(0, 80).map(r => `
      <tr>
        <td><strong>${esc(r.college_name)}</strong><br><small class="muted">${esc(r.college_id || 'Unlinked')}</small></td>
        <td><span class="badge badge-type">${esc(r.academic_year)}</span></td>
        <td>${esc(r.category)}</td>
        <td><div>${esc(r.record_summary.slice(0, 140))}${r.record_summary.length > 140 ? '…' : ''}</div><small class="muted">${esc(r.source_name)} · ${esc(r.last_verified)}</small></td>
        <td><span class="badge ${r.approval_status === 'approved' ? 'badge-active' : (r.approval_status === 'rejected' ? 'badge-archived' : 'badge-type')}">${esc(r.approval_status)}</span></td>
        <td>
          <div style="display:flex;gap:4px;flex-wrap:wrap">
            ${r.approval_status !== 'approved' ? `<button type="button" class="btn-secondary" data-hist-approve="${r.id}">Approve</button>` : ''}
            ${r.approval_status !== 'rejected' ? `<button type="button" class="btn-secondary" data-hist-reject="${r.id}">Reject</button>` : ''}
            <button type="button" class="btn-danger" data-hist-del="${r.id}">Delete</button>
          </div>
        </td>
      </tr>
    `).join('') : '<tr><td colspan="6" class="muted">No historical records match your filter.</td></tr>';
  }

  /* ---------- Downloads with Bearer Auth ---------- */
  async function downloadWithAuth(url, filename) {
    const res = await fetch(`${resolvedApiBase}${url}`, { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!res.ok) { toast('Download failed'); return; }
    const blob = await res.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  function openMobileSidebar() {
    document.getElementById('adminSidebar')?.classList.add('open');
    document.getElementById('sidebarBackdrop').hidden = false;
  }
  function closeMobileSidebar() {
    document.getElementById('adminSidebar')?.classList.remove('open');
    document.getElementById('sidebarBackdrop').hidden = true;
  }

  function askConfirm(title, message, onConfirm) {
    state.pendingConfirm = onConfirm;
    document.getElementById('confirmTitle').textContent = title;
    document.getElementById('confirmMsg').textContent = message;
    document.getElementById('confirmModal').hidden = false;
  }

  /* ---------- Event Wiring ---------- */
  function bindEvents() {
    document.getElementById('adminLoginForm')?.addEventListener('submit', async e => {
      e.preventDefault();
      const email = document.getElementById('adminEmail').value.trim();
      const password = document.getElementById('adminPassword').value;
      const errEl = document.getElementById('adminAuthError');
      const btn = document.getElementById('adminSignInBtn');
      errEl.textContent = '';
      if (btn) { btn.disabled = true; btn.textContent = 'Signing in…'; }
      try {
        const res = await api('/api/admin/login', { method: 'POST', body: JSON.stringify({ email, password }) });
        setToken(res.token, res.email);
        document.getElementById('adminPassword').value = '';
        showAuth(true);
        toast('Signed in to EduNexaAI Control Center');
        switchView('overview');
      } catch (err) {
        errEl.textContent = err.message || 'Invalid administrator credentials';
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = 'Sign In to Control Center ↗'; }
      }
    });

    document.getElementById('refreshHealthBtn')?.addEventListener('click', loadSystemStatus);

    document.getElementById('adminLogoutBtn')?.addEventListener('click', () => {
      setToken('');
      showAuth(false);
      toast('Signed out of Administrator portal');
    });

    document.getElementById('collapseSidebarBtn')?.addEventListener('click', () => {
      document.getElementById('adminAppShell')?.classList.toggle('collapsed');
    });
    document.getElementById('openSidebarBtn')?.addEventListener('click', openMobileSidebar);
    document.getElementById('closeSidebarBtn')?.addEventListener('click', closeMobileSidebar);
    document.getElementById('sidebarBackdrop')?.addEventListener('click', closeMobileSidebar);
    document.getElementById('refreshAllBtn')?.addEventListener('click', () => loadActiveViewData(state.activeView));

    // Global click delegation
    document.addEventListener('click', async e => {
      const nav = e.target.closest('[data-admin-view]');
      if (nav) { switchView(nav.dataset.adminView); return; }

      const viewCol = e.target.closest('[data-view-col]');
      if (viewCol) { await openViewCollege(viewCol.dataset.viewCol); return; }

      const editCol = e.target.closest('[data-edit-col]');
      if (editCol) { await openCollegeForm('edit', editCol.dataset.editCol); return; }

      const delCol = e.target.closest('[data-del-col]');
      if (delCol) {
        const cid = delCol.dataset.delCol;
        const col = state.colleges.find(c => c.college_id === cid);
        const isHard = col && col.status === 'archived';
        askConfirm(
          isHard ? 'Permanently Delete College?' : 'Archive College?',
          isHard ? `Permanently delete ${col.college_name} and all its courses from SQLite?` : `Archive ${col ? col.college_name : cid}? Archived colleges are hidden from student search.`,
          async () => {
            await api(`/api/admin/colleges/${encodeURIComponent(cid)}?hard=${isHard}`, { method: 'DELETE' });
            toast(isHard ? 'College permanently deleted' : 'College archived');
            await loadColleges();
          }
        );
        return;
      }

      const editCr = e.target.closest('[data-edit-course]');
      if (editCr) {
        const co = state.courses.find(x => String(x.id) === editCr.dataset.editCourse);
        if (!co) return;
        document.getElementById('courseModalTitle').textContent = 'Edit Course';
        document.getElementById('crId').value = co.id;
        document.getElementById('crCollege').value = co.college_id;
        document.getElementById('crLevel').value = co.course_level || 'UG';
        document.getElementById('crName').value = co.course_name || '';
        document.getElementById('crSpec').value = co.specialization || '';
        document.getElementById('crDuration').value = co.duration || '';
        document.getElementById('crTuition').value = co.tuition_fee || '';
        document.getElementById('crIntake').value = co.seat_intake || '';
        document.getElementById('crAvgPkg').value = co.average_package || '';
        document.getElementById('crAdm').value = co.admission_process || '';
        document.getElementById('crElig').value = co.eligibility || '';
        document.getElementById('crSource').value = co.source_url || '';
        document.getElementById('crStatus').value = (co.verification_status === 'Source Available' ? 'Officially Published' : (co.verification_status === 'Not Yet Verified' ? 'Not Found' : co.verification_status)) || 'Officially Published';
        document.getElementById('courseFormModal').hidden = false;
        return;
      }

      const delCr = e.target.closest('[data-del-course]');
      if (delCr) {
        const id = delCr.dataset.delCourse;
        askConfirm('Delete Course?', 'Remove this course permanently from the database?', async () => {
          await api(`/api/admin/courses/${id}`, { method: 'DELETE' });
          toast('Course deleted');
          await loadCourses();
        });
        return;
      }

      const editKb = e.target.closest('[data-edit-kb]');
      if (editKb) {
        const k = state.knowledge.find(x => String(x.id) === editKb.dataset.editKb);
        if (!k) return;
        document.getElementById('kbFormTitle').textContent = `Edit Knowledge Entry #${k.id}`;
        document.getElementById('kbEditId').value = k.id;
        document.getElementById('kbPattern').value = k.question_pattern;
        document.getElementById('kbIntent').value = k.intent;
        document.getElementById('kbAnswerEn').value = k.answer_en;
        document.getElementById('kbAnswerTe').value = k.answer_te || '';
        document.getElementById('kbSourceUrl').value = k.source_url || '';
        document.getElementById('kbStatus').value = k.verification_status || 'Officially Verified';
        document.getElementById('kbCancelEditBtn').hidden = false;
        return;
      }

      const delKb = e.target.closest('[data-del-kb]');
      if (delKb) {
        await api(`/api/admin/knowledge/${delKb.dataset.delKb}`, { method: 'DELETE' });
        toast('Knowledge entry deleted');
        await loadKnowledgeBase();
        return;
      }

      const toggleStu = e.target.closest('[data-toggle-stu]');
      if (toggleStu) {
        const email = toggleStu.dataset.toggleStu;
        const nextStatus = toggleStu.dataset.nextStatus;
        await api(`/api/admin/students/${encodeURIComponent(email)}/status`, {
          method: 'PATCH',
          body: JSON.stringify({ status: nextStatus })
        });
        toast(`Account ${email} set to ${nextStatus}`);
        await loadStudents();
        return;
      }

      const createKb = e.target.closest('[data-create-kb-from]');
      if (createKb) {
        switchView('knowledge');
        document.getElementById('kbPattern').value = createKb.dataset.createKbFrom;
        document.getElementById('kbAnswerEn').focus();
        return;
      }

      const promoteInt = e.target.closest('[data-promote-intent]');
      if (promoteInt) {
        switchView('intents');
        document.getElementById('intentPatternInput').value = promoteInt.dataset.promoteIntent;
        return;
      }

      const kaggleDl = e.target.closest('[data-kaggle-dl]');
      if (kaggleDl) {
        const slug = kaggleDl.dataset.kaggleDl;
        const res = await api('/api/admin/datasets/download', { method: 'POST', body: JSON.stringify({ slug }) });
        toast(res.downloaded ? `Downloaded ${slug}` : `Download skipped: ${res.reason}`);
        await loadDatasetsManagement();
        return;
      }

      const histApp = e.target.closest('[data-hist-approve]');
      if (histApp) {
        await api(`/api/admin/historical-records/${histApp.dataset.histApprove}/status`, { method: 'PATCH', body: JSON.stringify({ approval_status: 'approved' }) });
        toast('Record approved and active in chatbot fallback');
        await loadDatasetsManagement();
        return;
      }

      const histRej = e.target.closest('[data-hist-reject]');
      if (histRej) {
        await api(`/api/admin/historical-records/${histRej.dataset.histReject}/status`, { method: 'PATCH', body: JSON.stringify({ approval_status: 'rejected' }) });
        toast('Record rejected');
        await loadDatasetsManagement();
        return;
      }

      const histDel = e.target.closest('[data-hist-del]');
      if (histDel) {
        await api(`/api/admin/historical-records/${histDel.dataset.histDel}`, { method: 'DELETE' });
        toast('Historical record deleted');
        await loadDatasetsManagement();
        return;
      }

      if (e.target.closest('[data-close-college-modal]')) { document.getElementById('collegeFormModal').hidden = true; return; }
      if (e.target.closest('[data-close-course-modal]')) { document.getElementById('courseFormModal').hidden = true; return; }
      if (e.target.closest('[data-close-view-modal]')) { document.getElementById('viewCollegeModal').hidden = true; return; }
      if (e.target.closest('[data-close-li-modal]')) { document.getElementById('liveIntelInspectModal').hidden = true; return; }
      if (e.target.closest('[data-close-confirm]')) { document.getElementById('confirmModal').hidden = true; state.pendingConfirm = null; return; }

      const liRef = e.target.closest('[data-li-refresh-col]');
      if (liRef) {
        const cid = liRef.dataset.liRefreshCol;
        liRef.disabled = true;
        liRef.textContent = 'Running…';
        try {
          const r = await api(`/api/admin/research-college/${encodeURIComponent(cid)}`, { method: 'POST' });
          toast(`${cid}: updated ${r.records_updated} records (${r.sources_succeeded}/${r.sources_checked} sources OK)`);
          await loadLiveIntelligence();
        } finally { liRef.disabled = false; liRef.textContent = '↻ Refresh'; }
        return;
      }

      const liIns = e.target.closest('[data-li-inspect-col]');
      if (liIns) { await openLiveIntelInspector(liIns.dataset.liInspectCol); return; }

      const liAct = e.target.closest('[data-li-act]');
      if (liAct) {
        const act = liAct.dataset.liAct;
        const id = liAct.dataset.liId;
        await api(`/api/admin/live-intel/${id}`, { method: 'PATCH', body: JSON.stringify({ action: act }) });
        toast(`Record #${id} -> ${act}`);
        if (state.inspectedLiveCollegeId && !document.getElementById('liveIntelInspectModal').hidden) {
          await openLiveIntelInspector(state.inspectedLiveCollegeId);
        }
        await loadLiveIntelligence();
        return;
      }

      const candBtn = e.target.closest('[data-cand-status]');
      if (candBtn) {
        await api(`/api/admin/training-candidates/${candBtn.dataset.candStatus}`, { method: 'PATCH', body: JSON.stringify({ approval_status: candBtn.dataset.val }) });
        toast(`Candidate marked ${candBtn.dataset.val}`);
        await loadAiManagement();
        return;
      }

      const rbBtn = e.target.closest('[data-rollback-ver]');
      if (rbBtn) {
        const ver = rbBtn.dataset.rollbackVer;
        await api(`/api/admin/model/rollback/${encodeURIComponent(ver)}`, { method: 'POST' });
        toast(`Rolled back active model to ${ver}`);
        await loadAiManagement();
        return;
      }
    });

    document.getElementById('confirmOkBtn')?.addEventListener('click', async () => {
      document.getElementById('confirmModal').hidden = true;
      if (typeof state.pendingConfirm === 'function') {
        const fn = state.pendingConfirm;
        state.pendingConfirm = null;
        await fn();
      }
    });

    // College Directory Controls
    ['colSearch', 'colTypeFilter', 'colStatusFilter'].forEach(id => {
      document.getElementById(id)?.addEventListener('input', () => { state.collegePage = 1; loadColleges(); });
      document.getElementById(id)?.addEventListener('change', () => { state.collegePage = 1; loadColleges(); });
    });
    document.getElementById('colSortSelect')?.addEventListener('change', renderCollegesDirectory);
    document.getElementById('toggleColViewBtn')?.addEventListener('click', e => {
      state.collegeViewMode = state.collegeViewMode === 'table' ? 'cards' : 'table';
      e.currentTarget.textContent = state.collegeViewMode === 'table' ? '⊞ Cards View' : '☰ Table View';
      renderCollegesDirectory();
    });
    document.getElementById('openAddCollegeBtn')?.addEventListener('click', () => openCollegeForm('create'));

    // Logo Upload Preview & Removal
    document.getElementById('cfLogoFile')?.addEventListener('change', e => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      if (!['image/jpeg', 'image/png', 'image/webp'].includes(f.type)) {
        toast('Only JPG, PNG, or WebP images are supported');
        e.target.value = '';
        return;
      }
      state.pendingLogoFile = f;
      state.removeLogoFlag = false;
      const reader = new FileReader();
      reader.onload = () => {
        document.getElementById('cfLogoPreview').innerHTML = `<img src="${reader.result}" alt="Preview">`;
      };
      reader.readAsDataURL(f);
    });
    document.getElementById('cfRemoveLogoBtn')?.addEventListener('click', () => {
      state.pendingLogoFile = null;
      state.removeLogoFlag = true;
      document.getElementById('cfLogoFile').value = '';
      document.getElementById('cfLogoPreview').textContent = 'CL';
    });

    // Save College Form (Create / Edit + Logo Upload)
    document.getElementById('collegeForm')?.addEventListener('submit', async e => {
      e.preventDefault();
      const mode = document.getElementById('cfMode').value;
      const cid = document.getElementById('cfId').value.trim().toUpperCase();
      const latVal = document.getElementById('cfLat').value.trim();
      const lngVal = document.getElementById('cfLng').value.trim();

      const payload = {
        college_id: cid,
        college_name: document.getElementById('cfName').value.trim(),
        college_type: document.getElementById('cfType').value,
        affiliation: document.getElementById('cfAffiliation').value.trim(),
        established_year: document.getElementById('cfEstYear').value.trim(),
        official_website: document.getElementById('cfWebsite').value.trim(),
        description: document.getElementById('cfDescription').value.trim(),
        state: document.getElementById('cfState').value.trim(),
        district: document.getElementById('cfDistrict').value.trim(),
        city_place: document.getElementById('cfCity').value.trim(),
        address: document.getElementById('cfAddress').value.trim(),
        latitude: latVal !== '' ? Number(latVal) : null,
        longitude: lngVal !== '' ? Number(lngVal) : null,
        admission_portal_name: document.getElementById('cfAdmPortalName')?.value.trim() || '',
        admission_portal_url: document.getElementById('cfAdmPortalUrl')?.value.trim() || '',
        fee_note: document.getElementById('cfFeeNote').value.trim(),
        fee_status: document.getElementById('cfFeeStatus').value,
        hostel_available: document.getElementById('cfHostelAvailable')?.value.trim() || 'Verify hostel notice on official portal',
        hostel_note: document.getElementById('cfHostelNote')?.value.trim() || '',
        hostel_status: document.getElementById('cfHostelStatus')?.value || 'Not Found',
        placement_status: document.getElementById('cfPlaceStatus')?.value || 'Not Found',
        nirf_rank: document.getElementById('cfNirfRank')?.value.trim() || '',
        source_name: document.getElementById('cfSourceName')?.value.trim() || '',
        placement_note: document.getElementById('cfPlaceNote').value.trim(),
        source_url: document.getElementById('cfSourceUrl').value.trim()
      };

      if (mode === 'create' && document.getElementById('cfCourseName').value.trim()) {
        payload.initial_course = {
          degree_programme: document.getElementById('cfDegreeProg').value,
          course_level: document.getElementById('cfDegreeProg').value,
          course_name: document.getElementById('cfCourseName').value.trim(),
          specialization: document.getElementById('cfBranch').value.trim(),
          duration: document.getElementById('cfCourseDuration')?.value.trim() || '',
          eligibility: document.getElementById('cfEligibility').value.trim(),
          admission_process: document.getElementById('cfAdmProcess').value.trim(),
          entrance_exams: document.getElementById('cfExams').value.trim(),
          seat_intake: document.getElementById('cfSeatIntake').value.trim(),
          tuition_fee: document.getElementById('cfTuition').value.trim(),
          hostel_fee: document.getElementById('cfHostelFee').value.trim(),
          mess_fee: document.getElementById('cfMessFee').value.trim(),
          other_charges: document.getElementById('cfOtherCharges').value.trim(),
          academic_year: document.getElementById('cfAcadYear').value.trim(),
          fee_source_url: document.getElementById('cfFeeUrl').value.trim(),
          placement_stats: document.getElementById('cfPlaceStat').value.trim(),
          average_package: document.getElementById('cfAvgPkg').value.trim(),
          highest_package: document.getElementById('cfHighPkg').value.trim(),
          placement_year: document.getElementById('cfPlaceYear').value.trim(),
          internship_info: document.getElementById('cfIntern').value.trim(),
          placement_source_url: document.getElementById('cfSourceUrl').value.trim()
        };
      }

      try {
        if (mode === 'create') {
          await api('/api/admin/colleges', { method: 'POST', body: JSON.stringify(payload) });
        } else {
          await api(`/api/admin/colleges/${encodeURIComponent(cid)}`, { method: 'PUT', body: JSON.stringify(payload) });
        }

        if (state.pendingLogoFile) {
          const fd = new FormData();
          fd.append('file', state.pendingLogoFile);
          await api(`/api/admin/colleges/${encodeURIComponent(cid)}/logo`, { method: 'POST', body: fd });
        } else if (state.removeLogoFlag && mode === 'edit') {
          await api(`/api/admin/colleges/${encodeURIComponent(cid)}/logo`, { method: 'DELETE' });
        }

        document.getElementById('collegeFormModal').hidden = true;
        toast(mode === 'create' ? `College ${cid} created and saved` : `College ${cid} updated`);
        await loadColleges();
      } catch (err) {
        toast(`Save failed: ${err.message}`);
      }
    });

    // CSV Import / Export
    document.getElementById('csvImportInput')?.addEventListener('change', async e => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      const fd = new FormData();
      fd.append('file', f);
      try {
        const res = await api('/api/admin/colleges/import-csv', { method: 'POST', body: fd });
        toast(`Imported ${res.added_colleges} colleges and ${res.added_courses} courses`);
        await loadColleges();
      } catch (err) {
        toast(`Import failed: ${err.message}`);
      } finally {
        e.target.value = '';
      }
    });
    document.getElementById('exportCollegesBtn')?.addEventListener('click', () => downloadWithAuth('/api/admin/colleges/export-csv', 'edunexa_colleges_export.csv'));
    document.getElementById('repExportColleges')?.addEventListener('click', () => downloadWithAuth('/api/admin/colleges/export-csv', 'edunexa_colleges_export.csv'));
    document.getElementById('exportConvBtn')?.addEventListener('click', () => downloadWithAuth('/api/admin/conversations/export', 'edunexa_conversations.csv'));
    document.getElementById('repExportConversations')?.addEventListener('click', () => downloadWithAuth('/api/admin/conversations/export', 'edunexa_conversations.csv'));

    // Course Form
    document.getElementById('courseCollegeFilter')?.addEventListener('change', loadCourses);
    document.getElementById('courseSearchInput')?.addEventListener('input', renderCoursesTable);
    document.getElementById('openAddCourseBtn')?.addEventListener('click', () => {
      document.getElementById('courseModalTitle').textContent = 'Add Course';
      document.getElementById('courseForm').reset();
      document.getElementById('crId').value = '';
      document.getElementById('courseFormModal').hidden = false;
    });
    document.getElementById('courseForm')?.addEventListener('submit', async e => {
      e.preventDefault();
      const id = document.getElementById('crId').value;
      const payload = {
        college_id: document.getElementById('crCollege').value,
        course_level: document.getElementById('crLevel').value,
        course_name: document.getElementById('crName').value.trim(),
        specialization: document.getElementById('crSpec').value.trim(),
        duration: document.getElementById('crDuration')?.value.trim() || '',
        tuition_fee: document.getElementById('crTuition').value.trim(),
        seat_intake: document.getElementById('crIntake').value.trim(),
        average_package: document.getElementById('crAvgPkg').value.trim(),
        admission_process: document.getElementById('crAdm').value.trim(),
        eligibility: document.getElementById('crElig').value.trim(),
        source_url: document.getElementById('crSource').value.trim(),
        verification_status: document.getElementById('crStatus').value
      };
      try {
        if (id) await api(`/api/admin/courses/${id}`, { method: 'PUT', body: JSON.stringify(payload) });
        else await api('/api/admin/courses', { method: 'POST', body: JSON.stringify(payload) });
        document.getElementById('courseFormModal').hidden = true;
        toast(id ? 'Course updated' : 'Course added');
        await loadCourses();
      } catch (err) {
        toast(`Failed: ${err.message}`);
      }
    });

    // AI / Intent / Knowledge / Retrain
    document.getElementById('intentAddForm')?.addEventListener('submit', async e => {
      e.preventDefault();
      const intent = document.getElementById('intentSelect').value;
      const pattern = document.getElementById('intentPatternInput').value.trim();
      if (!intent || !pattern) return;
      await api('/api/admin/dataset/add', { method: 'POST', body: JSON.stringify({ intent, pattern }) });
      document.getElementById('intentPatternInput').value = '';
      toast(`Added pattern to ${intent}`);
      await loadAiManagement();
    });

    document.getElementById('kbForm')?.addEventListener('submit', async e => {
      e.preventDefault();
      const editId = document.getElementById('kbEditId').value;
      const payload = {
        question_pattern: document.getElementById('kbPattern').value.trim(),
        intent: document.getElementById('kbIntent').value,
        answer_en: document.getElementById('kbAnswerEn').value.trim(),
        answer_te: document.getElementById('kbAnswerTe').value.trim(),
        source_url: document.getElementById('kbSourceUrl').value.trim(),
        verification_status: document.getElementById('kbStatus').value
      };
      if (editId) await api(`/api/admin/knowledge/${editId}`, { method: 'PUT', body: JSON.stringify(payload) });
      else await api('/api/admin/knowledge', { method: 'POST', body: JSON.stringify(payload) });
      document.getElementById('kbForm').reset();
      document.getElementById('kbEditId').value = '';
      document.getElementById('kbFormTitle').textContent = 'Add Verified Knowledge Entry (Live Immediately)';
      document.getElementById('kbCancelEditBtn').hidden = true;
      toast('Knowledge entry saved — active immediately in student chatbot!');
      await loadKnowledgeBase();
    });

    document.getElementById('kbCancelEditBtn')?.addEventListener('click', () => {
      document.getElementById('kbForm').reset();
      document.getElementById('kbEditId').value = '';
      document.getElementById('kbFormTitle').textContent = 'Add Verified Knowledge Entry (Live Immediately)';
      document.getElementById('kbCancelEditBtn').hidden = true;
    });

    document.getElementById('retrainModelBtn')?.addEventListener('click', async e => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = 'Training…';
      try {
        const res = await api('/api/admin/model/retrain', { method: 'POST' });
        toast(`ML Model retrained! Held-out accuracy: ${(res.held_out_metrics.accuracy * 100).toFixed(2)}%`);
        await loadAiManagement();
      } catch (err) {
        toast(`Retrain error: ${err.message}`);
      } finally {
        btn.disabled = false;
        btn.textContent = '⚡ Retrain ML Model Now';
      }
    });

    // Live All-College Intelligence & Candidate Queue events
    document.getElementById('liSearchInput')?.addEventListener('input', renderLiveIntelMatrix);
    document.getElementById('liResearchAllBtn')?.addEventListener('click', async e => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = 'Researching All Colleges…';
      try {
        const res = await api('/api/admin/research-all-colleges', { method: 'POST' });
        toast(`Researched ${res.colleges_researched} colleges — updated ${res.total_records_updated} live records`);
        await loadLiveIntelligence();
      } catch (err) {
        toast(`All-college research failed: ${err.message}`);
      } finally {
        btn.disabled = false;
        btn.textContent = '↻ Research All Colleges Now';
      }
    });
    document.getElementById('liExportCsvBtn')?.addEventListener('click', () => downloadWithAuth('/api/admin/export-college-intel', 'edunexa_live_college_intel.csv'));
    document.getElementById('liSchedulesBar')?.addEventListener('change', async e => {
      const sel = e.target.closest('.li-sch-sel');
      if (!sel) return;
      const cat = sel.dataset.schCat;
      await api(`/api/admin/refresh-schedules/${encodeURIComponent(cat)}`, { method: 'PATCH', body: JSON.stringify({ frequency: sel.value, enabled: 1 }) });
      toast(`Schedule for ${cat} set to ${sel.value}`);
    });
    document.getElementById('liAddSourceForm')?.addEventListener('submit', async e => {
      e.preventDefault();
      const cid = document.getElementById('liSourceCid').value;
      const category = document.getElementById('liSourceCategory').value;
      const url = document.getElementById('liSourceUrlInput').value.trim();
      await api(`/api/admin/college-sources/${encodeURIComponent(cid)}`, { method: 'POST', body: JSON.stringify({ category, url, source_type: 'admin_custom', priority: 1 }) });
      document.getElementById('liSourceUrlInput').value = '';
      toast(`Added source URL for ${cid}`);
      await openLiveIntelInspector(cid);
    });
    document.getElementById('liModalRefreshColBtn')?.addEventListener('click', async () => {
      const cid = state.inspectedLiveCollegeId;
      if (!cid) return;
      await api(`/api/admin/research-college/${encodeURIComponent(cid)}`, { method: 'POST' });
      toast(`Refreshed ${cid} live sources`);
      await openLiveIntelInspector(cid);
      await loadLiveIntelligence();
    });
    document.getElementById('candidateQueueForm')?.addEventListener('submit', async e => {
      e.preventDefault();
      const query_text = document.getElementById('candQueryInput').value.trim();
      const suggested_intent = document.getElementById('candIntentSelect').value;
      if (!query_text) return;
      await api('/api/admin/training-candidates', { method: 'POST', body: JSON.stringify({ query_text, suggested_intent, source: 'admin' }) });
      document.getElementById('candQueryInput').value = '';
      toast('Candidate queued for approval');
      await loadAiManagement();
    });

    // Student & Conversation filters
    ['stuSearch', 'stuStatusFilter'].forEach(id => {
      document.getElementById(id)?.addEventListener('input', loadStudents);
      document.getElementById(id)?.addEventListener('change', loadStudents);
    });
    ['convSearch', 'convIntentFilter', 'convDateFrom', 'convFbFilter', 'convUnansweredOnly'].forEach(id => {
      document.getElementById(id)?.addEventListener('input', loadConversations);
      document.getElementById(id)?.addEventListener('change', loadConversations);
    });

    // Dataset Management & Historical Validation events
    ['histSearch', 'histStatusFilter', 'histCatFilter'].forEach(id => {
      document.getElementById(id)?.addEventListener('input', loadHistoricalRecordsTable);
      document.getElementById(id)?.addEventListener('change', loadHistoricalRecordsTable);
    });
    document.getElementById('dsRefreshResearchBtn')?.addEventListener('click', async () => {
      const res = await api('/api/admin/datasets/research', { method: 'POST' });
      toast(`Kaggle catalog checked (${res.count} datasets evaluated)`);
      await loadDatasetsManagement();
    });
    document.getElementById('dsRetrainBtn')?.addEventListener('click', () => document.getElementById('retrainModelBtn')?.click());

    document.getElementById('dsPreviewBtn')?.addEventListener('click', async () => {
      const f = document.getElementById('dsFileInput')?.files?.[0];
      if (!f) { toast('Please select a CSV or JSON file first'); return; }
      const fd = new FormData();
      fd.append('file', f);
      const qs = new URLSearchParams({
        source_name: document.getElementById('dsSourceNameInput')?.value.trim() || 'Uploaded Dataset',
        source_url: document.getElementById('dsSourceUrlInput')?.value.trim() || '',
        academic_year: document.getElementById('dsAcadYearInput')?.value.trim() || '2024-25'
      }).toString();
      try {
        const res = await api(`/api/admin/datasets/preview?${qs}`, { method: 'POST', body: fd });
        const box = document.getElementById('dsPreviewBox');
        if (box) {
          box.hidden = false;
          box.innerHTML = `
            <h4>Preview Validation (${esc(res.file_format.toUpperCase())})</h4>
            <p class="muted" style="margin-bottom:8px">Total Rows: <strong>${res.total_rows}</strong> · Valid New Rows: <strong style="color:var(--sage)">${res.valid_count}</strong> · Duplicates Skipped: <strong>${res.duplicate_count}</strong> · Invalid/Missing: <strong style="color:var(--pink)">${res.invalid_count}</strong></p>
            ${(res.preview_rows || []).slice(0, 5).map(r => `<div class="list-item"><div><strong>${esc(r.college_name || r.intent)}</strong> (${esc(r.academic_year)}) — ${esc(r.record_summary || (r.patterns || []).join(', '))}</div><span class="badge badge-active">Valid</span></div>`).join('')}
            ${(res.duplicate_rows || []).slice(0, 3).map(d => `<div class="list-item"><div><strong>Duplicate:</strong> ${esc(d.college_name || '')} (${esc(d.academic_year || '')}) — ${esc(d.reason)}</div><span class="badge badge-type">Duplicate</span></div>`).join('')}
            ${(res.invalid_rows || []).slice(0, 3).map(v => `<div class="list-item"><div><strong>Row ${v.row}:</strong> ${esc(v.reason)}</div><span class="badge badge-archived">Invalid</span></div>`).join('')}
          `;
        }
      } catch (err) {
        toast(`Preview failed: ${err.message}`);
      }
    });

    document.getElementById('dsImportForm')?.addEventListener('submit', async e => {
      e.preventDefault();
      const f = document.getElementById('dsFileInput')?.files?.[0];
      if (!f) { toast('Please select a CSV or JSON file to import'); return; }
      const fd = new FormData();
      fd.append('file', f);
      const tier = document.getElementById('dsSourceTierSelect')?.value || 'kaggle_supporting';
      const qs = new URLSearchParams({
        dataset_name: document.getElementById('dsNameInput')?.value.trim() || f.name,
        source_name: document.getElementById('dsSourceNameInput')?.value.trim() || 'Uploaded Dataset',
        source_url: document.getElementById('dsSourceUrlInput')?.value.trim() || '',
        source_tier: tier,
        academic_year: document.getElementById('dsAcadYearInput')?.value.trim() || '2024-25',
        auto_approve: tier !== 'kaggle_supporting' ? 'true' : 'false'
      }).toString();
      try {
        const res = await api(`/api/admin/datasets/import?${qs}`, { method: 'POST', body: fd });
        toast(`Imported ${res.imported_rows} records (${res.duplicate_rows_skipped} duplicates skipped)!`);
        document.getElementById('dsImportForm').reset();
        const box = document.getElementById('dsPreviewBox');
        if (box) box.hidden = true;
        await loadDatasetsManagement();
      } catch (err) {
        toast(`Import failed: ${err.message}`);
      }
    });
  }

  bindEvents();
  (async function bootAdmin() {
    if (!getToken()) {
      showAuth(false);
      return;
    }
    try {
      await api('/api/admin/me');
      showAuth(true);
      switchView('overview');
    } catch (_) {
      setToken('');
      showAuth(false);
    }
  })();
})();
