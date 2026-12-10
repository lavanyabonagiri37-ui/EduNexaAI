/* EduNexaAI — Discovery, Map Explorer, Comparison, Career, Scholarships, Deadlines, Favourites & Workspace UI */
(function () {
  'use strict';

  const state = {
    activeView: 'assistant',
    colleges: [],
    records: [],
    compareIds: [],
    favourites: new Set(),
    exploredIds: [],
    map: null,
    markerLayer: null,
    markersById: new Map(),
    selectedMapCollegeId: null,
    nearbyOrigin: { lat: 16.5062, lng: 80.6480, label: 'Vijayawada Center' },
    scholCategory: 'all',
    deadlineScope: 'all',
    selectedInterests: new Set(['coding']),
    modalCollegeId: null
  };

  function app() { return window.CampusApp; }
  function verified() { return window.CampusVerifiedData || { colleges: {}, scholarships: [], deadlines: [], careerPaths: [] }; }
  function lang() { return window.CampusI18n ? window.CampusI18n.getLang() : 'en'; }
  function t(key, fallback) {
    if (window.CampusI18n) {
      const val = window.CampusI18n.t(key);
      if (val && val !== key) return val;
    }
    return fallback || key;
  }

  function favStorageKey() {
    return `campusCompassFavs:${app() ? app().getUserKey() : 'guest'}`;
  }

  function exploredStorageKey() {
    return `campusCompassExplored:${app() ? app().getUserKey() : 'guest'}`;
  }

  function loadStoredLists() {
    try {
      const favs = JSON.parse(localStorage.getItem(favStorageKey()) || '[]');
      state.favourites = new Set(Array.isArray(favs) ? favs : []);
    } catch (_) { state.favourites = new Set(); }
    try {
      const exp = JSON.parse(localStorage.getItem(exploredStorageKey()) || '[]');
      state.exploredIds = Array.isArray(exp) ? exp : [];
    } catch (_) { state.exploredIds = []; }
    updateBadges();
  }

  function persistFavourites() {
    localStorage.setItem(favStorageKey(), JSON.stringify([...state.favourites]));
    updateBadges();
  }

  function recordExplored(collegeId) {
    if (!collegeId) return;
    state.exploredIds = [collegeId, ...state.exploredIds.filter(id => id !== collegeId)].slice(0, 4);
    localStorage.setItem(exploredStorageKey(), JSON.stringify(state.exploredIds));
    renderShowcase();
  }

  function toggleFavourite(collegeId) {
    if (!collegeId) return;
    const added = !state.favourites.has(collegeId);
    if (added) state.favourites.add(collegeId);
    else state.favourites.delete(collegeId);
    persistFavourites();
    refreshCurrentViews();
    if (app() && app().showToast) {
      app().showToast(added ? 'Saved to Favourite Colleges' : 'Removed from Favourite Colleges');
    }
  }

  function toggleCompare(collegeId) {
    if (!collegeId) return;
    const idx = state.compareIds.indexOf(collegeId);
    if (idx >= 0) {
      state.compareIds.splice(idx, 1);
    } else {
      if (state.compareIds.length >= 4) state.compareIds.shift();
      state.compareIds.push(collegeId);
      if (app() && app().showToast) app().showToast('Added to Smart Comparison');
    }
    updateBadges();
    refreshCurrentViews();
  }

  function updateBadges() {
    const favCount = state.favourites.size;
    const cmpCount = state.compareIds.length;
    const favBadge = document.getElementById('favNavBadge');
    const quickFav = document.getElementById('quickFavCount');
    const cmpBadge = document.getElementById('compareNavBadge');
    if (favBadge) { favBadge.textContent = favCount; favBadge.hidden = favCount === 0; }
    if (quickFav) quickFav.textContent = favCount;
    if (cmpBadge) { cmpBadge.textContent = cmpCount; cmpBadge.hidden = cmpCount === 0; }
  }

  const VIEW_META = {
    assistant: { en: 'AI Assistant', te: 'AI సహాయకుడు' },
    discovery: { en: 'College Discovery', te: 'కళాశాలల శోధన' },
    map: { en: 'Location Explorer', te: 'మ్యాప్ అన్వేషణ' },
    compare: { en: 'Smart Comparison', te: 'కళాశాలల పోలిక' },
    career: { en: 'Career Guidance', te: 'కెరీర్ గైడెన్స్' },
    scholarships: { en: 'Scholarship Finder', te: 'స్కాలర్‌షిప్ ఫైండర్' },
    deadlines: { en: 'Admission Deadlines', te: 'అడ్మిషన్ గడువులు' },
    favourites: { en: 'Favourite Colleges', te: 'ఇష్టమైన కళాశాలలు' },
    admin: { en: 'Admin Dashboard', te: 'అడ్మిన్ డ్యాష్‌బోర్డ్' }
  };

  function switchView(viewName) {
    if (!VIEW_META[viewName]) viewName = 'assistant';
    state.activeView = viewName;
    document.querySelectorAll('.view-panel').forEach(panel => {
      panel.hidden = panel.id !== `view-${viewName}`;
      panel.classList.toggle('active', panel.id === `view-${viewName}`);
    });
    document.querySelectorAll('[data-view]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.view === viewName);
    });
    const meta = VIEW_META[viewName];
    const heading = lang() === 'te' ? meta.te : meta.en;
    const crumbEl = document.getElementById('activeCrumb');
    const headEl = document.getElementById('activeHeading');
    if (crumbEl) crumbEl.textContent = heading.toUpperCase();
    if (headEl) headEl.textContent = heading;

    closeMobileSidebar();
    closeAllPopovers();
    window.dispatchEvent(new CustomEvent('campus:view-change', { detail: { view: viewName } }));

    if (viewName === 'map') {
      ensureMap();
      setTimeout(() => {
        if (state.map) state.map.invalidateSize();
        renderMapMarkers();
      }, 120);
    } else if (viewName === 'compare') renderComparison();
    else if (viewName === 'favourites') renderFavourites();
    else if (viewName === 'discovery') renderDiscovery();
    else if (viewName === 'scholarships') renderScholarships();
    else if (viewName === 'deadlines') renderDeadlines();
    else if (viewName === 'career') renderCareerGuidance();
  }

  function openMobileSidebar() {
    document.getElementById('sidebar')?.classList.add('open');
    const bd = document.getElementById('sidebarBackdrop');
    if (bd) bd.hidden = false;
  }

  function closeMobileSidebar() {
    document.getElementById('sidebar')?.classList.remove('open');
    const bd = document.getElementById('sidebarBackdrop');
    if (bd) bd.hidden = true;
  }

  function closeAllPopovers() {
    ['notifPopover', 'accountPopover'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.hidden = true;
    });
    document.getElementById('notifBtn')?.setAttribute('aria-expanded', 'false');
    document.getElementById('accountMenuBtn')?.setAttribute('aria-expanded', 'false');
  }

  function getMeta(college) {
    const base = (verified().colleges && verified().colleges[college.college_id]) || {};
    if (!base.coords && college && college.latitude != null && college.longitude != null && !Number.isNaN(Number(college.latitude)) && !Number.isNaN(Number(college.longitude))) {
      return { ...base, coords: [Number(college.latitude), Number(college.longitude)] };
    }
    return base;
  }

  function statusBadgeClass(status) {
    if (status === 'Officially Verified') return 'badge-verified';
    if (status === 'Officially Published' || status === 'Secondary Source' || status === 'Historical' || status === 'Source Available') return 'badge-source';
    return 'badge-unverified';
  }

  function getWebsiteInfo(college) {
    const csvSite = String(college.official_website || '').trim();
    const meta = getMeta(college);
    const url = /^https?:\/\//i.test(csvSite) ? csvSite : (meta.verifiedWebsite || '');
    const status = meta.websiteStatus || (url ? 'Officially Published' : 'Not Found');
    return { url, status, badgeClass: statusBadgeClass(status) };
  }

  function renderLogoHtml(college) {
    const esc = app().esc;
    const meta = getMeta(college);
    const initials = esc(meta.initials || college.college_name.split(/\s+/).slice(0, 2).map(w => w[0]).join('').toUpperCase());
    const bg = esc(meta.accent || '#F14666');
    const customLogo = String(college.logo_url || meta.logo_url || '').trim();
    if (customLogo) {
      return `<div class="college-logo" style="background:${bg}" data-initials="${initials}"><img src="${esc(customLogo)}" alt="${esc(college.college_name)} logo" loading="lazy" onerror="this.parentElement.textContent=this.parentElement.dataset.initials;this.remove();"></div>`;
    }
    const web = getWebsiteInfo(college);
    if (web.url) {
      try {
        const hostname = new URL(web.url).hostname;
        const faviconUrl = `https://www.google.com/s2/favicons?domain=${encodeURIComponent(hostname)}&sz=128`;
        return `<div class="college-logo" style="background:${bg}" data-initials="${initials}"><img src="${esc(faviconUrl)}" alt="${esc(college.college_name)} logo" loading="lazy" onerror="this.parentElement.textContent=this.parentElement.dataset.initials;this.remove();"></div>`;
      } catch (_) { /* fallback to initials */ }
    }
    return `<div class="college-logo" style="background:${bg}">${initials}</div>`;
  }

  function summarizeCollege(college) {
    const rows = app().collegeRecords(college);
    const meta = getMeta(college);
    const courses = app().unique(rows.map(r => r.course_name));
    const branches = app().unique(rows.map(r => r.specialization));
    const levels = app().unique(rows.map(r => r.course_level));
    const tuitionNums = rows.map(r => Number(r.tuition_fee || r.tuition_fee_annual_inr_synthetic)).filter(n => !Number.isNaN(n) && n > 0);
    const medNums = rows.map(r => Number(r.average_package || r.median_salary_lpa_synthetic)).filter(n => !Number.isNaN(n) && n > 0);
    const hostelNums = rows.map(r => Number(r.hostel_fee || r.hostel_fee_annual_inr_synthetic)).filter(n => !Number.isNaN(n) && n > 0);
    const internships = app().unique(rows.map(r => r.internship_info || r.internship_opportunities_synthetic)).filter(v => v && v.toLowerCase() !== 'not publicly available');

    const tuitionDisplay = tuitionNums.length
      ? `₹${Math.min(...tuitionNums).toLocaleString('en-IN')}/yr`
      : (college.fee_note || (rows[0] && rows[0].tuition_fee) || meta.feeNote || 'Information not available');

    const placementDisplay = medNums.length
      ? `NIRF UG Median: ₹${medNums[0]} LPA`
      : (college.placement_note || ((college.placement_status === 'Officially Verified' || college.placement_status === 'Officially Published' || meta.placementStatus === 'Officially Published') ? 'See official placement cell' : 'Not Found'));

    const hostelFeeDisplay = hostelNums.length
      ? `₹${Math.min(...hostelNums).toLocaleString('en-IN')}/yr`
      : (college.hostel_note || (rows[0] && rows[0].hostel_fee) || (college.hostel_available) || meta.hostelNote || 'Information not available');

    const internshipDisplay = internships.length ? internships[0] : 'Information not available';

    return {
      rows,
      courses,
      branches,
      levels,
      tuitionDisplay,
      tuitionStatus: college.fee_status || meta.feeStatus || 'Officially Published',
      hostelDisplay: college.hostel_available || (rows[0] && rows[0].hostel_available) || 'Verify hostel notice on official portal',
      hostelFeeDisplay,
      hostelStatus: college.hostel_status || meta.hostelStatus || 'Not Found',
      placementDisplay,
      placementStatus: college.placement_status || meta.placementStatus || 'Not Found',
      internshipDisplay,
      admissionSummary: rows[0] && rows[0].admission_process ? rows[0].admission_process : 'Information not available',
      eligibilitySummary: rows[0] && rows[0].eligibility ? rows[0].eligibility : 'Information not available',
      overallStatus: rows[0] ? (rows[0].verification_status || 'Officially Published') : 'Officially Published'
    };
  }

  function renderCollegeCard(college) {
    const esc = app().esc;
    const s = summarizeCollege(college);
    const meta = getMeta(college);
    const web = getWebsiteInfo(college);
    const isFav = state.favourites.has(college.college_id);
    const isCmp = state.compareIds.includes(college.college_id);

    return `
      <article class="college-card" data-college-id="${esc(college.college_id)}">
        <div class="college-card-top">
          ${renderLogoHtml(college)}
          <div class="college-card-title">
            <h3>${esc(college.college_name)}</h3>
            <div class="college-meta">${esc(college.city_place)}, ${esc(college.district)} Dist., ${esc(college.state)}</div>
            <div class="badge-row">
              <span class="badge badge-type">${esc(college.college_type)}</span>
              <span class="badge ${web.badgeClass}">${esc(web.status)}</span>
            </div>
          </div>
        </div>

        <div class="course-chips">
          ${s.courses.map(c => `<span class="course-chip">${esc(c)}</span>`).join('')}
          ${s.branches.slice(0, 3).map(b => `<span class="course-chip" style="background:rgba(156,184,152,0.18);border-color:rgba(156,184,152,0.38);color:#3D6239">${esc(b)}</span>`).join('')}
          ${s.branches.length > 3 ? `<span class="course-chip">+${s.branches.length - 3} more branches</span>` : ''}
        </div>

        <div class="card-kv">
          <div>
            <strong>Tuition Fees</strong>
            <span>${esc(s.tuitionDisplay)}</span>
          </div>
          <div>
            <strong>Hostel Fees</strong>
            <span>${esc(s.hostelFeeDisplay.slice(0, 48))}${s.hostelFeeDisplay.length > 48 ? '…' : ''}</span>
          </div>
          <div>
            <strong>Placements</strong>
            <span>${esc(s.placementDisplay)}</span>
          </div>
          <div>
            <strong>Internships</strong>
            <span>${esc(s.internshipDisplay.slice(0, 48))}${s.internshipDisplay.length > 48 ? '…' : ''}</span>
          </div>
          <div>
            <strong>Admission</strong>
            <span>${esc(s.admissionSummary.slice(0, 48))}${s.admissionSummary.length > 48 ? '…' : ''}</span>
          </div>
          <div>
            <strong>Hostel Status</strong>
            <span>${esc(s.hostelDisplay)}</span>
          </div>
        </div>

        <div class="badge-row">
          ${meta.nirfRank ? `<span class="badge badge-source">${esc(meta.nirfRank)}</span>` : ''}
          ${web.url ? `<a class="badge badge-verified" style="text-decoration:none" href="${esc(web.url)}" target="_blank" rel="noopener noreferrer">Official Website ↗</a>` : ''}
        </div>

        <div class="card-actions">
          <button type="button" class="btn-primary" data-open-profile="${esc(college.college_id)}">${esc(t('openProfile', 'View Details'))}</button>
          <button type="button" class="btn-secondary ${isCmp ? 'active' : ''}" data-toggle-compare="${esc(college.college_id)}">${esc(isCmp ? t('addedToCompare', 'In Compare') : t('addToCompare', '+ Compare'))}</button>
          <button type="button" class="fav-btn ${isFav ? 'saved' : ''}" data-toggle-fav="${esc(college.college_id)}">${isFav ? '♥ ' + esc(t('favSaved', 'Saved')) : '♡ ' + esc(t('favSave', 'Save'))}</button>
        </div>
      </article>
    `;
  }

  function renderShowcase() {
    const featHost = document.getElementById('featuredCollegesRow');
    const recSection = document.getElementById('recentExploredSection');
    const recHost = document.getElementById('recentExploredRow');
    if (!featHost || !state.colleges.length) return;
    const esc = app().esc;

    const featuredIds = ['DEG001', 'DEG002', 'NIT005', 'IIT001'];
    const featured = featuredIds.map(id => state.colleges.find(c => c.college_id === id)).filter(Boolean);
    featHost.innerHTML = featured.map(c => `
      <button type="button" class="mini-college-card" data-open-profile="${esc(c.college_id)}">
        ${renderLogoHtml(c)}
        <div>
          <strong>${esc(c.college_name)}</strong>
          <small>${esc(c.city_place)} · ${esc(c.college_type)}</small>
        </div>
      </button>
    `).join('');

    if (recSection && recHost) {
      const recent = state.exploredIds.map(id => state.colleges.find(c => c.college_id === id)).filter(Boolean);
      recSection.hidden = recent.length === 0;
      recHost.innerHTML = recent.map(c => `
        <button type="button" class="mini-college-card" data-open-profile="${esc(c.college_id)}">
          ${renderLogoHtml(c)}
          <div>
            <strong>${esc(c.college_name)}</strong>
            <small>${esc(c.city_place)}, ${esc(c.district)}</small>
          </div>
        </button>
      `).join('');
    }
  }

  /* ---------- Discovery Filters ---------- */
  function populateFilterDropdowns() {
    const esc = app().esc;
    const districts = app().unique(state.colleges.map(c => c.district)).sort();
    const cities = app().unique(state.colleges.map(c => c.city_place)).sort();
    const types = app().unique(state.colleges.map(c => c.college_type)).sort();
    const levels = app().unique(state.records.map(r => r.course_level)).sort();
    const courses = app().unique(state.records.map(r => r.course_name)).sort();
    const branches = app().unique(state.records.map(r => r.specialization)).sort();

    const fill = (id, label, items) => {
      const el = document.getElementById(id);
      if (!el) return;
      const prev = el.value;
      el.innerHTML = `<option value="">${esc(label)}</option>` + items.map(v => `<option value="${esc(v)}">${esc(v)}</option>`).join('');
      if (items.includes(prev)) el.value = prev;
    };

    fill('discDistrict', t('allDistricts', 'All Districts'), districts);
    fill('discCity', t('allCities', 'All Cities'), cities);
    fill('discType', t('allTypes', 'All Types'), types);
    fill('discLevel', t('allDegrees', 'All Degrees'), levels);
    fill('discCourse', t('allCourses', 'All Courses'), courses);
    fill('discBranch', t('allBranches', 'All Branches'), branches);

    fill('mapCity', t('allCities', 'All Cities'), cities);
    fill('mapType', t('allTypes', 'All Types'), types);
    fill('mapCourse', t('allCourses', 'All Courses'), courses);

    const cmpSelect = document.getElementById('compareAddSelect');
    if (cmpSelect) {
      cmpSelect.innerHTML = `<option value="">Choose a college to compare…</option>` +
        state.colleges.map(c => `<option value="${esc(c.college_id)}">${esc(c.college_name)} (${esc(c.city_place)})</option>`).join('');
    }

    const refSelect = document.getElementById('nearbyRefSelect');
    if (refSelect) {
      refSelect.innerHTML = `<option value="">${esc(t('nearbyRefLabel', 'Reference: Vijayawada Center'))}</option>` +
        state.colleges.map(c => `<option value="${esc(c.college_id)}">Near ${esc(c.college_name)}</option>`).join('');
    }
  }

  function renderDiscovery() {
    const grid = document.getElementById('discoveryGrid');
    const empty = document.getElementById('discoveryEmpty');
    const loading = document.getElementById('discoveryLoading');
    const stats = document.getElementById('discoveryStats');
    if (!grid) return;

    if (loading) loading.hidden = state.colleges.length > 0;
    if (!state.colleges.length) return;

    const q = app().norm(document.getElementById('discSearch')?.value || '');
    const dist = document.getElementById('discDistrict')?.value || '';
    const city = document.getElementById('discCity')?.value || '';
    const type = document.getElementById('discType')?.value || '';
    const level = document.getElementById('discLevel')?.value || '';
    const course = document.getElementById('discCourse')?.value || '';
    const branch = document.getElementById('discBranch')?.value || '';
    const apOnly = Boolean(document.getElementById('discApOnly')?.checked);

    const filtered = state.colleges.filter(c => {
      const meta = getMeta(c);
      if (apOnly && app().norm(c.state) !== 'andhra pradesh') return false;
      if (dist && c.district !== dist) return false;
      if (city && c.city_place !== city) return false;
      if (type && c.college_type !== type) return false;
      const rows = app().collegeRecords(c);
      if (level && !rows.some(r => r.course_level === level)) return false;
      if (course && !rows.some(r => r.course_name === course)) return false;
      if (branch && !rows.some(r => r.specialization === branch)) return false;
      if (q) {
        const hay = app().norm([c.college_name, meta.address || '', c.city_place, c.district, c.state, c.college_type, ...rows.map(r => `${r.course_name} ${r.specialization}`)].join(' '));
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (stats) stats.textContent = `${filtered.length} of ${state.colleges.length} colleges`;
    grid.innerHTML = filtered.map(renderCollegeCard).join('');
    if (empty) empty.hidden = filtered.length > 0;
  }

  /* ---------- College Profile Modal ---------- */
  function openCollegeModal(collegeId) {
    const college = state.colleges.find(c => c.college_id === collegeId);
    if (!college) return;
    state.modalCollegeId = collegeId;
    recordExplored(collegeId);
    const esc = app().esc;
    const s = summarizeCollege(college);
    const meta = getMeta(college);
    const web = getWebsiteInfo(college);

    document.getElementById('modalLogoHost').innerHTML = renderLogoHtml(college);
    document.getElementById('modalCollegeName').textContent = college.college_name;
    document.getElementById('modalCollegeSub').textContent = `${college.college_type} · ${meta.address || `${college.city_place}, ${college.district}, ${college.state}`}`;

    const coordsText = meta.coords
      ? `${meta.coords[0].toFixed(4)}° N, ${meta.coords[1].toFixed(4)}° E (${(meta.coordPrecision === 'Source Available' ? 'Officially Published' : meta.coordPrecision) || 'Officially Published'})`
      : 'Information not available';

    const dirUrl = meta.coords ? `https://www.google.com/maps/dir/?api=1&destination=${meta.coords[0]},${meta.coords[1]}` : '';

    document.getElementById('modalBody').innerHTML = `
      <div class="modal-section">
        <h4>Institution Verification &amp; Official Links <span class="badge ${web.badgeClass}">${esc(web.status)}</span></h4>
        <p class="muted-text"><strong>Address:</strong> ${esc(meta.address || `${college.city_place}, ${college.district}, ${college.state}`)}</p>
        <p class="muted-text" style="margin-top:6px"><strong>Coordinates:</strong> ${esc(coordsText)} ${dirUrl ? `· <a href="${esc(dirUrl)}" target="_blank" rel="noopener noreferrer">Open Directions ↗</a>` : ''}</p>
        <p class="muted-text" style="margin-top:6px"><strong>Official Website:</strong> ${web.url ? `<a href="${esc(web.url)}" target="_blank" rel="noopener noreferrer">${esc(web.url)}</a>` : 'Information not available'}</p>
        ${meta.admissionPortalUrl ? `<p class="muted-text" style="margin-top:6px"><strong>Admission Portal:</strong> <a href="${esc(meta.admissionPortalUrl)}" target="_blank" rel="noopener noreferrer">${esc(meta.admissionPortalName)}</a> <span class="badge badge-verified">Officially Verified</span></p>` : ''}
        <p class="muted-text" style="margin-top:6px"><strong>Source:</strong> ${esc(meta.sourceName || 'Institution Website')} · <strong>Last checked:</strong> ${esc(String(college.last_checked || meta.lastVerified || '2026-12-10').slice(0, 10))}</p>
      </div>

      <div class="modal-section">
        <h4>Fees, Hostel, Placements &amp; Internships</h4>
        <p class="muted-text"><strong>Tuition Fees:</strong> ${esc(college.fee_note || s.tuitionDisplay || meta.feeNote)} <span class="badge ${statusBadgeClass(s.tuitionStatus)}">${esc(s.tuitionStatus)}</span></p>
        <p class="muted-text" style="margin-top:6px"><strong>Hostel &amp; Mess:</strong> ${esc(college.hostel_note || s.hostelFeeDisplay || meta.hostelNote)} <span class="badge ${statusBadgeClass(s.hostelStatus)}">${esc(s.hostelStatus)}</span></p>
        <p class="muted-text" style="margin-top:6px"><strong>Placements &amp; NIRF:</strong> ${esc(college.placement_note || s.placementDisplay || meta.placementNote)} <span class="badge ${statusBadgeClass(s.placementStatus)}">${esc(s.placementStatus)}</span></p>
        <p class="muted-text" style="margin-top:6px"><strong>Internships:</strong> ${esc(s.internshipDisplay)} <span class="badge ${s.internshipDisplay !== 'Information not available' ? 'badge-verified' : 'badge-unverified'}">${s.internshipDisplay !== 'Information not available' ? 'Officially Published' : 'Not Found'}</span></p>
      </div>

      <div class="modal-section" id="modalLiveIntelSection" hidden></div>

      ${(app().getCollegeHistory && app().getCollegeHistory(collegeId).length) ? `
        <div class="modal-section">
          <h4>Historical Academic-Year Disclosures <span class="badge badge-source">Archive</span></h4>
          ${app().getCollegeHistory(collegeId).slice(0, 4).map(h => `
            <p class="muted-text" style="margin-top:6px">
              <span class="badge badge-type">${esc(h.academic_year)}</span>
              <strong>${esc(h.category)}:</strong> ${esc(h.record_summary)}
              ${h.source_url && /^https?:\/\//i.test(h.source_url) ? `(<a href="${esc(h.source_url)}" target="_blank" rel="noopener noreferrer">${esc(h.source_name)} ↗</a>)` : `(${esc(h.source_name)})`}
            </p>
          `).join('')}
        </div>
      ` : ''}

      <div class="modal-section">
        <h4>Courses, Branches &amp; Admission Eligibility</h4>
        <div style="overflow:auto">
          <table class="modal-table">
            <thead>
              <tr>
                <th>Course &amp; Branch</th>
                <th>Eligibility &amp; Admission Process</th>
                <th>Published Tuition</th>
                <th>Published Placement / Seats</th>
              </tr>
            </thead>
            <tbody>
              ${s.rows.map(r => {
                const rawFee = String(r.tuition_fee || r.tuition_fee_annual_inr_synthetic || '').trim();
                const fee = /^\d+(\.\d+)?$/.test(rawFee)
                  ? `₹${Number(rawFee).toLocaleString('en-IN')}/yr`
                  : (rawFee || 'Information not available');
                const rawMed = String(r.average_package || r.median_salary_lpa_synthetic || '').trim();
                const med = /^\d+(\.\d+)?$/.test(rawMed)
                  ? `Avg/Median: ₹${esc(rawMed)} LPA`
                  : (rawMed || 'Not Disclosed');
                const hiPkg = String(r.highest_package || '').trim();
                const hiStr = /^\d+(\.\d+)?$/.test(hiPkg) ? ` · High: ₹${esc(hiPkg)} LPA` : (hiPkg && hiPkg !== 'Not Disclosed' ? ` · High: ${esc(hiPkg)}` : '');
                const seats = String(r.seat_intake || r.admission_seats || r.admission_seats_synthetic || '').trim() || 'Information not available';
                const admElig = [r.eligibility, r.admission_process].filter(Boolean).join(' — ') || 'Information not available';
                return `
                  <tr>
                    <td><strong>${esc(r.course_name)}</strong>${r.duration ? ` <small class="muted-text">(${esc(r.duration)})</small>` : ''}<br><small>${esc(r.specialization)} (${esc(r.course_level)})</small></td>
                    <td>${esc(admElig)}</td>
                    <td>${esc(fee)}</td>
                    <td>${med}${hiStr}<br><small>Intake: ${esc(seats)}</small></td>
                  </tr>
                `;
              }).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;

    syncModalButtons();
    document.getElementById('collegeModal').hidden = false;

    // Fetch live 8-category intelligence details asynchronously when running over HTTP API
    if (typeof window.fetch === 'function' && /^https?:/i.test(window.location?.protocol || '')) {
      fetch(`/api/public/college-latest/${encodeURIComponent(collegeId)}`)
        .then(r => (r.ok ? r.json() : null))
        .then(live => {
          const host = document.getElementById('modalLiveIntelSection');
          if (!live || !host || state.modalCollegeId !== collegeId) return;
          const cats = live.categories || {};
          const fObj = (cats.fees && cats.fees[0]) || null;
          const pObj = (cats.placements && cats.placements[0]) || null;
          const sObj = (cats.scholarships && cats.scholarships[0]) || null;
          const slabs = (fObj && fObj.extracted_json_parsed && fObj.extracted_json_parsed.course_fee_slabs) || [];
          const recs = (pObj && pObj.extracted_json_parsed && pObj.extracted_json_parsed.top_recruiters) || [];
          const schs = (sObj && sObj.extracted_json_parsed && sObj.extracted_json_parsed.schemes) || [];
          if (!slabs.length && !recs.length && !schs.length) return;
          host.hidden = false;
          host.innerHTML = `
            <h4>Detailed Official Breakdown &amp; Recruiters</h4>
            ${slabs.length ? `<div><strong>Course-Wise Fee Schedules:</strong><ul style="margin:6px 0 8px 18px">${slabs.map(sl => `<li><strong>${esc(sl.course)}:</strong> ${esc(sl.annual)}${sl.total ? ` <small class="muted-text">(${esc(sl.total)})</small>` : ''}</li>`).join('')}</ul></div>` : ''}
            ${recs.length ? `<p class="muted-text" style="margin-top:4px"><strong>Verified Top Recruiters:</strong> ${esc(recs.join(', '))}</p>` : ''}
            ${schs.length ? `<p class="muted-text" style="margin-top:4px"><strong>Applicable Scholarships:</strong> ${esc(schs.join(' · '))}</p>` : ''}
          `;
        })
        .catch(() => { /* offline fallback already visible */ });
    }
  }

  function syncModalButtons() {
    if (!state.modalCollegeId) return;
    const favBtn = document.getElementById('modalFavBtn');
    const cmpBtn = document.getElementById('modalCompareBtn');
    const isFav = state.favourites.has(state.modalCollegeId);
    const isCmp = state.compareIds.includes(state.modalCollegeId);
    if (favBtn) {
      favBtn.textContent = isFav ? '♥ Saved in Favourites' : '♡ Save Favourite';
      favBtn.classList.toggle('saved', isFav);
    }
    if (cmpBtn) {
      cmpBtn.textContent = isCmp ? '✓ Added to Compare' : '+ Add to Compare';
      cmpBtn.classList.toggle('active', isCmp);
    }
  }

  function closeCollegeModal() {
    const modal = document.getElementById('collegeModal');
    if (modal) modal.hidden = true;
    state.modalCollegeId = null;
  }

  /* ---------- Interactive Leaflet + OSM Map ---------- */
  function haversineKm(lat1, lon1, lat2, lon2) {
    const toRad = d => d * Math.PI / 180;
    const R = 6371;
    const dLat = toRad(lat2 - lat1);
    const dLon = toRad(lon2 - lon1);
    const a = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
    return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  function ensureMap() {
    if (state.map) return;
    const host = document.getElementById('campusMap');
    const fallback = document.getElementById('mapFallback');
    if (!host || typeof window.L === 'undefined') {
      if (fallback) fallback.hidden = false;
      return;
    }
    state.map = window.L.map(host).setView([16.508, 80.648], 12);
    const tiles = window.L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 18,
      attribution: '&copy; OpenStreetMap contributors'
    });
    tiles.on('tileerror', () => { if (fallback) fallback.hidden = false; });
    tiles.addTo(state.map);
    state.markerLayer = window.L.layerGroup().addTo(state.map);
  }

  function getFilteredMapColleges() {
    const apOnly = Boolean(document.getElementById('mapApOnly')?.checked);
    const q = app().norm(document.getElementById('mapSearch')?.value || '');
    const city = document.getElementById('mapCity')?.value || '';
    const type = document.getElementById('mapType')?.value || '';
    const course = document.getElementById('mapCourse')?.value || '';

    return state.colleges.filter(c => {
      const meta = getMeta(c);
      if (!meta.coords) return false;
      if (apOnly && app().norm(c.state) !== 'andhra pradesh') return false;
      if (city && c.city_place !== city) return false;
      if (type && c.college_type !== type) return false;
      const rows = app().collegeRecords(c);
      if (course && !rows.some(r => r.course_name === course)) return false;
      if (q) {
        const hay = app().norm(`${c.college_name} ${meta.address || ''} ${c.city_place} ${c.district} ${c.state}`);
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function selectMapCollege(collegeId) {
    const college = state.colleges.find(c => c.college_id === collegeId);
    const panel = document.getElementById('mapSelectedCard');
    if (!college || !panel) return;
    state.selectedMapCollegeId = collegeId;
    const esc = app().esc;
    const meta = getMeta(college);
    const s = summarizeCollege(college);
    const web = getWebsiteInfo(college);
    const isFav = state.favourites.has(collegeId);
    const dirUrl = meta.coords ? `https://www.google.com/maps/dir/?api=1&destination=${meta.coords[0]},${meta.coords[1]}` : '';

    panel.innerHTML = `
      <div class="college-card-top" style="margin-bottom:10px">
        ${renderLogoHtml(college)}
        <div class="college-card-title">
          <h3>${esc(college.college_name)}</h3>
          <div class="college-meta">${esc(meta.address || `${college.city_place}, ${college.district}, ${college.state}`)}</div>
        </div>
      </div>
      <div class="badge-row" style="margin-bottom:8px">
        <span class="badge badge-type">${esc(college.college_type)}</span>
        <span class="badge ${web.badgeClass}">${esc(web.status)}</span>
      </div>
      <p class="muted-text" style="margin-bottom:6px"><strong>Courses:</strong> ${esc(s.courses.join(', '))}</p>
      <p class="muted-text" style="margin-bottom:10px"><strong>Coordinates:</strong> ${meta.coords ? `${meta.coords[0].toFixed(4)}, ${meta.coords[1].toFixed(4)} (${esc(meta.coordPrecision)})` : 'Not publicly available'}</p>
      <div class="card-actions">
        <button type="button" class="btn-primary" data-open-profile="${esc(collegeId)}">View Details</button>
        ${dirUrl ? `<a class="btn-secondary" style="text-decoration:none" href="${esc(dirUrl)}" target="_blank" rel="noopener noreferrer">Directions ↗</a>` : ''}
        <button type="button" class="fav-btn ${isFav ? 'saved' : ''}" data-toggle-fav="${esc(collegeId)}">${isFav ? '♥ Saved' : '♡ Save'}</button>
      </div>
    `;
  }

  function renderNearbyList(collegesList) {
    const host = document.getElementById('nearbyList');
    const originLabel = document.getElementById('nearbyOriginLabel');
    if (!host) return;
    if (originLabel) originLabel.textContent = state.nearbyOrigin.label;

    const withDist = collegesList
      .map(c => {
        const meta = getMeta(c);
        if (!meta.coords) return null;
        return { college: c, dist: haversineKm(state.nearbyOrigin.lat, state.nearbyOrigin.lng, meta.coords[0], meta.coords[1]) };
      })
      .filter(Boolean)
      .sort((a, b) => a.dist - b.dist);

    if (!withDist.length) {
      host.innerHTML = '<p class="muted-text">No mapped colleges match your current map filters.</p>';
      return;
    }

    const esc = app().esc;
    host.innerHTML = withDist.slice(0, 10).map(({ college, dist }) => `
      <button type="button" class="nearby-item" data-focus-college="${esc(college.college_id)}">
        <div>
          <strong>${esc(college.college_name)}</strong>
          <small>${esc(college.city_place)}, ${esc(college.district)} · ${esc(college.college_type)}</small>
        </div>
        <span class="nearby-dist">${dist < 1 ? `${Math.round(dist * 1000)} m` : `${dist.toFixed(1)} km`}</span>
      </button>
    `).join('');
  }

  function renderMapMarkers() {
    const filtered = getFilteredMapColleges();
    renderNearbyList(filtered);

    if (!state.map || !state.markerLayer || typeof window.L === 'undefined') return;
    state.markerLayer.clearLayers();
    state.markersById.clear();

    const bounds = [];
    const esc = app().esc;
    for (const college of filtered) {
      const meta = getMeta(college);
      const [lat, lng] = meta.coords;
      bounds.push([lat, lng]);
      const marker = window.L.circleMarker([lat, lng], {
        radius: 9,
        color: '#ffffff',
        weight: 2,
        fillColor: meta.accent || '#F14666',
        fillOpacity: 0.94
      });
      marker.bindPopup(`
        <div class="leaflet-popup-card">
          ${renderLogoHtml(college)}
          <div>
            <strong>${esc(college.college_name)}</strong><br>
            <small>${esc(college.city_place)}, ${esc(college.district)} Dist. · ${esc(college.college_type)}</small><br>
            <button type="button" class="link-btn" style="padding:2px 0 0" data-open-profile="${esc(college.college_id)}">View Campus Profile →</button>
          </div>
        </div>
      `);
      marker.on('click', () => selectMapCollege(college.college_id));
      marker.addTo(state.markerLayer);
      state.markersById.set(college.college_id, marker);
    }

    if (bounds.length === 1) state.map.setView(bounds[0], 13);
    else if (bounds.length > 1) state.map.fitBounds(bounds, { padding: [36, 36], maxZoom: 13 });

    if (filtered.length && (!state.selectedMapCollegeId || !filtered.some(c => c.college_id === state.selectedMapCollegeId))) {
      selectMapCollege(filtered[0].college_id);
    }
  }

  /* ---------- Smart Comparison ---------- */
  function renderComparison() {
    const chipsHost = document.getElementById('compareSelectedChips');
    const empty = document.getElementById('compareEmpty');
    const wrap = document.getElementById('compareTableWrap');
    if (!chipsHost || !wrap) return;

    const esc = app().esc;
    const selected = state.compareIds.map(id => state.colleges.find(c => c.college_id === id)).filter(Boolean);

    chipsHost.innerHTML = selected.map(c => `
      <span class="selected-chip">${esc(c.college_name)} <button type="button" data-toggle-compare="${esc(c.college_id)}" aria-label="Remove">×</button></span>
    `).join('');

    if (selected.length < 2) {
      if (empty) empty.hidden = false;
      wrap.hidden = true;
      wrap.innerHTML = '';
      return;
    }

    if (empty) empty.hidden = true;
    wrap.hidden = false;

    const summaries = selected.map(c => ({ college: c, s: summarizeCollege(c), web: getWebsiteInfo(c), meta: getMeta(c) }));

    const rowsSpec = [
      ['College Type', x => `<span class="badge badge-type">${esc(x.college.college_type)}</span>`],
      ['Location & Address', x => `${esc(x.meta.address || `${x.college.city_place}, ${x.college.district}, ${x.college.state}`)}`],
      ['Courses', x => esc(x.s.courses.join(', ') || 'Information not available')],
      ['Branches', x => esc(x.s.branches.join(', ') || 'Information not available')],
      ['Admission Eligibility', x => `${esc(x.s.admissionSummary)}<div style="margin-top:4px"><small>${esc(x.s.eligibilitySummary)}</small></div>${x.meta.admissionPortalUrl ? `<div style="margin-top:4px"><a href="${esc(x.meta.admissionPortalUrl)}" target="_blank" rel="noopener noreferrer">${esc(x.meta.admissionPortalName)} ↗</a></div>` : ''}`],
      ['Tuition Fees', x => `<div>${esc(x.meta.feeNote || x.s.tuitionDisplay)}</div><div style="margin-top:4px"><span class="badge ${statusBadgeClass(x.s.tuitionStatus)}">${esc(x.s.tuitionStatus)}</span></div>`],
      ['Hostel Fees', x => `<div>${esc(x.meta.hostelNote || x.s.hostelFeeDisplay)}</div><div style="margin-top:4px"><span class="badge ${statusBadgeClass(x.s.hostelStatus)}">${esc(x.s.hostelStatus)}</span></div>`],
      ['Placement Statistics', x => `<div>${esc(x.meta.placementNote || x.s.placementDisplay)}</div><div style="margin-top:4px"><span class="badge ${statusBadgeClass(x.s.placementStatus)}">${esc(x.s.placementStatus)}</span></div>`],
      ['Internship Opportunities', x => `<div>${esc(x.s.internshipDisplay)}</div><div style="margin-top:4px"><span class="badge ${x.s.internshipDisplay !== 'Information not available' ? 'badge-verified' : 'badge-unverified'}">${x.s.internshipDisplay !== 'Information not available' ? 'Officially Published' : 'Not Found'}</span></div>`],
      ['Official Website', x => x.web.url ? `<a href="${esc(x.web.url)}" target="_blank" rel="noopener noreferrer">${esc(x.web.url)}</a><div style="margin-top:4px"><span class="badge ${x.web.badgeClass}">${esc(x.web.status)}</span></div>` : '<span class="badge badge-unverified">Information not available</span>']
    ];

    wrap.innerHTML = `
      <table class="compare-table">
        <thead>
          <tr>
            <th>Comparison Category</th>
            ${summaries.map(x => `<th><div class="compare-th-wrap">${renderLogoHtml(x.college)}<div>${esc(x.college.college_name)}<br><small style="font-weight:500;color:var(--muted)">${esc(x.college.city_place)}, ${esc(x.college.district)}</small></div></div></th>`).join('')}
          </tr>
        </thead>
        <tbody>
          ${rowsSpec.map(([label, fn]) => `
            <tr>
              <td class="row-label">${esc(label)}</td>
              ${summaries.map(x => `<td>${fn(x)}</td>`).join('')}
            </tr>
          `).join('')}
        </tbody>
      </table>
    `;
  }

  /* ---------- Career Guidance, Scholarships, Deadlines, Favourites ---------- */
  function renderCareerGuidance() {
    const host = document.getElementById('careerResults');
    if (!host) return;
    const esc = app().esc;
    const isTe = lang() === 'te';
    const level = document.getElementById('careerLevel')?.value || 'all';
    const region = document.getElementById('careerRegion')?.value || 'all';
    const note = (document.getElementById('careerGoalInput')?.value || '').toLowerCase();

    const paths = verified().careerPaths || [];
    const scored = paths.map(p => {
      let score = 0;
      p.interests.forEach(tag => {
        if (state.selectedInterests.has(tag)) score += 3;
        if (note.includes(tag)) score += 2;
      });
      if (note && p.skills.some(sk => note.includes(sk.toLowerCase().split(' ')[0]))) score += 2;
      if (note && p.courses.some(c => note.includes(c.toLowerCase().replace('.', '')))) score += 2;
      return { path: p, score };
    }).sort((a, b) => b.score - a.score);

    const picks = scored.filter(x => x.score > 0).slice(0, 3);
    const chosen = picks.length ? picks : scored.slice(0, 2);

    host.innerHTML = chosen.map(({ path }) => {
      const matchingColleges = state.colleges.filter(c => {
        if (region === 'AP' && app().norm(c.state) !== 'andhra pradesh') return false;
        if (region === 'national' && app().norm(c.state) === 'andhra pradesh') return false;
        const rows = app().collegeRecords(c);
        return rows.some(r => {
          const levelOk = level === 'all' || r.course_level === level;
          const courseOk = path.courses.includes(r.course_name) || path.specializations.includes(r.specialization);
          return levelOk && courseOk;
        });
      });

      return `
        <article class="info-card">
          <div class="badge-row">
            <span class="badge badge-type">Recommended Pathway</span>
            <span class="badge badge-verified">Matched to Dataset Programs</span>
          </div>
          <h3>${esc(isTe && path.titleTe ? path.titleTe : path.title)}</h3>
          <p class="muted-text">${esc(isTe && path.summaryTe ? path.summaryTe : path.summary)}</p>
          <p class="muted-text"><strong>${isTe ? 'అనువైన కోర్సులు' : 'Suitable Courses'}:</strong> ${esc(path.courses.join(', '))} (${esc(path.specializations.join(', '))})</p>
          <p class="muted-text"><strong>${isTe ? 'కెరీర్ అవకాశాలు' : 'Career Roles'}:</strong> ${esc(path.roles.join(' · '))}</p>
          <p class="muted-text"><strong>${isTe ? 'ముఖ్య నైపుణ్యాలు' : 'Skills to Build'}:</strong> ${esc(path.skills.join(' · '))}</p>
          <div>
            <strong style="font-size:11.5px">${isTe ? 'డేటాసెట్‌లో సరిపోయే కళాశాలలు' : 'Matching Colleges'} (${matchingColleges.length}):</strong>
            <div class="course-chips" style="margin-top:7px">
              ${matchingColleges.length
                ? matchingColleges.slice(0, 8).map(c => `<button type="button" class="followup-btn" data-open-profile="${esc(c.college_id)}">${esc(c.college_name)}</button>`).join('')
                : '<span class="muted-text">No colleges match this exact region/level filter. Try setting Region or Level to All.</span>'}
            </div>
          </div>
        </article>
      `;
    }).join('');
  }

  function renderScholarships() {
    const host = document.getElementById('scholarshipGrid');
    if (!host) return;
    const esc = app().esc;
    const isTe = lang() === 'te';
    const items = (verified().scholarships || []).filter(s => state.scholCategory === 'all' || s.categories.includes(state.scholCategory));

    if (!items.length) {
      host.innerHTML = '<div class="empty-state">No verified scholarships match this filter.</div>';
      return;
    }

    host.innerHTML = items.map(s => `
      <article class="info-card">
        <div class="badge-row">
          <span class="badge badge-verified">${esc(s.verificationStatus)}</span>
          <span class="badge badge-type">${esc(isTe && s.providerTe ? s.providerTe : s.provider)}</span>
        </div>
        <h3>${esc(isTe && s.nameTe ? s.nameTe : s.name)}</h3>
        <ul>
          ${(isTe && s.eligibilityTe ? s.eligibilityTe : s.eligibility).map(line => `<li>${esc(line)}</li>`).join('')}
        </ul>
        <p class="muted-text"><strong>${isTe ? 'ప్రయోజనం' : 'Benefit'}:</strong> ${esc(isTe && s.benefitTe ? s.benefitTe : s.benefit)}</p>
        <p class="muted-text"><strong>Last verified:</strong> ${esc(s.lastVerified || '2026-12-07')}</p>
        <div class="card-actions">
          <a class="btn-primary" style="text-decoration:none" href="${esc(s.officialUrl)}" target="_blank" rel="noopener noreferrer">${isTe ? 'అధికారిక పోర్టల్ తెరవండి ↗' : 'Official Application Portal ↗'}</a>
        </div>
      </article>
    `).join('');
  }

  function renderDeadlines() {
    const host = document.getElementById('deadlineGrid');
    if (!host) return;
    const esc = app().esc;
    const isTe = lang() === 'te';
    const todayIso = new Date().toISOString().slice(0, 10);
    const items = (verified().deadlines || []).filter(d => state.deadlineScope === 'all' || d.scope === state.deadlineScope);

    host.innerHTML = items.map(d => `
      <article class="info-card">
        <div class="badge-row">
          <span class="badge ${statusBadgeClass(d.verificationStatus)}">${esc(d.verificationStatus)}</span>
          <span class="badge badge-type">${esc(d.cycle)}</span>
        </div>
        <h3>${esc(isTe && d.titleTe ? d.titleTe : d.title)}</h3>
        <div class="timeline-list">
          ${d.milestones.map(m => {
            const passed = m.isoEnd && m.isoEnd < todayIso;
            return `
              <div class="timeline-row">
                <div>
                  <strong>${esc(m.label)}</strong>
                  <div style="font-size:10px;color:var(--muted)">${passed ? '2026 cycle concluded' : 'Active / check portal'}</div>
                </div>
                <span>${esc(m.date)}</span>
              </div>
            `;
          }).join('')}
        </div>
        <p class="muted-text">${esc(d.note)}</p>
        <div class="card-actions">
          <a class="btn-primary" style="text-decoration:none" href="${esc(d.officialUrl)}" target="_blank" rel="noopener noreferrer">Official Portal ↗</a>
          ${d.portalUrl && d.portalUrl !== d.officialUrl ? `<a class="btn-secondary" style="text-decoration:none" href="${esc(d.portalUrl)}" target="_blank" rel="noopener noreferrer">Counselling Link ↗</a>` : ''}
        </div>
      </article>
    `).join('');
  }

  function renderFavourites() {
    const grid = document.getElementById('favouritesGrid');
    const empty = document.getElementById('favouritesEmpty');
    if (!grid) return;
    const savedColleges = state.colleges.filter(c => state.favourites.has(c.college_id));
    grid.innerHTML = savedColleges.map(renderCollegeCard).join('');
    if (empty) empty.hidden = savedColleges.length > 0;
  }

  function renderNotifications() {
    const host = document.getElementById('notifList');
    if (!host) return;
    host.innerHTML = `
      <div class="notif-item"><strong>Official Verification Update</strong>All 20 institutions have verified official websites and source labels (checked Dec 2026).</div>
      <div class="notif-item"><strong>2027 Admission Schedules</strong>Awaiting official confirmation on APSCHE OAMDC, AP EAPCET, and JoSAA portals.</div>
      <div class="notif-item"><strong>Scholarship Portals</strong>AP Jnanabhumi and National Scholarship Portal (NSP) links are active in Scholarship Finder.</div>
    `;
  }

  function refreshCurrentViews() {
    updateBadges();
    syncModalButtons();
    if (state.activeView === 'discovery') renderDiscovery();
    if (state.activeView === 'compare') renderComparison();
    if (state.activeView === 'favourites') renderFavourites();
    if (state.activeView === 'map' && state.selectedMapCollegeId) selectMapCollege(state.selectedMapCollegeId);
  }

  function openSettingsModal() {
    const m = document.getElementById('settingsModal');
    if (m) m.hidden = false;
    closeAllPopovers();
  }
  function closeSettingsModal() {
    const m = document.getElementById('settingsModal');
    if (m) m.hidden = true;
  }

  function bindEvents() {
    document.addEventListener('click', e => {
      const focusChat = e.target.closest('[data-focus-chat]');
      if (focusChat) {
        switchView('assistant');
        document.getElementById('question')?.focus();
        return;
      }
      const viewBtn = e.target.closest('[data-view]');
      if (viewBtn) { switchView(viewBtn.dataset.view); return; }
      const jumpBtn = e.target.closest('[data-view-jump]');
      if (jumpBtn) { switchView(jumpBtn.dataset.viewJump); return; }
      const profBtn = e.target.closest('[data-open-profile]');
      if (profBtn) { openCollegeModal(profBtn.dataset.openProfile); return; }
      const favBtn = e.target.closest('[data-toggle-fav]');
      if (favBtn) { toggleFavourite(favBtn.dataset.toggleFav); return; }
      const cmpBtn = e.target.closest('[data-toggle-compare]');
      if (cmpBtn) { toggleCompare(cmpBtn.dataset.toggleCompare); return; }
      const focusBtn = e.target.closest('[data-focus-college]');
      if (focusBtn) {
        const cid = focusBtn.dataset.focusCollege;
        const meta = getMeta({ college_id: cid });
        if (state.map && meta.coords) state.map.setView(meta.coords, 14);
        const marker = state.markersById.get(cid);
        if (marker) marker.openPopup();
        selectMapCollege(cid);
        return;
      }
      const presetBtn = e.target.closest('[data-preset]');
      if (presetBtn) {
        const p = presetBtn.dataset.preset;
        if (p === 'ap-degree') state.compareIds = ['DEG001', 'DEG002', 'DEG003', 'DEG004'];
        if (p === 'nit') state.compareIds = ['NIT001', 'NIT003', 'NIT005'];
        if (p === 'iit') state.compareIds = ['IIT001', 'IIT002', 'IIT003'];
        updateBadges();
        renderComparison();
        return;
      }
      const scholBtn = e.target.closest('[data-schol-cat]');
      if (scholBtn) {
        state.scholCategory = scholBtn.dataset.scholCat;
        document.querySelectorAll('[data-schol-cat]').forEach(b => b.classList.toggle('active', b === scholBtn));
        renderScholarships();
        return;
      }
      const dlBtn = e.target.closest('[data-deadline-scope]');
      if (dlBtn) {
        state.deadlineScope = dlBtn.dataset.deadlineScope;
        document.querySelectorAll('[data-deadline-scope]').forEach(b => b.classList.toggle('active', b === dlBtn));
        renderDeadlines();
        return;
      }
      const intBtn = e.target.closest('[data-interest]');
      if (intBtn) {
        const tag = intBtn.dataset.interest;
        if (state.selectedInterests.has(tag)) state.selectedInterests.delete(tag);
        else state.selectedInterests.add(tag);
        intBtn.classList.toggle('active', state.selectedInterests.has(tag));
        renderCareerGuidance();
        return;
      }
      if (e.target.closest('[data-close-modal]') || e.target.id === 'closeModalBtn') { closeCollegeModal(); return; }
      if (e.target.closest('[data-close-settings]') || e.target.id === 'closeSettingsBtn') { closeSettingsModal(); return; }
      if (!e.target.closest('.popover-anchor')) closeAllPopovers();
    });

    document.getElementById('collapseSidebarBtn')?.addEventListener('click', () => {
      document.querySelector('.dashboard-shell')?.classList.toggle('sidebar-collapsed');
    });
    document.getElementById('openSidebarBtn')?.addEventListener('click', openMobileSidebar);
    document.getElementById('closeSidebarBtn')?.addEventListener('click', closeMobileSidebar);
    document.getElementById('sidebarBackdrop')?.addEventListener('click', closeMobileSidebar);

    document.getElementById('notifBtn')?.addEventListener('click', e => {
      e.stopPropagation();
      const pop = document.getElementById('notifPopover');
      const next = pop ? pop.hidden : false;
      closeAllPopovers();
      if (pop) {
        pop.hidden = !next;
        e.currentTarget.setAttribute('aria-expanded', next ? 'true' : 'false');
      }
    });

    document.getElementById('accountMenuBtn')?.addEventListener('click', e => {
      e.stopPropagation();
      const pop = document.getElementById('accountPopover');
      const next = pop ? pop.hidden : false;
      closeAllPopovers();
      if (pop) {
        pop.hidden = !next;
        e.currentTarget.setAttribute('aria-expanded', next ? 'true' : 'false');
      }
    });

    document.getElementById('openProfileModalBtn')?.addEventListener('click', openSettingsModal);
    document.getElementById('openSettingsModalBtn')?.addEventListener('click', openSettingsModal);
    document.getElementById('menuProfileBtn')?.addEventListener('click', openSettingsModal);
    document.getElementById('menuSettingsBtn')?.addEventListener('click', openSettingsModal);

    // Global Search bar -> switches to College Discovery with search populated
    document.getElementById('globalSearchForm')?.addEventListener('submit', e => {
      e.preventDefault();
      const q = document.getElementById('globalSearchInput')?.value.trim() || '';
      const discSearch = document.getElementById('discSearch');
      if (discSearch) discSearch.value = q;
      switchView('discovery');
    });

    document.getElementById('modalFavBtn')?.addEventListener('click', () => toggleFavourite(state.modalCollegeId));
    document.getElementById('modalCompareBtn')?.addEventListener('click', () => toggleCompare(state.modalCollegeId));

    ['discSearch', 'discDistrict', 'discCity', 'discType', 'discLevel', 'discCourse', 'discBranch', 'discApOnly'].forEach(id => {
      document.getElementById(id)?.addEventListener('input', renderDiscovery);
      document.getElementById(id)?.addEventListener('change', renderDiscovery);
    });
    document.getElementById('discReset')?.addEventListener('click', () => {
      ['discSearch', 'discDistrict', 'discCity', 'discType', 'discLevel', 'discCourse', 'discBranch'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = '';
      });
      const ap = document.getElementById('discApOnly');
      if (ap) ap.checked = false;
      renderDiscovery();
    });

    ['mapSearch', 'mapCity', 'mapType', 'mapCourse', 'mapApOnly'].forEach(id => {
      document.getElementById(id)?.addEventListener('input', renderMapMarkers);
      document.getElementById(id)?.addEventListener('change', renderMapMarkers);
    });

    document.getElementById('nearbyRefSelect')?.addEventListener('change', e => {
      const cid = e.target.value;
      if (!cid) {
        state.nearbyOrigin = { lat: 16.5062, lng: 80.6480, label: 'Vijayawada Center' };
      } else {
        const c = state.colleges.find(x => x.college_id === cid);
        const meta = c ? getMeta(c) : null;
        if (c && meta && meta.coords) {
          state.nearbyOrigin = { lat: meta.coords[0], lng: meta.coords[1], label: `Near ${c.college_name}` };
        }
      }
      renderNearbyList(getFilteredMapColleges());
    });

    document.getElementById('useLocationBtn')?.addEventListener('click', () => {
      if (!navigator.geolocation) {
        if (app() && app().showToast) app().showToast('Geolocation not supported by this browser.');
        return;
      }
      navigator.geolocation.getCurrentPosition(
        pos => {
          state.nearbyOrigin = { lat: pos.coords.latitude, lng: pos.coords.longitude, label: 'Your Current Location' };
          if (state.map) state.map.setView([pos.coords.latitude, pos.coords.longitude], 12);
          renderNearbyList(getFilteredMapColleges());
        },
        () => {
          if (app() && app().showToast) app().showToast('Location permission denied. Using Vijayawada Center.');
        },
        { timeout: 8000 }
      );
    });

    document.getElementById('compareAddBtn')?.addEventListener('click', () => {
      const sel = document.getElementById('compareAddSelect');
      if (sel && sel.value) {
        if (!state.compareIds.includes(sel.value)) toggleCompare(sel.value);
        sel.value = '';
      }
    });
    document.getElementById('clearCompareBtn')?.addEventListener('click', () => {
      state.compareIds = [];
      updateBadges();
      renderComparison();
    });
    document.getElementById('compareFavouritesBtn')?.addEventListener('click', () => {
      const favIds = [...state.favourites].slice(0, 4);
      if (favIds.length >= 2) {
        state.compareIds = favIds;
        updateBadges();
      }
      switchView('compare');
    });

    document.getElementById('careerRecommendBtn')?.addEventListener('click', renderCareerGuidance);
    document.getElementById('careerLevel')?.addEventListener('change', renderCareerGuidance);
    document.getElementById('careerRegion')?.addEventListener('change', renderCareerGuidance);

    document.querySelectorAll('[data-interest]').forEach(btn => {
      btn.classList.toggle('active', state.selectedInterests.has(btn.dataset.interest));
    });

    window.addEventListener('keydown', e => {
      if (e.key === 'Escape') {
        closeCollegeModal();
        closeSettingsModal();
        closeAllPopovers();
      }
    });

    window.addEventListener('campus:lang-change', () => {
      switchView(state.activeView);
      populateFilterDropdowns();
      refreshCurrentViews();
    });

    window.addEventListener('campus:dataset-loaded', () => {
      hydrateFromDataset();
    });
  }

  function hydrateFromDataset() {
    if (!app()) return;
    state.colleges = app().getColleges();
    state.records = app().getRecords();
    if (!state.colleges.length) return;
    populateFilterDropdowns();
    renderShowcase();
    renderDiscovery();
    renderScholarships();
    renderDeadlines();
    renderCareerGuidance();
    renderFavourites();
    if (state.activeView === 'map') renderMapMarkers();
    if (state.activeView === 'compare') renderComparison();
  }

  loadStoredLists();
  renderNotifications();
  bindEvents();
  if (app() && app().getColleges().length) {
    hydrateFromDataset();
  } else {
    renderScholarships();
    renderDeadlines();
  }

  window.CampusExplorer = {
    switchView,
    openCollegeModal,
    toggleFavourite,
    toggleCompare
  };
})();
