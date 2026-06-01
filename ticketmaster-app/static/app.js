(() => {
  const $ = (sel) => document.querySelector(sel);

  // Status badge colors per rubric
  const STATUS_BADGES = {
    onsale: "green",
    offsale: "red",
    canceled: "black",
    cancelled: "black",
    postponed: "orange",
    rescheduled: "orange",
    unavailable: "gray",
  };

  const STATUS_LABELS = {
    onsale: "On Sale",
    offsale: "Off Sale",
    canceled: "Canceled",
    cancelled: "Canceled",
    postponed: "Postponed",
    rescheduled: "Rescheduled",
    unavailable: "Unavailable",
  };

  // IPinfo token for browser-side auto-detect
  const IPINFO_TOKEN = "e1674a1f040a8c";

  let lastPayload = null;
  let currentSort = { col: null, dir: 1 };
  let lastSelectedCategory = "Default";

  window.addEventListener("DOMContentLoaded", () => {
    const resultsEl = $("#results");
    const detailsEl = $("#details");
    const form = $("#searchForm");
    const locationInput = $("#location");
    const autoChk = $("#autodetect");
    const locReq = $("#locReq");

    if (!resultsEl || !form || !locationInput || !autoChk || !locReq || !detailsEl) return;

    // Toggle location field visibility
    function toggleLocationRequired() {
      const on = !!autoChk.checked;
      if (on) {
        locationInput.classList.add("hidden");
        locationInput.removeAttribute("required");
        locReq.classList.add("hidden");
      } else {
        locationInput.classList.remove("hidden");
        locationInput.setAttribute("required", "required");
        locReq.classList.remove("hidden");
      }
    }
    autoChk.addEventListener("change", toggleLocationRequired);
    toggleLocationRequired();

    // Clear button
    $("#btnClear")?.addEventListener("click", () => {
      form.reset();
      toggleLocationRequired();
      resultsEl.innerHTML = "";
      detailsEl.innerHTML = "";
      lastPayload = null;
      currentSort = { col: null, dir: 1 };
    });

    // Search form submission
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!form.reportValidity()) return;

      detailsEl.innerHTML = "";

      const keyword = $("#keyword").value.trim();
      const distance = $("#distance").value.trim() || "10";
      const category = $("#category").value.trim();
      lastSelectedCategory = category;

      try {
        const { lat, lon } = autoChk.checked
          ? await getCoordsAuto()
          : await getCoordsByAddress(locationInput.value.trim());

        const query = new URLSearchParams({ keyword, radius: distance, category, lat, lon }).toString();
        const resp = await fetch(`/api/search?${query}`);
        
        if (!resp.ok) {
          let msg = "Search failed.";
          try {
            const err = await resp.json();
            if (err?.error) msg = err.error;
          } catch {}
          throw new Error(msg);
        }
        
        const data = await resp.json();
        lastPayload = data;
        renderTable(data);
      } catch (err) {
        console.error(err);
        resultsEl.innerHTML = noResultsBanner("Something went sideways.");
      }
    });

    // Location helpers
    async function getCoordsAuto() {
      const url = `https://ipinfo.io/json?token=${encodeURIComponent(IPINFO_TOKEN)}`;
      const res = await fetch(url);
      if (!res.ok) throw new Error("Auto-detect failed.");
      
      const d = await res.json();
      const loc = (d?.loc || "").trim();
      if (!loc || !loc.includes(",")) throw new Error("Auto-detect returned no coordinates.");
      
      const [lat, lon] = loc.split(",").map((s) => s.trim());
      return { lat: String(lat), lon: String(lon) };
    }

    async function getCoordsByAddress(address) {
      if (!address) throw new Error("Please enter a location.");
      
      const res = await fetch(`/api/geocode?address=${encodeURIComponent(address)}`);
      const d = await res.json().catch(() => ({}));
      
      if (!res.ok || !d.lat || !d.lon) throw new Error("Geocoding failed");
      return { lat: String(d.lat), lon: String(d.lon) };
    }

    // No-results banner
    function noResultsBanner(text = "No records found") {
      return `<div class="no-results-banner">${escapeHtml(text)}</div>`;
    }

    // Results table
    function renderTable(payload) {
      if (!payload || !Array.isArray(payload.events) || payload.events.length === 0) {
        resultsEl.innerHTML = noResultsBanner("No records found");
        return;
      }

      const rowsHtml = payload.events
        .map((e) => {
          const nameBtn = `<button class="eventlink" data-evt="${e.id}" title="Show Details">${escapeHtml(
            e.name || ""
          )}</button>`;
          return `
          <tr>
            <td class="col-date valign-middle">
              ${escapeHtml(e.date || "")}
              ${e.time ? `<br><span class="date-bottom">${escapeHtml(e.time)}</span>` : ""}
            </td>
            <td class="col-icon valign-middle">
              ${e.icon ? `<img class="icon" src="${e.icon}" alt="">` : ""}
            </td>
            <td class="col-event valign-middle">${nameBtn}</td>
            <td class="col-genre valign-middle">${escapeHtml(e.genre || "")}</td>
            <td class="col-venue valign-middle">${escapeHtml(e.venue || "")}</td>
          </tr>
        `;
        })
        .join("");

      const html = `
        <table class="table table-white table-centered">
          <thead>
            <tr>
              <th class="col-date">Date</th>
              <th class="col-icon">Icon</th>
              <th class="col-event sortable" data-sort="event">Event</th>
              <th class="col-genre sortable" data-sort="genre">Genre</th>
              <th class="col-venue sortable" data-sort="venue">Venue</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      `;
      resultsEl.innerHTML = html;

      // Event name click handlers
      resultsEl.querySelectorAll("button.eventlink[data-evt]")?.forEach((btn) => {
        btn.addEventListener("click", () => showEventDetails(btn.getAttribute("data-evt")));
      });

      // Sorting handlers
      resultsEl.querySelectorAll("th.sortable").forEach((th) => {
        th.addEventListener("click", () => {
          const col = th.getAttribute("data-sort");
          sortBy(col);
        });
      });
    }

    function sortBy(col) {
      if (!lastPayload?.events) return;
      
      if (currentSort.col === col) {
        currentSort.dir *= -1;
      } else {
        currentSort = { col, dir: 1 };
      }

      const keyMap = { event: "name", genre: "genre", venue: "venue" };
      const key = keyMap[col];
      if (!key) return;

      lastPayload.events.sort((a, b) => {
        const av = (a[key] || "").toLowerCase();
        const bv = (b[key] || "").toLowerCase();
        if (av < bv) return -1 * currentSort.dir;
        if (av > bv) return 1 * currentSort.dir;
        return 0;
      });
      
      renderTable(lastPayload);
    }

    // Event details
    async function showEventDetails(eventId) {
      detailsEl.innerHTML = "";

      const catParam =
        lastSelectedCategory && lastSelectedCategory.toLowerCase() !== "default"
          ? `&cat=${encodeURIComponent(lastSelectedCategory)}`
          : "";

      const res = await fetch(`/api/event?id=${encodeURIComponent(eventId)}${catParam}`);
      
      if (!res.ok) {
        detailsEl.innerHTML = noResultsBanner("Failed to load event details.");
        return;
      }
      
      const d = await res.json();

      // Artists: prefer attraction URL; fallback to TM search
      const artists = (d.artists || [])
        .map((a) => {
          const nm = a?.name || "";
          const url = a?.url || (nm ? `https://www.ticketmaster.com/search?q=${encodeURIComponent(nm)}` : "");
          return url ? `<a href="${url}" target="_blank" rel="noopener">${escapeHtml(nm)}</a>` : escapeHtml(nm);
        })
        .filter(Boolean);

      const rows = [];
      
      if (d.date) rows.push(infoRow("Date", escapeHtml(d.date)));
      if (artists.length) rows.push(infoRow("Artist/Team", artists.join(" | "), true));
      if (d.venue) rows.push(infoRow("Venue", escapeHtml(d.venue)));
      if (d.genres) rows.push(infoRow("Genres", d.genres));
      if (d.priceRange) rows.push(infoRow("Price Ranges", escapeHtml(d.priceRange)));

      // Ticket status with color coding
      const statusCode = (d.status || "").toLowerCase().trim();
      if (statusCode) {
        const badgeColor = STATUS_BADGES[statusCode] || null;
        const labelText = STATUS_LABELS[statusCode] || statusCode.charAt(0).toUpperCase() + statusCode.slice(1);
        const statusBadge = `<span class="badge" style="${
          badgeColor ? `background:${badgeColor};` : ""
        }">${escapeHtml(labelText)}</span>`;
        rows.push(infoRow("Ticket Status", statusBadge, true));
      }

      // Buy Ticket link - show if Ticketmaster provides URL
      if (d.buyUrl) {
        rows.push(
          infoRow("Buy Ticket At", `<a href="${d.buyUrl}" target="_blank" rel="noopener">Ticketmaster</a>`, true)
        );
      }

      const seatmapImg = d.seatmap ? `<img class="seatmap" src="${d.seatmap}" alt="Seat map">` : "";

      const html = `
        <div class="card">
          <h2>${escapeHtml(d.title || "Event")}</h2>
          <div class="cardgrid">
            <div class="meta">
              ${rows.join("") || infoRow("Details", "N/A")}
            </div>
            <div class="visual">
              ${seatmapImg}
            </div>
          </div>
        </div>

        <div id="venueToggle" class="toggle-venue">
          <span>Show Venue Details</span>
          <span class="chevron-down" aria-hidden="true"></span>
        </div>
        <div id="venueSection"></div>
      `;
      
      detailsEl.innerHTML = html;
      detailsEl.scrollIntoView({ behavior: "smooth", block: "start" });

      // Venue toggle handler
      $("#venueToggle")?.addEventListener("click", async () => {
        const venDiv = $("#venueSection");
        $("#venueToggle").classList.add("hidden");
        venDiv.innerHTML = `<p class="loading">Loading venue...</p>`;

        const resV = await fetch(`/api/venue?name=${encodeURIComponent(d.venue || "")}`);
        
        if (!resV.ok) {
          venDiv.innerHTML = noResultsBanner("Venue details unavailable.");
          return;
        }
        
        const v = await resV.json();
        if (!v.found) {
          venDiv.innerHTML = noResultsBanner("Venue details unavailable.");
          return;
        }

        const venueHtml = `
          <div class="venue-card">
            <div class="venue-frame">
              <div class="venue-header">${escapeHtml(v.name || "N/A")}</div>
              ${v.imageUrl ? `<img class="venue-logo" src="${v.imageUrl}" alt="">` : ""}
              <div class="venue-body">
                <div class="venue-left">
                  <div class="address-row">
                    <div class="addr-label">Address:</div>
                    <div class="addr-val">
                      <div>${escapeHtml(v.address || "N/A")}</div>
                      <div>${escapeHtml(v.cityState || "N/A")}</div>
                      <div>${escapeHtml(v.postalCode || "N/A")}</div>
                    </div>
                  </div>
                  <div class="venue-links">
                    ${
                      v.mapsUrl
                        ? `<a href="${v.mapsUrl}" target="_blank" rel="noopener">Open in Google Maps</a>`
                        : "N/A"
                    }
                  </div>
                </div>

                <div class="venue-divider" aria-hidden="true"></div>

                <div class="venue-right">
                  ${
                    v.moreEventsUrl
                      ? `<a href="${v.moreEventsUrl}" target="_blank" rel="noopener">More events at this venue</a>`
                      : "N/A"
                  }
                </div>
              </div>
            </div>
          </div>
        `;
        
        venDiv.innerHTML = venueHtml;
        venDiv.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    }

    // Helper functions
    function infoRow(label, valueHtml, raw = false) {
      return `
        <div class="rowinfo">
          <div class="label">${escapeHtml(label)}</div>
          <div class="value">${raw ? valueHtml : escapeHtml(valueHtml)}</div>
        </div>
      `;
    }

    function escapeHtml(s) {
      return String(s || "").replace(/[&<>"']/g, (m) => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[m]);
    }
  });
})();