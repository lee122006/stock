// StockScore Client-Side Logic (SSR Integration)

// 1. Metric Explanations Dictionary for Modals
const metricDefinitions = {
  "Current Price": {
    desc: "The latest traded market price of one share of the stock on the National Stock Exchange (NSE).",
    formula: "Current traded price"
  },
  "Market Cap": {
    desc: "The total market value of the company's outstanding shares. It represents the size of the company.",
    formula: "Current Share Price × Total Outstanding Shares"
  },
  "P/E Ratio": {
    desc: "Price-to-Earnings Ratio shows how much investors are paying for every ₹1 of company earnings. Lower relative to peers is often cheaper.",
    formula: "Current Share Price / Earnings Per Share (EPS)"
  },
  "P/B Ratio": {
    desc: "Price-to-Book Ratio compares the market price to the net assets (book value) of the company. Useful for asset-heavy firms.",
    formula: "Current Share Price / Book Value Per Share"
  },
  "ROCE": {
    desc: "Return on Capital Employed measures how efficiently a company generates profits from its total capital (equity + loans). Over 15% is good.",
    formula: "Operating Profit (EBIT) / Capital Employed (Total Assets - Current Liabilities)"
  },
  "ROE": {
    desc: "Return on Equity measures the profitability of the company in relation to the shareholders' equity. Over 15-20% is desirable.",
    formula: "Net Income / Shareholders' Equity"
  },
  "Debt to Equity": {
    desc: "Measures the leverage of the company. A ratio less than 1.0 indicates the company has more equity than debt, which is safer.",
    formula: "Total Debt / Shareholders' Equity"
  },
  "EPS": {
    desc: "Earnings Per Share shows how much net profit the company has earned for each share. Higher is better.",
    formula: "Net Profit / Total Outstanding Shares"
  },
  "Dividend Yield": {
    desc: "The percentage return that a company pays out to its shareholders in the form of annual dividends relative to its share price.",
    formula: "(Annual Dividend Per Share / Share Price) × 100"
  },
  "Profit Growth": {
    desc: "The year-on-year growth rate of net profit. Consistent high double-digit growth shows strong momentum.",
    formula: "((Current Net Profit - Previous Net Profit) / Previous Net Profit) × 100"
  },
  "Sales Growth": {
    desc: "The year-on-year growth rate of company revenues. Indicates expanding market demand.",
    formula: "((Current Sales - Previous Sales) / Previous Sales) × 100"
  },
  "Operating Margin": {
    desc: "The percentage of sales revenue remaining after paying direct operating costs like labor and materials.",
    formula: "(Operating Profit / Total Sales Revenue) × 100"
  },
  "Net Margin": {
    desc: "The percentage of revenue that becomes clear net profit after all expenses, taxes, and loan interest are paid.",
    formula: "(Net Profit / Total Sales Revenue) × 100"
  },
  "Book Value": {
    desc: "The net asset value of the company per share. If the company liquidated tomorrow, this is the theoretical value of each share.",
    formula: "(Total Assets - Total Liabilities) / Total Outstanding Shares"
  },
  "52 Week High": {
    desc: "The highest trading price of the stock during the last one year (52 weeks).",
    formula: "Highest trading value recorded in past 365 days"
  },
  "52 Week Low": {
    desc: "The lowest trading price of the stock during the last one year (52 weeks).",
    formula: "Lowest trading value recorded in past 365 days"
  },
  "Distance from 52 Week High": {
    desc: "How far the current price is below its highest point of the last 1 year. Small values indicate a strong upward breakout trend.",
    formula: "((52W High - Current Price) / 52W High) × 100"
  },
  "Average Volume": {
    desc: "The average number of shares traded daily. Higher volume means high liquidity (easy to buy and sell without price shocks).",
    formula: "Total volume traded over period / Number of trading days"
  },
  "Sector": {
    desc: "The general category of the economy in which the company operates (e.g. Technology, Utilities).",
    formula: "Industry Sector classification"
  },
  "Industry": {
    desc: "The specific business line or marketplace category that the company operates in.",
    formula: "Industrial sub-category classification"
  },
  "Promoter Holding": {
    desc: "The percentage of company equity held by the creators/promoters of the firm. High holding (>50%) shows high founder alignment.",
    formula: "(Shares held by Promoters / Total Outstanding Shares) × 100"
  },
  "Institutional Holding": {
    desc: "The percentage of company shares held by professional fund managers, mutual funds, insurance firms, and foreign investors.",
    formula: "(Shares held by Institutions / Total Outstanding Shares) × 100"
  }
};

