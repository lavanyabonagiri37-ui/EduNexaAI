/* EduNexaAI — ML-Powered Context-Aware Bilingual Chatbot (English & Telugu)
   Integrates /api/chat/intent (TF-IDF + Logistic Regression + Semantic Fallback)
   with local fuzzy fallback, verified CSV/metadata retrieval, and multi-turn clarification.
   Never invents fees, placements, scholarships, deadlines, or seat intake. */
(function () {
  'use strict';

  const context = {
    lastColleges: [],
    lastDomain: null,
    lastLocation: null,
    lastCourse: null,
    lastIntent: null,
    turnCount: 0
  };

  const TELUGU_CHAR_RE = /[\u0C00-\u0C7F]/;

  const TELUGU_SYNONYMS = [
    [/విజయవాడ|\bvja\b|\bvijyawada\b|\bvijaywada\b/gi, 'vijayawada'],
    [/ఎన్టీఆర్/gi, 'ntr'],
    [/కళాశాలలు|కాలేజీలు|కళాశాల|కాలేజీ|\bcolges\b|\bclg\b/gi, 'colleges'],
    [/ఫీజులు|ఫీజు|ట్యూషన్|ఖర్చు|ధర|\bfess\b|\btution\b|entha fee|fee entha/gi, 'fees'],
    [/హాస్టల్|మెస్|వసతి|\bhostal\b|hostel unda/gi, 'hostel'],
    [/అడ్మిషన్|ప్రవేశం|అర్హత|సీట్లు|సీటు|\badmision\b|\bprocdures\b/gi, 'admissions'],
    [/ప్లేస్‌మెంట్స్|ప్లేస్మెంట్|ఉద్యోగాలు|జీతం|ప్యాకేజీ|\bplacments\b|\bplcmnts\b/gi, 'placements'],
    [/ఇంటర్న్‌షిప్|ఇంటర్న్షిప్|\bintrnship\b|\bintrnships\b/gi, 'internships'],
    [/కోర్సులు|కోర్సు|బ్రాంచ్‌లు|బ్రాంచ్/gi, 'courses'],
    [/స్కాలర్‌షిప్|స్కాలర్షిప్|ఉపకార వేతనం|\bscolarship\b|\bscolarships\b|vidya deevena|vasathi deevena|jnanabhumi/gi, 'scholarship'],
    [/గడువు|తేదీలు|లాస్ట్ డేట్|కౌన్సెలింగ్|\bdedline\b/gi, 'deadline'],
    [/పోల్చు|పోలిక|మధ్య తేడా|\bcomapre\b/gi, 'compare'],
    [/కెరీర్|భవిష్యత్తు|ఏ కోర్సు|మార్గదర్శనం|\bcarrer\b/gi, 'career'],
    [/ఆంధ్ర లొయోలా|\bloyla\b/gi, 'andhra loyola college'],
    [/కెబిఎన్/gi, 'kbn college'],
    [/మారిస్ స్టెల్లా/gi, 'maris stella college'],
    [/సిద్ధార్థ/gi, 'pb siddhartha'],
    [/ఎన్ఐటి వరంగల్|\bwarangl\b/gi, 'nit warangal'],
    [/ఐఐటి మద్రాస్/gi, 'iit madras'],
    [/బిటెక్|\bb\.?tech\b/gi, 'btech'],
    [/బిఎస్సీ|\bb\.?sc\b/gi, 'bsc'],
    [/బికాం|\bb\.?com\b/gi, 'bcom'],
    [/బిబిఎ/gi, 'bba'],
    [/బిసిఎ/gi, 'bca'],
    [/ఎంటెక్|\bm\.?tech\b/gi, 'mtech'],
    [/\beligibilty\b|\beligblty\b/gi, 'eligibility'],
    [/\bentrnce\b/gi, 'entrance'],
    [/\bcse\b/gi, 'computer science'],
    [/\bece\b/gi, 'electronics communication'],
    [/\beee\b/gi, 'electrical engineering'],
    [/\bmech\b/gi, 'mechanical engineering'],
    [/గత సంవత్సరం|పాత ఫీజు/gi, 'last year'],
    [/ర్యాంకింగ్|ర్యాంక్/gi, 'nirf ranking'],
    [/సౌకర్యాలు|ల్యాబ్|లైబ్రరీ/gi, 'facilities'],
    [/కటాఫ్|అలాట్‌మెంట్/gi, 'cutoff allotment'],
    [/నమస్కారం|నమస్తే|ధన్యవాదాలు|శుభోదయం/gi, 'hello'],
    [/కంపెనీలు|రిక్రూటర్ల/gi, 'recruiters'],
    [/నోటిఫికేషన్లు|తాజా సమాచారం/gi, 'notifications'],
    [/హాస్టల్ గదులు|బాలికల హాస్టల్|అబ్బాయిల హాస్టల్/gi, 'hostel availability']
  ];

  function detectReplyLang(rawQuery) {
    const q = String(rawQuery || '').toLowerCase();
    if (/\b(in english|english lo)\b/.test(q)) return 'en';
    if (TELUGU_CHAR_RE.test(rawQuery) || /\b(in telugu|telugu lo|telugulo)\b/.test(q)) return 'te';
    return window.CampusI18n ? window.CampusI18n.getLang() : 'en';
  }

  function translateTokens(rawQuery) {
    let text = String(rawQuery || '');
    for (const [pattern, replacement] of TELUGU_SYNONYMS) {
      text = text.replace(pattern, ` ${replacement} `);
    }
    return text.replace(/\s+/g, ' ').trim();
  }

  function isFollowUpReference(q) {
    return /\b(its|their|that college|this college|same college|there|above|them|it|more details|tell me more|what about|how about|and hostel|and fees|and placements|and internships|and courses|what about them|వీటి|దాని|అక్కడ|మరి|ఇంకా|ఆ కళాశాల)\b/i.test(q);
  }

  function detectFlexibleDomain(q) {
    if (/\b(hostel|mess|accommodation|room|stay|boarding)\b/.test(q)) return 'hostel';
    if (/\b(fee|fees|tuition|cost|costs|price|charges|expenses|pay|structure)\b/.test(q)) return 'fees';
    if (/\b(admission|admissions|eligibility|eligible|seat|seats|intake|apply|application|cutoff|counselling|counseling|procedure|procedures|join|joining)\b/.test(q)) return 'admissions';
    if (/\b(placement|placements|placed|salary|salaries|package|packages|ctc|lpa|job|jobs|recruiter|recruiters|career outcome|nirf)\b/.test(q)) return 'placements';
    if (/\b(internship|internships|intern|interns|training|industrial)\b/.test(q)) return 'internships';
    if (/\b(course|courses|branch|branches|specialization|specialisations|program|programs|programme|degree|degrees|stream|streams|btech|bsc|bca|bba|bcom|mtech|msc|ba)\b/.test(q)) return 'courses';
    return null;
  }

  function detectSpecialTopic(q) {
    if (/\b(scholarship|scholarships|vidya deevena|vasathi deevena|jnanabhumi|nsp|pragati|saksham|financial aid|fee reimbursement)\b/.test(q)) return 'scholarships';
    if (/\b(notification|notifications|circular|circulars|deadline|deadlines|last date|dates|schedule|timeline|oamdc|eapcet|josaa|csab|when do admissions)\b/.test(q)) return 'deadlines';
    if (/\b(career|guidance|which course|what should i study|interest|skills|future scope|after 12th|after inter|recommend career)\b/.test(q)) return 'career';
    if (/\b(entrance|jee|eapcet|eamcet|gate|iit jam|ccmt|coap)\b/.test(q)) return 'entrance';
    return null;
  }

  function normStatus(st) {
    if (!st || st === 'Not Yet Verified') return 'Not Found';
    if (st === 'Source Available') return 'Officially Published';
    return st;
  }

  function getLiveIntel(mlInfo, cid, category) {
    const map = mlInfo && mlInfo.live_intel_by_college && mlInfo.live_intel_by_college[cid];
    if (!map || !Array.isArray(map[category]) || !map[category].length) return null;
    const rank = { 'Officially Verified': 1, 'Officially Published': 2, 'Secondary Source': 3, Historical: 4, 'Needs Review': 5, 'Not Found': 6 };
    return map[category].slice().sort((a, b) => (rank[normStatus(a.verification_status)] || 9) - (rank[normStatus(b.verification_status)] || 9))[0];
  }

  function getLiveCourses(mlInfo, cid, app) {
    const list = mlInfo && mlInfo.live_courses_by_college && mlInfo.live_courses_by_college[cid];
    if (Array.isArray(list) && list.length) return list;
    return app.collegeRecords({ college_id: cid });
  }

  function renderMetaFooter(rec, fallbackSite, app) {
    if (!rec) {
      return /^https?:\/\//i.test(fallbackSite || '')
        ? `<div class="meta">Source: <a href="${app.esc(fallbackSite)}" target="_blank" rel="noopener noreferrer">Official Website ↗</a></div>`
        : '';
    }
    const st = normStatus(rec.verification_status);
    const pub = rec.publication_date ? `Publication Date: ${app.esc(rec.publication_date)}` : 'Publication Date: Not disclosed on source page';
    const chk = rec.last_checked ? `Last Checked: ${app.esc(String(rec.last_checked).slice(0, 10))}` : '';
    const yr = rec.academic_year ? `Academic Year: ${app.esc(rec.academic_year)}` : '';
    const src = /^https?:\/\//i.test(rec.source_url || fallbackSite || '')
      ? `<a href="${app.esc(rec.source_url || fallbackSite)}" target="_blank" rel="noopener noreferrer">${app.esc(rec.source_name || 'Official Source')} ↗</a>`
      : app.esc(rec.source_name || 'Verified Database');
    return `<div class="meta">${[yr, pub, chk, `Status: ${app.esc(st)}`].filter(Boolean).join(' · ')}<br>Source: ${src}</div>`;
  }

  function renderHostelAnswer(colleges, lang, app, mlInfo = null) {
    const verifiedMap = (window.CampusVerifiedData && window.CampusVerifiedData.colleges) || {};
    if (!colleges.length) {
      return lang === 'te'
        ? '<p>దయచేసి ఏ కళాశాల హాస్టల్ వివరాలు కావాలో పేరు చెప్పండి (ఉదా: "NIT Warangal hostel").</p>'
        : '<p>Which college would you like hostel details for? Try asking for a specific institution such as <em>“NIT Warangal hostel”</em> or <em>“KBN College hostel”</em>.</p>';
    }
    const histRecords = (mlInfo && mlInfo.historical_fallback && mlInfo.historical_fallback.fees) || [];
    const items = colleges.slice(0, 4).map(c => {
      const v = verifiedMap[c.college_id] || {};
      const liveH = getLiveIntel(mlInfo, c.college_id, 'hostel');
      const liveJ = (liveH && liveH.extracted_json_parsed) || {};
      const courses = getLiveCourses(mlInfo, c.college_id, app);
      const dbHostelFee = courses.map(r => r.hostel_fee || r.hostel_fee_annual_inr_synthetic).find(x => x && String(x).trim() && !/contact|not publicly/i.test(String(x)));
      const dbMessFee = courses.map(r => r.mess_fee || r.mess_fee_annual_inr_synthetic).find(x => x && String(x).trim() && !/contact|not publicly/i.test(String(x)));
      const status = liveH ? normStatus(liveH.verification_status) : normStatus(v.hostelStatus || 'Not Found');
      const existsLabel = (liveJ.facility_exists === true || liveJ.hostel_exists === 'yes')
        ? 'Yes'
        : (liveJ.facility_exists === false || liveJ.hostel_exists === 'no'
          ? 'Not confirmed on accessible official pages'
          : (c.hostel_available && !/contact|not/i.test(c.hostel_available) ? c.hostel_available : 'Verify with official hostel office'));
      const hType = liveJ.hostel_type || (c.hostel_available && /boys|girls|women/i.test(c.hostel_available) ? c.hostel_available : 'Not specified in retrieved notice');
      const feeLine = (liveJ.hostel_fee && !/not published/i.test(liveJ.hostel_fee)) ? liveJ.hostel_fee : (dbHostelFee ? `₹${Number(dbHostelFee).toLocaleString('en-IN')}/yr${dbMessFee ? ` + Mess: ${dbMessFee}` : ''}` : '');
      const vacLine = liveJ.vacancies || liveJ.vacancies_status || 'Current hostel vacancies were not published in the available official sources.';
      const appHist = (app.getCollegeHistory ? app.getCollegeHistory(c.college_id) : []);
      const apiHist = histRecords.find(h => h.college_id === c.college_id && h.hostel_fee);
      const fallbackHist = apiHist || appHist.find(h => String(h.category || '').includes('fee') && h.record_summary);
      let extraText = (liveH && liveH.summary_text && normStatus(liveH.verification_status) !== 'Not Found') ? liveH.summary_text : '';
      if (!extraText && apiHist && apiHist.hostel_fee) extraText = `Historical ${apiHist.academic_year}: ${apiHist.hostel_fee}`;
      else if (!extraText && fallbackHist) extraText = `Historical ${fallbackHist.academic_year}: ${fallbackHist.record_summary}`;
      return `<li><strong>HOSTEL INFORMATION — ${app.esc(c.college_name)}</strong>
        <div><strong>Hostel Facility Exists:</strong> ${app.esc(existsLabel)}</div>
        <div><strong>Hostel Type:</strong> ${app.esc(hType)}</div>
        <div><strong>Hostel / Mess Fees:</strong> ${app.esc(feeLine || (liveH && liveH.fee_value) || 'Not published in available official sources')}</div>
        <div><strong>Current Availability / Vacancies:</strong> ${app.esc(vacLine)}</div>
        ${extraText ? `<div><strong>Official Notice Details:</strong> ${app.esc(extraText)}</div>` : ''}
        ${renderMetaFooter(liveH, c.official_website || v.verifiedWebsite, app)}
      </li>`;
    }).join('');
    const title = lang === 'te' ? '<p><strong>అధికారిక హాస్టల్ సమాచారం:</strong></p>' : '<p><strong>Hostel Facilities, Fees &amp; Official Notice Status:</strong></p>';
    return `${title}<ol class="result-list">${items}</ol>`;
  }

  function renderFeesLiveCard(colleges, lang, app, mlInfo) {
    const verifiedMap = (window.CampusVerifiedData && window.CampusVerifiedData.colleges) || {};
    const blocks = colleges.slice(0, 4).map(c => {
      const v = verifiedMap[c.college_id] || {};
      const liveF = getLiveIntel(mlInfo, c.college_id, 'fees');
      const liveJ = (liveF && liveF.extracted_json_parsed) || {};
      const slabs = Array.isArray(liveJ.course_fee_slabs) ? liveJ.course_fee_slabs : [];
      const courses = app.uniqueCourses(getLiveCourses(mlInfo, c.college_id, app));
      const site = c.official_website || v.verifiedWebsite || '';
      const admUrl = liveJ.admission_url || c.admission_portal_url || v.admissionPortalUrl || '';
      const slabsHtml = slabs.length
        ? `<ul style="margin:6px 0 6px 18px;font-size:0.93em">${slabs.map(sl => `<li><strong>${app.esc(sl.course)}:</strong> ${app.esc(sl.annual)}${sl.total ? ` <span class="muted">(${app.esc(sl.total)})</span>` : ''}</li>`).join('')}</ul>`
        : '';
      const courseRowsHtml = !slabs.length && courses.length
        ? `<ul style="margin:6px 0 6px 18px;font-size:0.92em">${courses.map(r => {
            const name = app.courseTitle(r);
            const dur = r.duration ? ` (${r.duration})` : '';
            const tf = r.tuition_fee || r.tuition_fee_annual_inr_synthetic || '';
            const feeTxt = /^\d+(\.\d+)?$/.test(String(tf).trim()) ? `₹${Number(tf).toLocaleString('en-IN')}/yr` : (tf && !/contact/i.test(String(tf)) ? tf : 'Verify fee order on official portal');
            const extra = [r.total_fee ? `Total: ${r.total_fee}` : '', r.hostel_fee ? `Hostel: ${r.hostel_fee}` : ''].filter(Boolean).join(' · ');
            return `<li><strong>${app.esc(name)}${app.esc(dur)}:</strong> ${app.esc(feeTxt)}${extra ? ` (${app.esc(extra)})` : ''}</li>`;
          }).join('')}</ul>`
        : '';
      const liveSum = liveF && normStatus(liveF.verification_status) !== 'Not Found'
        ? `<div><strong>Official Fee Schedule (${app.esc(liveF.academic_year || 'Current')}):</strong> ${app.esc(liveF.summary_text)}</div>`
        : (c.fee_note ? `<div><strong>Fee Overview:</strong> ${app.esc(c.fee_note)}</div>` : (v.feeNote ? `<div><strong>Fee Note:</strong> ${app.esc(v.feeNote)}</div>` : ''));
      const linksLine = admUrl && /^https?:\/\//i.test(admUrl)
        ? `<div><a href="${app.esc(admUrl)}" target="_blank" rel="noopener noreferrer">Official Admissions &amp; Fee Portal ↗</a></div>`
        : '';
      return `<li><strong>Course-wise Fee Details — ${app.esc(c.college_name)}</strong>${slabsHtml}${courseRowsHtml}${liveSum}${linksLine}${renderMetaFooter(liveF, site, app)}</li>`;
    }).join('');
    const heading = lang === 'te' ? '<p><strong>కోర్సుల వారీగా ఫీజు వివరాలు:</strong></p>' : '<p><strong>Course-Wise Fee Schedules &amp; Breakdown:</strong></p>';
    return `${heading}<ol class="result-list">${blocks}</ol>`;
  }

  function renderCollegeScholarshipsLiveCard(colleges, lang, app, mlInfo) {
    const blocks = colleges.slice(0, 4).map(c => {
      const liveS = getLiveIntel(mlInfo, c.college_id, 'scholarships');
      const liveJ = (liveS && liveS.extracted_json_parsed) || {};
      const schemes = Array.isArray(liveJ.schemes) ? liveJ.schemes : [];
      const listHtml = schemes.length
        ? `<ul style="margin:6px 0 6px 18px;font-size:0.92em">${schemes.map(s => `<li>${app.esc(s)}</li>`).join('')}</ul>`
        : `<div>${app.esc((liveS && liveS.summary_text) || 'AP Jagananna Vidya Deevena / Vasathi Deevena & National Scholarship Portal (NSP) schemes apply per eligibility.')}</div>`;
      return `<li><strong>Scholarships &amp; Fee Reimbursement — ${app.esc(c.college_name)}</strong>${listHtml}${renderMetaFooter(liveS, c.official_website, app)}</li>`;
    }).join('');
    return `<p><strong>${lang === 'te' ? 'కళాశాల స్కాలర్‌షిప్ &amp; ఫీజు రీయింబర్స్‌మెంట్ వివరాలు:' : 'College Scholarship &amp; Fee Waiver Details:'}</strong></p><ol class="result-list">${blocks}</ol>`;
  }

  function renderCollegeAdmissionsCoursesCard(colleges, lang, app, mlInfo) {
    const blocks = colleges.slice(0, 4).map(c => {
      const liveA = getLiveIntel(mlInfo, c.college_id, 'admissions');
      const liveJ = (liveA && liveA.extracted_json_parsed) || {};
      const courses = app.uniqueCourses(getLiveCourses(mlInfo, c.college_id, app));
      const exams = Array.isArray(liveJ.entrance_exams) && liveJ.entrance_exams.length ? liveJ.entrance_exams.join(', ') : 'OAMDC / State Counseling';
      const admUrl = liveJ.admission_url || c.admission_portal_url || c.official_website;
      const courseLines = courses.map(r => {
        const dur = r.duration ? ` (${r.duration})` : '';
        const seats = r.seat_intake ? ` · Intake: ${r.seat_intake}` : '';
        return `<li><strong>${app.esc(app.courseTitle(r))}${app.esc(dur)}:</strong> ${app.esc(r.eligibility || liveJ.eligibility || '10+2 / Relevant Degree')}${app.esc(seats)}</li>`;
      }).join('');
      return `<li><strong>Courses, Eligibility &amp; Admissions — ${app.esc(c.college_name)}</strong>
        <div><strong>Admission Pathway:</strong> ${app.esc(exams)}</div>
        <div><strong>Eligibility:</strong> ${app.esc(liveJ.eligibility || (courses[0] && courses[0].eligibility) || 'See official admission brochure')}</div>
        ${courseLines ? `<ul style="margin:6px 0 6px 18px;font-size:0.92em">${courseLines}</ul>` : ''}
        <div><a href="${app.esc(c.official_website)}" target="_blank" rel="noopener noreferrer">Official Website ↗</a> · <a href="${app.esc(admUrl)}" target="_blank" rel="noopener noreferrer">Official Admissions Portal ↗</a></div>
        ${renderMetaFooter(liveA, c.official_website, app)}
      </li>`;
    }).join('');
    return `<p><strong>${lang === 'te' ? 'కోర్సులు, అర్హత &amp; అడ్మిషన్ లింకులు:' : 'Courses, Eligibility &amp; Official Admission Links:'}</strong></p><ol class="result-list">${blocks}</ol>`;
  }

  function renderInternshipsLiveCard(colleges, lang, app, mlInfo) {
    const verifiedMap = (window.CampusVerifiedData && window.CampusVerifiedData.colleges) || {};
    const blocks = colleges.slice(0, 4).map(c => {
      const v = verifiedMap[c.college_id] || {};
      const liveI = getLiveIntel(mlInfo, c.college_id, 'internships');
      const liveJ = (liveI && liveI.extracted_json_parsed) || {};
      const courses = getLiveCourses(mlInfo, c.college_id, app);
      const dbInt = courses.map(r => r.internship_info || r.internship_opportunities_synthetic).find(x => x && !/not publicly/i.test(String(x)));
      const partners = Array.isArray(liveJ.companies_or_partners) && liveJ.companies_or_partners.length
        ? liveJ.companies_or_partners.join(', ')
        : (Array.isArray(liveJ.partners) && liveJ.partners.length ? liveJ.partners.join(', ') : '');
      const depts = Array.isArray(liveJ.departments) && liveJ.departments.length ? liveJ.departments.slice(0, 6).join(', ') : '';
      const summary = liveI && normStatus(liveI.verification_status) !== 'Not Found'
        ? liveI.summary_text
        : (dbInt || 'Official internship statistics, partner companies, and stipend details were not published on the accessible pages checked.');
      return `<li><strong>Internship Opportunities — ${app.esc(c.college_name)}</strong>
        <div><strong>Summary:</strong> ${app.esc(summary)}</div>
        ${depts ? `<div><strong>Departments Covered:</strong> ${app.esc(depts)}</div>` : ''}
        ${partners ? `<div><strong>Organizations / Partners:</strong> ${app.esc(partners)}</div>` : ''}
        <div><strong>Stipend:</strong> ${app.esc(liveJ.stipend || 'Not Disclosed')} · <strong>Duration:</strong> ${app.esc(liveJ.duration || 'As per CBCS / department guidelines')}</div>
        ${renderMetaFooter(liveI, c.official_website || v.verifiedWebsite, app)}
      </li>`;
    }).join('');
    return `<p><strong>${lang === 'te' ? 'ఇంటర్న్‌షిప్ అవకాశాలు:' : 'Internship Programs, Partners &amp; Stipend Status:'}</strong></p><ol class="result-list">${blocks}</ol>`;
  }

  function renderPlacementsLiveCard(colleges, lang, app, mlInfo, recruitersOnly = false) {
    const verifiedMap = (window.CampusVerifiedData && window.CampusVerifiedData.colleges) || {};
    const blocks = colleges.slice(0, 4).map(c => {
      const v = verifiedMap[c.college_id] || {};
      const liveP = getLiveIntel(mlInfo, c.college_id, 'placements');
      const liveJ = (liveI => liveI)(liveP && liveP.extracted_json_parsed) || {};
      const courses = getLiveCourses(mlInfo, c.college_id, app);
      const medVal = courses.map(r => r.average_package || r.median_salary_lpa_synthetic).find(x => /^\d+(\.\d+)?$/.test(String(x || '').trim()));
      const hiVal = courses.map(r => r.highest_package || r.highest_salary_lpa_synthetic).find(x => /^\d+(\.\d+)?$/.test(String(x || '').trim()));
      const dbYear = courses.map(r => r.placement_year).find(Boolean);
      const yr = (liveP && liveP.academic_year) || dbYear || 'Latest Disclosed Cycle';
      const recruitersList = Array.isArray(liveJ.top_recruiters) && liveJ.top_recruiters.length
        ? liveJ.top_recruiters
        : (Array.isArray(liveJ.recruiters) && liveJ.recruiters.length ? liveJ.recruiters : []);
      const recruiters = recruitersList.length ? recruitersList.join(', ') : '';
      const medianDisplay = liveJ.median_package || (medVal ? `₹${medVal} LPA` : 'Not Disclosed');
      const highestDisplay = liveJ.highest_package || (hiVal ? `₹${hiVal} LPA` : 'Not Disclosed');
      const avgDisplay = liveJ.average_package || 'Not Disclosed';
      const placedDisplay = liveJ.students_placed || (liveJ.placed_count ? `${liveJ.placed_count} students` : 'Not Disclosed');
      const pctDisplay = liveJ.placement_percentage || 'Not Disclosed';
      return `<li><strong>${recruitersOnly ? 'Top Recruiting Companies' : 'Placement Statistics'} — ${app.esc(c.college_name)}</strong>
        <div><strong>Academic Year:</strong> ${app.esc(yr)}</div>
        ${recruitersOnly ? '' : `<div><strong>Highest Package:</strong> ${app.esc(highestDisplay)} · <strong>Average:</strong> ${app.esc(avgDisplay)} · <strong>Median:</strong> ${app.esc(medianDisplay)} · <strong>Placement %:</strong> ${app.esc(pctDisplay)} · <strong>Placed Count:</strong> ${app.esc(placedDisplay)}</div>`}
        ${recruiters ? `<div><strong>Recruiters Mentioned in Source:</strong> ${app.esc(recruiters)}</div>` : (recruitersOnly ? '<div><strong>Recruiters:</strong> Not enumerated cleanly in retrieved HTML/PDF text; inspect official placement cell link below.</div>' : '')}
        ${liveP && liveP.summary_text && normStatus(liveP.verification_status) !== 'Not Found' ? `<div><strong>Official Report Summary:</strong> ${app.esc(liveP.summary_text)}</div>` : (v.placementNote ? `<div>${app.esc(v.placementNote)}</div>` : '')}
        ${renderMetaFooter(liveP, liveJ.placement_report_url || c.official_website || v.verifiedWebsite, app)}
      </li>`;
    }).join('');
    return `<p><strong>${recruitersOnly ? 'Campus Recruiting Companies:' : 'Placement Statistics (Single Academic Year Shown Cleanly):'}</strong></p><ol class="result-list">${blocks}</ol>`;
  }

  function renderNotificationsLiveCard(colleges, lang, app, mlInfo) {
    const blocks = colleges.slice(0, 4).map(c => {
      const liveN = getLiveIntel(mlInfo, c.college_id, 'notifications');
      const liveA = getLiveIntel(mlInfo, c.college_id, 'admissions');
      const items = [liveN, liveA].filter(Boolean);
      const noticeLinks = (liveN && liveN.extracted_json_parsed && Array.isArray(liveN.extracted_json_parsed.notifications))
        ? liveN.extracted_json_parsed.notifications.slice(0, 4).map(n => `<li><a href="${app.esc(n.url)}" target="_blank" rel="noopener noreferrer">${app.esc(n.title)} ↗</a></li>`).join('')
        : '';
      const desc = items.length
        ? items.map(x => `<div><strong>${app.esc(x.category.toUpperCase())} (${app.esc(x.academic_year || 'Latest')}):</strong> ${app.esc(x.summary_text)}${renderMetaFooter(x, c.official_website, app)}</div>`).join('')
        : '<div>No recent notifications extracted yet; check official portal link.</div>';
      return `<li><strong>Official Notifications — ${app.esc(c.college_name)}</strong>${desc}${noticeLinks ? `<ul style="margin:4px 0 4px 18px;font-size:0.9em">${noticeLinks}</ul>` : ''}</li>`;
    }).join('');
    return `<p><strong>Latest Official Circulars &amp; Admission Notices:</strong></p><ol class="result-list">${blocks}</ol>`;
  }

  function withFollowUps(html, prompts) {
    const clean = (prompts || []).filter(Boolean).slice(0, 3);
    if (!clean.length) return html;
    const esc = window.CampusApp ? window.CampusApp.esc : s => String(s);
    return `${html}<div class="followup-bar">${clean.map(p => `<button type="button" class="followup-btn" data-prompt="${esc(p)}">${esc(p)}</button>`).join('')}</div>`;
  }

  function friendlyBilingualReply(rawQuery, lang) {
    const q = String(rawQuery || '').trim().toLowerCase();
    const teGreetings = [
      [/^(నమస్కారం|నమస్తే|హాయ్|హలో|namaskaram|namaste)/i, 'నమస్కారం! 😊 నేను EduNexaAI. ఆంధ్రప్రదేశ్ & జాతీయ కళాశాలలు, కోర్సులు, స్కాలర్‌షిప్‌లు లేదా చదువు అంశాల గురించి అడగండి!'],
      [/^(ధన్యవాదాలు|థాంక్స్|thanks|thank you)/i, 'మీకు ఎల్లప్పుడూ సహాయం చేయడానికి సిద్ధంగా ఉన్నాను! 😊 ఇంకేమైనా తెలుసుకోవాలనుకుంటున్నారా?'],
      [/^(బై|వెళ్తున్నాను|bye|goodbye)/i, 'శుభదినం! 👋 మీ చదువులో విజయం సాధించాలని కోరుకుంటున్నాను!']
    ];
    if (lang === 'te') {
      for (const [re, msg] of teGreetings) {
        if (re.test(rawQuery.trim())) {
          return withFollowUps(`<p>${msg}</p>`, [
            'విజయవాడలోని కళాశాలలు చూపించు',
            'స్కాలర్‌షిప్‌లు ఏవి ఉన్నాయి?',
            'B.Tech కోర్సులు చూపించు'
          ]);
        }
      }
    }
    if (window.CampusFriendly) {
      const f = window.CampusFriendly.reply(rawQuery);
      if (f) {
        if (lang === 'te') {
          if (/^(hi|hello|hey|hii)/i.test(q)) return withFollowUps('<p>హాయ్! 😊 మీకు కళాశాలలు, కోర్సులు, ఫీజులు, స్కాలర్‌షిప్‌లు లేదా చదువు అంశాలపై ఎలా సహాయం చేయగలను?</p>', ['విజయవాడ కళాశాలలు', 'AP స్కాలర్‌షిప్‌లు', 'B.Tech కోర్సులు']);
          if (/^(thank|thanks|thx|ty)/i.test(q)) return '<p>ధన్యవాదాలు! 😊 ఇంకా ఏదైనా కళాశాల లేదా కోర్సు గురించి అడగండి.</p>';
        }
        return withFollowUps(`<p>${f}</p>`, [
          'Show colleges near Vijayawada.',
          'Find scholarships.',
          'Recommend career paths.'
        ]);
      }
    }
    return null;
  }

  function updateContextPill() {
    const pill = document.getElementById('chatContextPill');
    if (!pill) return;
    if (!context.lastColleges.length && !context.lastLocation && !context.lastCourse) {
      pill.hidden = true;
      return;
    }
    const parts = [];
    if (context.lastColleges.length === 1) parts.push(context.lastColleges[0].college_name);
    else if (context.lastColleges.length > 1) parts.push(`${context.lastColleges.length} colleges`);
    else if (context.lastLocation) parts.push(context.lastLocation);
    if (context.lastCourse) parts.push(context.lastCourse);
    if (context.lastDomain) parts.push(context.lastDomain);
    pill.textContent = `Context: ${parts.join(' · ')}`;
    pill.hidden = false;
  }

  function renderHostelAnswer(colleges, lang, app, mlInfo = null) {
    const verifiedMap = (window.CampusVerifiedData && window.CampusVerifiedData.colleges) || {};
    if (!colleges.length) {
      return lang === 'te'
        ? '<p>దయచేసి ఏ కళాశాల హాస్టల్ వివరాలు కావాలో పేరు చెప్పండి (ఉదా: "NIT Warangal hostel").</p>'
        : '<p>Which college would you like hostel details for? Try asking for a specific institution such as <em>“NIT Warangal hostel”</em> or <em>“Andhra Loyola College hostel”</em>.</p>';
    }
    const histRecords = (mlInfo && mlInfo.historical_fallback && mlInfo.historical_fallback.fees) || [];
    const items = colleges.slice(0, 6).map(c => {
      const v = verifiedMap[c.college_id] || {};
      const status = (v.hostelStatus === 'Not Yet Verified' ? 'Not Found' : v.hostelStatus) || 'Not Found';
      const note = v.hostelNote || '';
      const site = v.verifiedWebsite || c.official_website;
      const appHist = (app.getCollegeHistory ? app.getCollegeHistory(c.college_id) : []);
      const apiHist = histRecords.find(h => h.college_id === c.college_id && h.hostel_fee);
      const fallbackHist = apiHist || appHist.find(h => String(h.category || '').includes('fee') && h.record_summary);
      let hostelDetail = note;
      if (!hostelDetail || hostelDetail.toLowerCase().includes('contact the college')) {
        if (apiHist && apiHist.hostel_fee) {
          hostelDetail = `According to available ${apiHist.academic_year} institutional information: ${apiHist.hostel_fee} (Historical · Source: ${apiHist.source_name}). Confirm current 2026–27 hostel charges with the college.`;
        } else if (fallbackHist) {
          hostelDetail = `According to available ${fallbackHist.academic_year} records: ${fallbackHist.record_summary} (Source: ${fallbackHist.source_name}).`;
        } else {
          hostelDetail = 'Current hostel details were not published in the available official sources.';
        }
      }
      return `<li><strong>${app.esc(c.college_name)}</strong><div><strong>Availability:</strong> ${app.esc(c.hostel_available || 'Facility details not disclosed')}</div><div>${app.esc(hostelDetail)}</div><div class="meta">Status: ${app.esc(status)}${v.lastVerified ? ` · Verified ${app.esc(v.lastVerified)}` : ''}</div>${/^https?:\/\//i.test(site) ? `<div><a href="${app.esc(site)}" target="_blank" rel="noopener noreferrer">Official Website ↗</a></div>` : ''}</li>`;
    }).join('');
    const title = lang === 'te' ? '<p>అధికారిక &amp; చారిత్రక హాస్టల్ సమాచారం:</p>' : '<p><strong>Hostel availability, historical disclosures &amp; verified status:</strong></p>';
    return `${title}<ol class="result-list">${items}</ol>`;
  }

  function renderScholarshipsChat(lang, app) {
    const list = (window.CampusVerifiedData && window.CampusVerifiedData.scholarships) || [];
    if (!list.length) return '<p>This information is not currently available from our verified sources.</p>';
    const htmlList = list.map(s => {
      const title = lang === 'te' && s.nameTe ? s.nameTe : s.name;
      const benefit = lang === 'te' && s.benefitTe ? s.benefitTe : s.benefit;
      const elig = (lang === 'te' && s.eligibilityTe ? s.eligibilityTe : s.eligibility).slice(0, 2).join(' ');
      return `<li><strong>${app.esc(title)}</strong><br><span>${app.esc(elig)}</span><div><strong>${lang === 'te' ? 'ప్రయోజనం' : 'Benefit'}:</strong> ${app.esc(benefit)}</div><div><a href="${app.esc(s.officialUrl)}" target="_blank" rel="noopener noreferrer">${app.esc(s.portalLabel)} ↗</a> · <span class="badge badge-verified">${app.esc(s.verificationStatus)}</span></div></li>`;
    }).join('');
    const intro = lang === 'te'
      ? '<p>ఆంధ్రప్రదేశ్ మరియు జాతీయ విద్యార్థుల కోసం <strong>అధికారిక స్కాలర్‌షిప్ పోర్టల్స్</strong>:</p>'
      : '<p>Here are <strong>officially verified government &amp; AICTE scholarship portals</strong>:</p>';
    return withFollowUps(`${intro}<ol class="result-list">${htmlList}</ol><p class="meta">Open Scholarship Finder in the workspace for category filters.</p>`, [
      lang === 'te' ? 'అడ్మిషన్ గడువులు చూపించు' : 'Show admission deadlines',
      'Show colleges near Vijayawada.'
    ]);
  }

  function renderDeadlinesChat(lang, app) {
    const list = (window.CampusVerifiedData && window.CampusVerifiedData.deadlines) || [];
    if (!list.length) return '<p>This information is not currently available from our verified sources.</p>';
    const htmlList = list.map(d => {
      const title = lang === 'te' && d.titleTe ? d.titleTe : d.title;
      const miles = d.milestones.slice(0, 2).map(m => `${app.esc(m.label)}: <strong>${app.esc(m.date)}</strong>`).join(' · ');
      return `<li><strong>${app.esc(title)}</strong><div>${miles}</div><div><a href="${app.esc(d.officialUrl)}" target="_blank" rel="noopener noreferrer">${app.esc(d.portalLabel)} ↗</a> · <span class="badge badge-verified">${app.esc(d.verificationStatus)}</span></div></li>`;
    }).join('');
    const intro = lang === 'te'
      ? '<p>అధికారిక పోర్టల్స్ నుండి ధృవీకరించబడిన <strong>అడ్మిషన్ &amp; స్కాలర్‌షిప్ షెడ్యూల్‌లు</strong>:</p>'
      : '<p><strong>Verified official admission &amp; scholarship timelines:</strong></p>';
    const note = lang === 'te'
      ? '<p class="meta">2027 తేదీలు అధికారిక ప్రకటన తర్వాతే పోర్టల్‌లో ప్రచురించబడతాయి.</p>'
      : '<p class="meta">Upcoming 2027 cycle dates are awaiting official confirmation and are never fabricated.</p>';
    return withFollowUps(`${intro}<ol class="result-list">${htmlList}</ol>${note}`, [
      'Find scholarships.',
      'Find the best colleges for B.Tech.'
    ]);
  }

  function renderEntranceExamsChat(lang) {
    if (lang === 'te') {
      return withFollowUps(
        `<p><strong>ప్రధాన ప్రవేశ పరీక్షలు (Entrance Examinations):</strong></p>
        <ul class="result-list">
          <li><strong>AP EAPCET:</strong> ఆంధ్రప్రదేశ్ ఇంజనీరింగ్ &amp; ఫార్మసీ కౌన్సెలింగ్ (<a href="https://cets.apsche.ap.gov.in/" target="_blank" rel="noopener noreferrer">cets.apsche.ap.gov.in</a>).</li>
          <li><strong>AP OAMDC (ప్రవేశ పరీక్ష అవసరం లేదు):</strong> విజయవాడ డిగ్రీ కళాశాలలకు 10+2 మార్కుల ఆధారంగా కౌన్సెలింగ్ (<a href="https://cap.apcfss.in/" target="_blank" rel="noopener noreferrer">cap.apcfss.in</a>).</li>
          <li><strong>JEE Main &amp; JEE Advanced:</strong> NITలకు JEE Main; IITలకు JEE Main + JEE Advanced (<a href="https://josaa.nic.in/" target="_blank" rel="noopener noreferrer">josaa.nic.in</a>).</li>
          <li><strong>GATE / IIT JAM:</strong> M.Tech కోసం GATE; M.Sc కోసం IIT JAM.</li>
        </ul>`,
        ['అడ్మిషన్ గడువులు చూపించు', 'విజయవాడలోని కళాశాలలు చూపించు']
      );
    }
    return withFollowUps(
      `<p><strong>Verified Entrance Examinations &amp; Admission Pathways:</strong></p>
      <ul class="result-list">
        <li><strong>AP Degree Colleges (B.Sc, B.Com, BBA, BCA, B.A.):</strong> No separate state entrance test required — admissions run via <a href="https://cap.apcfss.in/" target="_blank" rel="noopener noreferrer">APSCHE OAMDC</a> on 10+2 merit.</li>
        <li><strong>AP EAPCET:</strong> State-level entrance exam for Andhra Pradesh Engineering &amp; Pharmacy seats (<a href="https://cets.apsche.ap.gov.in/" target="_blank" rel="noopener noreferrer">cets.apsche.ap.gov.in</a>).</li>
        <li><strong>JEE Main (NITs) &amp; JEE Advanced (IITs):</strong> National B.Tech entrance tests routed through <a href="https://josaa.nic.in/" target="_blank" rel="noopener noreferrer">JoSAA Counselling</a>.</li>
        <li><strong>GATE &amp; IIT JAM:</strong> Postgraduate entrance tests for M.Tech (COAP/CCMT) and M.Sc (JAM/CCMN).</li>
      </ul>`,
      ['Show admission deadlines', 'Find the best colleges for B.Tech.']
    );
  }

  function renderAdmissionGuideChat(lang) {
    return renderEntranceExamsChat(lang);
  }

  function renderCareerChat(rawQuery, lang, app) {
    const paths = (window.CampusVerifiedData && window.CampusVerifiedData.careerPaths) || [];
    const q = rawQuery.toLowerCase();
    const matched = paths.filter(p => p.interests.some(k => q.includes(k)) || p.courses.some(c => q.includes(c.toLowerCase().replace('.', ''))));
    const picks = matched.length ? matched.slice(0, 2) : paths.slice(0, 3);
    const items = picks.map(p => {
      const title = lang === 'te' && p.titleTe ? p.titleTe : p.title;
      const summary = lang === 'te' && p.summaryTe ? p.summaryTe : p.summary;
      return `<li><strong>${app.esc(title)}</strong><div>${app.esc(summary)}</div><div><strong>${lang === 'te' ? 'సూచించిన కోర్సులు' : 'Courses'}:</strong> ${app.esc(p.courses.join(', '))} · <strong>${lang === 'te' ? 'నైపుణ్యాలు' : 'Key skills'}:</strong> ${app.esc(p.skills.slice(0, 3).join(', '))}</div></li>`;
    }).join('');
    const intro = lang === 'te'
      ? '<p>మీ ఆసక్తులకు సరిపోయే <strong>కెరీర్ &amp; కోర్సు మార్గాలు</strong>:</p>'
      : '<p>Recommended <strong>course &amp; career pathways</strong>:</p>';
    return withFollowUps(`${intro}<ul class="result-list">${items}</ul><p class="meta">Open Career Guidance in the sidebar to match your interests directly with dataset colleges.</p>`, [
      'Find the best colleges for B.Tech.',
      'Show colleges near Vijayawada.'
    ]);
  }

  function renderRichCompareChat(colleges, lang, app, mlInfo = null) {
    const verifiedMap = (window.CampusVerifiedData && window.CampusVerifiedData.colleges) || {};
    const list = colleges.slice(0, 4);
    const colsHtml = list.map(c => {
      const rows = getLiveCourses(mlInfo, c.college_id, app);
      const courses = app.unique(rows.map(r => `${r.course_name}${r.specialization && app.norm(r.specialization) !== app.norm(r.course_name) ? ` (${r.specialization})` : ''}`)).slice(0, 5);
      const v = verifiedMap[c.college_id] || {};
      const liveF = getLiveIntel(mlInfo, c.college_id, 'fees');
      const liveH = getLiveIntel(mlInfo, c.college_id, 'hostel');
      const liveI = getLiveIntel(mlInfo, c.college_id, 'internships');
      const liveP = getLiveIntel(mlInfo, c.college_id, 'placements');
      const livePJ = (liveP && liveP.extracted_json_parsed) || {};
      const medVal = rows.map(r => r.average_package || r.median_salary_lpa_synthetic).find(x => /^\d+(\.\d+)?$/.test(String(x || '').trim()));
      const tuitionNums = rows.map(r => Number(r.tuition_fee || r.tuition_fee_annual_inr_synthetic)).filter(n => !Number.isNaN(n) && n > 0);
      const feeSummary = tuitionNums.length
        ? `₹${Math.min(...tuitionNums).toLocaleString('en-IN')}${Math.max(...tuitionNums) > Math.min(...tuitionNums) ? `–₹${Math.max(...tuitionNums).toLocaleString('en-IN')}` : ''}/yr`
        : (liveF && normStatus(liveF.verification_status) !== 'Not Found' ? liveF.summary_text : (v.feeNote || 'Not Disclosed'));
      const hostelSummary = (liveH && normStatus(liveH.verification_status) !== 'Not Found' ? liveH.summary_text : (v.hostelNote && !/contact the college/i.test(v.hostelNote) ? v.hostelNote : (c.hostel_available || 'Not Found')));
      const intSummary = (liveI && normStatus(liveI.verification_status) !== 'Not Found' ? liveI.summary_text : (rows.map(r => r.internship_info).find(x => x && !/not publicly/i.test(x)) || 'Not Disclosed'));
      const pkgSummary = livePJ.median_package || (medVal ? `Median ₹${medVal} LPA` : (liveP && normStatus(liveP.verification_status) !== 'Not Found' ? liveP.summary_text : 'Not Disclosed'));
      const recSummary = Array.isArray(livePJ.recruiters) && livePJ.recruiters.length ? livePJ.recruiters.slice(0, 5).join(', ') : 'Not Disclosed';
      const web = /^https?:\/\//i.test(c.official_website) ? c.official_website : (v.verifiedWebsite || '');
      return {
        college: c,
        courses: courses.join(', ') || 'Not Disclosed',
        feeSummary,
        hostelSummary,
        intSummary,
        pkgSummary,
        recSummary,
        nirf: c.nirf_rank || v.nirfRank || 'Participating',
        web
      };
    });

    const th = colsHtml.map(x => `<th>${app.esc(x.college.college_name)}<br><small>${app.esc(x.college.city_place)}, ${app.esc(x.college.college_type)}</small></th>`).join('');
    const row = (label, getter) => `<tr><th>${app.esc(label)}</th>${colsHtml.map(x => `<td>${getter(x)}</td>`).join('')}</tr>`;
    const table = `<div style="overflow-x:auto"><table class="compare-table" style="width:100%;font-size:0.88em;border-collapse:collapse">
      <thead><tr><th>Metric</th>${th}</tr></thead>
      <tbody>
        ${row('Courses Offered', x => app.esc(x.courses))}
        ${row('Fees', x => app.esc(x.feeSummary))}
        ${row('Hostel', x => app.esc(x.hostelSummary))}
        ${row('Internships', x => app.esc(x.intSummary))}
        ${row('Packages', x => app.esc(x.pkgSummary))}
        ${row('Top Recruiters', x => app.esc(x.recSummary))}
        ${row('Accreditation / NIRF', x => app.esc(x.nirf))}
        ${row('Official Source', x => x.web ? `<a href="${app.esc(x.web)}" target="_blank" rel="noopener noreferrer">Official Link ↗</a>` : 'Not Available')}
      </tbody>
    </table></div>`;

    const intro = lang === 'te'
      ? `<p>మీరు ఎంచుకున్న <strong>${colsHtml.length} కళాశాలల</strong> పోలిక:</p>`
      : `<p>Verified side-by-side comparison across <strong>${colsHtml.length} institution${colsHtml.length === 1 ? '' : 's'}</strong> (up to 4):</p>`;
    return withFollowUps(`${intro}${table}`, [
      `Fees in ${list[0].college_name}`,
      `Hostel in ${list[0].college_name}`,
      `Placements in ${list[0].college_name}`
    ]);
  }

  function resolveDomainClarification(domain, colleges, lang, app) {
    const sampleNames = colleges.slice(0, 3).map(c => `${domain.charAt(0).toUpperCase() + domain.slice(1)} in ${c.college_name}`);
    const promptMsg = lang === 'te'
      ? `<p>మీరు ఏ కళాశాల <strong>${app.esc(domain)}</strong> వివరాలు తెలుసుకోవాలనుకుంటున్నారు? లేదా అందుబాటులో ఉన్న కళాశాలల సమాచారాన్ని పోల్చమంటారా?</p>`
      : `<p>Which college would you like to know about? Or I can compare the available <strong>${app.esc(domain)}</strong> information across these ${colleges.length} colleges.</p>`;
    return withFollowUps(promptMsg, [...sampleNames.slice(0, 2), `Compare ${colleges[0].college_name} and ${colleges[1].college_name}`]);
  }

  function buildResponse(rawQuery, mlInfo = null) {
    const app = window.CampusApp;
    if (!app) return { html: '', intent: 'unknown', confidence: 0, is_unanswered: true };
    const lang = detectReplyLang(rawQuery);
    const mlIntent = mlInfo ? mlInfo.intent : null;
    const mlConf = mlInfo ? (mlInfo.confidence || 0) : 0;

    // 1. Immediate Admin Knowledge Base retrieval (takes effect without model retraining)
    if (mlInfo && mlInfo.knowledge_match) {
      const kb = mlInfo.knowledge_match;
      const ansText = (lang === 'te' && kb.answer_te) ? kb.answer_te : kb.answer_en;
      const srcHtml = kb.source_url && /^https?:\/\//i.test(kb.source_url)
        ? `<div><a href="${app.esc(kb.source_url)}" target="_blank" rel="noopener noreferrer">Official Source ↗</a></div>`
        : '';
      return {
        html: withFollowUps(
          `<p>${app.esc(ansText)}</p>${srcHtml}<p class="meta">Knowledge Base · Status: ${app.esc(kb.verification_status || 'Officially Verified')}</p>`,
          ['Show colleges near Vijayawada.', 'Find scholarships.']
        ),
        intent: kb.intent || mlIntent || 'knowledge_base',
        confidence: kb.match_score || mlConf || 0.95,
        is_unanswered: false
      };
    }

    // 2. Greetings / small talk
    const friendly = friendlyBilingualReply(rawQuery, lang);
    if (friendly) {
      return { html: friendly, intent: mlIntent || 'greetings_small_talk', confidence: mlConf || 0.95, is_unanswered: false };
    }

    const allRecords = app.getRecords();
    const allColleges = app.getColleges();
    if (!allRecords.length) {
      return {
        html: lang === 'te'
          ? '<p>డేటాసెట్ ఇంకా లోడ్ కాలేదు. దయచేసి లోకల్ HTTP సర్వర్ ద్వారా తెరవండి.</p>'
          : '<p>The dataset has not loaded yet. Please run this project using the server and refresh.</p>',
        intent: mlIntent || 'system',
        confidence: mlConf,
        is_unanswered: false
      };
    }

    const translated = translateTokens(rawQuery);
    const q = app.norm(translated);
    if (!q) {
      return {
        html: lang === 'te' ? '<p>దయచేసి మీ ప్రశ్నను నమోదు చేయండి.</p>' : '<p>Please enter a question.</p>',
        intent: 'empty',
        confidence: 0,
        is_unanswered: false
      };
    }

    // 2. Direct support for suggested prompts & ML-classified intents
    if (/\b(best colleges for b ?tech|best b ?tech|top b ?tech)\b/.test(q) && !detectLocation(q, app)) {
      const engColleges = allColleges.filter(c => c.college_type === 'IIT' || c.college_type === 'NIT');
      context.lastColleges = engColleges.slice();
      context.lastCourse = 'B.Tech';
      context.lastLocation = null;
      context.lastDomain = 'courses';
      updateContextPill();
      const vMap = (window.CampusVerifiedData && window.CampusVerifiedData.colleges) || {};
      const list = engColleges.map(c => {
        const v = vMap[c.college_id] || {};
        return `<li><strong>${app.esc(c.college_name)}</strong> (${app.esc(c.city_place)}, ${app.esc(c.state)})<div>${app.esc(v.placementNote || 'Check official website')}</div><div><a href="${app.esc(v.verifiedWebsite || c.official_website)}" target="_blank" rel="noopener noreferrer">Official Website ↗</a></div></li>`;
      }).join('');
      return {
        html: withFollowUps(`<p><strong>Engineering Institutes offering B.Tech in your verified dataset (${engColleges.length}):</strong></p><ol class="result-list">${list}</ol>`, ['Compare IIT Madras and IIT Bombay', 'Explain admission procedures.']),
        intent: mlIntent || 'btech_mtech_courses',
        confidence: mlConf || 0.9,
        is_unanswered: false
      };
    }

    if (/\b(compare two universities|compare two colleges|compare universities)\b/.test(q)) {
      const sample = allColleges.filter(c => c.college_id === 'IIT001' || c.college_id === 'NIT005');
      return { html: renderRichCompareChat(sample, lang, app), intent: mlIntent || 'college_comparisons', confidence: mlConf || 0.9, is_unanswered: false };
    }

    if (/\b(explain admission procedures|admission procedure|admission procedures)\b/.test(q)) {
      return { html: renderAdmissionGuideChat(lang), intent: mlIntent || 'admissions', confidence: mlConf || 0.9, is_unanswered: false };
    }

    // Entities from ML backend + local fallback
    let mentioned = [];
    if (mlInfo && mlInfo.entities && Array.isArray(mlInfo.entities.college_ids) && mlInfo.entities.college_ids.length) {
      mentioned = mlInfo.entities.college_ids.map(id => allColleges.find(c => c.college_id === id)).filter(Boolean);
    }
    if (!mentioned.length) mentioned = app.findMentionedColleges(q);

    let location = (mlInfo && mlInfo.entities && mlInfo.entities.locations && mlInfo.entities.locations[0]) || app.detectLocation(q);
    let courseTerm = (mlInfo && mlInfo.entities && mlInfo.entities.courses && mlInfo.entities.courses[0]) || app.detectCourseFilters(q);

    // Special notifications query if a specific college is mentioned
    if ((/\b(notification|notifications|circular|circulars|latest update|latest news)\b/.test(q) || mlIntent === 'admission_deadlines') && mentioned.length) {
      return {
        html: withFollowUps(renderNotificationsLiveCard(mentioned, lang, app, mlInfo), [`Fees in ${mentioned[0].college_name}`, `Admissions in ${mentioned[0].college_name}`]),
        intent: mlIntent || 'admission_deadlines',
        confidence: mlConf || 0.85,
        is_unanswered: false
      };
    }

    // Map ML intent + local regex into domain/topic
    const special = detectSpecialTopic(q);
    if (special === 'scholarships' || (!special && mlIntent === 'scholarships' && mlConf >= 0.45)) {
      if (mentioned.length) {
        return {
          html: withFollowUps(renderCollegeScholarshipsLiveCard(mentioned, lang, app, mlInfo), [`Fees in ${mentioned[0].college_name}`, `Admissions in ${mentioned[0].college_name}`]),
          intent: mlIntent || 'scholarships',
          confidence: mlConf || 0.88,
          is_unanswered: false
        };
      }
      return { html: renderScholarshipsChat(lang, app), intent: mlIntent || 'scholarships', confidence: mlConf || 0.85, is_unanswered: false };
    }
    if (special === 'deadlines' || (!special && mlIntent === 'admission_deadlines' && mlConf >= 0.45)) {
      return { html: renderDeadlinesChat(lang, app), intent: mlIntent || 'admission_deadlines', confidence: mlConf || 0.85, is_unanswered: false };
    }
    if (special === 'career' || (!special && mlIntent === 'career_guidance' && mlConf >= 0.45)) {
      return { html: renderCareerChat(translated, lang, app), intent: mlIntent || 'career_guidance', confidence: mlConf || 0.85, is_unanswered: false };
    }
    if (special === 'entrance' || (!special && mlIntent === 'entrance_examinations' && mlConf >= 0.45 && !mentioned.length)) {
      return { html: renderEntranceExamsChat(lang), intent: mlIntent || 'entrance_examinations', confidence: mlConf || 0.85, is_unanswered: false };
    }

    const intentToDomain = {
      college_fees: 'fees',
      hostel_fees: 'hostel',
      hostel_availability: 'hostel',
      admissions: 'admissions',
      eligibility: 'admissions',
      placements: 'placements',
      recruiting_companies: 'placements',
      internships: 'internships',
      btech_mtech_courses: 'courses',
      degree_courses: 'courses'
    };

    let domain = detectFlexibleDomain(q) || app.detectDomain(q) || (mlConf >= 0.40 ? intentToDomain[mlIntent] : null);

    // Check multi-turn follow-up context
    const hasFollowUpCue = isFollowUpReference(rawQuery) || (mlIntent === 'follow_up_questions' && mlConf >= 0.40);

    // Special handling: "Best B.Tech colleges in Vijayawada?" -> stores matching colleges, then "What about fees?" asks clarification!
    if (!mentioned.length && !location && (hasFollowUpCue || (domain && context.lastColleges.length && !courseTerm))) {
      if (context.lastColleges.length > 1 && domain && domain !== 'courses') {
        context.lastDomain = domain;
        updateContextPill();
        return {
          html: resolveDomainClarification(domain, context.lastColleges, lang, app),
          intent: mlIntent || 'follow_up_questions',
          confidence: mlConf || 0.8,
          is_unanswered: false
        };
      }
      mentioned = context.lastColleges.slice();
    }
    if (!location && !mentioned.length && hasFollowUpCue && context.lastLocation) {
      location = context.lastLocation;
    }
    if (!courseTerm && hasFollowUpCue && context.lastCourse && !domain) {
      courseTerm = context.lastCourse;
    }

    // "Best B.Tech colleges in Vijayawada?" or "Colleges in Vijayawada" with location + optional course
    if (location && /\b(college|colleges|university|universities|institute|institutes|best|top|list|show|find|near|nearby)\b/.test(q) && (!domain || domain === 'courses')) {
      let matching = allColleges.filter(c => app.norm(c.city_place) === app.norm(location) || app.norm(c.district) === app.norm(location) || app.norm(c.state) === app.norm(location));
      let notePrefix = '';
      if (courseTerm) {
        const courseFiltered = matching.filter(c => app.collegeRecords(c).some(r => app.norm(r.course_name).includes(app.norm(courseTerm))));
        if (courseFiltered.length) matching = courseFiltered;
        else notePrefix = `<p>No colleges in <strong>${app.esc(location)}</strong> offer <strong>${app.esc(courseTerm)}</strong> in the current dataset. Here are the colleges in ${app.esc(location)} instead:</p>`;
      }
      context.lastColleges = matching.slice();
      context.lastLocation = location;
      if (courseTerm) context.lastCourse = courseTerm;
      context.lastDomain = 'courses';
      updateContextPill();

      const listHtml = notePrefix ? `${notePrefix}<ol class="result-list">${matching.map(c => `<li><strong>${app.esc(c.college_name)}</strong> (${app.esc(c.college_type)}) — ${app.esc(c.city_place)}${c.official_website && /^https?:\/\//i.test(c.official_website) ? ` · <a href="${app.esc(c.official_website)}" target="_blank" rel="noopener noreferrer">Official Website</a>` : ''}</li>`).join('')}</ol>` : app.renderCollegeList(matching);
      return {
        html: withFollowUps(listHtml, ['What about fees?', `Compare ${matching[0]?.college_name || 'Andhra Loyola College'} and ${matching[1]?.college_name || 'KBN College'}`]),
        intent: mlIntent || 'college_locations',
        confidence: mlConf || 0.85,
        is_unanswered: false
      };
    }

    // Update context when fresh entities are matched
    if (mentioned.length) context.lastColleges = mentioned.slice();
    if (location) context.lastLocation = location;
    if (courseTerm) context.lastCourse = courseTerm;
    if (domain) context.lastDomain = domain;
    context.turnCount += 1;
    updateContextPill();

    // Comparison intent (up to 4 colleges)
    if ((/\b(compare|comparison|versus|vs)\b/.test(` ${q} `) || mlIntent === 'college_comparisons') && mentioned.length >= 2) {
      return { html: renderRichCompareChat(mentioned, lang, app, mlInfo), intent: mlIntent || 'college_comparisons', confidence: mlConf || 0.88, is_unanswered: false };
    }

    // Historical Fallback Intent / Explicit Academic Year Questions
    const wantsHistorical = mlIntent === 'historical_fees_placements' || /\b(last year|previous year|past year|2024|2025|historical)\b/.test(q) || /గత సంవత్సరం|పాత/.test(rawQuery);
    if (wantsHistorical && mlInfo && mlInfo.historical_fallback && mlInfo.historical_fallback.records && mlInfo.historical_fallback.records.length) {
      const recs = mlInfo.historical_fallback.records.slice(0, 8);
      const list = recs.map(r => {
        const srcLink = r.source_url && /^https?:\/\//i.test(r.source_url)
          ? `<a href="${app.esc(r.source_url)}" target="_blank" rel="noopener noreferrer">${app.esc(r.source_name)} ↗</a>`
          : app.esc(r.source_name);
        return `<li><strong>${app.esc(r.college_name)}</strong> <span class="badge badge-source">${app.esc(r.academic_year)} · ${app.esc(r.verification_status)}</span><div>${app.esc(r.record_summary)}</div><div class="meta">Category: ${app.esc(r.category)} · Source: ${srcLink} · Last verified: ${app.esc(r.last_verified)}</div></li>`;
      }).join('');
      const intro = lang === 'te'
        ? '<p><strong>చారిత్రక (గత విద్యా సంవత్సరం) కళాశాలల వివరాలు:</strong> (ప్రస్తుత 2026–27 ఫీజులు/వివరాలను దయచేసి కళాశాలలో నిర్ధారించుకోండి)</p>'
        : '<p><strong>Historical Academic-Year Information</strong> (clearly labelled — current 2026–27 official figures should always be confirmed directly with the institution):</p>';
      return {
        html: withFollowUps(`${intro}<ol class="result-list">${list}</ol>`, ['Find scholarships.', 'Show colleges near Vijayawada.']),
        intent: mlIntent || 'historical_fees_placements',
        confidence: mlConf || 0.85,
        is_unanswered: false
      };
    }

    // Dedicated NIRF / Cutoffs / Fee Waiver / Facilities Intents
    if (mlIntent === 'nirf_rankings' && mlConf >= 0.45) {
      const rankList = (mentioned.length ? mentioned : allColleges.filter(c => {
        const vv = (window.CampusVerifiedData && window.CampusVerifiedData.colleges[c.college_id]) || {};
        return Boolean(vv.nirfRank);
      })).slice(0, 10).map(c => {
        const vv = (window.CampusVerifiedData && window.CampusVerifiedData.colleges[c.college_id]) || {};
        return `<li><strong>${app.esc(c.college_name)}</strong> (${app.esc(c.city_place)}, ${app.esc(c.state)}) — <strong>${app.esc(vv.nirfRank || 'NIRF Participating')}</strong> <div class="meta">Source: ${app.esc(vv.sourceName || 'NIRF India')}</div></li>`;
      }).join('');
      return {
        html: withFollowUps(`<p><strong>Verified NIRF &amp; Accreditation Standings:</strong></p><ol class="result-list">${rankList}</ol>`, ['Compare NIT Warangal and NIT Trichy', 'Best B.Tech colleges']),
        intent: 'nirf_rankings',
        confidence: mlConf,
        is_unanswered: false
      };
    }

    if (mlIntent === 'cutoffs_allotment' && mlConf >= 0.45 && !mentioned.length) {
      return {
        html: withFollowUps(
          `<p><strong>Admission Seat Allotment &amp; Cutoff Pathways:</strong></p><ul class="result-list"><li><strong>AP Degree Colleges (OAMDC):</strong> No entrance cutoff rank — 100% 10+2 merit allotment on <a href="https://cap.apcfss.in/" target="_blank" rel="noopener noreferrer">cap.apcfss.in</a>.</li><li><strong>AP Engineering (AP EAPCET):</strong> State-level rank allotment via <a href="https://cets.apsche.ap.gov.in/" target="_blank" rel="noopener noreferrer">APSCHE EAPCET</a>.</li><li><strong>NITs / IITs (JoSAA / CSAB):</strong> Opening and closing JEE Main / JEE Advanced category ranks are published round-wise on <a href="https://josaa.nic.in/" target="_blank" rel="noopener noreferrer">josaa.nic.in</a>.</li></ul>`,
          ['Explain admission procedures.', 'Show admission deadlines']
        ),
        intent: 'cutoffs_allotment',
        confidence: mlConf,
        is_unanswered: false
      };
    }

    // Nearby colleges intent
    if (mlIntent === 'nearby_colleges' && !mentioned.length && !domain) {
      return {
        html: withFollowUps(
          lang === 'te'
            ? '<p>మీకు దగ్గరలోని కళాశాలలను చూడటానికి సైడ్‌బార్‌లోని <strong>Location Explorer</strong> ఉపయోగించండి లేదా నగరం/కళాశాల పేరు చెప్పండి.</p>'
            : '<p>To discover nearby colleges with exact distances, open <strong>Location Explorer</strong> in the sidebar and click <em>“Use My Location”</em> or choose a reference campus. Most AP institutions in this dataset are in Vijayawada (NTR District).</p>',
          ['Show colleges near Vijayawada.', 'Tell me about Andhra Loyola College']
        ),
        intent: 'nearby_colleges',
        confidence: mlConf || 0.85,
        is_unanswered: false
      };
    }

    // Hostel domain
    if (domain === 'hostel') {
      const targetColleges = mentioned.length
        ? mentioned
        : (location ? allColleges.filter(c => app.norm(c.city_place) === app.norm(location) || app.norm(c.district) === app.norm(location)) : []);
      const hostelHtml = renderHostelAnswer(targetColleges, lang, app, mlInfo);
      const targetName = targetColleges[0] ? targetColleges[0].college_name : 'NIT Warangal';
      return {
        html: withFollowUps(hostelHtml, [`Fees in ${targetName}`, `Placements in ${targetName}`]),
        intent: mlIntent || 'hostel_availability',
        confidence: mlConf || 0.85,
        is_unanswered: false
      };
    }

    // Live College-Specific Structured Domains (Fees, Internships, Placements / Recruiters, Admissions / Courses)
    if (mentioned.length && (domain === 'fees' || domain === 'internships' || domain === 'placements' || domain === 'admissions' || domain === 'courses')) {
      const targetName = mentioned[0].college_name;
      let structuredHtml = '';
      if (domain === 'fees') {
        structuredHtml = renderFeesLiveCard(mentioned, lang, app, mlInfo);
      } else if (domain === 'internships') {
        structuredHtml = renderInternshipsLiveCard(mentioned, lang, app, mlInfo);
      } else if (domain === 'admissions' || domain === 'courses') {
        structuredHtml = renderCollegeAdmissionsCoursesCard(mentioned, lang, app, mlInfo);
      } else {
        const recruitersOnly = mlIntent === 'recruiting_companies' || /\b(recruit\w*|compan\w*|employer\w*|hiring)\b/.test(q);
        structuredHtml = renderPlacementsLiveCard(mentioned, lang, app, mlInfo, recruitersOnly);
      }
      const medNote = mlInfo && mlInfo.confidence_band === 'medium'
        ? '<p class="meta">Need a narrower breakdown (e.g., course-specific fee, single academic year, or admission portal)? Pick a follow-up below.</p>'
        : '';
      return {
        html: withFollowUps(`${structuredHtml}${medNote}`, [`Courses in ${targetName}`, `Hostel in ${targetName}`, `Placements in ${targetName}`]),
        intent: mlIntent || domain,
        confidence: mlConf || 0.88,
        is_unanswered: false
      };
    }

    // Core 5 college domains (when filtered by city/course without specific college card)
    if (domain) {
      if (!mentioned.length && !location && !courseTerm) {
        const unknown = app.unknownCollegeHint(q);
        if (unknown) {
          return {
            html: withFollowUps(
              lang === 'te'
                ? `<p><strong>${app.esc(unknown)}</strong> ప్రస్తుత డేటాసెట్‌లో లేదు. నేను లేని సమాచారాన్ని కల్పించను.</p><p>లభ్యమైన ${allColleges.length} కళాశాలలు: ${allColleges.map(c => app.esc(c.college_name)).join('; ')}.</p>`
                : `<p><strong>${app.esc(unknown)}</strong> was not found in our database. No information will be fabricated for unlisted institutions.</p><p>Available institutions (${allColleges.length}): ${allColleges.map(c => app.esc(c.college_name)).join('; ')}.</p>`,
              ['Show colleges near Vijayawada.', 'Find the best colleges for B.Tech.']
            ),
            intent: mlIntent || domain,
            confidence: mlConf,
            is_unanswered: true
          };
        }
      }
      const coreReply = app.answerDomain(translated, domain, mentioned, location, courseTerm);
      const prefix = lang === 'te' ? `<p><em>తెలుగు సారాంశం:</em> ధృవీకరించబడిన ${app.esc(domain)} వివరాలు:</p>` : '';
      const followTarget = mentioned[0] ? mentioned[0].college_name : (location === 'Vijayawada' ? 'Andhra Loyola College' : 'NIT Warangal');
      const followUps = domain === 'courses'
        ? [`Fees in ${followTarget}`, `Hostel in ${followTarget}`, `Placements in ${followTarget}`]
        : [`Courses in ${followTarget}`, `Hostel in ${followTarget}`, 'Find scholarships.'];
      return {
        html: withFollowUps(`${prefix}${coreReply}`, followUps),
        intent: mlIntent || domain,
        confidence: mlConf || 0.82,
        is_unanswered: false
      };
    }

    // College detailed comprehensive overview (All 8 Domains)
    if (mentioned.length) {
      const c = mentioned[0];
      const rows = app.collegeRecords(c);
      const verified = (window.CampusVerifiedData && window.CampusVerifiedData.colleges[c.college_id]) || {};
      const courses = app.unique(rows.map(r => r.course_name)).join(', ');
      const branches = app.unique(rows.map(r => r.specialization)).join(', ');
      const site = /^https?:\/\//i.test(c.official_website) ? c.official_website : (verified.verifiedWebsite || '');
      const admLive = getLiveIntel(mlInfo, c.college_id, 'admissions');
      const admUrl = (admLive && admLive.extracted_json_parsed && admLive.extracted_json_parsed.admission_url) || c.admission_portal_url || verified.admissionPortalUrl || site;
      const siteHtml = site ? `<a href="${app.esc(site)}" target="_blank" rel="noopener noreferrer">${app.esc(site)} ↗</a>` : 'Information not available';
      const admHtml = admUrl ? `<a href="${app.esc(admUrl)}" target="_blank" rel="noopener noreferrer">Official Admissions Portal ↗</a>` : '';
      const feeLive = getLiveIntel(mlInfo, c.college_id, 'fees');
      const placeLive = getLiveIntel(mlInfo, c.college_id, 'placements');
      const hostelLive = getLiveIntel(mlInfo, c.college_id, 'hostel');
      const internLive = getLiveIntel(mlInfo, c.college_id, 'internships');
      const scholLive = getLiveIntel(mlInfo, c.college_id, 'scholarships');
      const recs = (placeLive && placeLive.extracted_json_parsed && Array.isArray(placeLive.extracted_json_parsed.top_recruiters))
        ? placeLive.extracted_json_parsed.top_recruiters.join(', ')
        : '';
      const feeStr = (feeLive && normStatus(feeLive.verification_status) !== 'Not Found')
        ? feeLive.summary_text
        : (c.fee_note || verified.feeNote || 'Not Found');
      const placeStr = (placeLive && normStatus(placeLive.verification_status) !== 'Not Found')
        ? placeLive.summary_text
        : (c.placement_note || verified.placementNote || 'Not Found');
      const hostelStr = (hostelLive && normStatus(hostelLive.verification_status) !== 'Not Found')
        ? hostelLive.summary_text
        : (c.hostel_note || c.hostel_available || 'Current hostel status awaiting official notice update');
      const internStr = (internLive && normStatus(internLive.verification_status) !== 'Not Found')
        ? internLive.summary_text
        : ((rows[0] && rows[0].internship_info) || 'Not Disclosed');
      const scholStr = (scholLive && normStatus(scholLive.verification_status) !== 'Not Found')
        ? scholLive.summary_text
        : 'AP Jagananna Vidya Deevena & NSP Central Scholarships';
      const eligStr = (admLive && admLive.extracted_json_parsed && admLive.extracted_json_parsed.eligibility) || (rows[0] && rows[0].eligibility) || 'Information not available';

      const summary = lang === 'te'
        ? `<p><strong>${app.esc(c.college_name)}</strong> (${app.esc(c.college_type)})</p>
           <ul class="result-list">
             <li><strong>చిరునామా:</strong> ${app.esc(verified.address || `${c.city_place}, ${c.district}, ${c.state}`)}</li>
             <li><strong>కోర్సులు &amp; బ్రాంచ్‌లు:</strong> ${app.esc(courses)} (${app.esc(branches)})</li>
             <li><strong>కోర్సుల వారీగా ఫీజులు:</strong> ${app.esc(feeStr)}</li>
             <li><strong>హాస్టల్ &amp; మెస్ ఫీజులు:</strong> ${app.esc(hostelStr)}</li>
             <li><strong>ఇంటర్న్‌షిప్‌లు:</strong> ${app.esc(internStr)}</li>
             <li><strong>ప్లేస్‌మెంట్స్ &amp; రిక్రూటర్లు:</strong> ${app.esc(placeStr)}${recs ? ` (${app.esc(recs)})` : ''}</li>
             <li><strong>అడ్మిషన్లు &amp; అర్హత:</strong> ${app.esc(eligStr)}</li>
             <li><strong>స్కాలర్‌షిప్‌లు:</strong> ${app.esc(scholStr)}</li>
             <li><strong>అధికారిక లింకులు:</strong> ${siteHtml}${admHtml ? ` · ${admHtml}` : ''}</li>
           </ul>
           <p class="meta">ఆధారం: ${app.esc(verified.sourceName || 'Official Website')} · చివరిగా తనిఖీ: ${app.esc(String(c.last_checked || '2026-12-10').slice(0, 10))}</p>`
        : `<p><strong>${app.esc(c.college_name)}</strong> <span class="badge badge-type">${app.esc(c.college_type)}</span> ${c.nirf_rank || verified.nirfRank ? `<span class="badge badge-source">${app.esc(c.nirf_rank || verified.nirfRank)}</span>` : ''}</p>
           <ul class="result-list">
             <li><strong>Location:</strong> ${app.esc(c.address || verified.address || `${c.city_place}, ${c.district}, ${c.state}`)}</li>
             <li><strong>Courses &amp; Eligibility:</strong> ${app.esc(courses)}${branches ? ` (${app.esc(branches)})` : ''} — <em>${app.esc(eligStr)}</em></li>
             <li><strong>Course-wise Fees:</strong> ${app.esc(feeStr)}</li>
             <li><strong>Hostel &amp; Mess Fees:</strong> ${app.esc(hostelStr)}</li>
             <li><strong>Internships:</strong> ${app.esc(internStr)}</li>
             <li><strong>Placements &amp; Recruiters:</strong> ${app.esc(placeStr)}${recs ? ` | Top Recruiters: ${app.esc(recs)}` : ''}</li>
             <li><strong>Scholarships:</strong> ${app.esc(scholStr)}</li>
             <li><strong>Official &amp; Admission Links:</strong> ${siteHtml}${admHtml ? ` · ${admHtml}` : ''}</li>
           </ul>
           <p class="meta">Source: ${app.esc((feeLive && feeLive.source_name) || verified.sourceName || 'Official Portal')} · Last checked: ${app.esc(String(c.last_checked || '2026-12-10').slice(0, 10))}</p>`;
      return {
        html: withFollowUps(summary, [`Fees in ${c.college_name}`, `Hostel in ${c.college_name}`, `Placements in ${c.college_name}`]),
        intent: mlIntent || 'college_discovery',
        confidence: mlConf || 0.85,
        is_unanswered: false
      };
    }

    if (/\b(all colleges|list colleges|show colleges|colleges|universities)\b/.test(q) || (mlIntent === 'college_discovery' && mlConf >= 0.55)) {
      context.lastColleges = allColleges.slice();
      updateContextPill();
      return {
        html: withFollowUps(app.renderCollegeList(allColleges), ['Show colleges near Vijayawada.', 'Find the best colleges for B.Tech.']),
        intent: mlIntent || 'college_discovery',
        confidence: mlConf || 0.85,
        is_unanswered: false
      };
    }

    // 3. Offline Academic Study Helper
    if (window.CampusStudy) {
      const study = window.CampusStudy.answer(rawQuery);
      if (study) {
        return {
          html: withFollowUps(study, ['Explain DBMS normalization', 'What is Binary Search?']),
          intent: mlIntent || 'general_student_questions',
          confidence: mlConf || 0.85,
          is_unanswered: false
        };
      }
    }

    // 4. Optional secure server-side AI explanation for general student/programming questions
    if (mlInfo && mlInfo.external_study_answer) {
      return {
        html: withFollowUps(`<p>${app.esc(mlInfo.external_study_answer)}</p><p class="meta">General academic guidance · College facts are never fabricated.</p>`, ['Explain DBMS normalization', 'Show colleges near Vijayawada.']),
        intent: mlIntent || 'general_student_questions',
        confidence: mlConf,
        is_unanswered: false
      };
    }

    // 5. Intelligent Unknown / Semantic Fallback Handling
    if (mlInfo && mlInfo.is_education_related && mlInfo.semantic_matches && mlInfo.semantic_matches.length && mlInfo.semantic_matches[0].similarity >= 0.25) {
      const suggestions = mlInfo.semantic_matches.map(m => m.matched_pattern).slice(0, 3);
      return {
        html: withFollowUps(
          lang === 'te'
            ? '<p>మీ విద్యా సంబంధిత ప్రశ్నపై పూర్తి స్పష్టత కోసం దయచేసి కళాశాల పేరు లేదా అంశాన్ని స్పష్టంగా చెప్పండి. దిగువ సూచనలను ప్రయత్నించండి:</p>'
            : '<p>Your question looks education-related, but I want to be sure I answer accurately without guessing. Did you mean one of these, or can you specify a college or topic?</p>',
          suggestions
        ),
        intent: mlIntent || 'general_student_questions',
        confidence: mlConf,
        is_unanswered: true
      };
    }

    return {
      html: withFollowUps(
        lang === 'te'
          ? '<p>క్షమించండి, ఈ ప్రశ్నకు ధృవీకరించబడిన సమాధానం నా వద్ద లేదు. నేను తప్పు సమాచారాన్ని కల్పించను.</p><p>మీరు <strong>కళాశాలలు, ఫీజులు, హాస్టల్, స్కాలర్‌షిప్‌లు, ప్రవేశ పరీక్షలు, అడ్మిషన్ గడువులు</strong> లేదా <strong>DBMS / OS / ML</strong> గురించి అడగవచ్చు.</p>'
          : '<p>This information is not currently available from our verified sources, and I could not match that to the offline academic notes.</p><p>Could you clarify which <strong>college, course, or study topic</strong> you are asking about? You can also click 👎 below so our administrator can review and expand the training dataset.</p>',
        ['Show colleges near Vijayawada.', 'Find scholarships.', 'Explain DBMS normalization']
      ),
      intent: mlIntent || 'unknown',
      confidence: mlConf,
      is_unanswered: true
    };
  }

  function detectLocation(q, app) {
    return app.detectLocation(q);
  }

  function reply(rawQuery) {
    return buildResponse(rawQuery, null).html;
  }

  async function replyAsync(rawQuery) {
    let mlInfo = null;
    try {
      const app = window.CampusApp;
      const studentEmail = app && app.getUserKey ? app.getUserKey() : 'guest';
      const payload = {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query: rawQuery,
          lang: detectReplyLang(rawQuery),
          student_email: studentEmail,
          context: {
            last_colleges: context.lastColleges.map(c => c.college_id),
            last_location: context.lastLocation,
            last_course: context.lastCourse,
            last_domain: context.lastDomain
          }
        })
      };
      const res = app && app.apiFetch
        ? await app.apiFetch('/api/chat/intent', payload)
        : await fetch('/api/chat/intent', payload);
      if (res.ok) mlInfo = await res.json();
    } catch (_) {
      // Static-only server fallback if FastAPI backend is not running
    }
    const out = buildResponse(rawQuery, mlInfo);
    if (mlInfo && mlInfo.conversation_id) out.conversation_id = mlInfo.conversation_id;
    return out;
  }

  function resetContext() {
    context.lastColleges = [];
    context.lastDomain = null;
    context.lastLocation = null;
    context.lastCourse = null;
    context.lastIntent = null;
    updateContextPill();
  }

  window.CampusChatbot = {
    reply,
    replyAsync,
    resetContext,
    getContext: () => ({ ...context })
  };
})();
