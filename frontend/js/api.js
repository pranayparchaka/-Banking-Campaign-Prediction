/* API client. JWTs are held in memory only and are never persisted. */
(function () {
  const DEPLOYED_API_BASE_URL = "https://banking-campaign-api-quhk.onrender.com/api";
  const LOCAL_API_BASE_URL = "http://127.0.0.1:8001/api";
  let accessToken = null;
  let currentUser = null;
  const authListeners = new Set();

  function getApiBaseUrl() {
    const location = window.location;
    const isLocalHost = location && ["localhost", "127.0.0.1"].includes(location.hostname);

    // Local development has a deterministic routing rule. Stored overrides
    // are deliberately ignored and cleared so an old Render URL cannot leak
    // into the local dashboard.
    if (isLocalHost) {
      try {
        localStorage.removeItem("banking_api_base_url");
        sessionStorage.removeItem("banking_api_base_url");
      } catch (error) {
        // Storage may be unavailable in a restricted browser context; the
        // local routing decision itself remains safe and deterministic.
      }
      return location.port === "5500" ? LOCAL_API_BASE_URL : `${location.origin}/api`;
    }

    const windowOverride = window.BANKING_API_BASE_URL;
    const storedOverride = localStorage.getItem("banking_api_base_url");
    if (windowOverride) return String(windowOverride).replace(/\/$/, "");
    if (storedOverride) return storedOverride.replace(/\/$/, "");
    if (window.location && (window.location.protocol === "http:" || window.location.protocol === "https:")) {
      if (window.location.hostname === "banking-campaign-api-quhk.onrender.com") return `${window.location.origin}/api`;
      return DEPLOYED_API_BASE_URL;
    }
    return DEPLOYED_API_BASE_URL;
  }

  function setApiBaseUrl(url) {
    const normalized = String(url || "").trim().replace(/\/$/, "");
    if (!normalized) throw new Error("API base URL cannot be empty.");
    localStorage.setItem("banking_api_base_url", normalized);
    return normalized;
  }

  function prepareBatchCustomers(customers, campaignId, role) {
    if (!Array.isArray(customers) || !customers.length) throw new Error("Enter a non-empty JSON array of customers.");
    if (role === "campaign_manager" && (!campaignId || !Number.isInteger(Number(campaignId)) || Number(campaignId) < 1)) {
      throw new Error("Select one of your campaigns before submitting a batch.");
    }
    return customers.map((customer) => {
      const item = { ...customer };
      if (campaignId) item.campaign_id = Number(campaignId);
      return item;
    });
  }

  function notifyAuth() {
    authListeners.forEach((listener) => listener(currentUser));
  }

  function clearAuth() {
    accessToken = null;
    currentUser = null;
    notifyAuth();
  }

  async function request(path, options = {}, requiresAuth = true) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
      const headers = { ...(isFormData ? {} : { "Content-Type": "application/json" }), ...(options.headers || {}) };
      if (requiresAuth && accessToken) headers.Authorization = `Bearer ${accessToken}`;
      const response = await fetch(`${getApiBaseUrl()}${path}`, {
        ...options,
        headers,
        signal: controller.signal,
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        const detail = body?.detail;
        const message = body?.error?.message || (typeof detail === "string" ? detail : detail?.message) || `Request failed with status ${response.status}.`;
        const error = new Error(message);
        error.status = response.status;
        error.details = body?.error?.details || (typeof detail === "object" ? detail : null);
        if (response.status === 401 && requiresAuth) clearAuth();
        throw error;
      }
      return body;
    } catch (error) {
      if (error.name === "AbortError") throw new Error("The API request timed out. Confirm that the backend is running.");
      if (error instanceof TypeError) throw new Error(`Cannot connect to the backend at ${getApiBaseUrl()}.`);
      throw error;
    } finally {
      clearTimeout(timeout);
    }
  }

  async function login(email, password) {
    const result = await request("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }, false);
    accessToken = result.access_token;
    try {
      currentUser = await request("/auth/me");
    } catch (error) {
      clearAuth();
      throw error;
    }
    notifyAuth();
    return currentUser;
  }

  window.BankingApi = {
    getApiBaseUrl,
    setApiBaseUrl,
    prepareBatchCustomers,
    health: () => request("/health", {}, false),
    summary: () => request("/summary", {}, false),
    modelInfo: () => request("/model-info", {}, false),
    rocCurve: () => request("/roc-curve", {}, false),
    campaigns: () => request("/campaigns"),
    assignmentStaff: () => request("/assignment-staff"),
    users: (skip = 0, limit = 200) => request(`/users?skip=${encodeURIComponent(skip)}&limit=${encodeURIComponent(limit)}`),
    createUser: (user) => request("/users", { method: "POST", body: JSON.stringify(user) }),
    updateUserStatus: (userId, isActive) => request(`/users/${encodeURIComponent(userId)}/status`, { method: "PATCH", body: JSON.stringify({ is_active: Boolean(isActive) }) }),
    createCampaignAssignment: (assignment) => request("/campaign-assignments", { method: "POST", body: JSON.stringify(assignment) }),
    updateCampaignAssignment: (assignmentId, assignment) => request(`/campaign-assignments/${encodeURIComponent(assignmentId)}`, { method: "PATCH", body: JSON.stringify(assignment) }),
    campaignCustomers: (campaignId) => request(`/campaigns/${encodeURIComponent(campaignId)}/customers`),
    customer: (customerId) => request(`/customers/${encodeURIComponent(customerId)}`),
    customerExplanation: (customerId, campaignId) => request(`/customers/${encodeURIComponent(customerId)}/explanation${campaignId ? `?campaign_id=${encodeURIComponent(campaignId)}` : ""}`),
    customerContacts: (customerId) => request(`/customers/${encodeURIComponent(customerId)}/contacts`),
    createContact: (contact) => request("/contacts", { method: "POST", body: JSON.stringify(contact) }),
    importCustomers: (file, campaignId) => {
      const form = new FormData();
      form.append("file", file);
      if (campaignId) form.append("campaign_id", String(campaignId));
      return request("/customers/import", { method: "POST", body: form });
    },
    login,
    logout: clearAuth,
    getCurrentUser: () => currentUser,
    isAuthenticated: () => Boolean(accessToken && currentUser),
    onAuthChange: (listener) => { authListeners.add(listener); return () => authListeners.delete(listener); },
    predict: (customer) => request("/predict", { method: "POST", body: JSON.stringify(customer) }),
    predictExplanation: (customer) => request("/predict/explanation", { method: "POST", body: JSON.stringify(customer) }),
    prioritize: (customers) => request("/prioritize", { method: "POST", body: JSON.stringify({ customers }) }),
    prioritizeInMemory: (customers) => request("/prioritize/in-memory", { method: "POST", body: JSON.stringify({ customers }) }),
    capacityAnalysis: (customers, capacityPercentage) => request("/capacity-analysis", { method: "POST", body: JSON.stringify({ customers, capacity_percentage: Number(capacityPercentage) }) }),
    capacityAnalysisInMemory: (customers, capacityPercentage) => request("/capacity-analysis/in-memory", { method: "POST", body: JSON.stringify({ customers, capacity_percentage: Number(capacityPercentage) }) }),
  };
})();