// 2. Client Stock Data Provider (Autocomplete Matching)
class ClientStockProvider {
  constructor() {
    this.nse500List = [];
    this.isLoaded = false;
  }

  async loadNSE500() {
    if (this.isLoaded) return;
    try {
      const response = await fetch('/nse500.json');
      this.nse500List = await response.json();
      this.isLoaded = true;
    } catch (e) {
      console.error("Failed to load autocomplete constituents database:", e);
    }
  }

  getNSE500List() {
    return this.nse500List;
  }

  findStockBySymbol(symbol) {
    const cleanSym = symbol.trim().toUpperCase();
    return this.nse500List.find(s => s.symbol === cleanSym);
  }
}

const clientProvider = new ClientStockProvider();

// 3. DOM Elements Setup
const dom = {
  themeToggle: document.getElementById("theme-toggle"),
  themeMoon: document.getElementById("theme-icon-moon"),
  themeSun: document.getElementById("theme-icon-sun"),
  
  // Search
  homeSearch: document.getElementById("home-search-input"),
  homeSuggestions: document.getElementById("autocomplete-results"),
  headerSearch: document.getElementById("header-search-input"),
  headerSuggestions: document.getElementById("header-autocomplete-results"),
  
  // Modal Elements
  modalOverlay: document.getElementById("metric-explanation-modal"),
  modalClose: document.getElementById("modal-close"),
  modalMetricName: document.getElementById("modal-metric-name"),
  modalMetricDesc: document.getElementById("modal-metric-desc"),
  modalFormulaContainer: document.getElementById("modal-metric-formula-container"),
  modalFormula: document.getElementById("modal-metric-formula")
};

// 4. Modal Triggers
function showMetricModal(metricName) {
  const def = metricDefinitions[metricName];
  if (!def) return;

  dom.modalMetricName.textContent = metricName;
  dom.modalMetricDesc.textContent = def.desc;
  
  if (def.formula && def.formula !== "None" && def.formula !== "Industry Sector classification" && def.formula !== "Industrial sub-category classification") {
    dom.modalFormula.textContent = def.formula;
    dom.modalFormulaContainer.style.display = "block";
  } else {
    dom.modalFormulaContainer.style.display = "none";
  }

  dom.modalOverlay.classList.add("show");
}

function hideMetricModal() {
  if (dom.modalOverlay) {
    dom.modalOverlay.classList.remove("show");
  }
}

// 5. Autocomplete suggestions generator
function handleAutocomplete(inputVal, suggestionsPanel) {
  const query = inputVal.trim().toUpperCase();
  suggestionsPanel.innerHTML = "";

  if (!query) {
    suggestionsPanel.classList.remove("show");
    return;
  }

  const list = clientProvider.getNSE500List();
  const matches = list.filter(s => 
    s.symbol.includes(query) || 
    s.name.toUpperCase().includes(query)
  ).slice(0, 8);

  if (matches.length > 0) {
    suggestionsPanel.innerHTML = `<div class="autocomplete-section-title">NIFTY 500 CONSTITUENTS</div>`;
    matches.forEach(stock => {
      const item = document.createElement("div");
      item.className = "autocomplete-suggestion";
      item.innerHTML = `
        <div class="suggestion-info">
          <div class="suggestion-symbol">${stock.symbol} <span class="suggestion-badge">${stock.sector}</span></div>
          <div class="suggestion-name">${stock.name}</div>
        </div>
        <div class="suggestion-score-indicator">
          <span style="font-size: 12px; color: var(--accent-primary)">View Analysis</span>
        </div>
      `;
      // Clicking a suggestion triggers a server route navigation
      item.addEventListener("click", () => {
        window.location.href = `/stocks/${stock.symbol}`;
      });
      suggestionsPanel.appendChild(item);
    });
  }

  // Allow custom symbol typing fallback
  if (query.length >= 2) {
    const customSym = query.replace(/[^A-Z0-9]/g, "");
    const isMatched = matches.some(s => s.symbol === customSym);
    
    if (!isMatched) {
      const item = document.createElement("div");
      item.className = "autocomplete-suggestion";
      item.style.borderTop = "1px dashed var(--border)";
      item.innerHTML = `
        <div class="suggestion-info">
          <div class="suggestion-symbol" style="color: var(--accent-primary)">Analyze Custom Ticker: ${customSym}</div>
          <div class="suggestion-name">Fetch latest live statistics and compute score</div>
        </div>
        <div class="suggestion-score-indicator">
          <span style="font-size: 11px; font-weight: 600; padding: 2px 6px; border-radius: 4px; background: var(--warning-bg); color: var(--warning);">Custom</span>
        </div>
      `;
      item.addEventListener("click", () => {
        window.location.href = `/stocks/${customSym}`;
      });
      suggestionsPanel.appendChild(item);
    }
  }

  if (suggestionsPanel.children.length === 0) {
    suggestionsPanel.innerHTML = `<div class="no-results-msg">No results matching "${query}"</div>`;
  }

  suggestionsPanel.classList.add("show");
}

