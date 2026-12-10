/* English & Telugu localization module for EduNexaAI */
(function () {
  'use strict';

  const STRINGS = {
    en: {
      brandSubtitle: 'INTELLIGENT UNIVERSITY COMPANION',
      workspaceLabel: 'WORKSPACE',
      newChatBtn: 'New Chat',
      navAssistant: 'AI Assistant',
      navDiscovery: 'College Discovery',
      navMap: 'Location Explorer',
      navCompare: 'Smart Comparison',
      navCareer: 'Career Guidance',
      navScholarships: 'Scholarship Finder',
      navDeadlines: 'Admission Deadlines',
      navFavourites: 'Favourite Colleges',
      navAdmin: 'Admin Dashboard',
      historyLink: 'Chat History',
      recentChatsLabel: 'RECENT CHATS',
      profileLabel: 'Student Profile',
      settingsLabel: 'Settings',
      logoutBtn: 'Log out',
      globalSearchPlaceholder: 'Search colleges, cities, districts, or courses…',
      crumbPrefix: 'EDUNEXAAI',
      welcomeHeading: 'Welcome to EduNexaAI',
      welcomeSubtitle: 'Your intelligent companion for every step of your university journey.',
      statColleges: 'COLLEGES',
      statRecords: 'COURSE RECORDS',
      statRegion: 'ANDHRA PRADESH + IIT/NIT',
      cardChatTitle: 'AI Chat',
      cardChatDesc: 'Ask about colleges, courses, fees, admissions, or study notes.',
      cardDiscTitle: 'College Discovery',
      cardDiscDesc: 'Explore verified official profiles, logos, branches, and portals.',
      cardMapTitle: 'Location Explorer',
      cardMapDesc: 'Browse Andhra Pradesh & national campuses on an interactive map.',
      cardCmpTitle: 'Smart Comparison',
      cardCmpDesc: 'Compare up to 4 institutions side by side with verified sources.',
      cardCareerTitle: 'Career Guidance',
      cardCareerDesc: 'Match your interests and skills to courses and career paths.',
      cardScholTitle: 'Scholarships',
      cardScholDesc: 'Find official state, national NSP, and AICTE scholarship portals.',
      featuredTitle: 'Featured Colleges',
      recentExploredTitle: 'Recently Explored Colleges',
      chatTitle: 'EduNexaAI Student Assistant',
      chatSub: 'Context-aware · English & Telugu · Verified sources only',
      chatReady: 'READY',
      chatPlaceholder: 'Ask EduNexaAI anything about colleges, courses, fees, scholarships, or study topics… (Shift+Enter for new line)',
      sendBtn: 'Send',
      disclaimer: 'Verified-data guidance · Unavailable figures are marked transparently and never fabricated.',
      searchPlaceholder: 'Search college, address, city, district, or branch…',
      allDistricts: 'All Districts',
      allCities: 'All Cities',
      allTypes: 'All Types',
      allDegrees: 'All Degrees',
      allCourses: 'All Courses',
      allBranches: 'All Branches',
      apOnlyLabel: 'Andhra Pradesh Only',
      loadingText: 'Loading verified college dataset…',
      emptyColleges: 'No colleges match the selected filters. Try resetting one or more filters.',
      favSaved: 'Saved',
      favSave: 'Save',
      openProfile: 'View Details',
      addToCompare: '+ Compare',
      addedToCompare: 'In Compare',
      nearbyBtn: 'Use My Location',
      nearbyRefLabel: 'Reference: Vijayawada Center'
    },
    te: {
      brandSubtitle: 'తెలివైన విశ్వవిద్యాలయ సహాయకుడు',
      workspaceLabel: 'నావిగేషన్',
      newChatBtn: 'కొత్త చాట్',
      navAssistant: 'AI సహాయకుడు',
      navDiscovery: 'కళాశాలల శోధన',
      navMap: 'మ్యాప్ అన్వేషణ',
      navCompare: 'కళాశాలల పోలిక',
      navCareer: 'కెరీర్ గైడెన్స్',
      navScholarships: 'స్కాలర్‌షిప్ ఫైండర్',
      navDeadlines: 'అడ్మిషన్ గడువులు',
      navFavourites: 'ఇష్టమైన కళాశాలలు',
      navAdmin: 'అడ్మిన్ డ్యాష్‌బోర్డ్',
      historyLink: 'చాట్ చరిత్ర',
      recentChatsLabel: 'ఇటీవలి చాట్‌లు',
      profileLabel: 'విద్యార్థి ప్రొఫైల్',
      settingsLabel: 'సెట్టింగ్‌లు',
      logoutBtn: 'లాగ్ అవుట్',
      globalSearchPlaceholder: 'కళాశాలలు, నగరాలు, జిల్లాలు లేదా కోర్సులు వెతకండి…',
      crumbPrefix: 'EDUNEXAAI',
      welcomeHeading: 'EduNexaAI కి స్వాగతం',
      welcomeSubtitle: 'మీ విశ్వవిద్యాలయ ప్రయాణంలోని ప్రతి అడుగులో మీ తెలివైన సహాయకుడు.',
      statColleges: 'కళాశాలలు',
      statRecords: 'కోర్సు రికార్డులు',
      statRegion: 'ఆంధ్రప్రదేశ్ + IIT/NIT',
      cardChatTitle: 'AI చాట్',
      cardChatDesc: 'కళాశాలలు, కోర్సులు, ఫీజులు, అడ్మిషన్లు లేదా స్టడీ నోట్స్ అడగండి.',
      cardDiscTitle: 'కళాశాలల శోధన',
      cardDiscDesc: 'ధృవీకరించబడిన ప్రొఫైల్‌లు, లోగోలు, బ్రాంచ్‌లు మరియు పోర్టల్స్ చూడండి.',
      cardMapTitle: 'మ్యాప్ అన్వేషణ',
      cardMapDesc: 'ఆంధ్రప్రదేశ్ & జాతీయ క్యాంపస్‌లను ఇంటరాక్టివ్ మ్యాప్‌లో చూడండి.',
      cardCmpTitle: 'స్మార్ట్ పోలిక',
      cardCmpDesc: '4 కళాశాలల వరకు పక్కపక్కనే ధృవీకరించబడిన సమాచారంతో పోల్చండి.',
      cardCareerTitle: 'కెరీర్ గైడెన్స్',
      cardCareerDesc: 'మీ ఆసక్తులు మరియు నైపుణ్యాలకు తగిన కోర్సులు తెలుసుకోండి.',
      cardScholTitle: 'స్కాలర్‌షిప్‌లు',
      cardScholDesc: 'అధికారిక రాష్ట్ర, NSP మరియు AICTE స్కాలర్‌షిప్ పోర్టల్స్ కనుగొనండి.',
      featuredTitle: 'ప్రముఖ కళాశాలలు',
      recentExploredTitle: 'ఇటీవల చూసిన కళాశాలలు',
      chatTitle: 'EduNexaAI విద్యార్థి సహాయకుడు',
      chatSub: 'సందర్భాన్ని అర్థం చేసుకుంటుంది · తెలుగు & English · అధికారిక ఆధారాలు',
      chatReady: 'సిద్ధం',
      chatPlaceholder: 'కళాశాలలు, కోర్సులు, ఫీజులు, స్కాలర్‌షిప్‌లు లేదా చదువు గురించి అడగండి…',
      sendBtn: 'పంపండి',
      disclaimer: 'అధికారిక ఆధారాల మార్గదర్శనం · అందుబాటులో లేని వివరాలు స్పష్టంగా చూపబడతాయి.',
      searchPlaceholder: 'కళాశాల, చిరునామా, నగరం, జిల్లా లేదా బ్రాంచ్ వెతకండి…',
      allDistricts: 'అన్ని జిల్లాలు',
      allCities: 'అన్ని నగరాలు',
      allTypes: 'అన్ని రకాలు',
      allDegrees: 'అన్ని స్థాయిలు',
      allCourses: 'అన్ని కోర్సులు',
      allBranches: 'అన్ని బ్రాంచ్‌లు',
      apOnlyLabel: 'ఆంధ్రప్రదేశ్ మాత్రమే',
      loadingText: 'డేటాసెట్ లోడ్ అవుతోంది…',
      emptyColleges: 'మీ ఫిల్టర్లకు సరిపోయే కళాశాలలు లేవు.',
      favSaved: 'సేవ్ అయింది',
      favSave: 'సేవ్ చేయండి',
      openProfile: 'వివరాలు చూడండి',
      addToCompare: '+ పోల్చండి',
      addedToCompare: 'పోలికలో ఉంది',
      nearbyBtn: 'నా లొకేషన్ ఉపయోగించండి',
      nearbyRefLabel: 'సూచన: విజయవాడ కేంద్రం'
    }
  };

  function getUserEmail() {
    try {
      const s = JSON.parse(localStorage.getItem('campusCompassSession') || 'null');
      return (s && s.email ? s.email : 'guest').toLowerCase();
    } catch (_) {
      return 'guest';
    }
  }

  function storageKey() {
    return `campusCompassLang:${getUserEmail()}`;
  }

  function getLang() {
    const saved = localStorage.getItem(storageKey());
    return saved === 'te' ? 'te' : 'en';
  }

  function setLang(lang) {
    const next = lang === 'te' ? 'te' : 'en';
    localStorage.setItem(storageKey(), next);
    document.documentElement.lang = next;
    applyTranslations();
    window.dispatchEvent(new CustomEvent('campus:lang-change', { detail: { lang: next } }));
    return next;
  }

  function t(key) {
    const lang = getLang();
    return (STRINGS[lang] && STRINGS[lang][key]) || STRINGS.en[key] || key;
  }

  function applyTranslations() {
    document.querySelectorAll('[data-i18n]').forEach(el => {
      const key = el.getAttribute('data-i18n');
      if (!key) return;
      if (el.hasAttribute('data-i18n-html')) el.innerHTML = t(key);
      else el.textContent = t(key);
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
      const key = el.getAttribute('data-i18n-placeholder');
      if (key) el.setAttribute('placeholder', t(key));
    });
    document.querySelectorAll('[data-lang-btn]').forEach(btn => {
      const active = btn.getAttribute('data-lang-btn') === getLang();
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
  }

  window.CampusI18n = {
    getLang,
    setLang,
    t,
    applyTranslations,
    STRINGS
  };
})();
