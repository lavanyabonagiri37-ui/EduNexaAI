/* EduNexaAI Theme System — Light & Dark modes with zero-flash localStorage persistence */
(function () {
  'use strict';

  const STORAGE_KEY = 'campusCompassTheme';

  function getTheme() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === 'dark' || saved === 'light') return saved;
      if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) return 'dark';
    } catch (_) { /* ignore */ }
    return 'light';
  }

  function applyTheme(theme) {
    const next = theme === 'dark' ? 'dark' : 'light';
    document.documentElement.dataset.theme = next;
    document.documentElement.style.colorScheme = next;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', next === 'dark' ? '#161318' : '#FFFFFF');
    document.querySelectorAll('[data-theme-toggle]').forEach(btn => {
      const isDark = next === 'dark';
      btn.setAttribute('aria-pressed', isDark ? 'true' : 'false');
      const icon = btn.querySelector('[data-theme-icon]');
      const label = btn.querySelector('[data-theme-label]');
      if (icon) icon.textContent = isDark ? '☀️' : '🌙';
      if (label) label.textContent = isDark ? 'Light Mode' : 'Dark Mode';
    });
    return next;
  }

  function setTheme(theme) {
    const next = applyTheme(theme);
    try { localStorage.setItem(STORAGE_KEY, next); } catch (_) { /* ignore */ }
    window.dispatchEvent(new CustomEvent('campus:theme-change', { detail: { theme: next } }));
    return next;
  }

  function toggleTheme() {
    return setTheme(getTheme() === 'dark' ? 'light' : 'dark');
  }

  applyTheme(getTheme());

  document.addEventListener('click', e => {
    const btn = e.target.closest('[data-theme-toggle]');
    if (btn) toggleTheme();
  });

  window.CampusTheme = { getTheme, setTheme, toggleTheme, applyTheme };
})();
