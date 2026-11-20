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
  history.unshift({ id: `${Date.now()}-${Math.random().toString(36).slice(2,8)}`, query, answer: answerText, time: new Date().toISOString() });
  localStorage.setItem(CAMPUS_HISTORY_KEY, JSON.stringify(history.slice(0, 200)));
  renderRecentChats();
}
function renderRecentChats() {
  const host = document.getElementById('recentList');
  if (!host) return;
  const history = readChatHistory().slice(0, 6);
  host.innerHTML = history.length ? history.map(item => `<button class="recent-item" type="button" data-recent-query="${String(item.query).replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;')}">${String(item.query).replace(/&/g,'&amp;').replace(/</g,'&lt;')}</button>`).join('') : '<small>No recent chats yet</small>';
}

const DATA_URL = 'data/college_course_dataset.csv';
let records = [];
let collegeMap = new Map();
const messages = document.getElementById('messages');
const form = document.getElementById('chatForm');
const input = document.getElementById('question');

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
    headers.forEach((h, i) => obj[h] = (r[i] ?? '').trim());
    return obj;
  });
}
function norm(s) { return String(s || '').toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9]+/g,' ').trim(); }
function esc(s) { return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function unique(arr) { return [...new Set(arr.filter(Boolean))]; }
function getColleges() { return [...collegeMap.values()]; }
function collegeRecords(c) { return records.filter(r => r.college_id === c.college_id); }
function linkFor(row) {
  const url = row.source_url && /^https?:\/\//i.test(row.source_url) ? row.source_url : row.official_website;
  if (!url || !/^https?:\/\//i.test(url)) return '';
  return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${row.source_url && /^https?:\/\//i.test(row.source_url) ? 'Source' : 'College website'}</a>`;
}
function addMessage(content, who='bot', html=false) {
  const row = document.createElement('div');
  row.className = `message ${who === 'user' ? 'user-message' : 'bot-message'}`;
  if (who !== 'user') {
    const avatar = document.createElement('div'); avatar.className='avatar-small'; avatar.textContent='C'; row.append(avatar);
  }
  const bubble = document.createElement('div');
  bubble.className = `bubble ${who === 'user' ? 'user-bubble' : 'bot-bubble'}`;
  if (html) bubble.innerHTML = content; else bubble.textContent = content;
  row.append(bubble); messages.append(row);
  messages.scrollTop = messages.scrollHeight;
  requestAnimationFrame(() => { messages.scrollTop = messages.scrollHeight; });
}
function renderCollegeList(list) {
  if (!list.length) return 'I could not find a matching college in the supplied dataset. Try a different spelling or location.';
  return `<p>I found <strong>${list.length}</strong> matching college${list.length===1?'':'s'} in your dataset:</p><ol class="result-list">${list.map(c=>`<li><strong>${esc(c.college_name)}</strong> — ${esc(c.city_place)}, ${esc(c.district)}${c.official_website && /^https?:\/\//i.test(c.official_website)?` · <a href="${esc(c.official_website)}" target="_blank" rel="noopener noreferrer">Website</a>`:''}</li>`).join('')}</ol><p class="meta">Results are limited to the uploaded dataset.</p>`;
}
function courseTitle(r) {
  const spec = r.specialization && norm(r.specialization)!==norm(r.course_name) ? ` — ${r.specialization}` : '';
  return `${r.course_name || 'Unnamed course'}${spec}`;
}
function uniqueCourses(rows) {
  const seen = new Set();
  return rows.filter(r => { const key=norm([r.college_id,r.course_level,r.course_name,r.specialization].join('|')); if(seen.has(key)) return false; seen.add(key); return true; });
}
function renderCourses(rows, title) {
  const items=uniqueCourses(rows);
  if(!items.length) return `<p>No matching course records were found for that combination.</p><p class="meta">Try removing the city or branch filter, or check which colleges are included in this dataset.</p>`;
  const shown=items.slice(0,70);
  return `<p>${esc(title)} <strong>(${items.length} matching records)</strong></p><ol class="result-list">${shown.map(r=>`<li><strong>${esc(courseTitle(r))}</strong> <span>— ${esc(r.college_name)}, ${esc(r.city_place)}</span>${r.verification_status?`<div class="meta">${esc(r.verification_status)}</div>`:''}${linkFor(r)?`<div>${linkFor(r)}</div>`:''}</li>`).join('')}</ol>${items.length>70?`<p class="meta">Showing first 70 unique course entries.</p>`:''}<p class="meta">Course availability and current admissions must be confirmed with the institution.</p>`;
}

const COLLEGE_ALIASES = {
  'National Institute of Technology Tiruchirappalli': ['nit trichy','nit tiruchirappalli','nitt'],
  'National Institute of Technology Rourkela': ['nit rourkela'],
  'National Institute of Technology Karnataka, Surathkal': ['nit surathkal','nit karnataka'],
  'National Institute of Technology Calicut': ['nit calicut','nit kozhikode'],
  'National Institute of Technology Warangal': ['nit warangal'],
  'Indian Institute of Technology Madras': ['iit madras','iit chennai'],
  'Indian Institute of Technology Delhi': ['iit delhi'],
  'Indian Institute of Technology Bombay': ['iit bombay','iit mumbai'],
  'Indian Institute of Technology Kanpur': ['iit kanpur'],
  'Indian Institute of Technology Kharagpur': ['iit kharagpur'],
  'Andhra Loyola College': ['andhra loyola'],
  'KBN College': ['kbn','k b n college'],
  'Maris Stella College': ['maris stella'],
  'Parvathaneni Brahmayya Siddhartha College of Arts & Science': ['pb siddhartha','pbsc','siddhartha college of arts'],
  'SRR & CVR Government Degree College': ['srr cvr','srr and cvr'],
  'Sri Durga Malleswara Siddhartha Mahila Kalasala': ['sdmsmk','durga malleswara siddhartha'],
};
function findMentionedColleges(q) {
  const hits = [];
  for (const c of getColleges()) {
    const full = norm(c.college_name);
    const aliases = [full, ...(COLLEGE_ALIASES[c.college_name] || []).map(norm)];
    if (aliases.some(a => a.length >= 3 && (` ${q} `).includes(` ${a} `))) hits.push(c);
  }
  return hits.sort((a,b)=>norm(b.college_name).length-norm(a.college_name).length);
}
function detectDomain(q) {
  if (/\b(fee|fees|tuition|academic fee|total course fee|hostel fee|mess fee|cost|price)\b/.test(q)) return 'fees';
  if (/\b(admission|admissions|eligibility|eligible|seat|seats|intake|apply|application|how to get admission)\b/.test(q)) return 'admissions';
  if (/\b(placement|placements|placed|salary|salaries|package|packages|median salary|highest salary)\b/.test(q)) return 'placements';
  if (/\b(internship|internships|intern|interns)\b/.test(q)) return 'internships';
  if (/\b(course|courses|branch|branches|specialization|specialisation|program|programs|programme|degree|btech|b tech|b\.tech|bsc|b sc|bca|bba|bcom|b com)\b/.test(q)) return 'courses';
  return null;
}
function collegeDomainRows(domain, rows) {
  const fieldMap = {
    fees: ['tuition_fee_annual_inr_synthetic','other_academic_fee_annual_inr_synthetic','estimated_total_course_fee_inr_synthetic','hostel_fee_annual_inr_synthetic','mess_fee_annual_inr_synthetic'],
    admissions: ['admission_process','eligibility','admission_seats_synthetic'],
    placements: ['placement_rate_percent_synthetic','median_salary_lpa_synthetic','highest_salary_lpa_synthetic','placement_year'],
    internships: ['internship_opportunities_synthetic','internship_duration_synthetic'],
  };
  const labels = {
    fees: [['Annual tuition fee','tuition_fee_annual_inr_synthetic','currency'],['Other academic fee','other_academic_fee_annual_inr_synthetic','currency'],['Estimated total course fee','estimated_total_course_fee_inr_synthetic','currency'],['Annual hostel fee','hostel_fee_annual_inr_synthetic','currency'],['Annual mess fee','mess_fee_annual_inr_synthetic','currency']],
    admissions: [['Admission process','admission_process'],['Eligibility','eligibility'],['Synthetic seat count','admission_seats_synthetic','number']],
    placements: [['Placement rate','placement_rate_percent_synthetic','percent'],['Median salary','median_salary_lpa_synthetic','lpa'],['Highest salary','highest_salary_lpa_synthetic','lpa'],['Placement year','placement_year']],
    internships: [['Internship opportunities','internship_opportunities_synthetic'],['Internship duration','internship_duration_synthetic']],
  };
  const fields=fieldMap[domain] || [];
  const populated=rows.filter(r=>fields.some(f=>String(r[f] ?? '').trim() !== ''));
  if (!populated.length) return `<p>No ${esc(domain)} values are populated in the supplied dataset for this selection.</p><p class="meta">I will not guess or invent missing information. Please confirm with the college's official website.</p>`;
  const shown=populated.slice(0,40);
  const list=shown.map(r=>{
    const values=labels[domain].map(([label,field,type])=>{
      const value=String(r[field] ?? '').trim();
      if (!value) return '';
      let display=esc(value);
      if (type==='currency' && /^\d+(\.\d+)?$/.test(value)) display=`₹${Number(value).toLocaleString('en-IN')}`;
      if (type==='number') display=`${esc(value)} seats (synthetic example)`;
      if (type==='percent') display=`${esc(value)}%`;
      if (type==='lpa') display=`${esc(value)} LPA`;
      return `<div><strong>${esc(label)}:</strong> ${display}</div>`;
    }).filter(Boolean).join('');
    const dataNote=r.data_type || r.verification_status || 'Dataset value';
    return `<li><strong>${esc(r.college_name)} — ${esc(courseTitle(r))}</strong>${values}<div class="meta">${esc(dataNote)}${r.placement_year && domain==='placements' ? ` · ${esc(r.placement_year)}` : ''}</div>${linkFor(r)?`<div>${linkFor(r)}</div>`:''}</li>`;
  }).join('');
  const domainTitle={fees:'Fee details',admissions:'Admission details',placements:'Placement details',internships:'Internship details'}[domain];
  return `<p>${domainTitle} found in the dataset <strong>(${populated.length} course records)</strong>:</p><ol class="result-list">${list}</ol>${populated.length>40?'<p class="meta">Showing the first 40 matching records.</p>':''}<p class="meta"><strong>Important:</strong> The workbook marks these numeric and descriptive values as SYNTHETIC / NOT OFFICIAL examples. They are for demonstration only and must not be treated as actual college figures. Verify current details with the institution.</p>`;
}
function detectCourseFilters(q) {
  const terms = unique(records.flatMap(r=>[r.course_name,r.specialization])).sort((a,b)=>norm(b).length-norm(a).length);
  let term=terms.find(t=>norm(t).length>2 && (` ${q} `).includes(` ${norm(t)} `));
  if (!term && /\b(b ?tech|btech)\b/.test(q)) term='B.Tech';
  if (!term && /\b(b ?sc)\b/.test(q)) term='B.Sc';
  if (!term && /\b(b ?com)\b/.test(q)) term='B.Com';
  if (!term && /\bbba\b/.test(q)) term='BBA';
  if (!term && /\bbca\b/.test(q)) term='BCA';
  if (!term && /\bm ?tech\b/.test(q)) term='M.Tech';
  return term;
}
function detectLocation(q) {
  const locations=unique(records.flatMap(r=>[r.city_place,r.district])).sort((a,b)=>norm(b).length-norm(a).length);
  return locations.find(loc=> (` ${q} `).includes(` ${norm(loc)} `));
}
function unknownCollegeHint(q) {
  const m=q.match(/\b(?:in|at|for|of)\s+([a-z0-9][a-z0-9 ]{1,50}?)(?:\s+(?:fees?|placements?|internships?|admissions?|courses?|branches?|admission|placement|internship|course)\b|$)/);
  if (!m) return '';
  const candidate=m[1].trim();
  if (!candidate || ['andhra pradesh','vijayawada','india'].includes(candidate)) return '';
  return candidate;
}
function answerDomain(query, domain, mentioned, location, courseTerm) {
  let rows=records;
  if (mentioned.length) rows=rows.filter(r=>mentioned.some(c=>c.college_id===r.college_id));
  if (location) rows=rows.filter(r=>norm(r.city_place)===norm(location)||norm(r.district)===norm(location));
  if (courseTerm) rows=rows.filter(r=>norm(r.course_name).includes(norm(courseTerm))||norm(r.specialization).includes(norm(courseTerm)));
  if (domain==='courses' && /\bdegree\b/.test(norm(query)) && !courseTerm) rows=rows.filter(r=>norm(r.college_type)==='degree');
  if (domain==='courses') return renderCourses(rows, `Course records${mentioned.length?` for ${mentioned.map(c=>c.college_name).join(', ')}`:''}${location?` in ${location}`:''}:`);
  if (!mentioned.length && !location && !courseTerm) {
    const colleges=getColleges();
    return `<p>I can search ${esc(domain)} details for the colleges in your dataset. Please include a college name, for example: “${domain} in NIT Warangal”.</p><p>Dataset coverage: <strong>${colleges.length} colleges</strong> and <strong>${records.length} course records</strong>.</p>`;
  }
  if (!rows.length) return `<p>I could not find ${esc(domain)} records for that college, location or course in the current dataset.</p><p class="meta">No unrelated college records are shown. Try a college included in this dataset.</p>`;
  return collegeDomainRows(domain, rows);
}
function answer(query) {
  const q=norm(query);
  if (!q) return 'Please enter a question.';
  if (window.CampusFriendly) {
    const friendly=window.CampusFriendly.reply(query);
    if (friendly) return friendly;
  }
  if (!records.length) return 'The dataset has not loaded yet. Please run this project using a local web server and refresh.';

  const domain=detectDomain(q);
  const mentioned=findMentionedColleges(q);
  const location=detectLocation(q);
  const courseTerm=detectCourseFilters(q);
  if (domain) {
    if (!mentioned.length && !location && !courseTerm) {
      const unknown=unknownCollegeHint(q);
      if (unknown) return `<p><strong>${esc(unknown)}</strong> was not found in the current dataset.</p><p>The current workbook contains 20 colleges: ${getColleges().map(c=>esc(c.college_name)).join('; ')}.</p><p class="meta">I won't substitute a different college or invent its details.</p>`;
    }
    return answerDomain(query,domain,mentioned,location,courseTerm);
  }

  if (/\b(compare|comparison|versus| vs )\b/.test(` ${q} `) && mentioned.length>=2) {
    return `<p>Here are the course-record counts for the colleges you named:</p><ul class="result-list">${mentioned.map(c=>`<li><strong>${esc(c.college_name)}</strong>: ${collegeRecords(c).length} dataset records · ${esc(c.city_place)}, ${esc(c.district)}</li>`).join('')}</ul><p class="meta">This compares dataset coverage, not college quality or ranking.</p>`;
  }
  if (mentioned.length && !domain) {
    const c=mentioned[0], rows=collegeRecords(c);
    return `<p><strong>${esc(c.college_name)}</strong></p><p>Location: ${esc(c.city_place)}, ${esc(c.district)}, ${esc(c.state)}</p><p>College type: ${esc(c.college_type||'Not listed')}</p><p>Dataset course records: <strong>${rows.length}</strong></p><p>${c.official_website && /^https?:\/\//i.test(c.official_website)?`Official website: <a href="${esc(c.official_website)}" target="_blank" rel="noopener noreferrer">${esc(c.official_website)}</a>`:'Official website is not listed in the dataset.'}</p><p class="meta">Current course availability and admissions must be confirmed with the institution.</p>`;
  }
  if (location && /\b(college|colleges|university|universities|institute|institutes)\b/.test(q)) {
    return renderCollegeList(getColleges().filter(c=>norm(c.city_place)===norm(location)||norm(c.district)===norm(location)));
  }
  if (window.CampusStudy) {
    const study=window.CampusStudy.answer(query);
    if (study) return study;
  }
  if (/\b(all colleges|list colleges|show colleges|colleges|universities)\b/.test(q)) return renderCollegeList(getColleges());
  return 'I can help with friendly conversation, Degree and B.Tech study questions, and the five college domains: courses, fees, admissions, placements and internships. Try “fees in NIT Warangal”, “internships at IIT Madras”, “B.Tech courses” or “Explain DBMS normalization”.';
}

async function loadDataset() {
  const state=document.getElementById('loadState');
  try {
    const response=await fetch(DATA_URL);
    if(!response.ok) throw new Error(`HTTP ${response.status}`);
    records=parseCSV(await response.text());
    collegeMap.clear();
    for(const r of records) if(r.college_id && !collegeMap.has(r.college_id)) collegeMap.set(r.college_id,r);
    document.getElementById('collegeCount').textContent=collegeMap.size;
    document.getElementById('recordCount').textContent=records.length.toLocaleString('en-IN');
    state.textContent='Dataset loaded';
    addMessage(`Dataset loaded successfully: ${collegeMap.size} colleges and ${records.length.toLocaleString('en-IN')} course records. Ask about courses, fees, admissions, placements or internships.`,'bot');
  } catch(err) {
    state.textContent='Could not load CSV';
    addMessage('I could not load the CSV file. Please keep the data folder beside index.html and run the project with a local web server (for example, VS Code Live Server). Opening index.html directly may block CSV loading.','bot');
    console.error(err);
  }
}
form.addEventListener('submit',e=>{e.preventDefault();const q=input.value.trim();if(!q)return;addMessage(q,'user');input.value='';setTimeout(()=>{const reply=answer(q);addMessage(reply,'bot',true);saveChatHistory(q,reply);},120);});
document.addEventListener('click',e=>{const recent=e.target.closest('[data-recent-query]');if(recent){input.value=recent.dataset.recentQuery;form.requestSubmit();return;}const b=e.target.closest('[data-prompt]');if(!b)return;input.value=b.dataset.prompt;form.requestSubmit();});
const accountEmail=document.getElementById('accountEmail'); if(accountEmail && CAMPUS_SESSION) accountEmail.textContent=CAMPUS_SESSION.email;
const logoutBtn=document.getElementById('logoutBtn'); if(logoutBtn) logoutBtn.addEventListener('click',()=>{localStorage.removeItem('campusCompassSession');window.location.href='login.html';});
renderRecentChats();
async function loadConversationModules() {
  const files = ['friendly.js', 'study.js'];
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
  addMessage('The conversation helper files could not be loaded. Keep friendly.js and study.js beside app.js, then refresh.', 'bot');
  loadDataset();
});