// 6. Theme managers
function initTheme() {
  const theme = localStorage.getItem("stockscore-theme") || "light";
  document.documentElement.setAttribute("data-theme", theme);
  updateThemeIcons(theme);
}

function updateThemeIcons(theme) {
  if (!dom.themeMoon || !dom.themeSun) return;
  if (theme === "dark") {
    dom.themeMoon.style.display = "none";
    dom.themeSun.style.display = "block";
  } else {
    dom.themeMoon.style.display = "block";
    dom.themeSun.style.display = "none";
  }
}

// 7. Event listeners binding
function setupEventListeners() {
  // Theme switcher
  if (dom.themeToggle) {
    dom.themeToggle.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme");
      const next = current === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("stockscore-theme", next);
      updateThemeIcons(next);
    });
  }

  // Home search keyboard binding
  if (dom.homeSearch) {
    dom.homeSearch.addEventListener("input", (e) => handleAutocomplete(e.target.value, dom.homeSuggestions));
    dom.homeSearch.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && dom.homeSearch.value.trim()) {
        const query = dom.homeSearch.value.trim().toUpperCase();
        const suggestions = dom.homeSuggestions.querySelectorAll(".autocomplete-suggestion");
        if (suggestions.length > 0) {
          suggestions[0].click();
        } else {
          window.location.href = `/stocks/${query}`;
        }
      }
    });
  }

  // Header search keyboard binding
  if (dom.headerSearch) {
    dom.headerSearch.addEventListener("input", (e) => handleAutocomplete(e.target.value, dom.headerSuggestions));
    dom.headerSearch.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && dom.headerSearch.value.trim()) {
        const query = dom.headerSearch.value.trim().toUpperCase();
        const suggestions = dom.headerSuggestions.querySelectorAll(".autocomplete-suggestion");
        if (suggestions.length > 0) {
          suggestions[0].click();
        } else {
          window.location.href = `/stocks/${query}`;
        }
      }
    });
  }

  // Click outside suggestions dropdown to close
  document.addEventListener("click", (e) => {
    if (dom.homeSearch && !dom.homeSearch.contains(e.target) && !dom.homeSuggestions.contains(e.target)) {
      dom.homeSuggestions.classList.remove("show");
    }
    if (dom.headerSearch && !dom.headerSearch.contains(e.target) && !dom.headerSuggestions.contains(e.target)) {
      dom.headerSuggestions.classList.remove("show");
    }
  });

  // Modal bindings for info buttons (loaded dynamically from HTML markup)
  document.querySelectorAll(".info-icon-btn").forEach(btn => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const metricName = btn.getAttribute("data-metric");
      showMetricModal(metricName);
    });
  });

  // Modal dismiss buttons
  if (dom.modalClose) {
    dom.modalClose.addEventListener("click", hideMetricModal);
  }
  if (dom.modalOverlay) {
    dom.modalOverlay.addEventListener("click", (e) => {
      if (e.target === dom.modalOverlay) hideMetricModal();
    });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") hideMetricModal();
  });
}

// 8. Load & Initialize
document.addEventListener("DOMContentLoaded", async () => {
  initTheme();
  setupEventListeners();
  await clientProvider.loadNSE500();
});
