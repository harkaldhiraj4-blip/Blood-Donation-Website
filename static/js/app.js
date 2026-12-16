/* PulseConnect Frontend Controller */

(() => {
  const state = {
    currentDonor: null,
    activeTab: "request",
    activeResultTab: "donors",
    lastMatches: { donors: [], banks: [] },
  };

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function showToast(message, isError = false) {
    const toast = $("#toast");
    toast.textContent = message;
    toast.classList.remove("hidden", "error");
    if (isError) toast.classList.add("error");
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => toast.classList.add("hidden"), 3800);
  }

  async function api(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function telHref(phone) {
    const cleaned = String(phone || "").replace(/[^\d+]/g, "");
    return `tel:${cleaned}`;
  }

  // ------------------------------------------------------------------
  // Theme Switcher & Navigation Tabs
  // ------------------------------------------------------------------
  function initThemePicker() {
    const saved = localStorage.getItem("pulseconnect_theme") || "crimson";
    applyTheme(saved);
    $$(".swatch").forEach((btn) => {
      btn.addEventListener("click", () => applyTheme(btn.dataset.setTheme));
    });
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("pulseconnect_theme", theme);
    $$(".swatch").forEach((b) =>
      b.classList.toggle("active", b.dataset.setTheme === theme)
    );
  }

  function switchTab(tabName) {
    state.activeTab = tabName;
    $$(".nav-pill").forEach((btn) =>
      btn.classList.toggle("active", btn.dataset.tab === tabName)
    );
    $$(".tab-panel").forEach((panel) =>
      panel.classList.toggle("active", panel.id === `tab-${tabName}`)
    );
    if (tabName === "banks") {
      loadRequestsFeed();
      loadAllBloodBanks();
      loadDbStatus();
    }
  }

  function initNavigation() {
    $$(".nav-pill").forEach((btn) =>
      btn.addEventListener("click", () => switchTab(btn.dataset.tab))
    );
    $$("[data-jump-tab]").forEach((btn) =>
      btn.addEventListener("click", () => switchTab(btn.dataset.jumpTab))
    );
    $("#authStatusBtn").addEventListener("click", () => switchTab("donor"));

    $$(".res-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.resTab;
        state.activeResultTab = target;
        $$(".res-tab").forEach((t) =>
          t.classList.toggle("active", t.dataset.resTab === target)
        );
        $("#matchedDonorsPane").classList.toggle("active", target === "donors");
        $("#matchedBanksPane").classList.toggle("active", target === "banks");
      });
    });
  }

  // ------------------------------------------------------------------
  // Blood Group Pills & Condition Checkboxes Helpers
  // ------------------------------------------------------------------
  function bindBloodGroupSelector(containerSel, hiddenInputSel, onChange) {
    const container = $(containerSel);
    const input = $(hiddenInputSel);
    $$(".bg-pill", container).forEach((btn) => {
      btn.addEventListener("click", () => {
        $$(".bg-pill", container).forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        input.value = btn.dataset.bg;
        if (onChange) onChange(btn.dataset.bg);
      });
    });
  }

  function setBloodGroupSelectorValue(containerSel, hiddenInputSel, value) {
    const container = $(containerSel);
    $(hiddenInputSel).value = value;
    $$(".bg-pill", container).forEach((b) =>
      b.classList.toggle("active", b.dataset.bg === value)
    );
  }

  function bindConditionChips(gridSel) {
    const grid = $(gridSel);
    const boxes = $$('input[type="checkbox"]', grid);
    boxes.forEach((box) => {
      box.addEventListener("change", () => {
        if (box.value === "None / Healthy" && box.checked) {
          boxes.forEach((other) => {
            if (other !== box) other.checked = false;
          });
        } else if (box.value !== "None / Healthy" && box.checked) {
          const healthy = boxes.find((b) => b.value === "None / Healthy");
          if (healthy) healthy.checked = false;
        }
      });
    });
  }

  function getSelectedConditions(gridSel) {
    const checked = $$('input[type="checkbox"]:checked', $(gridSel)).map(
      (b) => b.value
    );
    return checked.length ? checked : ["None / Healthy"];
  }

  function setSelectedConditions(gridSel, conditions) {
    const set = new Set(conditions && conditions.length ? conditions : ["None / Healthy"]);
    $$('input[type="checkbox"]', $(gridSel)).forEach((b) => {
      b.checked = set.has(b.value);
    });
  }

  function bindGpsButton(btnSel, locInputSel, latSel, lngSel, afterLocate) {
    $(btnSel).addEventListener("click", () => {
      if (!navigator.geolocation) {
        showToast("Geolocation is not supported by your browser.", true);
        return;
      }
      const btn = $(btnSel);
      btn.textContent = "Locating...";
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          btn.textContent = "Use GPS";
          const lat = pos.coords.latitude.toFixed(5);
          const lng = pos.coords.longitude.toFixed(5);
          $(latSel).value = lat;
          $(lngSel).value = lng;
          if (!$(locInputSel).value.trim()) {
            $(locInputSel).value = `GPS (${lat}, ${lng})`;
          }
          showToast("GPS coordinates attached for accurate distance matching.");
          if (afterLocate) afterLocate();
        },
        () => {
          btn.textContent = "Use GPS";
          showToast("Could not access GPS. You can still type your area or city.", true);
        },
        { enableHighAccuracy: true, timeout: 8000 }
      );
    });
  }

  // ------------------------------------------------------------------
  // Stats Banner
  // ------------------------------------------------------------------
  async function loadStats() {
    try {
      const s = await api("/api/stats");
      $("#statActiveDonors").textContent = s.active_donors;
      $("#statBanks").textContent = s.connected_blood_banks;
      $("#statUnits").textContent = s.total_bank_units;
      $("#statRequests").textContent = s.open_requests;
    } catch {
      // Ignore stats error silently on initial boot
    }
  }

  async function loadDbStatus() {
    try {
      const db = await api("/api/db/status");
      const badge = $("#dbStatusBadge");
      if (badge) {
        badge.textContent = db.connected
          ? `${db.engine} Connected (${db.database_file})`
          : "DB Disconnected";
      }
      const summary = $("#dbConnectionSummary");
      if (summary) {
        summary.innerHTML = `
          <div class="db-stat-box"><span>Engine</span><strong>${escapeHtml(db.engine)}</strong></div>
          <div class="db-stat-box"><span>Database File</span><strong>${escapeHtml(db.database_file)}</strong></div>
          <div class="db-stat-box"><span>Donors Table</span><strong>${db.tables.donors} rows</strong></div>
          <div class="db-stat-box"><span>Blood Banks Table</span><strong>${db.tables.blood_banks} rows</strong></div>
          <div class="db-stat-box"><span>Requests Table</span><strong>${db.tables.blood_requests} rows</strong></div>
        `;
      }
      const tableWrap = $("#dbDonorsTableWrap");
      if (tableWrap && state.activeTab === "banks") {
        const snapshot = await api("/api/db/export");
        const donors = snapshot.donors || [];
        tableWrap.innerHTML = donors.length
          ? `<table class="db-table">
              <thead>
                <tr>
                  <th>ID</th><th>Donor Name</th><th>Blood</th><th>Mobile</th><th>Email</th><th>Location</th><th>Health / Disease</th><th>Status</th><th>Call</th>
                </tr>
              </thead>
              <tbody>
                ${donors
                  .map(
                    (d) => `
                  <tr>
                    <td>#${d.id}</td>
                    <td><strong>${escapeHtml(d.name)}</strong></td>
                    <td><span class="tag tag-exact">${escapeHtml(d.blood_group)}</span></td>
                    <td>${escapeHtml(d.mobile)}</td>
                    <td>${escapeHtml(d.email)}</td>
                    <td>${escapeHtml(d.location_name)}</td>
                    <td>${escapeHtml(d.disease_summary)}</td>
                    <td>${d.is_eligible && d.is_available ? "Available" : d.is_eligible ? "Paused" : "Deferred"}</td>
                    <td><a href="${telHref(d.mobile)}" class="btn btn-call btn-sm">Call</a></td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>`
          : `<div class="empty-state">No donors stored in the database yet.</div>`;
      }
    } catch {
      const badge = $("#dbStatusBadge");
      if (badge) badge.textContent = "DB Offline";
    }
  }

  // ------------------------------------------------------------------
  // Blood Request Card & Automatic Nearby Donors + Blood Banks
  // ------------------------------------------------------------------
  async function fetchNearbyMatches(kickerText = "Live Automatic Area Match") {
    const bloodGroup = $("#reqBloodGroup").value;
    const location = $("#reqLocation").value.trim();
    const radius = $("#reqRadius").value;
    const includeCompatible = $("#reqIncludeCompatible").checked;
    const lat = $("#reqLat").value;
    const lng = $("#reqLng").value;

    $("#matchStatusKicker").textContent = kickerText;
    $("#matchHeading").textContent = location
      ? `Matches for ${bloodGroup} near ${location}`
      : `Available ${bloodGroup} Donors & Blood Banks`;

    const params = new URLSearchParams({
      blood_group: bloodGroup,
      location,
      radius_km: radius,
      include_compatible: String(includeCompatible),
    });
    if (lat && lng) {
      params.set("lat", lat);
      params.set("lng", lng);
    }

    try {
      const data = await api(`/api/donors/nearby?${params.toString()}`);
      renderMatchedDonors(data.matched_donors || []);
      renderMatchedBanks(data.matched_blood_banks || [], bloodGroup);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function renderMatchedDonors(donors) {
    $("#donorMatchCount").textContent = donors.length;
    const container = $("#matchedDonorsList");
    if (!donors.length) {
      container.innerHTML = `<div class="empty-state">No available voluntary donors matched within this radius yet. Try increasing the radius or check the <strong>Connected Blood Banks</strong> tab!</div>`;
      return;
    }

    container.innerHTML = donors
      .map(
        (d) => `
      <div class="match-item">
        <div class="match-left">
          <div class="blood-badge">${escapeHtml(d.blood_group)}</div>
          <div>
            <div class="match-title">
              <span>${escapeHtml(d.name)}</span>
              <span class="tag ${d.exact_match ? "tag-exact" : "tag-compat"}">${escapeHtml(d.match_type)}</span>
              <span class="tag tag-dist">${escapeHtml(d.proximity_label)}</span>
            </div>
            <div class="match-meta">
              Area: <strong>${escapeHtml(d.location_name)}</strong> · Health: ${escapeHtml(d.disease_summary)} · Consent Verified
            </div>
          </div>
        </div>
        <div class="match-actions">
          <a href="${telHref(d.mobile)}" class="btn btn-call" data-direct-call="${escapeHtml(d.mobile)}">
            Direct Call
          </a>
          <button type="button" class="btn btn-outline btn-sm copy-phone-btn" data-phone="${escapeHtml(d.mobile)}">
            ${escapeHtml(d.mobile)}
          </button>
        </div>
      </div>`
      )
      .join("");

    $$(".copy-phone-btn", container).forEach((btn) => {
      btn.addEventListener("click", () => {
        navigator.clipboard?.writeText(btn.dataset.phone).catch(() => {});
        showToast(`Copied donor number: ${btn.dataset.phone}`);
      });
    });
  }

  function renderMatchedBanks(banks, requestedGroup) {
    $("#bankMatchCount").textContent = banks.length;
    const container = $("#matchedBanksList");
    if (!banks.length) {
      container.innerHTML = `<div class="empty-state">No connected blood banks with matching stock found in this radius. Try expanding the search radius or connect a local blood bank.</div>`;
      return;
    }

    container.innerHTML = banks
      .map((b) => {
        const stockBadges = Object.entries(b.compatible_stock || {})
          .map(([grp, qty]) => `<span class="tag ${grp === requestedGroup ? "tag-exact" : "tag-dist"}">${escapeHtml(grp)}: ${qty} units</span>`)
          .join(" ");
        const reserveGroup = b.exact_units > 0 ? requestedGroup : Object.keys(b.compatible_stock)[0];

        return `
        <div class="match-item">
          <div class="match-left">
            <div class="blood-badge">${b.exact_units > 0 ? `${b.exact_units}u` : `${b.total_matching_units}u`}</div>
            <div>
              <div class="match-title">
                <span>${escapeHtml(b.name)}</span>
                <span class="tag tag-dist">${escapeHtml(b.proximity_label)}</span>
                <span class="tag tag-exact">${escapeHtml(b.hours)}</span>
              </div>
              <div class="match-meta">
                ${escapeHtml(b.address ? `${b.address}, ` : "")}${escapeHtml(b.location_name)}
              </div>
              <div style="margin-top:0.4rem;display:flex;flex-wrap:wrap;gap:0.3rem;">${stockBadges}</div>
            </div>
          </div>
          <div class="match-actions">
            <a href="${telHref(b.phone)}" class="btn btn-call">Call Bank</a>
            <button type="button" class="btn btn-soft btn-sm reserve-unit-btn" data-bank-id="${b.id}" data-group="${escapeHtml(reserveGroup)}">
              Reserve 1 ${escapeHtml(reserveGroup)}
            </button>
          </div>
        </div>`;
      })
      .join("");

    $$(".reserve-unit-btn", container).forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api(`/api/blood-banks/${btn.dataset.bankId}/inventory`, {
            method: "PATCH",
            body: JSON.stringify({ reserve_group: btn.dataset.group, units: 1 }),
          });
          showToast(`Reserved 1 unit of ${btn.dataset.group}. Call the blood bank to confirm pickup.`);
          fetchNearbyMatches();
          loadStats();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  }

  function initRequestCard() {
    $$(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        $$(".seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const rType = btn.dataset.requester;
        $("#reqType").value = rType;
        $("#reqHospitalLabel").textContent =
          rType === "Hospital" ? "Hospital Name *" : "Hospital Name (Optional)";
        $("#reqHospitalName").required = rType === "Hospital";
      });
    });

    bindBloodGroupSelector("#reqBgSelector", "#reqBloodGroup", () =>
      fetchNearbyMatches()
    );

    $("#reqRadius").addEventListener("input", (e) => {
      $("#reqRadiusVal").textContent = `${e.target.value} km`;
    });
    $("#reqRadius").addEventListener("change", () => fetchNearbyMatches());
    $("#reqIncludeCompatible").addEventListener("change", () =>
      fetchNearbyMatches()
    );

    let locDebounce = null;
    $("#reqLocation").addEventListener("input", () => {
      $("#reqLat").value = "";
      $("#reqLng").value = "";
      clearTimeout(locDebounce);
      locDebounce = setTimeout(() => fetchNearbyMatches(), 350);
    });

    bindGpsButton("#reqGpsBtn", "#reqLocation", "#reqLat", "#reqLng", () =>
      fetchNearbyMatches()
    );
    $("#refreshMatchesBtn").addEventListener("click", () =>
      fetchNearbyMatches()
    );

    $("#bloodRequestForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const payload = {
          requester_type: $("#reqType").value,
          patient_name: $("#reqPatientName").value.trim(),
          hospital_name: $("#reqHospitalName").value.trim(),
          contact_mobile: $("#reqContact").value.trim(),
          blood_group: $("#reqBloodGroup").value,
          units_needed: Number($("#reqUnits").value || 1),
          urgency: $("#reqUrgency").value,
          location_name: $("#reqLocation").value.trim(),
          latitude: $("#reqLat").value || null,
          longitude: $("#reqLng").value || null,
          notes: $("#reqNotes").value.trim(),
          radius_km: Number($("#reqRadius").value || 35),
          include_compatible: $("#reqIncludeCompatible").checked,
        };
        const res = await api("/api/requests", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        $("#matchStatusKicker").textContent = `Request #${res.request.id} Posted · Auto-Fetched`;
        $("#matchHeading").textContent = `Matches for ${res.request.blood_group} near ${res.request.location_name}`;
        renderMatchedDonors(res.matched_donors || []);
        renderMatchedBanks(res.matched_blood_banks || [], res.request.blood_group);
        loadStats();
        showToast(
          `Blood request submitted! Found ${res.matched_donors.length} donor(s) & ${res.matched_blood_banks.length} blood bank(s) nearby.`
        );
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  // ------------------------------------------------------------------
  // Voluntary Donor Sign-In & Donor Card Management
  // ------------------------------------------------------------------
  function renderDonorSession(donor) {
    state.currentDonor = donor;
    const authBtn = $("#authStatusBtn");
    if (!donor) {
      authBtn.textContent = "Donor Sign In";
      $("#donorAuthContainer").classList.remove("hidden");
      $("#donorProfileContainer").classList.add("hidden");
      return;
    }

    authBtn.textContent = `${donor.name.split(" ")[0]} (${donor.blood_group})`;
    $("#donorAuthContainer").classList.add("hidden");
    $("#donorProfileContainer").classList.remove("hidden");

    // Populate Digital Donor Card
    $("#cardDonorName").textContent = donor.name;
    $("#cardDonorLocation").textContent = donor.location_name;
    $("#cardDonorBg").textContent = donor.blood_group;
    $("#cardDonorMobile").textContent = donor.mobile;
    $("#cardDonorEmail").textContent = donor.email;
    $("#cardDonorConsent").textContent = donor.consent_given ? "Verified" : "Pending";
    $("#cardDonorEligibility").textContent = donor.is_eligible ? "Eligible" : "Deferred";
    $("#cardDonorDisease").textContent = donor.disease_summary || "None / Healthy";

    const availToggle = $("#cardAvailabilityToggle");
    availToggle.checked = Boolean(donor.is_available);
    availToggle.disabled = !donor.is_eligible;
    $("#cardAvailabilityText").textContent = !donor.is_eligible
      ? "Medically Deferred"
      : donor.is_available
      ? "Available to Donate"
      : "Temporarily Unavailable";

    // Populate Update Form
    $("#updName").value = donor.name;
    $("#updMobile").value = donor.mobile;
    $("#updLocation").value = donor.location_name;
    $("#updLat").value = donor.latitude ?? "";
    $("#updLng").value = donor.longitude ?? "";
    $("#updDiseaseNotes").value = donor.disease_notes || "";
    $("#updConsent").checked = Boolean(donor.consent_given);
    setBloodGroupSelectorValue("#updBgSelector", "#updBloodGroup", donor.blood_group);
    setSelectedConditions("#updConditionsGrid", donor.disease_conditions);
  }

  async function loadCurrentSession() {
    try {
      const data = await api("/api/auth/me");
      renderDonorSession(data.donor);
    } catch {
      renderDonorSession(null);
    }
  }

  function initDonorPortal() {
    bindBloodGroupSelector("#regBgSelector", "#regBloodGroup");
    bindBloodGroupSelector("#updBgSelector", "#updBloodGroup");
    bindConditionChips("#regConditionsGrid");
    bindConditionChips("#updConditionsGrid");
    bindGpsButton("#regGpsBtn", "#regLocation", "#regLat", "#regLng");
    bindGpsButton("#updGpsBtn", "#updLocation", "#updLat", "#updLng");

    $("#donorLoginForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({
            email: $("#loginEmail").value.trim(),
            password: $("#loginPassword").value,
          }),
        });
        renderDonorSession(res.donor);
        showToast(`Welcome back, ${res.donor.name}!`);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#donorRegisterForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const payload = {
          name: $("#regName").value.trim(),
          mobile: $("#regMobile").value.trim(),
          email: $("#regEmail").value.trim(),
          password: $("#regPassword").value,
          blood_group: $("#regBloodGroup").value,
          location_name: $("#regLocation").value.trim(),
          latitude: $("#regLat").value || null,
          longitude: $("#regLng").value || null,
          disease_conditions: getSelectedConditions("#regConditionsGrid"),
          disease_notes: $("#regDiseaseNotes").value.trim(),
          consent_given: $("#regConsent").checked,
        };
        const res = await api("/api/auth/register", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        renderDonorSession(res.donor);
        loadStats();
        loadDbStatus();
        fetchNearbyMatches();
        showToast("Donor Card saved to database! You are now signed in.");
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#donorUpdateForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const payload = {
          name: $("#updName").value.trim(),
          mobile: $("#updMobile").value.trim(),
          blood_group: $("#updBloodGroup").value,
          location_name: $("#updLocation").value.trim(),
          latitude: $("#updLat").value || null,
          longitude: $("#updLng").value || null,
          disease_conditions: getSelectedConditions("#updConditionsGrid"),
          disease_notes: $("#updDiseaseNotes").value.trim(),
          consent_given: $("#updConsent").checked,
        };
        const res = await api("/api/donor/profile", {
          method: "PUT",
          body: JSON.stringify(payload),
        });
        renderDonorSession(res.donor);
        loadStats();
        fetchNearbyMatches();
        showToast("Donor Card updated successfully.");
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#cardAvailabilityToggle").addEventListener("change", async (e) => {
      try {
        const res = await api("/api/donor/profile", {
          method: "PUT",
          body: JSON.stringify({ is_available: e.target.checked }),
        });
        renderDonorSession(res.donor);
        loadStats();
        fetchNearbyMatches();
        showToast(
          res.donor.is_available
            ? "You are now visible as Available to Donate."
            : "Your availability is paused."
        );
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#logoutBtn").addEventListener("click", async () => {
      await api("/api/auth/logout", { method: "POST" });
      renderDonorSession(null);
      showToast("Signed out.");
    });
  }

  // ------------------------------------------------------------------
  // Connected Blood Banks & Open Requests Feed
  // ------------------------------------------------------------------
  async function loadRequestsFeed() {
    try {
      const data = await api("/api/requests");
      const list = $("#requestsFeedList");
      const requests = data.requests || [];
      if (!requests.length) {
        list.innerHTML = `<div class="empty-state">No blood requests yet.</div>`;
        return;
      }

      list.innerHTML = requests
        .map(
          (r) => `
        <div class="match-item">
          <div class="match-left">
            <div class="blood-badge">${escapeHtml(r.blood_group)}</div>
            <div>
              <div class="match-title">
                <span>${escapeHtml(r.patient_name)}</span>
                <span class="tag ${r.status === "Open" ? "tag-compat" : "tag-exact"}">${escapeHtml(r.status)}</span>
                <span class="tag tag-dist">${escapeHtml(r.requester_type)} · ${escapeHtml(r.urgency)}</span>
              </div>
              <div class="match-meta">
                ${escapeHtml(r.hospital_name ? `${r.hospital_name} · ` : "")}<strong>${escapeHtml(r.location_name)}</strong> · ${r.units_needed} unit(s)
              </div>
              <div class="match-meta">
                Auto-matched: ${r.matched_donor_count} donor(s), ${r.matched_bank_count} blood bank(s)
              </div>
            </div>
          </div>
          <div class="match-actions">
            ${
              r.contact_mobile
                ? `<a href="${telHref(r.contact_mobile)}" class="btn btn-call">Direct Call</a>`
                : ""
            }
            <button type="button" class="btn btn-soft btn-sm inspect-req-btn" data-bg="${escapeHtml(r.blood_group)}" data-loc="${escapeHtml(r.location_name)}">
              View Matches
            </button>
            <button type="button" class="btn btn-outline btn-sm toggle-req-btn" data-id="${r.id}" data-next="${r.status === "Open" ? "Fulfilled" : "Open"}">
              ${r.status === "Open" ? "Mark Fulfilled" : "Reopen"}
            </button>
          </div>
        </div>`
        )
        .join("");

      $$(".inspect-req-btn", list).forEach((btn) => {
        btn.addEventListener("click", () => {
          setBloodGroupSelectorValue("#reqBgSelector", "#reqBloodGroup", btn.dataset.bg);
          $("#reqLocation").value = btn.dataset.loc;
          $("#reqLat").value = "";
          $("#reqLng").value = "";
          switchTab("request");
          fetchNearbyMatches("Matched from Open Request");
        });
      });

      $$(".toggle-req-btn", list).forEach((btn) => {
        btn.addEventListener("click", async () => {
          await api(`/api/requests/${btn.dataset.id}/status`, {
            method: "PATCH",
            body: JSON.stringify({ status: btn.dataset.next }),
          });
          loadRequestsFeed();
          loadStats();
        });
      });
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function loadAllBloodBanks() {
    try {
      const data = await api("/api/blood-banks");
      const grid = $("#allBanksGrid");
      const banks = data.blood_banks || [];
      grid.innerHTML = banks
        .map((b) => {
          const chips = Object.entries(b.inventory || {})
            .map(
              ([grp, qty]) =>
                `<div class="stock-chip"><span>${escapeHtml(grp)}</span><strong>${qty}</strong></div>`
            )
            .join("");
          return `
          <div class="bank-card">
            <div class="match-title">
              <span>${escapeHtml(b.name)}</span>
              <span class="tag tag-exact">${escapeHtml(b.hours)}</span>
            </div>
            <div class="match-meta">${escapeHtml(b.address ? `${b.address}, ` : "")}${escapeHtml(b.location_name)}</div>
            <div class="bank-stock-grid">${chips}</div>
            <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;">
              <span class="phone-text">${escapeHtml(b.phone)}</span>
              <a href="${telHref(b.phone)}" class="btn btn-call">Call Blood Bank</a>
            </div>
          </div>`;
        })
        .join("");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function initBloodBankPortal() {
    $("#refreshFeedBtn").addEventListener("click", () => {
      loadRequestsFeed();
      loadAllBloodBanks();
    });

    $("#connectBankForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const inventory = {};
        $$("[data-bank-bg]").forEach((inp) => {
          inventory[inp.dataset.bankBg] = Number(inp.value || 0);
        });
        await api("/api/blood-banks", {
          method: "POST",
          body: JSON.stringify({
            name: $("#bankName").value.trim(),
            phone: $("#bankPhone").value.trim(),
            location_name: $("#bankLocation").value.trim(),
            hours: $("#bankHours").value.trim() || "24x7 Open",
            address: $("#bankAddress").value.trim(),
            inventory,
          }),
        });
        $("#connectBankForm").reset();
        $("#bankHours").value = "24x7 Open";
        loadAllBloodBanks();
        loadStats();
        fetchNearbyMatches();
        showToast("Blood bank connected to the network!");
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  // ------------------------------------------------------------------
  // Boot Application
  // ------------------------------------------------------------------
  document.addEventListener("DOMContentLoaded", () => {
    initThemePicker();
    initNavigation();
    initRequestCard();
    initDonorPortal();
    initBloodBankPortal();
    loadStats();
    loadDbStatus();
    loadCurrentSession();
    fetchNearbyMatches();
  });
})();
