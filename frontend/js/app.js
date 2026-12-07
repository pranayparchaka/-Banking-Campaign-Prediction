(function () {
  const FIELD_DEFINITIONS = [
    ['customer_id', 'Customer ID', 'text', 'demo-001'], ['age', 'Age', 'number', 35], ['job', 'Job', 'text', 'management'], ['marital', 'Marital Status', 'text', 'married'], ['education', 'Education', 'text', 'tertiary'], ['default', 'Credit Default', 'text', 'no'], ['balance', 'Account Balance', 'number', 1500], ['housing', 'Housing Loan', 'text', 'yes'], ['loan', 'Personal Loan', 'text', 'no'], ['contact', 'Contact Method', 'text', 'cellular'], ['day', 'Contact Day', 'number', 15], ['month', 'Contact Month', 'text', 'may'], ['campaign', 'Campaign Contacts', 'number', 1], ['pdays', 'Days Since Prior Contact', 'number', -1], ['previous', 'Previous Contacts', 'number', 0], ['poutcome', 'Previous Outcome', 'text', 'unknown'],
  ];
  const sampleCustomer = { customer_id: 'demo-001', age: 35, job: 'management', marital: 'married', education: 'tertiary', default: 'no', balance: 1500, housing: 'yes', loan: 'no', contact: 'cellular', day: 15, month: 'may', campaign: 1, pdays: -1, previous: 0, poutcome: 'unknown' };
  const sampleCustomers = [sampleCustomer, { ...sampleCustomer, customer_id: 'demo-002', age: 58, job: 'retired', balance: 4200, housing: 'no', month: 'oct' }, { ...sampleCustomer, customer_id: 'demo-003', age: 29, job: 'student', balance: 800, housing: 'no', month: 'mar' }];
  const PRIORITY_CSV_COLUMNS = ['customer_id', 'age', 'job', 'marital', 'education', 'default', 'balance', 'housing', 'loan', 'contact', 'day', 'month', 'campaign', 'pdays', 'previous', 'poutcome'];
  const selectedPriorityCustomerIds = new Set();
  let latestPriorityRows = [], loadedPriorityCustomers = [], capacityBatchCustomers = [], priorityPage = 1, priorityPageSize = 50, capacitySelectedRows = [], capacityRemainingRows = [], capacitySelectedPage = 1, capacityRemainingPage = 1, wizardStep = 0, pendingSection = 'overview', availableCampaigns = [], staffAssignments = [], selectedStaffAssignment = null, latestSummary = null, latestModelInfo = null, loginReturnState = null, predictionInFlight = false, loadedPredictionCustomerId = null, predictionExplanationVersion = 0;
  const wizardData = { ...sampleCustomer };
  const $ = id => document.getElementById(id);
  const pct = (v, d = 2) => `${(Number(v || 0) * 100).toFixed(d)}%`;
  const num = (v, d = 1) => Number(v || 0).toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: d });
  const steps = [
    { title: 'Customer Details', help: 'Enter the customer’s basic profile.', keys: ['customer_id', 'age', 'job', 'marital', 'education', 'default', 'balance', 'housing', 'loan'] },
    { title: 'Contact History', help: 'Add previous contact information available before the current call.', keys: ['contact', 'pdays', 'previous', 'poutcome'] },
    { title: 'Campaign Details', help: 'Enter the current campaign contact details.', keys: ['day', 'month', 'campaign'] },
  ];

  function alertMsg(message, type = 'error') { $('globalAlert').textContent = message; $('globalAlert').className = `alert ${type}`; }
  function clearAlert() { $('globalAlert').className = 'alert hidden'; }
  function loading(btn, on, label) { btn.disabled = on; btn.textContent = on ? 'Working…' : label; }
  function esc(v) { return String(v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
  function formatDateValue(value) { const date = value ? new Date(`${value}T00:00:00`) : new Date();
    return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' }).format(date); }
  function setDashboardDate(value, announce = false) { const date = value || new Date().toISOString().slice(0, 10);
    $('dashboardDatePicker').value = date;
    $('dashboardDateLabel').textContent = formatDateValue(date);
    if (announce) alertMsg('Display date updated. Dashboard metrics remain the unfiltered API snapshot because date filtering is not supported by the current APIs.', 'success'); }
  function featureLabel(feature) { return ({ poutcome_success: 'Previous outcome: success', contact_unknown: 'Contact method: unknown', housing_yes: 'Housing loan: yes', housing_no: 'Housing loan: no', contact_cellular: 'Contact method: cellular', loan_no: 'Personal loan: no', marital_married: 'Marital status: married', marital_single: 'Marital status: single' })[feature] || feature.replaceAll('_', ' '); }
  function renderFeatureImportance(items) { const target = $('featureImportanceContent');
    if (!target) return;
    if (!Array.isArray(items) || !items.length) { target.innerHTML = '<div class="unavailable-box"><span>i</span><div><b>Feature importance unavailable</b><p>Verified values were not available for the selected model artifact.</p></div></div>';
      return; } const max = Math.max(...items.map(item => Number(item.importance) || 0), 1);
    target.innerHTML = items.map(item => { const value = Number(item.importance) || 0; const label = featureLabel(String(item.feature)); return `<div class="importance-row" title="Global model importance for ${esc(label)}; not a customer-specific explanation."><div class="importance-label"><span>${esc(label)}</span><strong>${(value * 100).toFixed(2)}%</strong></div><div class="importance-track"><span style="width:${Math.max(3, value / max * 100)}%"></span></div></div>`; }).join(''); }
  function renderInsights() { const body = $('campaignInsightsBody');
    if (!body || !latestSummary || !latestModelInfo) return;
    const rate = pct(latestSummary.historical_response_rate, 1);
    const roc = Number(latestSummary.roc_auc).toFixed(4);
    const pr = Number(latestSummary.pr_auc).toFixed(4);
    const calibration = latestModelInfo.calibration?.method || latestSummary.calibration_method || 'the configured calibration method';
    body.innerHTML = `<div class="insight-item"><b>Historical response signal</b><p>The dataset response rate is <strong>${rate}</strong>. This is a historical aggregate, not live campaign performance.</p></div><div class="insight-item"><b>Model quality</b><p>The selected model reports ROC-AUC <strong>${roc}</strong> and PR-AUC <strong>${pr}</strong> on held-out evaluation data.</p></div><div class="insight-item"><b>Probability use</b><p>${esc(calibration)} calibration supports response estimates. Use the raw ranking score for ordering and calibrated probability for expected responders.</p></div>`; }
  function toggleInsights(open) { const panel = $('campaignInsightsPanel');
    const toggle = $('campaignInsightsToggle');
    if (!panel || !toggle) return;
    const next = open ?? panel.classList.contains('hidden');
    panel.classList.toggle('hidden', !next);
    toggle.setAttribute('aria-expanded', String(next));
    if (next) renderInsights(); }
  function isProtectedSection(id) { return ['predict', 'staff', 'prioritize', 'capacity', 'importCustomers', 'adminUsers'].includes(id); }
  function isAllowedSection(id, user) { if (!isProtectedSection(id)) return true;
    if (!user) return false;
    if (id === 'staff') return user.role === 'staff';
    if (id === 'adminUsers') return user.role === 'admin';
    return id === 'predict' || ['admin', 'campaign_manager'].includes(user.role); }

  function updateRoleVisibility(user) {
    const authenticated = Boolean(user);
    $('userChip').classList.toggle('hidden', !authenticated);
    $('authButton').classList.toggle('hidden', authenticated);
    $('logoutButton').classList.toggle('hidden', !authenticated);
    $('userChip').textContent = authenticated ? `${user.full_name} · ${user.role}` : '';
    document.querySelectorAll('.nav-link').forEach(link => { const section = link.dataset.section; const visible = section === 'staff' ? user?.role === 'staff' : section === 'adminUsers' ? user?.role === 'admin' : !['prioritize', 'capacity', 'importCustomers'].includes(section) || (user && ['admin', 'campaign_manager'].includes(user.role)); link.classList.toggle('hidden', !visible); });
    const manager = user?.role === 'campaign_manager';
    ['prioritizeCampaign', 'capacityCampaign'].forEach(id => { if ($(id)) $(id).disabled = !manager && user?.role !== 'admin'; });
    if ($('predictionCampaign')) $('predictionCampaign').disabled = false;
    ['prioritizeCampaignHelp', 'capacityCampaignHelp'].forEach(id => { if ($(id)) $(id).textContent = manager ? 'Select one of your campaigns. The selected campaign is added to every submitted customer.' : 'Admins may leave campaign scope empty or select a campaign for the batch.'; });
    if ($('importCampaignHelp')) $('importCampaignHelp').textContent = manager ? 'Select one of your campaigns. Every imported customer will be assigned to it.' : 'Admins may import globally or select a campaign for the imported customers.';
    if ($('predictionCampaignHelp')) $('predictionCampaignHelp').textContent = user?.role === 'admin' ? 'Admins may leave campaign scope empty or select a campaign.' : 'Select one of your authorized campaigns before running a prediction.';
    populateCampaignSelectors();
  }
  function populateCampaignSelectors() { ['prioritizeCampaign', 'capacityCampaign', 'predictionCampaign', 'importCampaign'].forEach(id => { const select = $(id); if (!select) return; const selected = select.value; const role = BankingApi.getCurrentUser()?.role; const emptyLabel = id === 'importCampaign' && role === 'admin' ? 'Admin: global import' : role === 'admin' ? 'Admin: no campaign scope' : 'Select an authorized campaign'; select.innerHTML = `<option value="">${emptyLabel}</option>` + availableCampaigns.map(c => `<option value="${c.campaign_id}">${esc(c.campaign_name)} (#${c.campaign_id})</option>`).join(''); if ([...select.options].some(option => option.value === selected)) select.value = selected; }); }
  async function loadCampaignOptions() { if (!BankingApi.isAuthenticated()) return;
    const user = BankingApi.getCurrentUser();
    if (!user || !['admin', 'campaign_manager', 'staff'].includes(user.role)) return;
    try { availableCampaigns = (await BankingApi.campaigns()).items || [];
      populateCampaignSelectors(); } catch (error) { availableCampaigns = [];
      populateCampaignSelectors();
      if (user.role !== 'admin') alertMsg(`Campaign scope could not be loaded: ${error.message}`); } }
  function showLogin(target = 'overview') {
    if ($('loginPanel').classList.contains('hidden')) {
      loginReturnState = {
        globeLandingVisible: !$('globeLanding')?.classList.contains('hidden'),
        landingVisible: !$('landing').classList.contains('hidden'),
        appShellVisible: !$('appShell').classList.contains('hidden'),
        hash: location.hash || '#home',
        scrollX: window.scrollX,
        scrollY: window.scrollY,
        focusElement: document.activeElement instanceof HTMLElement ? document.activeElement : null,
      };
    }
    pendingSection = target;
    $('loginPanel').classList.remove('hidden');
    $('loginPanel').setAttribute('aria-hidden', 'false');
  $('loginEmail').focus({ preventScroll: true });
  if (loginReturnState) {
    setTimeout(() => window.scrollTo({ left: loginReturnState.scrollX, top: loginReturnState.scrollY, behavior: 'auto' }), 50);
  }
  }
  function closeLogin(restorePrevious = true) {
    const returnState = loginReturnState;
    $('loginPanel').classList.add('hidden');
    $('loginPanel').setAttribute('aria-hidden', 'true');
    $('loginPassword').value = '';
    $('loginSubmit').disabled = false;
    $('loginSubmit').textContent = 'Sign in →';
    loginReturnState = null;
    if (!restorePrevious || !returnState) return;

    $('globeLanding')?.classList.toggle('hidden', !returnState.globeLandingVisible);
    if (returnState.globeLandingVisible) window.BankingGlobeLanding?.start();
    $('landing').classList.toggle('hidden', !returnState.landingVisible);
    $('appShell').classList.toggle('hidden', !returnState.appShellVisible);
    if (returnState.hash && location.hash !== returnState.hash) history.replaceState(null, '', returnState.hash);
    requestAnimationFrame(() => {
      window.scrollTo({ left: returnState.scrollX, top: returnState.scrollY, behavior: 'auto' });
      const focusTarget = returnState.focusElement?.isConnected && !returnState.focusElement.closest('.hidden')
        ? returnState.focusElement
        : (returnState.globeLandingVisible ? $('globeSignIn') : returnState.landingVisible ? $('authButton') : $('menuToggle'));
      focusTarget?.focus({ preventScroll: true });
      window.scrollTo({ left: returnState.scrollX, top: returnState.scrollY, behavior: 'auto' });
    });
  }
  function showSection(id) {
    const titles = { overview: ['Campaign Overview', 'A summary of campaign performance and model insights.'], predict: ['AI Prediction', 'Estimate the probability of a customer responding to your campaign.'], staff: ['My Assigned Customers', 'View assigned customer details and record permitted campaign contacts.'], importCustomers: ['Import Customers', 'Validate and insert customer records from a CSV file.'], prioritize: ['Customer Prioritization', 'Rank customers by likelihood of subscription.'], capacity: ['Capacity Analysis', 'Estimate expected responders for different contact limits.'], adminUsers: ['User Management', 'Create and manage authenticated BankingAI users.'], model: ['Model Intelligence', 'Understand the model, calibration, and key performance metrics.'] };
    if (!titles[id]) id = 'overview';
    document.querySelectorAll('.page-section').forEach(section => section.classList.toggle('active-section', section.id === id));
    document.querySelectorAll('.nav-link').forEach(link => link.classList.toggle('active', link.dataset.section === id));
    $('pageTitle').textContent = titles[id][0];
    $('pageSubtitle').textContent = titles[id][1];
    $('sidebar').classList.remove('open');
    history.replaceState(null, '', `#${id}`);
    return id;
  }
  function openDashboard(id = 'overview') { const user = BankingApi.getCurrentUser();
    if (!isAllowedSection(id, user)) { $('globeLanding')?.classList.add('hidden');
      window.BankingGlobeLanding?.stop();
      $('landing').classList.add('hidden');
      $('appShell').classList.remove('hidden');
      showSection('overview');
      if (!user) showLogin(id);
      alertMsg(user ? 'Your role is not authorized for this workflow.' : 'Sign in with an authorized account to access this workflow.');
      return; } $('globeLanding')?.classList.add('hidden');
    window.BankingGlobeLanding?.stop();
    $('landing').classList.add('hidden');
    $('appShell').classList.remove('hidden');
    showSection(id);
    closeLogin(false);
    if (!window.__bankingLoaded) { window.__bankingLoaded = true;
      loadOverview(); } if (id === 'staff') loadStaffWorkspace();
    if (id === 'adminUsers') loadUserManagement(); }
  function resetPredictionResult() { predictionExplanationVersion += 1;
    if (!$('predictionResult')) return;
    $('predictionResult').innerHTML = '<div class="empty-state"><div class="empty-icon">✳</div><h3>AI-Powered Prediction</h3><p>Complete the four steps to view a calibrated probability estimate and raw ranking score.</p><div class="assurance-list"><span>✓ Calibrated probability</span><span>✓ Separate ranking score</span><span>✓ Pre-call attributes only</span></div></div>'; }
  const NUMBER_RULES = {
    age: { min: 18, max: 100, integer: true, label: 'Age' },
    day: { min: 1, max: 31, integer: true, label: 'Contact Day' },
    campaign: { min: 1, integer: true, label: 'Campaign Contacts' },
    pdays: { min: -1, integer: true, label: 'Days Since Prior Contact' },
    previous: { min: 0, integer: true, label: 'Previous Contacts' },
  };
  function numberInputAttrs(key) {
    const rule = NUMBER_RULES[key];
    if (!rule) return 'step="any"';
    const parts = [rule.integer ? 'step="1"' : 'step="any"'];
    if (rule.min !== undefined) parts.push(`min="${rule.min}"`);
    if (rule.max !== undefined) parts.push(`max="${rule.max}"`);
    return parts.join(' ');
  }
  function setWizardValidationError(message = '') {
    const el = $('wizardValidationError');
    if (!el) return;
    el.textContent = message;
    el.classList.toggle('hidden', !message);
  }
  function validatePredictionField(key, rawValue) {
    const def = FIELD_DEFINITIONS.find(f => f[0] === key);
    const label = def ? def[1] : key;
    const type = def ? def[2] : 'text';
    const trimmed = String(rawValue ?? '').trim();
    if (!trimmed) return `${label} is required.`;
    if (type !== 'number') return null;
    const num = Number(trimmed);
    if (!Number.isFinite(num)) return `${label} must be a valid number.`;
    const rule = NUMBER_RULES[key];
    if (!rule) return null;
    if (rule.integer && !Number.isInteger(num)) {
      return `${rule.label} must be a whole number.`;
    }
    if (rule.min !== undefined && rule.max !== undefined && (num < rule.min || num > rule.max)) {
      return `${rule.label} must be between ${rule.min} and ${rule.max}.`;
    }
    if (rule.min !== undefined && num < rule.min) {
      return `${rule.label} must be at least ${rule.min}.`;
    }
    return null;
  }
  function renderFields() { const keys = steps[wizardStep].keys;
    setWizardValidationError('');
    $('predictionForm').innerHTML = keys.map(k => { const [, label, type, value] = FIELD_DEFINITIONS.find(f => f[0] === k); const current = wizardData[k] ?? value; if (k === 'customer_id') return `<div class="field full"><label for="field-${k}">${label}</label><div class="input-with-action"><input id="field-${k}" name="${k}" type="${type}" value="${esc(current)}" required><button class="btn btn-outline" id="loadPredictionCustomerButton" type="button">Load customer</button></div><p class="input-help" id="predictionLookupStatus">Enter a customer ID to load its saved details, or edit the fields manually.</p></div>`; return `<div class="field"><label for="field-${k}">${label}</label><input id="field-${k}" name="${k}" type="${type}" value="${esc(current)}" ${type === 'number' ? numberInputAttrs(k) : ''} required></div>`; }).join('');
    $('wizardTitle').textContent = steps[wizardStep].title;
    $('wizardHelp').textContent = steps[wizardStep].help;
    $('wizardEyebrow').textContent = `STEP 0${wizardStep + 1}`;
    $('wizardBack').disabled = wizardStep === 0;
    $('wizardNext').classList.toggle('hidden', wizardStep === 2);
    $('predictButton').classList.toggle('hidden', wizardStep !== 2);
    $('loadPredictionCustomerButton')?.addEventListener('click', loadPredictionCustomer);
    $('field-customer_id')?.addEventListener('input', () => { loadedPredictionCustomerId = null; resetPredictionResult(); });
    document.querySelectorAll('#predictionStepper .step').forEach((step, index) => { step.classList.toggle('active', index === wizardStep); step.classList.toggle('done', index < wizardStep); }); }
  function validateWizardStep() { let valid = true, firstInvalid = null, firstMessage = '';
    steps[wizardStep].keys.forEach(key => { const input = $(`field-${key}`); if (!input) return; const errorMessage = validatePredictionField(key, input.value); const invalid = Boolean(errorMessage); input.classList.toggle('input-invalid', invalid); if (invalid) { valid = false; if (!firstInvalid) { firstInvalid = input; firstMessage = errorMessage; } } });
    setWizardValidationError(firstMessage);
    if (firstInvalid) { firstInvalid.focus();
      alertMsg(firstMessage || 'Complete all required fields with valid values before continuing.'); } return valid; }
  function saveWizardStep() { steps[wizardStep].keys.forEach(key => { const input = $(`field-${key}`); if (input) wizardData[key] = input.type === 'number' ? Number(input.value) : input.value.trim(); }); }
  function collectCustomer() { saveWizardStep(); return { ...wizardData }; }
  function renderSummary(s, info, rocData) { latestSummary = s;
    latestModelInfo = info;
    const total = Number(s.total_customers), responders = Number(s.total_historical_responders), roc = Number(rocData.roc_auc);
    $('summaryCards').innerHTML = `<div class="stat-card"><span class="stat-label">Total Customers</span><strong>${total.toLocaleString()}</strong><span class="stat-foot">Historical campaign population</span></div><div class="stat-card"><span class="stat-label">Response Rate</span><strong>${pct(s.historical_response_rate, 1)}</strong><span class="stat-foot">${responders.toLocaleString()} historical responders</span></div><div class="stat-card"><span class="stat-label">ROC-AUC</span><strong>${roc.toFixed(4)}</strong><span class="stat-foot">Held-out test evaluation</span></div><div class="stat-card"><span class="stat-label">PR-AUC</span><strong>${Number(s.pr_auc).toFixed(4)}</strong><span class="stat-foot">Imbalanced-response quality</span></div>`;
    $('heroCustomers').textContent = total.toLocaleString();
    $('heroResponseRate').textContent = pct(s.historical_response_rate, 1);
    $('heroRoc').textContent = roc.toFixed(4);
    $('heroPr').textContent = Number(s.pr_auc).toFixed(4);
    $('donutTotal').textContent = total.toLocaleString();
    $('responseLegend').innerHTML = `<div><i class="legend-blue"></i><span><b>Subscribed</b><small>${pct(s.historical_response_rate, 1)} · ${responders.toLocaleString()} customers</small></span></div><div><i class="legend-gray"></i><span><b>Not Subscribed</b><small>${pct(1 - s.historical_response_rate, 1)} · ${(total - responders).toLocaleString()} customers</small></span></div>`;
    $('rocValue').textContent = roc.toFixed(4);
    $('rocBadge').textContent = `ROC-AUC ${roc.toFixed(4)}`;
    $('modelName').textContent = info.model_name;
    $('modelCalibration').textContent = info.calibration.method || s.calibration_method;
    $('modelRoc').textContent = roc.toFixed(4);
    $('modelBrier').textContent = Number(info.calibration.brier_score_outer_test).toFixed(4);
    renderFeatureImportance(info.top_feature_importance);
    renderInsights();
    DashboardCharts.responseChart(responders, total);
    DashboardCharts.rocChart(rocData); }
  function explanationRows(items) { return (items || []).map(item => { const positive = item.direction === 'positive'; const magnitude = Math.abs(Number(item.contribution_percentage_points || 0)); return `<div class="explanation-row"><div class="explanation-row-label"><span>${esc(item.feature)}</span><small>${esc(item.value)}</small></div><div class="explanation-bar"><span class="${positive ? 'positive' : 'negative'}" style="width:${Math.min(100, Math.max(4, magnitude * 4))}%"></span></div><strong class="${positive ? 'positive-text' : 'negative-text'}">${positive ? '+' : '−'}${magnitude.toFixed(2)} pp</strong></div>`; }).join(''); }
  // Renders the collapsible AI Priority / SHAP explanation panel (collapsed by default).
  function renderExplanationPanel(result, targetId) { const target = $(targetId);
    if (!target) return;
    const probability = result?.calibrated_probability == null ? 'Unavailable' : pct(result.calibrated_probability, 3);
    const body = !result || result.status !== 'available' ? `<div class="explanation-unavailable"><span>i</span><div><b>Individual explanation unavailable</b><p>${esc(result?.message || 'The calibrated probability remains available, but SHAP contributions could not be generated safely.')}</p></div></div>` : `<div class="explanation-summary"><span>Baseline probability <strong>${pct(result.baseline_probability, 3)}</strong></span><span>Reconstructed probability <strong>${pct(result.calibrated_probability, 3)}</strong></span><span>Error <strong>${Number(result.reconstruction_error).toExponential(2)}</strong></span></div><p class="explanation-note">SHAP values describe model contribution relative to the background baseline; they are not causal effects. Contributions are percentage points.</p><div class="explanation-columns"><div><h4>Increases subscription probability</h4>${explanationRows(result.positive_contributions) || '<p class="muted">No positive contributions in the top five.</p>'}</div><div><h4>Decreases subscription probability</h4>${explanationRows(result.negative_contributions) || '<p class="muted">No negative contributions in the top five.</p>'}</div></div>`;
    target.innerHTML = `<details class="ai-explanation-details"><summary><span class="ai-explanation-summary-label"><strong>AI Priority</strong><span>${probability}</span></span><span class="ai-explanation-toggle">View explanation <span class="ai-explanation-chevron" aria-hidden="true">⌄</span></span></summary><div class="ai-explanation-content"><div class="ai-explanation-content-inner">${body}</div></div></details>`; }
  async function loadPredictionExplanation(payload, version) { const target = $('predictionExplanation');
    if (!target) return;
    target.innerHTML = '<div class="explanation-loading">Generating customer-specific explanation…</div>';
    try { const explanation = await BankingApi.predictExplanation(payload);
      if (version === predictionExplanationVersion && String(explanation.customer_id) === String(payload.customer_id)) renderExplanationPanel(explanation, 'predictionExplanation'); } catch (error) { if (version === predictionExplanationVersion) renderExplanationPanel({ status: 'unavailable', message: error.message }, 'predictionExplanation'); } }
  function renderPrediction(r) { $('predictionResult').innerHTML = `<div class="prediction-result"><div class="panel-heading"><div><p class="eyebrow">PREDICTION RESULT</p><h3>${esc(r.customer_id)}</h3><p class="muted">Calibrated response estimate</p></div><span class="priority-badge ${String(r.priority_category).toLowerCase()}">${esc(r.priority_category)}</span></div><div class="score-main"><span>Calibrated probability</span><strong>${pct(r.calibrated_response_probability, 3)}</strong><span>Predicted class: ${esc(r.predicted_response_class)}</span></div><div class="score-grid"><div class="score-item"><small>Raw ranking score</small><strong>${Number(r.raw_ranking_score).toFixed(6)}</strong></div><div class="score-item"><small>Priority category</small><strong>${esc(r.priority_category)}</strong></div></div><p class="disclaimer">${esc(r.probability_note || 'Calibrated probabilities are estimates, not guarantees.')}</p><div id="predictionExplanation"><div class="explanation-loading">Generating customer-specific explanation…</div></div></div>`;
    $('predictionStepper').querySelectorAll('.step').forEach(step => step.classList.add('done')); }
  function parseCustomers(text, campaignId, role) { let parsed;
    try { parsed = JSON.parse(text); } catch (error) { throw Error('Customer input is not valid JSON.'); } return BankingApi.prepareBatchCustomers(parsed, campaignId, role); }
  function renderCapacityBatchState(message) { const summary = $('capacityBatchSummary');
    if (!summary) return;
    summary.textContent = message;
    summary.className = `capacity-batch-summary${capacityBatchCustomers.length ? ' ready' : ''}`; }
  function selectCapacityBatch(customers, source) { capacityBatchCustomers = customers.map(customer => ({ ...customer }));
    renderCapacityBatchState(capacityBatchCustomers.length ? `${source} · ${capacityBatchCustomers.length} customer${capacityBatchCustomers.length === 1 ? '' : 's'} ready for analysis.` : 'No customer batch selected yet.');
    if ($('capacityResults')) $('capacityResults').classList.add('hidden');
    if ($('capacityEmpty')) $('capacityEmpty').classList.remove('hidden'); }
  function setupCapacityBatchPicker() { const legacyInput = $('capacityInputJson');
    if (!legacyInput) return;
    const picker = document.createElement('div');
    picker.className = 'capacity-batch-picker';
    picker.innerHTML = '<div><p class="eyebrow">CUSTOMER BATCH</p><h3>Choose an in-memory customer batch</h3><p class="muted">Use customers already loaded on Customer Prioritization, or load the existing sample batch for a quick demonstration. Nothing is inserted into MySQL.</p></div><div class="capacity-batch-actions"><button class="btn btn-outline" id="loadSampleCapacityBatch" type="button">Use sample batch</button></div><p id="capacityBatchSummary" class="capacity-batch-summary" aria-live="polite">No customer batch selected yet.</p>';
    legacyInput.replaceWith(picker);
    const legacyButton = $('copyPriorityBatch');
    if (legacyButton) { legacyButton.textContent = 'Use loaded CSV batch';
      legacyButton.title = 'Use the CSV batch loaded on Customer Prioritization'; } renderCapacityBatchState('No customer batch selected yet.'); }
  function parsePriorityCsv(text) { text = text.replace(/^\uFEFF/, '');
    const rows = [];
    let row = [], value = '', quoted = false;
    for (let index = 0; index < text.length; index += 1) { const char = text[index];
      if (char === '"') { if (quoted && text[index + 1] === '"') { value += '"';
      index += 1; } else { quoted = !quoted; } } else if (char === ',' && !quoted) { row.push(value);
      value = ''; } else if ((char === '\n' || char === '\r') && !quoted) { if (char === '\r' && text[index + 1] === '\n') index += 1;
      row.push(value);
      value = '';
      if (row.some(cell => cell.trim() !== '')) rows.push(row);
      row = []; } else { value += char; } } if (quoted) return { rows: [], errors: ['CSV contains an unterminated quoted field.'] };
    if (value || row.length) { row.push(value);
      if (row.some(cell => cell.trim() !== '')) rows.push(row); } if (!rows.length) return { rows: [], errors: ['CSV must contain a header row and at least one data row.'] };
    const headers = rows[0].map(header => header.trim());
    const errors = [];
    const duplicates = headers.filter((header, index) => header && headers.indexOf(header) !== index);
    const missing = PRIORITY_CSV_COLUMNS.filter(column => !headers.includes(column));
    const unsupported = headers.filter(header => !PRIORITY_CSV_COLUMNS.includes(header));
    if (duplicates.length) errors.push(`Duplicate column headers: ${[...new Set(duplicates)].join(', ')}.`);
    if (missing.length) errors.push(`Missing required columns: ${missing.join(', ')}.`);
    if (unsupported.length) errors.push(`Unsupported columns: ${[...new Set(unsupported)].join(', ')}.`);
    if (errors.length) return { rows: [], errors };
    const position = Object.fromEntries(headers.map((header, index) => [header, index]));
    const seen = new Set();
    const parsed = [];
    const integerFields = new Set(['age', 'day', 'campaign', 'pdays', 'previous']);
    const textFields = ['customer_id', 'job', 'marital', 'education', 'default', 'housing', 'loan', 'contact', 'month', 'poutcome'];
    for (let rowIndex = 1; rowIndex < rows.length; rowIndex += 1) { const source = rows[rowIndex];
      const line = rowIndex + 1;
      if (source.length !== headers.length) { errors.push(`Row ${line}: column count does not match the header.`);
      continue; } const customer = Object.fromEntries(PRIORITY_CSV_COLUMNS.map(column => [column, String(source[position[column]] ?? '').trim()]));
      if (!Object.values(customer).some(Boolean)) { errors.push(`Row ${line}: blank rows are not allowed.`);
      continue; } if (!customer.customer_id) errors.push(`Row ${line}: customer_id must not be blank.`);
      if (customer.customer_id.length > 50) errors.push(`Row ${line}: customer_id must not exceed 50 characters.`);
      if (seen.has(customer.customer_id)) errors.push(`Row ${line}: duplicate customer_id ${customer.customer_id}.`);
      seen.add(customer.customer_id);
      textFields.slice(1).forEach(field => { if (!customer[field]) errors.push(`Row ${line}: ${field} must not be blank.`); });
      integerFields.forEach(field => { if (!/^-?\d+$/.test(customer[field])) errors.push(`Row ${line}: ${field} must be an integer.`); });
      const numeric = Number(customer.balance);
      if (!customer.balance || !Number.isFinite(numeric)) errors.push(`Row ${line}: balance must be numeric.`);
      const ints = Object.fromEntries([...integerFields].map(field => [field, Number(customer[field])]));
      if (ints.age < 18 || ints.age > 100) errors.push(`Row ${line}: age must be between 18 and 100.`);
      if (ints.day < 1 || ints.day > 31) errors.push(`Row ${line}: day must be between 1 and 31.`);
      if (ints.campaign < 1) errors.push(`Row ${line}: campaign must be at least 1.`);
      if (ints.pdays < -1) errors.push(`Row ${line}: pdays must be at least -1.`);
      if (ints.previous < 0) errors.push(`Row ${line}: previous must be non-negative.`);
      if (!errors.some(error => error.startsWith(`Row ${line}:`))) parsed.push({ ...customer, age: ints.age, balance: numeric, day: ints.day, campaign: ints.campaign, pdays: ints.pdays, previous: ints.previous }); } return { rows: errors.length ? [] : parsed, errors }; }
  const UCI_PRIORITY_COLUMNS = ['age', 'job', 'marital', 'education', 'default', 'balance', 'housing', 'loan', 'contact', 'day', 'month', 'duration', 'campaign', 'pdays', 'previous', 'poutcome', 'y'];
  function detectCsvDelimiter(text) { const first = text.split(/\r?\n/).find(line => line.trim()) || '';
    return (first.match(/;/g) || []).length > (first.match(/,/g) || []).length ? ';' : ','; }
  function parseDelimitedRows(text, delimiter) { const rows = [];
    let row = [], value = '', quoted = false;
    for (let index = 0; index < text.length; index += 1) { const char = text[index];
      if (char === '"') { if (quoted && text[index + 1] === '"') { value += '"';
      index += 1; } else quoted = !quoted; } else if (char === delimiter && !quoted) { row.push(value);
      value = ''; } else if ((char === '\n' || char === '\r') && !quoted) { if (char === '\r' && text[index + 1] === '\n') index += 1;
      row.push(value);
      value = '';
      if (row.some(cell => cell.trim() !== '')) rows.push(row);
      row = []; } else value += char; } if (quoted) return { rows: [], errors: ['CSV contains an unterminated quoted field.'] };
    if (value || row.length) { row.push(value);
      if (row.some(cell => cell.trim() !== '')) rows.push(row); } return { rows, errors: [] }; }
  function parseDatasetCsv(text) { text = text.replace(/^\uFEFF/, '');
    const delimiter = detectCsvDelimiter(text);
    const parsedRows = parseDelimitedRows(text, delimiter);
    if (parsedRows.errors.length) return parsedRows;
    const rows = parsedRows.rows;
    if (!rows.length) return { rows: [], errors: ['CSV must contain a header row and at least one data row.'] };
    const headers = rows[0].map(header => header.trim());
    const uci = UCI_PRIORITY_COLUMNS.every(column => headers.includes(column));
    const required = uci ? UCI_PRIORITY_COLUMNS : PRIORITY_CSV_COLUMNS;
    const allowed = new Set(uci ? [...UCI_PRIORITY_COLUMNS, 'customer_id'] : PRIORITY_CSV_COLUMNS);
    const errors = [];
    const duplicates = headers.filter((header, index) => header && headers.indexOf(header) !== index);
    const missing = required.filter(column => !headers.includes(column));
    const unsupported = headers.filter(header => !allowed.has(header));
    if (duplicates.length) errors.push(`Duplicate column headers: ${[...new Set(duplicates)].join(', ')}.`);
    if (missing.length) errors.push(`Missing required columns: ${missing.join(', ')}.`);
    if (unsupported.length) errors.push(`Unsupported columns: ${[...new Set(unsupported)].join(', ')}.`);
    if (errors.length) return { rows: [], errors };
    const position = Object.fromEntries(headers.map((header, index) => [header, index]));
    const seen = new Set();
    const parsed = [];
    const integerFields = new Set(['age', 'day', 'campaign', 'pdays', 'previous']);
    for (let rowIndex = 1; rowIndex < rows.length; rowIndex += 1) { const source = rows[rowIndex];
      const line = rowIndex + 1;
      if (source.length !== headers.length) { errors.push(`Row ${line}: column count does not match the header.`);
      continue; } const raw = Object.fromEntries(headers.map(column => [column, String(source[position[column]] ?? '').trim()]));
      if (!Object.values(raw).some(Boolean)) { errors.push(`Row ${line}: blank rows are not allowed.`);
      continue; } if (uci) { if (raw.duration === '' || !/^\d+$/.test(raw.duration)) errors.push(`Row ${line}: duration must be a non-negative integer.`);
      if (!['yes', 'no'].includes(raw.y.toLowerCase())) errors.push(`Row ${line}: y must be either yes or no.`); } const customer = Object.fromEntries(PRIORITY_CSV_COLUMNS.map(column => [column, raw[column] || '']));
      if (!customer.customer_id) customer.customer_id = `uci-${String(rowIndex).padStart(6, '0')}`;
      if (customer.customer_id.length > 50) errors.push(`Row ${line}: customer_id must not exceed 50 characters.`);
      if (seen.has(customer.customer_id)) errors.push(`Row ${line}: duplicate customer_id ${customer.customer_id}.`);
      seen.add(customer.customer_id);
      const textFields = ['customer_id', 'job', 'marital', 'education', 'default', 'housing', 'loan', 'contact', 'month', 'poutcome'];
      textFields.slice(1).forEach(field => { if (!customer[field]) errors.push(`Row ${line}: ${field} must not be blank.`); });
      integerFields.forEach(field => { if (!/^-?\d+$/.test(customer[field])) errors.push(`Row ${line}: ${field} must be an integer.`); });
      const numeric = Number(customer.balance);
      if (!customer.balance || !Number.isFinite(numeric)) errors.push(`Row ${line}: balance must be numeric.`);
      const ints = Object.fromEntries([...integerFields].map(field => [field, Number(customer[field])]));
      if (ints.age < 18 || ints.age > 100) errors.push(`Row ${line}: age must be between 18 and 100.`);
      if (ints.day < 1 || ints.day > 31) errors.push(`Row ${line}: day must be between 1 and 31.`);
      if (ints.campaign < 1) errors.push(`Row ${line}: campaign must be at least 1.`);
      if (ints.pdays < -1) errors.push(`Row ${line}: pdays must be at least -1.`);
      if (ints.previous < 0) errors.push(`Row ${line}: previous must be non-negative.`);
      if (!errors.some(error => error.startsWith(`Row ${line}:`))) parsed.push({ ...customer, age: ints.age, balance: numeric, day: ints.day, campaign: ints.campaign, pdays: ints.pdays, previous: ints.previous }); } return { rows: errors.length ? [] : parsed, errors }; }
  async function loadPriorityCsv() { const input = $('prioritizeCsvFile');
    const status = $('prioritizeCsvStatus');
    const file = input?.files?.[0];
    loadedPriorityCustomers = [];
    $('prioritizeButton').disabled = true;
    if (!file) { status.textContent = 'Choose a CSV file first.';
      status.className = 'input-help error-text';
      return; } if (!file.name.toLowerCase().endsWith('.csv')) { status.textContent = 'Only .csv files are accepted.';
      status.className = 'input-help error-text';
      return; } try { const result = parseDatasetCsv(await file.text());
      if (result.errors.length) { status.textContent = result.errors.join(' ');
      status.className = 'input-help error-text';
      return; } loadedPriorityCustomers = result.rows;
      $('prioritizeButton').disabled = false;
      status.textContent = `${file.name} loaded · ${result.rows.length} customer${result.rows.length === 1 ? '' : 's'} ready.`;
      status.className = 'input-help success-text'; } catch (error) { status.textContent = 'Unable to read the selected CSV file.';
      status.className = 'input-help error-text'; } }
  function tableRows(rows) { return rows.map(r => `<tr><td class="rank-cell">${r.priority_rank}</td><td><strong>${esc(r.customer_id)}</strong></td><td class="raw-cell">${Number(r.raw_ranking_score).toFixed(6)}</td><td class="probability-cell">${pct(r.calibrated_response_probability, 3)}</td><td><span class="priority-badge ${String(r.priority_category).toLowerCase()}">${esc(r.priority_category)}</span></td></tr>`).join(''); }
  function csvCell(value) { const text = String(value ?? ''); return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text; }
  function downloadPriorityCsv() { if (!latestPriorityRows.length) return;
    const headers = ['customer_id', 'priority_rank', 'calibrated_response_probability', 'priority'];
    const lines = [headers.join(',')];
    latestPriorityRows.forEach(row => lines.push([row.customer_id, row.priority_rank, Number(row.calibrated_response_probability).toFixed(6), row.priority_category].map(csvCell).join(',')));
    const blob = new Blob([`\uFEFF${lines.join('\r\n')}\r\n`], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'bankingai-prioritized-customers.csv';
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url); }
  function priorityTableRows(rows) {
  return rows.map(r => {
    const id = String(r.customer_id);
    const priority = String(r.priority_category).toLowerCase();
    const allowed = ['high', 'medium'].includes(priority);

    return `<tr>
      <td>
        <input type="checkbox"
          data-priority-id="${esc(id)}"
          ${allowed ? '' : 'disabled'}
          ${selectedPriorityCustomerIds.has(id) ? 'checked' : ''}>
      </td>
      <td>${r.priority_rank}</td>
      <td><strong>${esc(id)}</strong></td>
      <td>${Number(r.raw_ranking_score).toFixed(6)}</td>
      <td>${pct(r.calibrated_response_probability, 3)}</td>
      <td><span class="priority-badge ${priority}">
        ${esc(r.priority_category)}
      </span></td>
    </tr>`;
  }).join('');
}

// Updates the ranked prioritization table and reveals Manager Staff Allocation when rows exist.
function renderPriority(rows) {
  latestPriorityRows = rows;
  selectedPriorityCustomerIds.clear();
  priorityPage = 1;
  filterPriority();

  $('prioritizeMeta').textContent =
    `Showing ${rows.length} ranked customers.`;
  $('prioritizeMeta').classList.remove('hidden');
  $('exportPriorityButton').disabled = !rows.length;
  updatePrioritySelectionUI();
}

  async function loadAssignmentStaff() {
    const user = BankingApi.getCurrentUser();
    if (!user || !['admin', 'campaign_manager'].includes(user.role)) return;
    try {
      const result = await BankingApi.assignmentStaff();
      const select = $('assignmentStaffSelect');
      if (!select) return;
      select.innerHTML = '<option value="">Select active staff</option>' +
        (result.items || []).map(staff => `<option value="${staff.user_id}">${esc(staff.full_name)}</option>`).join('');
      updatePrioritySelectionUI();
    } catch (error) {
      const status = $('assignmentStatus');
      if (status) status.textContent = `Unable to load active staff: ${error.message}`;
    }
  }

  async function assignSelectedCustomers() {
    const user = BankingApi.getCurrentUser();
    const campaignId = Number($('prioritizeCampaign')?.value || 0);
    const staffId = Number($('assignmentStaffSelect')?.value || 0);
    const selected = [...selectedPriorityCustomerIds].filter(id => {
      const row = latestPriorityRows.find(item => String(item.customer_id) === id);
      return row && ['high', 'medium'].includes(String(row.priority_category).toLowerCase());
    });
    if (!user || !['admin', 'campaign_manager'].includes(user.role)) return alertMsg('Only administrators and campaign managers can assign customers.');
    if (!campaignId) return alertMsg('Select an authorized campaign before assigning customers.');
    if (!staffId) return alertMsg('Select an active staff member before assigning customers.');
    if (!selected.length) return alertMsg('Select at least one High or Medium priority customer.');
    const button = $('assignSelectedCustomersButton');
    loading(button, true, 'Assign Selected Customers');
    try {
      const existing = (await BankingApi.campaignCustomers(campaignId)).items || [];
      const byCustomerId = new Map(existing.map(item => [String(item.customer_id), item]));
      const operations = selected.map(customerId => {
        const assignment = byCustomerId.get(String(customerId));
        if (assignment && Number(assignment.assigned_to_user_id) === staffId) {
          return Promise.resolve({ kind: 'skipped', customerId });
        }
        if (assignment) {
          return BankingApi.updateCampaignAssignment(assignment.campaign_customer_id, {
            assignment_status: 'assigned',
            assigned_to_user_id: staffId,
          }).then(() => ({ kind: 'updated', customerId }));
        }
        return BankingApi.createCampaignAssignment({
          campaign_id: campaignId,
          customer_id: customerId,
          assignment_status: 'assigned',
          assigned_to_user_id: staffId,
        }).then(() => ({ kind: 'created', customerId }));
      });
      const results = await Promise.allSettled(operations);
      const failed = results.filter(result => result.status === 'rejected');
      const completed = results.filter(result => result.status === 'fulfilled').map(result => result.value);
      completed.forEach(result => selectedPriorityCustomerIds.delete(result.customerId));
      updatePrioritySelectionUI();
      const created = completed.filter(result => result.kind === 'created').length;
      const updated = completed.filter(result => result.kind === 'updated').length;
      const skipped = completed.filter(result => result.kind === 'skipped').length;
      const status = $('assignmentStatus');
      if (status) status.textContent = `${created} created, ${updated} reassigned, ${skipped} skipped, ${failed.length} failed.${failed.length ? ` ${failed[0].reason?.message || 'Review the failed customer.'}` : ''}`;
    } catch (error) {
      const status = $('assignmentStatus');
      if (status) status.textContent = `Assignment lookup failed: ${error.message}`;
    } finally {
      loading(button, false, 'Assign Selected Customers');
    }
  }

function filterPriority() {
  const query = $('prioritySearch').value.toLowerCase();
  const filter = $('priorityFilter').value;

  const rows = latestPriorityRows.filter(row => {
    const priority = String(row.priority_category).toLowerCase();

    return String(row.customer_id).toLowerCase().includes(query) &&
      (filter === 'all' ||
       (filter === 'high-medium' && ['high', 'medium'].includes(priority)) ||
       filter === priority);
  });

  const pageCount = Math.max(1, Math.ceil(rows.length / priorityPageSize));
  priorityPage = Math.min(priorityPage, pageCount);
  const start = (priorityPage - 1) * priorityPageSize;
  $('prioritizeTable').innerHTML = rows.length
    ? priorityTableRows(rows.slice(start, start + priorityPageSize))
    : '<tr><td colspan="6">No matching customers.</td></tr>';
  renderQueuePagination('priorityPagination', priorityPage, priorityPageSize, rows.length, (nextPage, nextSize = priorityPageSize) => { priorityPage = nextPage; priorityPageSize = nextSize; filterPriority(); });
}
  function updatePrioritySelectionUI() {
  const eligible = [...selectedPriorityCustomerIds].filter(id => {
    const row = latestPriorityRows.find(
      item => String(item.customer_id) === id
    );

    return row &&
      ['high', 'medium'].includes(
        String(row.priority_category).toLowerCase()
      );
  });

  $('prioritySelectionCount').textContent =
    `${eligible.length} selected`;

  const user = BankingApi.getCurrentUser();
  const canAssign = user &&
    ['admin', 'campaign_manager'].includes(user.role) &&
    latestPriorityRows.length > 0;

  $('managerAssignmentPanel').classList.toggle('hidden', !canAssign);

  $('assignSelectedCustomersButton').disabled =
    eligible.length === 0 ||
    !$('assignmentStaffSelect').value ||
    !$('prioritizeCampaign').value;
}
  function renderStaffAssignments() { $('staffCustomerCount').textContent = `${staffAssignments.length} customer${staffAssignments.length === 1 ? '' : 's'}`;
    $('staffCustomers').innerHTML = staffAssignments.length ? staffAssignments.map((item, index) => `<button type="button" class="staff-customer-card ${selectedStaffAssignment === index ? 'selected' : ''}" data-staff-index="${index}"><span class="staff-card-id">${esc(item.customer_id)}</span><span>${esc(item.campaign_name)}</span><small>${esc(item.assignment_status)} · Campaign #${item.campaign_id}</small></button>`).join('') : '<div class="empty-state"><h3>No assigned customers</h3><p>Your assigned campaign queue is empty.</p></div>';
    document.querySelectorAll('[data-staff-index]').forEach(button => button.addEventListener('click', () => selectStaffAssignment(Number(button.dataset.staffIndex)))); }
  function formatContactDate(value) { if (!value) return 'Date unavailable';
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? String(value) : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(parsed); }
  function renderStaffDetails(customer, item, contacts) { const history = contacts.items || [];
    const latest = history[0];
    const timeline = history.length ? history.map(contact => `<div class="contact-history-row"><strong>${esc(contact.contact_outcome)}</strong><span>${esc(formatContactDate(contact.contacted_at))}</span><small>${esc(contact.contact_channel)}${contact.contact_duration_seconds == null ? '' : ` · ${contact.contact_duration_seconds}s`} · ${esc(contact.notes || 'No notes')}</small></div>`).join('') : '<p class="muted">No contact history for this customer yet.</p>';
    $('staffDetailPanel').innerHTML = `<div class="panel-heading"><div><p class="eyebrow">CUSTOMER PROFILE</p><h3>${esc(customer.customer_id)}</h3><p class="muted">${esc(item.campaign_name)} · Assignment ${esc(item.assignment_status)}</p></div><span class="chip chip-blue">Campaign #${item.campaign_id}</span></div><div class="staff-detail-grid"><div><small>Age</small><strong>${esc(customer.age)}</strong></div><div><small>Job</small><strong>${esc(customer.job)}</strong></div><div><small>Education</small><strong>${esc(customer.education)}</strong></div><div><small>Balance</small><strong>${esc(customer.balance)}</strong></div><div><small>Housing loan</small><strong>${esc(customer.housing)}</strong></div><div><small>Personal loan</small><strong>${esc(customer.loan)}</strong></div><div><small>AI priority</small><strong class="eligibility-unavailable">See explanation below</strong><span>Calculated from the authorized customer's current features.</span></div></div><div id="staffExplanation" class="staff-explanation"><div class="explanation-loading">Generating customer-specific explanation…</div></div><div class="contact-summary-grid"><div><small>Last contacted</small><strong>${esc(latest ? formatContactDate(latest.contacted_at) : 'No record')}</strong></div><div><small>Previous outcome</small><strong>${esc(latest?.contact_outcome || 'No record')}</strong></div><div><small>Eligibility</small><strong class="eligibility-unavailable">Unavailable</strong><span>No consent or cooldown policy is stored.</span></div></div><div class="staff-history"><div class="panel-heading"><div><p class="eyebrow">CONTACT TIMELINE</p><h3>${history.length} permitted record${history.length === 1 ? '' : 's'}</h3></div></div>${timeline}</div><form id="staffContactForm" class="staff-contact-form"><div class="panel-heading"><div><p class="eyebrow">LOG CONTACT</p><h3>Record outreach outcome</h3></div></div><div class="staff-form-grid"><label>Channel<select name="contact_channel" required><option value="phone">Phone</option><option value="cellular">Cellular</option><option value="email">Email</option><option value="other">Other</option></select></label><label>Outcome<input name="contact_outcome" required maxlength="50" placeholder="connected, no answer…"></label><label>Duration (seconds)<input name="contact_duration_seconds" type="number" min="0" step="1"></label><label class="full">Notes<textarea name="notes" maxlength="1000" rows="3" placeholder="Optional contact notes"></textarea></label></div><button class="btn btn-primary" type="submit">Save contact →</button></form>`;
    $('staffContactForm').addEventListener('submit', event => handleStaffContact(event, item)); }
  async function loadStaffExplanation(customer, item) { const target = $('staffExplanation');
    if (!target) return;
    try { const explanation = await BankingApi.customerExplanation(customer.customer_id, item.campaign_id);
      renderExplanationPanel(explanation, 'staffExplanation'); } catch (error) { renderExplanationPanel({ status: 'unavailable', message: error.message }, 'staffExplanation'); } }
  async function selectStaffAssignment(index) { const item = staffAssignments[index];
    if (!item) return;
    selectedStaffAssignment = index;
    renderStaffAssignments();
    $('staffDetailPanel').innerHTML = '<div class="empty-state"><h3>Loading customer details…</h3></div>';
    try { const [customer, contacts] = await Promise.all([BankingApi.customer(item.customer_id), BankingApi.customerContacts(item.customer_id)]);
      renderStaffDetails(customer, item, contacts);
      loadStaffExplanation(customer, item); } catch (error) { $('staffDetailPanel').innerHTML = `<div class="empty-state"><h3>Unable to load customer</h3><p>${esc(error.message)}</p></div>`; } }
  async function handleStaffContact(event, item) { event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const duration = String(data.get('contact_duration_seconds') || '').trim();
    const payload = { customer_id: item.customer_id, campaign_id: item.campaign_id, contact_channel: String(data.get('contact_channel')), contact_outcome: String(data.get('contact_outcome')).trim(), contact_duration_seconds: duration ? Number(duration) : null, notes: String(data.get('notes') || '').trim() || null };
    const button = form.querySelector('button[type="submit"]');
    loading(button, true, 'Save contact →');
    try { await BankingApi.createContact(payload);
      alertMsg('Contact history saved.', 'success');
      await selectStaffAssignment(selectedStaffAssignment); } catch (error) { alertMsg(error.message); } finally { loading(button, false, 'Save contact →'); } }
  async function loadStaffWorkspace() { const user = BankingApi.getCurrentUser();
    if (!user || user.role !== 'staff') return;
    selectedStaffAssignment = null;
    staffAssignments = [];
    renderStaffAssignments();
    $('staffDetailPanel').innerHTML = '<div class="empty-state"><h3>Loading assignments…</h3></div>';
    try { const campaigns = (await BankingApi.campaigns()).items || [];
      const responses = await Promise.all(campaigns.map(campaign => BankingApi.campaignCustomers(campaign.campaign_id)));
      staffAssignments = responses.flatMap((response, index) => (response.items || []).map(item => ({ ...item, campaign_id: campaigns[index].campaign_id, campaign_name: campaigns[index].campaign_name, customer_id: item.customer_id })));
      renderStaffAssignments();
      if (staffAssignments.length) await selectStaffAssignment(0);
      else $('staffDetailPanel').innerHTML = '<div class="empty-state"><h3>No assigned customers</h3><p>Your assigned campaign queue is empty.</p></div>'; } catch (error) { $('staffCustomers').innerHTML = `<div class="empty-state"><h3>Unable to load assignments</h3><p>${esc(error.message)}</p></div>`;
      $('staffDetailPanel').innerHTML = '<div class="empty-state"><p>Try refreshing the staff workspace.</p></div>'; } }
  async function loadOverview() { clearAlert();
    $('statusLabel').textContent = 'Checking API';
    try { const [health, summary, info, rocData] = await Promise.all([BankingApi.health(), BankingApi.summary(), BankingApi.modelInfo(), BankingApi.rocCurve()]);
      $('statusDot').className = 'status-dot online';
      $('statusLabel').textContent = 'API connected';
      renderSummary(summary, info, rocData); } catch (error) { $('statusDot').className = 'status-dot offline';
      $('statusLabel').textContent = 'API unavailable';
      alertMsg(error.message);
      $('summaryCards').innerHTML = `<div class="panel" style="grid-column:1/-1;padding:25px"><b>Backend connection required</b><p class="muted">${esc(error.message)} Start FastAPI and refresh the dashboard.</p></div>`; } }
  async function handleLogin(event) { event.preventDefault();
    const button = $('loginSubmit');
    clearAlert();
    loading(button, true, 'Sign in →');
    try { const user = await BankingApi.login($('loginEmail').value, $('loginPassword').value);
      updateRoleVisibility(user);
      $('loginForm').reset();
      const target = pendingSection;
      pendingSection = 'overview';
      openDashboard(target);
      alertMsg(`Signed in as ${user.full_name} (${user.role}).`, 'success'); } catch (error) { alertMsg(error.message || 'Login failed.'); } finally { loading(button, false, 'Sign in →'); } }
  async function loadPredictionCustomer() { const button = $('loadPredictionCustomerButton');
    const customerId = String($('field-customer_id')?.value || '').trim();
    clearAlert();
    if (!BankingApi.isAuthenticated()) return showLogin('predict');
    if (!customerId) { alertMsg('Enter a customer ID before loading customer details.');
      $('field-customer_id')?.focus();
      return; } loading(button, true, 'Loading customer…');
    try { const customer = await BankingApi.customer(customerId);
      Object.keys(wizardData).forEach(key => { if (key !== 'campaign_id' && customer[key] !== undefined) wizardData[key] = customer[key]; });
      loadedPredictionCustomerId = String(customer.customer_id);
      resetPredictionResult();
      renderFields();
      $('predictionLookupStatus').textContent = `Loaded ${customer.customer_id}. Review the values before predicting.`;
      alertMsg(`Loaded customer ${customer.customer_id}.`, 'success'); } catch (error) { loadedPredictionCustomerId = null;
      resetPredictionResult();
      alertMsg(error.message || 'Customer lookup failed.'); } finally { loading(button, false, 'Load customer'); } }
  async function handlePredict() { const button = $('predictButton');
    clearAlert();
    if (predictionInFlight) return;
    if (!BankingApi.isAuthenticated()) return showLogin('predict');
    if (!validateWizardStep()) return;
    const user = BankingApi.getCurrentUser();
    const campaignValue = $('predictionCampaign')?.value || '';
    if (user?.role !== 'admin' && !campaignValue) { alertMsg('Select one of your authorized campaigns before running a prediction.');
      $('predictionCampaign')?.focus();
      return; } wizardData.campaign_id = campaignValue ? Number(campaignValue) : null;
    const submitted = collectCustomer();
    resetPredictionResult();
    predictionInFlight = true;
    loading(button, true, 'Predicting…');
    try { const result = await BankingApi.predict(submitted);
      if (String(result.customer_id) !== String(submitted.customer_id)) throw new Error('Prediction response did not match the selected customer.');
      renderPrediction(result);
      const version = predictionExplanationVersion;
      loadPredictionExplanation(submitted, version); } catch (error) { alertMsg(error.message || 'Prediction failed.'); } finally { predictionInFlight = false;
      loading(button, false, 'Run Prediction →'); } }
  async function handlePrioritize() { const button = $('prioritizeButton');
    clearAlert();
    const user = BankingApi.getCurrentUser();
    if (!user) return showLogin('prioritize');
    if (!loadedPriorityCustomers.length) { alertMsg('Load a valid CSV file before prioritizing.');
      return; } loading(button, true, 'Prioritize →');
    try { const customers = BankingApi.prepareBatchCustomers(loadedPriorityCustomers, $('prioritizeCampaign').value, user.role);
      const rows = (await BankingApi.prioritizeInMemory(customers)).customers;
      renderPriority(rows); } catch (error) { alertMsg(error.message); } finally { loading(button, false, 'Prioritize →'); } }
  function capacityComparison(result, cost) { const ranked = result.customers || [];
    const limits = [...new Set([20, 40, 60, 80, 100, Number(result.capacity_percentage)])].filter(value => value >= 1 && value <= 100).sort((a, b) => a - b);
    return limits.map(limit => { const selectedCount = ranked.length ? (limit === 100 ? ranked.length : Math.max(1, Math.floor(ranked.length * limit / 100))) : 0; const selected = ranked.slice(0, selectedCount); const expected = selected.reduce((sum, row) => sum + Number(row.calibrated_response_probability || 0), 0); const rate = selectedCount ? expected / selectedCount : 0; return { limit, selectedCount, expected, rate, cost: cost == null ? null : selectedCount * cost }; }); }
  function renderCapacityComparison(result, cost) { const rows = capacityComparison({ ...result, customers: result.ranked_customers || result.customers || [] }, cost);
    $('capacityComparisonTable').innerHTML = rows.length ? rows.map(row => `<tr><td>${row.limit}%</td><td>${row.selectedCount.toLocaleString()}</td><td>${num(row.expected, 2)}</td><td>${pct(row.rate, 3)}</td><td>${row.cost == null ? '—' : row.cost.toFixed(2)}</td></tr>`).join('') : '<tr><td colspan="5"><div class="empty-table">No ranked results are available for comparison.</div></td></tr>';
    $('capacityComparisonNote').textContent = `Comparison uses the full probability-ranked queue returned for the current scenario. Cost is shown only when you provide a cost per contact; no campaign cost is assumed.`;
    DashboardCharts.capacityScenario(result, rows); }
  function renderQueuePagination(id, page, pageSize, total, onPage) { const target = $(id);
    if (!target) return;
    const pages = Math.max(1, Math.ceil(total / pageSize));
    const current = Math.min(Math.max(1, page), pages);
    const start = total ? ((current - 1) * pageSize) + 1 : 0;
    const end = total ? Math.min(current * pageSize, total) : 0;
    target.innerHTML = `<span>Showing ${start.toLocaleString()}–${end.toLocaleString()} of ${total.toLocaleString()}</span><span>Page ${current.toLocaleString()} of ${pages.toLocaleString()}</span><label>Rows <select data-page-size><option value="50" ${pageSize === 50 ? 'selected' : ''}>50</option><option value="100" ${pageSize === 100 ? 'selected' : ''}>100</option><option value="200" ${pageSize === 200 ? 'selected' : ''}>200</option></select></label><button type="button" class="btn btn-outline" data-page="${current - 1}" ${current <= 1 ? 'disabled' : ''}>Previous</button><button type="button" class="btn btn-outline" data-page="${current + 1}" ${current >= pages ? 'disabled' : ''}>Next</button>`;
    target.querySelectorAll('[data-page]').forEach(button => button.addEventListener('click', () => onPage(Number(button.dataset.page))));
    target.querySelector('[data-page-size]')?.addEventListener('change', event => onPage(1, Number(event.target.value))); }
  function renderPagedQueue(targetId, controlsId, rows, page, pageSize, emptyMessage, onPage) { const target = $(targetId);
    if (!target) return;
    const pages = Math.max(1, Math.ceil(rows.length / pageSize));
    const current = Math.min(Math.max(1, page), pages);
    const start = (current - 1) * pageSize;
    target.innerHTML = rows.length ? tableRows(rows.slice(start, start + pageSize)) : `<tr><td colspan="5"><div class="empty-table">${emptyMessage}</div></td></tr>`;
    renderQueuePagination(controlsId, current, pageSize, rows.length, onPage); }
  function renderCapacityQueues() { renderPagedQueue('capacityTable', 'capacitySelectedPagination', capacitySelectedRows, capacitySelectedPage, priorityPageSize, 'No customers are selected at this capacity.', (page, size = priorityPageSize) => { capacitySelectedPage = page; priorityPageSize = size; renderCapacityQueues(); });
    renderPagedQueue('capacityRemainingTable', 'capacityRemainingPagination', capacityRemainingRows, capacityRemainingPage, priorityPageSize, 'All ranked customers are selected at this capacity.', (page, size = priorityPageSize) => { capacityRemainingPage = page; priorityPageSize = size; renderCapacityQueues(); }); }
  function setupPriorityPagination() { const table = $('prioritizeTable');
    if (!table || $('priorityPagination')) return;
    table.closest('.table-scroll')?.insertAdjacentHTML('afterend', '<div id="priorityPagination" class="queue-pagination"></div>');
    const select = $('topN');
    if (select) { select.innerHTML = '<option value="50">50</option><option value="100">100</option><option value="200">200</option>';
      select.value = '50';
      if (select.previousElementSibling) select.previousElementSibling.textContent = 'Rows per page';
      select.addEventListener('change', event => { priorityPageSize = Number(event.target.value); priorityPage = 1; filterPriority(); }); } }
  function setupCapacityMetrics() { const used = $('capacityUsed');
    if (!used || $('capacityAvailable')) return;
    used.closest('.stat-card')?.insertAdjacentHTML('beforebegin', '<div class="stat-card"><span class="stat-label">Total eligible customers</span><strong id="capacityAvailable">—</strong><span class="stat-foot">Full ranked dataset</span></div>'); }
  function setupCapacityRankedTables() { const selected = $('capacityTable');
    if (!selected || $('capacityRemainingTable')) return;
    const article = selected.closest('article');
    if (!article) return;
    article.insertAdjacentHTML('beforeend', '<div id="capacitySelectedPagination" class="queue-pagination"></div>');
    article.insertAdjacentHTML('afterend', '<article class="panel results-panel"><div class="panel-heading"><h3>Remaining Ranked Customers</h3><span class="chip chip-blue">Not selected</span></div><div class="table-scroll"><table class="data-table"><thead><tr><th>#</th><th>Customer ID</th><th>Raw Ranking Score</th><th>Calibrated Probability</th><th>Priority</th></tr></thead><tbody id="capacityRemainingTable"></tbody></table></div><div id="capacityRemainingPagination" class="queue-pagination"></div></article>'); }
  async function handleCapacity() { const button = $('capacityButton');
    clearAlert();
    const user = BankingApi.getCurrentUser();
    if (!user) return showLogin('capacity');
    if (!capacityBatchCustomers.length) { alertMsg('Choose a customer batch before analyzing the scenario.');
      $('copyPriorityBatch')?.focus();
      return; } const rawCost = String($('contactCost')?.value || '').trim();
    const cost = rawCost === '' ? null : Number(rawCost);
    if (cost != null && (!Number.isFinite(cost) || cost < 0)) { alertMsg('Enter a non-negative cost per contact or leave it blank.');
      $('contactCost')?.focus();
      return; } loading(button, true, 'Analyzing scenario…');
    try { const customers = BankingApi.prepareBatchCustomers(capacityBatchCustomers, $('capacityCampaign').value, user.role);
      const result = await BankingApi.capacityAnalysisInMemory(customers, Number($('capacityInput').value));
      const ranked = result.ranked_customers || result.customers || [];
      capacitySelectedRows = result.customers || [];
      capacityRemainingRows = ranked.slice(capacitySelectedRows.length);
      capacitySelectedPage = 1;
      capacityRemainingPage = 1;
      $('capacityEmpty').classList.add('hidden');
      $('capacityResults').classList.remove('hidden');
      $('capacityAvailable').textContent = Number(result.customers_available).toLocaleString();
      $('selectedCount').textContent = Number(result.customers_selected).toLocaleString();
      $('averageProbability').textContent = pct(result.average_calibrated_response_probability, 3);
      $('expectedResponders').textContent = num(result.expected_responders_estimate, 2);
      $('expectedResponseRate').textContent = pct(result.average_calibrated_response_probability, 3);
      $('estimatedCost').textContent = cost == null ? '—' : (Number(result.customers_selected) * cost).toFixed(2);
      $('capacityUsed').textContent = `${result.capacity_percentage}%`;
      renderCapacityQueues();
      renderCapacityComparison({ ...result, ranked_customers: ranked }, cost); } catch (error) { alertMsg(error.message); } finally { loading(button, false, 'Analyze capacity →'); } }
  function renderCustomerImportResult(result) { const target = $('customerImportResult');
    if (!target) return;
    const errors = Array.isArray(result?.errors) ? result.errors : [];
    target.className = `import-result ${errors.length ? 'error' : 'success'}`;
    target.innerHTML = `<strong>${errors.length ? 'Import completed with rejected rows' : 'Import completed successfully'}</strong><p>Imported: ${Number(result?.imported_count || 0)} · Assigned: ${Number(result?.assignment_count || 0)} · Rejected: ${Number(result?.rejected_count || 0)}</p>${errors.length ? `<ul class="import-errors">${errors.map(error => `<li>Row ${esc(error.row)}${error.field ? ` · ${esc(error.field)}` : ''}: ${esc(error.message)}</li>`).join('')}</ul>` : ''}`;
    target.classList.remove('hidden'); }
  function importErrorDetails(error) { const details = error?.details;
    if (Array.isArray(details)) return details;
    if (details && Array.isArray(details.details)) return details.details;
    return []; }
  async function handleCustomerImport() { const button = $('customerImportButton');
    const fileInput = $('customerCsvFile');
    const user = BankingApi.getCurrentUser();
    clearAlert();
    if (!user) return showLogin('importCustomers');
    const file = fileInput?.files?.[0];
    if (!file) { alertMsg('Choose a .csv file before importing.');
      fileInput?.focus();
      return; } const campaignId = $('importCampaign')?.value || '';
    if (user.role === 'campaign_manager' && !campaignId) { alertMsg('Select one of your owned campaigns before importing.');
      $('importCampaign')?.focus();
      return; } loading(button, true, 'Importing…');
    try { const result = await BankingApi.importCustomers(file, campaignId ? Number(campaignId) : null);
      renderCustomerImportResult(result);
      if (fileInput) fileInput.value = '';
      alertMsg(`Imported ${Number(result.imported_count || 0)} customers.`, 'success'); } catch (error) { renderCustomerImportResult({ imported_count: 0, assignment_count: 0, rejected_count: importErrorDetails(error).length, errors: importErrorDetails(error) });
      alertMsg(error.message || 'Customer import failed.'); } finally { loading(button, false, 'Import Customers →'); } }

  let adminUsers = [];
  function renderUsers(filter = '') {
    const table = $('userManagementTable'); const state = $('userManagementState'); if (!table || !state) return;
    const query = String(filter || '').trim().toLowerCase();
    const rows = adminUsers.filter(user => !query || `${user.full_name} ${user.email} ${user.role}`.toLowerCase().includes(query));
    state.textContent = rows.length ? `${rows.length} of ${adminUsers.length} user${adminUsers.length === 1 ? '' : 's'}` : 'No users match the current search.';
    table.innerHTML = rows.length ? rows.map(user => `<tr><td>${esc(user.full_name)}</td><td>${esc(user.email)}</td><td><span class="chip chip-blue">${esc(user.role)}</span></td><td><span class="user-status ${user.is_active ? 'active' : 'inactive'}">${user.is_active ? 'Active' : 'Inactive'}</span></td><td><button type="button" class="btn btn-outline user-status-button" data-user-id="${Number(user.user_id)}" data-active="${user.is_active ? 'true' : 'false'}">${user.is_active ? 'Deactivate' : 'Activate'}</button></td></tr>`).join('') : '<tr><td colspan="5"><div class="empty-table">No registered users found.</div></td></tr>';
    table.querySelectorAll('[data-user-id]').forEach(button => button.addEventListener('click', () => toggleUserStatus(Number(button.dataset.userId), button.dataset.active !== 'true')));
  }
  async function loadUserManagement() {
    const user = BankingApi.getCurrentUser(); if (!user || user.role !== 'admin') return;
    const state = $('userManagementState'); if (state) state.textContent = 'Loading users…';
    try { const result = await BankingApi.users();
      adminUsers = Array.isArray(result?.items) ? result.items : [];
      renderUsers($('userSearch')?.value); } catch (error) { if (state) state.textContent = `Unable to load users: ${error.message}`; }
  }
  async function handleCreateUser(event) {
    event.preventDefault(); const form = $('createUserForm'); const button = $('createUserButton'); if (!form) return;
    const data = Object.fromEntries(new FormData(form).entries()); data.is_active = $('newUserActive')?.checked !== false; clearAlert(); loading(button, true, 'Creating…');
    try { await BankingApi.createUser({ full_name: String(data.full_name || '').trim(), email: String(data.email || '').trim(), password: data.password, role: data.role, is_active: data.is_active });
      form.reset();
      $('newUserActive').checked = true;
      alertMsg('User created successfully. The password is not displayed or stored in the browser.', 'success');
      await loadUserManagement(); } catch (error) { alertMsg(error.message || 'User creation failed.'); } finally { loading(button, false, 'Create User →'); }
  }
  async function toggleUserStatus(userId, isActive) {
    if (!isActive && !window.confirm('Deactivate this account? The user will no longer be able to access protected APIs.')) return;
    try { await BankingApi.updateUserStatus(userId, isActive);
      alertMsg(`User ${isActive ? 'activated' : 'deactivated'} successfully.`, 'success');
      await loadUserManagement(); } catch (error) { alertMsg(error.message || 'Unable to update account status.'); }
  }

  function init() {
    setDashboardDate();
    renderFields();
    setupCapacityBatchPicker();
    setupPriorityPagination();
    setupCapacityMetrics();
    setupCapacityRankedTables();
    updateRoleVisibility(BankingApi.getCurrentUser());
    BankingApi.onAuthChange(user => { updateRoleVisibility(user); if (user) loadCampaignOptions(); });
    if (BankingApi.isAuthenticated()) loadCampaignOptions();
    document.querySelectorAll('[data-open]').forEach(button => button.addEventListener('click', event => { event.preventDefault(); $('landingLinks')?.classList.remove('open'); $('globeLinks')?.classList.remove('open'); openDashboard(button.dataset.open); }));
    $('landingMenu').addEventListener('click', () => { const open = $('landingLinks').classList.toggle('open'); $('landingMenu').setAttribute('aria-expanded', String(open)); });
    $('globeMenu')?.addEventListener('click', () => { const open = $('globeLinks').classList.toggle('open'); $('globeMenu').setAttribute('aria-expanded', String(open)); });
    $('globeSignIn')?.addEventListener('click', () => { $('globeLinks')?.classList.remove('open'); showLogin('overview'); });
    $('globeExplore')?.addEventListener('click', () => { if (BankingApi.isAuthenticated()) openDashboard('overview'); else showLogin('overview'); });
    $('globeWatchDemo')?.addEventListener('click', () => { $('globeLanding')?.classList.add('hidden'); window.BankingGlobeLanding?.stop(); $('landing').classList.remove('hidden'); document.getElementById('features')?.scrollIntoView({ behavior: 'smooth' }); });
    $('globeFeaturesLink')?.addEventListener('click', event => { event.preventDefault(); $('globeLinks')?.classList.remove('open'); $('globeLanding')?.classList.add('hidden'); window.BankingGlobeLanding?.stop(); $('landing').classList.remove('hidden'); document.getElementById('features')?.scrollIntoView({ behavior: 'smooth' }); });
    $('globeAboutLink')?.addEventListener('click', event => { event.preventDefault(); $('globeLinks')?.classList.remove('open'); $('globeLanding')?.classList.add('hidden'); window.BankingGlobeLanding?.stop(); $('landing').classList.remove('hidden'); document.getElementById('about')?.scrollIntoView({ behavior: 'smooth' }); });
    $('authButton').addEventListener('click', () => showLogin('overview'));
    $('logoutButton').addEventListener('click', () => { BankingApi.logout(); closeLogin(false); $('appShell').classList.add('hidden'); $('landing').classList.add('hidden'); $('globeLanding')?.classList.remove('hidden'); window.BankingGlobeLanding?.start(); history.replaceState(null, '', '#home'); window.scrollTo(0, 0); alertMsg('You have been signed out.', 'success'); });
    $('loginForm').addEventListener('submit', handleLogin);
    $('loginClose').addEventListener('click', () => closeLogin());
    $('loginCancel').addEventListener('click', () => closeLogin());
    $('loginPanel').addEventListener('click', event => { if (event.target === $('loginPanel')) closeLogin(); });
    $('dashboardDatePicker')?.addEventListener('change', event => setDashboardDate(event.target.value, true));
    $('campaignInsightsToggle')?.addEventListener('click', () => toggleInsights());
    $('campaignInsightsClose')?.addEventListener('click', () => toggleInsights(false));
    document.addEventListener('keydown', event => { if (event.key === 'Escape') { if (!$('loginPanel').classList.contains('hidden')) closeLogin(); else toggleInsights(false); } });
    document.addEventListener('click', event => { const panel = $('campaignInsightsPanel'); const toggle = $('campaignInsightsToggle'); if (panel && !panel.classList.contains('hidden') && !panel.contains(event.target) && event.target !== toggle && !toggle?.contains(event.target)) toggleInsights(false); });
    $('backHome')?.addEventListener('click', () => { $('appShell').classList.add('hidden'); if (BankingApi.isAuthenticated()) { $('globeLanding')?.classList.add('hidden'); window.BankingGlobeLanding?.stop(); $('landing').classList.remove('hidden'); } else { $('landing').classList.add('hidden'); $('globeLanding')?.classList.remove('hidden'); window.BankingGlobeLanding?.start(); } window.scrollTo(0, 0); });
    $('brandHome')?.addEventListener('click', event => { event.preventDefault(); $('backHome')?.click(); });
    $('menuToggle')?.addEventListener('click', () => $('sidebar')?.classList.toggle('open'));
    document.querySelectorAll('.nav-link').forEach(link => link.addEventListener('click', event => { event.preventDefault(); openDashboard(link.dataset.section); }));
    $('refreshOverview')?.addEventListener('click', loadOverview);
    $('refreshStaff')?.addEventListener('click', loadStaffWorkspace);
    $('wizardNext')?.addEventListener('click', () => { clearAlert(); if (!validateWizardStep()) return; saveWizardStep(); wizardStep = Math.min(2, wizardStep + 1); renderFields(); });
    $('wizardBack')?.addEventListener('click', () => { saveWizardStep(); wizardStep = Math.max(0, wizardStep - 1); renderFields(); });
    $('predictButton')?.addEventListener('click', handlePredict);
    $('prioritizeButton')?.addEventListener('click', handlePrioritize);
    $('capacityButton')?.addEventListener('click', handleCapacity);
    $('exportPriorityButton')?.addEventListener('click', downloadPriorityCsv);
    $('prioritySearch')?.addEventListener('input', filterPriority);
    $('priorityFilter')?.addEventListener('change', filterPriority);

$('prioritizeTable')?.addEventListener('change', event => {
  const checkbox = event.target.closest('[data-priority-id]');
  if (!checkbox) return;

  const id = checkbox.dataset.priorityId;

  if (checkbox.checked) {
    selectedPriorityCustomerIds.add(id);
  } else {
    selectedPriorityCustomerIds.delete(id);
  }

  updatePrioritySelectionUI();
});

$('prioritizeCampaign')?.addEventListener(
  'change',
  updatePrioritySelectionUI
);
$('loadSampleCustomers')?.addEventListener('click', () => { if ($('prioritizeInput')) $('prioritizeInput').value = JSON.stringify(sampleCustomers, null, 2); });
$('copyPriorityBatch')?.addEventListener('click', () => { if (!loadedPriorityCustomers.length) { renderCapacityBatchState('Load a CSV on Customer Prioritization first, or use the sample batch.'); return; } selectCapacityBatch(loadedPriorityCustomers, 'Loaded CSV batch'); });
$('loadSampleCapacityBatch')?.addEventListener('click', () => selectCapacityBatch(sampleCustomers, 'Sample batch'));
$('capacityInput')?.addEventListener('input', event => { if ($('capacityValue')) $('capacityValue').textContent = `${event.target.value}%`; });
$('predictionForm')?.addEventListener('input', event => { const target = event.target; if (target && target.name) { const err = validatePredictionField(target.name, target.value); target.classList.toggle('input-invalid', Boolean(err)); if (!err) setWizardValidationError(''); } loadedPredictionCustomerId = null; resetPredictionResult(); });
$('predictionCampaign')?.addEventListener('change', () => { resetPredictionResult(); });
    $('customerImportButton')?.addEventListener('click', handleCustomerImport);
    $('createUserForm')?.addEventListener('submit', handleCreateUser);
    $('refreshUsers')?.addEventListener('click', loadUserManagement);
    $('userSearch')?.addEventListener('input', event => renderUsers(event.target.value));
    $('assignSelectedCustomersButton')?.addEventListener('click', assignSelectedCustomers);
    $('assignmentStaffSelect')?.addEventListener('change', updatePrioritySelectionUI);
    BankingApi.onAuthChange(user => { if (user) loadAssignmentStaff(); });
    if (BankingApi.isAuthenticated()) loadAssignmentStaff();
    $('prioritizeCsvFile')?.addEventListener('change', () => { const file = $('prioritizeCsvFile').files?.[0]; loadedPriorityCustomers = []; $('prioritizeButton').disabled = true; const status = $('prioritizeCsvStatus'); status.textContent = file ? `${file.name} selected. Click Load CSV.` : 'Choose a CSV file using the existing customer import columns.'; status.className = 'input-help'; });
    $('loadPriorityCsvButton')?.addEventListener('click', loadPriorityCsv);
    // Hash-based routing protects role-restricted sections while keeping #home/#globeLanding public.
    const knownSections = ['overview', 'predict', 'staff', 'importCustomers', 'prioritize', 'capacity', 'adminUsers', 'model'];
    function handleHashRoute() {
      const hash = location.hash.replace('#', '');
      if (!hash || hash === 'home') {
        if (!BankingApi.isAuthenticated()) {
          $('appShell').classList.add('hidden');
          $('landing').classList.add('hidden');
          $('globeLanding')?.classList.remove('hidden');
          window.BankingGlobeLanding?.start();
        }
        return;
      }
      if (['features', 'about'].includes(hash)) {
        $('appShell').classList.add('hidden');
        $('globeLanding')?.classList.add('hidden');
        window.BankingGlobeLanding?.stop();
        $('landing').classList.remove('hidden');
        return;
      }
      if (knownSections.includes(hash)) openDashboard(hash);
    }
    window.addEventListener('hashchange', handleHashRoute);
    const hash = location.hash.replace('#', ''); openDashboard(knownSections.includes(hash) ? hash : 'overview');
  }
  document.addEventListener('DOMContentLoaded', init);
})();

(function () { const initialHash = location.hash; document.addEventListener('DOMContentLoaded', async () => { if (!initialHash || initialHash === '#home') { document.getElementById('appShell').classList.add('hidden'); document.getElementById('landing').classList.add('hidden'); document.getElementById('globeLanding')?.classList.remove('hidden'); window.BankingGlobeLanding?.start(); } try { const summary = await BankingApi.summary(); document.getElementById('heroCustomers').textContent = Number(summary.total_customers).toLocaleString(); document.getElementById('heroResponseRate').textContent = `${(Number(summary.historical_response_rate) * 100).toFixed(1)}%`; document.getElementById('heroRoc').textContent = Number(summary.roc_auc).toFixed(4); document.getElementById('heroPr').textContent = Number(summary.pr_auc).toFixed(4); } catch (error) { /* dashboard shows the connection state */ } }); })();
