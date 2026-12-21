(() => {
  const menuToggle = document.querySelector('[data-menu-toggle]');
  const sidebar = document.querySelector('#sidebar');
  const overlay = document.querySelector('[data-menu-overlay]');

  const setMenuOpen = (isOpen) => {
    if (!sidebar || !overlay || !menuToggle) return;
    sidebar.classList.toggle('is-open', isOpen);
    overlay.classList.toggle('is-visible', isOpen);
    menuToggle.setAttribute('aria-expanded', String(isOpen));
  };

  menuToggle?.addEventListener('click', () => {
    setMenuOpen(!sidebar?.classList.contains('is-open'));
  });
  overlay?.addEventListener('click', () => setMenuOpen(false));
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') setMenuOpen(false);
  });

  const processStepButtons = document.querySelectorAll('[data-process-step]');
  const processStepTitle = document.querySelector('[data-process-step-title]');
  const processStepDescription = document.querySelector('[data-process-step-description]');

  processStepButtons.forEach((button) => {
    button.addEventListener('click', () => {
      processStepButtons.forEach((stepButton) => {
        stepButton.setAttribute('aria-pressed', 'false');
      });
      button.setAttribute('aria-pressed', 'true');

      if (processStepTitle) {
        processStepTitle.textContent = button.dataset.stepTitle || '';
      }
      if (processStepDescription) {
        processStepDescription.textContent = button.dataset.stepDescription || '';
      }
    });
  });


  const printButton = document.querySelector('[data-print-page]');
  printButton?.addEventListener('click', () => window.print());

  const scenarioSelect = document.querySelector('[data-scenario-select]');
  scenarioSelect?.addEventListener('change', () => {
    scenarioSelect.form?.requestSubmit();
  });

  // Page-specific dashboard preferences. Request and document cards are stored separately.
  const dashboardStats = document.querySelector('[data-dashboard-stats]');
  if (dashboardStats) {
    const dashboardToggles = Array.from(document.querySelectorAll('[data-dashboard-toggle]'));
    const dashboardEmptyHint = document.querySelector('[data-dashboard-empty]');
    const showAllDashboardCards = document.querySelector('[data-dashboard-show-all]');
    const preferenceKey = dashboardStats.dataset.dashboardPreferenceKey || 'buyer-cabinet-dashboard-cards-v1';
    let savedPreferences = {};

    try {
      const storedValue = window.localStorage.getItem(preferenceKey);
      savedPreferences = storedValue ? JSON.parse(storedValue) : {};
      if (!savedPreferences || typeof savedPreferences !== 'object' || Array.isArray(savedPreferences)) {
        savedPreferences = {};
      }
    } catch (error) {
      savedPreferences = {};
    }

    const applyDashboardPreferences = (persist = false) => {
      let visibleCount = 0;
      dashboardToggles.forEach((toggle) => {
        const cardKey = toggle.dataset.dashboardToggle;
        const card = dashboardStats.querySelector(`[data-dashboard-card="${cardKey}"]`);
        if (!card) return;

        card.hidden = !toggle.checked;
        if (toggle.checked) visibleCount += 1;
        savedPreferences[cardKey] = toggle.checked;
      });

      dashboardStats.dataset.visibleCount = String(visibleCount);
      if (dashboardEmptyHint) dashboardEmptyHint.hidden = visibleCount > 0;
      if (persist) {
        try {
          window.localStorage.setItem(preferenceKey, JSON.stringify(savedPreferences));
        } catch (error) {
          // The page remains usable when browser storage is disabled.
        }
      }
    };

    showAllDashboardCards?.addEventListener('click', () => {
      dashboardToggles.forEach((toggle) => { toggle.checked = true; });
      applyDashboardPreferences(true);
    });

    dashboardToggles.forEach((toggle) => {
      const cardKey = toggle.dataset.dashboardToggle;
      if (typeof savedPreferences[cardKey] === 'boolean') {
        toggle.checked = savedPreferences[cardKey];
      }
      toggle.addEventListener('change', () => applyDashboardPreferences(true));
    });

    applyDashboardPreferences(false);
  }

})();
