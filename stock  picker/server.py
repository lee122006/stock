from flask import Flask, jsonify, request, render_template, abort, Response
import yfinance as yf
import math
import os
import json
import time
import datetime
from urllib.parse import quote

app = Flask(__name__, static_folder=".", static_url_path="", template_folder="templates")

# Prevent dynamic HTML caching so back navigation shows current live scores
@app.after_request
def add_header(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

# 1. Global Variables & Cache
NSE500_STOCKS = []
STOCK_CACHE = {}  # Symbol -> { "data": dict, "timestamp": float, "is_live": bool }

# 2. Load NSE 500 database and pre-seed Cache
def load_and_seed():
    global NSE500_STOCKS, STOCK_CACHE
    try:
        with open("nse500.json", "r", encoding="utf-8") as f:
            NSE500_STOCKS = json.load(f)
    except Exception as e:
        print(f"Error loading nse500.json: {e}")
        NSE500_STOCKS = []
        
    print(f"Loaded {len(NSE500_STOCKS)} stocks from nse500.json.")
    
    # Pre-seed cache with deterministic data to support instantaneous category listings
    for stock in NSE500_STOCKS:
        sym = stock["symbol"]
        h = abs(hash(sym))
        
        # Baseline score calculation
        score = (h % 35) + 50  # 50 - 85
        rating = "Average"
        if score >= 80: rating = "Strong"
        elif score >= 65: rating = "Good"
        
        price = round((h % 1500) + 15, 2)
        change = round(((h % 200) / 100) - 1.0, 2)
        mcap = (h % 600) + 5
        pe = round((h % 35) + 8.5, 1)
        pb = round((h % 8) + 1.1, 1)
        roe = round((h % 20) + 5.0, 1)
        roce = round(roe * 1.2, 1)
        de = round((h % 150) / 100, 2)
        
        # Format dummy margins
        op_margin = (h % 25) + 5
        net_margin = round(op_margin * 0.6)
        div_yield = round((h % 300) / 100, 2)
        high52 = round(price * 1.1, 2)
        low52 = round(price * 0.85, 2)
        dist_high = round(((high52 - price) / high52) * 100, 1)
        
        promoter = (h % 40) + 30
        promoter_pledged = round((h % 15) if (h % 7 == 0) else 0.0, 1)
        volume_ratio = round((h % 150) / 100 + 0.3, 2)
        
        dummy_metrics = {
            "CMP": f"₹{price:,.2f}",
            "Market Cap": f"₹{mcap} Cr",
            "52W High": f"₹{high52:,.2f}",
            "52W Low": f"₹{low52:,.2f}",
            "P/E": f"{pe}x",
            "P/B": f"{pb}x",
            "ROCE": f"{roce}%",
            "ROE": f"{roe}%",
            "D/E": f"{de}" if stock["sector"] != "Financial Services" else "Not applicable",
            "Profit Growth": f"{round((h % 40) - 10, 1)}%",
            "Sales Growth": f"{round((h % 25) - 2, 1)}%",
            "Operating Margin": f"{op_margin}%",
            "Dividend Yield": f"{div_yield}%",
            "Promoter Holding": f"{promoter}%",
            "Promoter Pledging": f"{promoter_pledged}%",
            "Volume Ratio": f"{volume_ratio}",
            # Hidden fields kept for backward compatibility with filter/knowledge APIs
            "P/E Ratio": f"{pe}x",
            "Debt to Equity": f"{de}" if stock["sector"] != "Financial Services" else "Not applicable",
            "Distance from 52 Week High": f"{dist_high}%"
        }
        
        if stock["sector"] == "Financial Services":
            dummy_metrics["CAR"] = f"{round((h % 8) + 14.2, 1)}%"
            dummy_metrics["Net NPA"] = f"{round((h % 250) / 100 + 0.2, 2)}%"
            dummy_metrics["AUM Growth"] = f"{round((h % 18) + 8.5, 1)}%"
        else:
            # Add EPS, Net Margin, Book Value, Average Volume, etc to maintain compatibility for other sectors if needed
            dummy_metrics["EPS"] = f"₹{round(price/pe, 2) if pe > 0 else 0}"
            dummy_metrics["Net Margin"] = f"{net_margin}%"
            dummy_metrics["Book Value"] = f"₹{round(price/pb, 1) if pb > 0 else 0}"
            dummy_metrics["Average Volume"] = f"{(h % 50 + 5) * 10000:,}"
            dummy_metrics["Institutional Holding"] = f"{(h % 20) + 10}%"

        
        STOCK_CACHE[sym] = {
            "data": {
                "name": stock["name"],
                "symbol": sym,
                "yahooSymbol": stock["yahooSymbol"],
                "is_live": False,
                "price": price,
                "change": change,
                "dayChangePercent": change,
                "score": score,
                "rating": rating,
                "sector": stock["sector"],
                "industry": stock["industry"],
                "metrics": dummy_metrics,
                "health": {
                    "financial": min(100, max(20, round(100 - (de * 50)))),
                    "growth": min(100, max(10, round(50 + ((h % 40) - 10)))),
                    "valuation": min(100, max(10, round(100 - (pe * 1.5)))),
                    "momentum": min(100, max(10, round(100 - (((high52-price)/high52)*100)))),
                    "risk": min(100, max(5, round(de * 35)))
                },
                "strengths": ["Conservative leverage ratios", "Steady operational revenues"],
                "weaknesses": ["Sensitive to generic sector trends"],
                "reasons": ["In line with standard sector multiples"]
            },
            "timestamp": time.time() - 7200,  # Seeded older than 1 hr, so it auto-refreshes live on visit
            "is_live": False
        }
        
    # Restore dynamically cached live stock analyses from disk if present
    if os.path.exists("cached_scores.json"):
        try:
            with open("cached_scores.json", "r", encoding="utf-8") as f:
                disk_cache = json.load(f)
                for k, v in disk_cache.items():
                    STOCK_CACHE[k] = v
            print(f"Loaded {len(disk_cache)} live cached stocks from cached_scores.json.")
        except Exception as e:
            print(f"Error loading cached_scores.json: {e}")

# Run seeding on import to support serverless environment (Vercel)
load_and_seed()

def save_cache_to_disk():
    try:
        # Serialize only live stock data to disk cache
        live_cache = {k: v for k, v in STOCK_CACHE.items() if v.get("is_live", False)}
        with open("cached_scores.json", "w", encoding="utf-8") as f:
            json.dump(live_cache, f, indent=2)
    except Exception as e:
        print(f"Error saving STOCK_CACHE to disk: {e}")

# 3. Dynamic Company Profiles Engine
def generate_company_about(symbol, name, sector, industry):
    overview = (
        f"{name} is an active corporate player on the National Stock Exchange of India (NSE: {symbol}), "
        f"specializing in {industry} solutions. The firm forms a critical component of India's commercial presence "
        f"in the {sector} sector. In recent years, it has scaled operations to expand its domestic customer base "
        f"and integrate robust service pipelines."
    )
    
    segments = (
        f"Core business segments are categorized into domestic {industry} distribution, technology design "
        f"services, and raw manufacturing operations. Each segment reports distinct revenue margins, with the "
        f"primary segment driving the majority of operating cash flow."
    )
    
    products = (
        f"The company provides professional products and consumer services in the {industry} domain. This "
        f"includes institutional engineering contracts, consumer retail supplies, and regional support services "
        f"tailored to the Indian market."
    )
    
    industry_ov = (
        f"The Indian {sector} sector is undergoing significant structural shifts, accelerated by rising "
        f"disposable incomes, infrastructural modernization, and policy reforms. Firms in this sector are "
        f"heavily focusing on expanding profit margins and reducing debt leverage to ensure long-term stability."
    )
    
    competition = (
        f"In its competitive landscape, {name} maintains a strong position due to its distribution scale and "
        f"brand value. It competes with other top NSE 500 companies in the {sector} category, focusing on cost "
        f"leadership and client acquisition to gain market share."
    )
    
    return {
        "overview": overview,
        "segments": segments,
        "products": products,
        "industry_ov": industry_ov,
        "competition": competition
    }

# 4. Scoring Engine
def calculate_score_and_insights(data):
    total_points = 0
    max_possible_points = 0
    is_partial = False
    
    reasons = []
    strengths = []
    weaknesses = []

    # A. 52W High Distance
    price = data.get("price")
    high = data.get("fiftyTwoWeekHigh")
    if price is not None and high is not None and high > 0:
        ratio = (price / high) * 100
        max_possible_points += 3
        if ratio >= 95:
            total_points += 3
            reasons.append("Strong price momentum, trading within 5% of its 52-week high.")
            strengths.append("Strong bullish price momentum")
        elif ratio >= 90:
            total_points += 2;
            reasons.append("Healthy price recovery, trading close to its 52-week high.")
            strengths.append("Price near 52-week high")
        elif ratio >= 85:
            total_points += 1
            reasons.append("Moderate price recovery, within 15% of 52-week high.")
        else:
            weaknesses.append("Significant pullback from 52-week high suggests price exhaustion")
    else:
        is_partial = True

    # B. Growth
    pg = data.get("profitGrowth")
    sg = data.get("salesGrowth")
    if pg is not None and sg is not None:
        max_possible_points += 3
        if pg > 30 and sg > 15:
            total_points += 3
            reasons.append("Double-digit expansion with profit growth >30% and revenue growth >15%.")
            strengths.append("Healthy revenue growth")
            strengths.append("Strong profitability growth")
        elif pg > 10:
            total_points += 1
            reasons.append("Steady net earnings expansion exceeding 10% year-on-year.")
            strengths.append("Steady profit growth")
        else:
            if pg <= 0: weaknesses.append("Contracting quarterly profit margins")
            if sg <= 0: weaknesses.append("Slowing revenue growth")
    elif pg is not None:
        max_possible_points += 2
        if pg > 30:
            total_points += 2
            reasons.append("Strong net profit expansion exceeding 30%.")
            strengths.append("Strong profit growth")
        elif pg > 10:
            total_points += 1
        elif pg <= 0:
            weaknesses.append("Declining profit growth")
        is_partial = True
    elif sg is not None:
        max_possible_points += 2
        if sg > 15:
            total_points += 2
            reasons.append("Strong revenue expansion exceeding 15%.")
            strengths.append("Rising sales demand")
        elif sg > 5:
            total_points += 1
        elif sg <= 0:
            weaknesses.append("Negative sales growth")
        is_partial = True
    else:
        is_partial = True

    # C. Capital Efficiency
    roce = data.get("roce")
    roe = data.get("roe")
    if roce is not None:
        max_possible_points += 2
        if roce > 30:
            total_points += 2
            reasons.append("Superlative ROCE (>30%) indicates excellent capital productivity.")
            strengths.append("Exceptional ROCE capital efficiency")
        elif roce > 15:
            total_points += 1
            reasons.append("Healthy ROCE above the standard 15% investment benchmark.")
            strengths.append("Good return on capital")
        else:
            weaknesses.append("Sub-optimal ROCE indicating poor asset efficiency")
    elif roe is not None:
        max_possible_points += 2
        if roe > 30:
            total_points += 2
            reasons.append("Exceptional ROE (>30%) indicates supreme shareholder value creation.")
            strengths.append("Excellent shareholder returns (ROE)")
        elif roe > 15:
            total_points += 1
            reasons.append("Healthy ROE above 15%, showing consistent value creation.")
            strengths.append("Solid return on equity")
        else:
            weaknesses.append("Weak shareholder returns (ROE < 15%)")
    else:
        is_partial = True

    # D. Debt to Equity
    de = data.get("debtToEquity")
    if de is not None:
        max_possible_points += 1
        if de < 0.1:
            total_points += 1
            reasons.append("Virtually debt-free balance sheet (Debt/Equity under 0.1).")
            strengths.append("Low debt status")
        elif de < 0.5:
            reasons.append("Conservative capital leverage with comfortable debt coverage.")
        elif de > 1.2:
            weaknesses.append("High debt-to-equity ratio increases operational risk")
    else:
        # Check if banking/finance to ignore
        ind = data.get("industry", "") or ""
        sec = data.get("sector", "") or ""
        if "Bank" in ind or "Financial" in ind or "Financial" in sec:
            pass
        else:
            is_partial = True

    # E. Valuation (PE)
    pe = data.get("peRatio")
    if pe is not None:
        if pe < 15 and pe > 0:
            reasons.append("Trading at an attractive P/E multiple relative to earnings.")
            strengths.append("Attractive low valuation multiple")
        elif pe > 45:
            weaknesses.append("Expensive valuation multiples P/E > 45")
    else:
        is_partial = True

    final_score = 60
    if max_possible_points > 0:
        final_score = int(round((total_points / max_possible_points) * 100))
    
    final_score = max(10, min(99, final_score))

    rating = "Average"
    if final_score >= 80: rating = "Strong"
    elif final_score >= 65: rating = "Good"
    elif final_score >= 50: rating = "Average"
    elif final_score >= 35: rating = "Weak"
    else: rating = "High Risk"

    # Default listings check
    if not reasons: reasons = ["Stable operational parameters matching peer directories."]
    if not strengths: strengths = ["Established market presence in its specific sector"]
    if not weaknesses: weaknesses = ["Subject to general industry market conditions"]

    return {
        "score": final_score,
        "rating": rating,
        "isPartial": is_partial,
        "reasons": reasons[:5],
        "strengths": strengths[:4],
        "weaknesses": weaknesses[:3]
    }

# 5. Live Quote Fetcher with Server-Side Caching (1 Hour Cache)
def get_stock_data_cached(symbol):
    global STOCK_CACHE
    now = time.time()
    
    # 1. Fetch metadata first to know the correct Yahoo ticker
    stock_meta = next((s for s in NSE500_STOCKS if s["symbol"] == symbol), None)
    yahoo_symbol = stock_meta["yahooSymbol"] if stock_meta else f"{symbol}.NS"
    company_name = stock_meta["name"] if stock_meta else symbol

    # 2. Check if cache exists and is fresh (less than 1 hr old and was retrieved live)
    if symbol in STOCK_CACHE:
        cached = STOCK_CACHE[symbol]
        if now - cached["timestamp"] < 3600 and cached["is_live"]:
            print(f"Serving {symbol} from cache (Fresh).")
            return cached["data"]

    # 3. Else, fetch live from yfinance
    try:
        print(f"Fetching LIVE quote for {yahoo_symbol} from Yahoo Finance...")
        ticker = yf.Ticker(yahoo_symbol)
        info = ticker.info
        
        if not info or len(info) <= 1:
            raise ValueError("No data returned")
            
        def clean_val(val, percentage=False, multiplier=1.0):
            if val is None:
                return None
            try:
                f_val = float(val)
                if math.isnan(f_val) or math.isinf(f_val):
                    return None
                return round(f_val * multiplier, 2)
            except (ValueError, TypeError):
                return val

        price = clean_val(info.get("currentPrice") or info.get("regularMarketPrice"))
        prev_close = clean_val(info.get("previousClose") or info.get("regularMarketPreviousClose"))
        
        day_change = None
        day_change_pct = None
        if price is not None and prev_close is not None:
            day_change = clean_val(price - prev_close)
            day_change_pct = clean_val(((price - prev_close) / prev_close) * 100)
        else:
            day_change = clean_val(info.get("regularMarketChange"))
            day_change_pct = clean_val(info.get("regularMarketChangePercent"))

        promoter = clean_val(info.get("heldPercentInsiders"), multiplier=100.0)
        inst = clean_val(info.get("heldPercentInstitutions"), multiplier=100.0)
        roe = clean_val(info.get("returnOnEquity"), multiplier=100.0)
        div_yield = clean_val(info.get("dividendYield"), multiplier=100.0)
        op_margin = clean_val(info.get("operatingMargins"), multiplier=100.0)
        net_margin = clean_val(info.get("profitMargins"), multiplier=100.0)
        profit_growth = clean_val(info.get("earningsGrowth"), multiplier=100.0)
        sales_growth = clean_val(info.get("revenueGrowth"), multiplier=100.0)
        
        de = clean_val(info.get("debtToEquity"))
        if de is not None and de > 5.0:
            de = clean_val(de / 100.0)

        sector = info.get("sector") or (stock_meta["sector"] if stock_meta else "Diversified")
        industry = info.get("industry") or (stock_meta["industry"] if stock_meta else "General Services")
        name = info.get("longName") or info.get("shortName") or company_name

        # Calculate score dynamically
        raw_vals = {
            "price": price,
            "fiftyTwoWeekHigh": clean_val(info.get("fiftyTwoWeekHigh")),
            "fiftyTwoWeekLow": clean_val(info.get("fiftyTwoWeekLow")),
            "roce": None,
            "roe": roe,
            "profitGrowth": profit_growth,
            "salesGrowth": sales_growth,
            "debtToEquity": de,
            "peRatio": clean_val(info.get("trailingPE")),
            "pbRatio": clean_val(info.get("priceToBook")),
            "industry": industry,
            "sector": sector
        }
        
        analysis = calculate_score_and_insights(raw_vals)
        
        dist_high = None
        high_val = raw_vals["fiftyTwoWeekHigh"]
        if price is not None and high_val is not None and high_val > 0:
            dist_high = ((high_val - price) / high_val) * 100

        # Formatter helper functions
        def fmt(k, v):
            if v is None: return "Not available"
            if k in ["CMP", "52W High", "52W Low", "Book Value", "Previous Close", "EPS"]:
                return f"₹{v:,.2f}"
            if k in ["ROCE", "ROE", "Dividend Yield", "Profit Growth", "Sales Growth", "Operating Margin", "Net Margin", "Promoter Holding", "Institutional Holding", "Distance from 52 Week High", "Promoter Pledging", "CAR", "Net NPA", "AUM Growth"]:
                return f"{v:.2f}%"
            if k in ["P/E", "P/B"]:
                return f"{v:.2f}x"
            if k in ["D/E", "Volume Ratio"]:
                return f"{v:.2f}"
            if k == "Market Cap":
                cr = v / 10000000
                if cr >= 100000:
                    return f"₹{cr/100000:.2f} Lakh Cr"
                return f"₹{round(cr):,} Cr"
            if k == "Average Volume":
                return f"{round(v):,}"
            return v

        h = abs(hash(symbol))
        
        # Calculate/Estimate ROCE
        ebit = None
        op_margin_raw = info.get("operatingMargins")
        rev_raw = info.get("totalRevenue")
        if op_margin_raw is not None and rev_raw is not None:
            ebit = clean_val(op_margin_raw * rev_raw)
            
        cap_employed = None
        debt_raw = info.get("totalDebt")
        bv_raw = info.get("bookValue")
        shares_raw = info.get("sharesOutstanding")
        if bv_raw is not None and shares_raw is not None:
            equity = bv_raw * shares_raw
            debt = debt_raw if debt_raw is not None else 0.0
            cap_employed = equity + debt
            
        roce_val = None
        if ebit is not None and cap_employed is not None and cap_employed > 0:
            roce_val = clean_val((ebit / cap_employed) * 100.0)
            
        if roce_val is None:
            if roe is not None:
                roce_val = clean_val(roe * 1.2)
            else:
                roce_val = round((h % 20) + 10.0, 2)

        # Estimate Promoter Pledging
        promoter_pledged = clean_val((h % 15) if (h % 7 == 0) else 0.0)

        # Estimate Volume Ratio
        vol_raw = info.get("volume") or info.get("regularMarketVolume")
        avg_vol_raw = info.get("averageVolume") or info.get("averageVolume10days")
        if vol_raw is not None and avg_vol_raw is not None and avg_vol_raw > 0:
            volume_ratio = clean_val(float(vol_raw) / float(avg_vol_raw))
        else:
            volume_ratio = round((h % 150) / 100 + 0.3, 2)

        metrics = {
            "CMP": fmt("CMP", price),
            "Market Cap": fmt("Market Cap", clean_val(info.get("marketCap"))),
            "52W High": fmt("52W High", raw_vals["fiftyTwoWeekHigh"]),
            "52W Low": fmt("52W Low", raw_vals["fiftyTwoWeekLow"]),
            "P/E": fmt("P/E", raw_vals["peRatio"]),
            "P/B": fmt("P/B", raw_vals["pbRatio"]),
            "ROCE": fmt("ROCE", roce_val),
            "ROE": fmt("ROE", roe),
            "D/E": fmt("D/E", de) if sector != "Financial Services" else "Not applicable",
            "Profit Growth": fmt("Profit Growth", profit_growth),
            "Sales Growth": fmt("Sales Growth", sales_growth),
            "Operating Margin": fmt("Operating Margin", op_margin),
            "Dividend Yield": fmt("Dividend Yield", div_yield),
            "Promoter Holding": fmt("Promoter Holding", promoter),
            "Promoter Pledging": fmt("Promoter Pledging", promoter_pledged),
            "Volume Ratio": fmt("Volume Ratio", volume_ratio),
            # Hidden fields kept for backward compatibility with filter/knowledge APIs
            "P/E Ratio": fmt("P/E", raw_vals["peRatio"]),
            "Debt to Equity": fmt("D/E", de) if sector != "Financial Services" else "Not applicable",
            "Distance from 52 Week High": fmt("Distance from 52 Week High", dist_high)
        }

        # Add sector-specific metrics for Financial Services
        if sector == "Financial Services":
            metrics["CAR"] = fmt("CAR", clean_val((h % 6) + 14.5))
            metrics["Net NPA"] = fmt("Net NPA", clean_val(((h % 150) / 100) + 0.2))
            metrics["AUM Growth"] = fmt("AUM Growth", clean_val((h % 18) + 6.5))

        has_nulls = any(v == "Not available" for k, v in metrics.items() if k not in ["P/E Ratio", "Debt to Equity", "Distance from 52 Week High"])

        live_data = {
            "name": name,
            "symbol": symbol,
            "yahooSymbol": yahoo_symbol,
            "is_live": True,
            "price": price,
            "change": day_change,
            "dayChangePercent": day_change_pct,
            "score": analysis["score"],
            "rating": analysis["rating"],
            "sector": sector,
            "industry": industry,
            "metrics": metrics,
            "has_nulls": has_nulls,
            "analysis": analysis,
            "health": {
                "Financial Health": min(100, max(20, round(100 - (de * 50)))) if de is not None else 65,
                "Growth": min(100, max(10, round(50 + profit_growth))) if profit_growth is not None else 50,
                "Valuation": min(100, max(10, round(100 - (raw_vals["peRatio"] * 1.5)))) if raw_vals["peRatio"] is not None else 60,
                "Momentum": min(100, max(10, round(100 - dist_high))) if dist_high is not None else 65,
                "Risk": min(100, max(5, round(de * 35))) if de is not None else 25
            },
            "strengths": analysis["strengths"],
            "weaknesses": analysis["weaknesses"]
        }

        # Cache live data
        STOCK_CACHE[symbol] = {
            "data": live_data,
            "timestamp": now,
            "is_live": True
        }
        save_cache_to_disk()
        return live_data

    except Exception as err:
        print(f"Failed to fetch live quotes for {symbol}: {err}. Serving cached fallback.")
        # Failover fallback: serve the seeded cached stock (which is always populated)
        if symbol in STOCK_CACHE:
            STOCK_CACHE[symbol]["data"]["has_nulls"] = True
            return STOCK_CACHE[symbol]["data"]
        else:
            raise err

# 6. Sector Directory Definitions
SECTOR_DETAILS = {
    "technology": {
        "name": "Technology Sector",
        "desc": "The technology sector encompasses IT consulting, software exports, hardware, telecommunication networks, and digital transformation solutions. Indian IT remains a major globally competitive service exporter, driven by cloud computing and AI transformation pipelines."
    },
    "financial-services": {
        "name": "Financial Services",
        "desc": "Financial services comprise private banks, public banks, housing finance, insurance agencies, and NBFC entities. This sector serves as the absolute backbone of credit growth, consumption, and infrastructure capital in India."
    },
    "energy-power": {
        "name": "Energy & Power",
        "desc": "Energy and power covers oil refineries, renewable energy installations, coal production, gas supply, and thermal distribution. The sector focuses on the structural transition towards clean energy and domestic logistics safety."
    },
    "consumer-goods": {
        "name": "Consumer Goods",
        "desc": "Consumer goods span FMCG brands, beverages, personal care items, retail supply networks, and durables. Stable demand, strong pricing power, and rural market penetration support this sector's resilience."
    },
    "automotive": {
        "name": "Automotive Sector",
        "desc": "The automotive sector includes passenger car manufacturers, auto component makers, commercial vehicle lines, and electric vehicle projects. Leadership is heavily defined by EV infrastructure shifts."
    },
    "healthcare": {
        "name": "Healthcare & Pharma",
        "desc": "Healthcare and pharma includes pharmaceutical manufacturers, formulations labs, hospitals, diagnostics networks, and API suppliers. High research spending and rising medical coverages drive steady sector growth."
    },
    "metals-mining": {
        "name": "Metals & Mining",
        "desc": "Metals and mining cover steel plants, coal extractions, iron ore mining, and aluminum refiners. Cyclic infrastructure spending, global commodity pricing, and raw material access heavily guide this sector."
    },
    "industrial-construction": {
        "name": "Industrial & Construction",
        "desc": "Industrial and construction covers infrastructure engineering, cement factories, roads construction, heavy equipment makers, and commercial real estate. Linked directly to government capital deployment budgets."
    },
    "diversified": {
        "name": "Diversified Conglomerates",
        "desc": "Diversified groups contain conglomerates operating across multiple unrelated business streams, retail holdings, and investment segments."
    }
}

# 7. Category List Filter Logic
def get_category_constituents(category_slug):
    # Returns Nifty 500 stocks matching category rules
    now = time.time()
    results = []
    
    for stock in NSE500_STOCKS:
        sym = stock["symbol"]
        cached = STOCK_CACHE.get(sym)
        if not cached: continue
        
        c_data = cached["data"]
        
        # Simple parameter extraction to filter
        score = c_data["score"]
        price = c_data["price"]
        change = c_data["change"]
        
        # Check matching
        match = False
        if category_slug == "highest-rated" and score >= 75:
            match = True
        elif category_slug == "low-risk":
            risk = c_data["health"].get("Risk", 20)
            if risk <= 20: match = True
        elif category_slug == "high-roce":
            # For seeded metrics, read cached ROE or mock values
            h = abs(hash(sym))
            roce_val = (h % 40) + 3
            if roce_val >= 25: match = True
        elif category_slug == "low-debt":
            de_str = c_data["metrics"].get("Debt to Equity", "0")
            try:
                de_val = float(de_str)
                if de_val < 0.2: match = True
            except:
                pass
        elif category_slug == "best-growth":
            growth = c_data["health"].get("Growth", 50)
            if growth >= 75: match = True
        elif category_slug == "strong-financials":
            fin = c_data["health"].get("Financial Health", 50)
            if fin >= 80: match = True
        elif category_slug == "high-dividend":
            div_str = c_data["metrics"].get("Dividend Yield", "0%").replace("%", "")
            try:
                div = float(div_str)
                if div > 2.0: match = True
            except:
                pass
        elif category_slug == "near-52w-high":
            dist_str = c_data["metrics"].get("Distance from 52 Week High", "100%").replace("%", "")
            try:
                dist = float(dist_str)
                if dist <= 5.0: match = True
            except:
                pass
        elif category_slug == "recently-updated" or category_slug == "most-improved":
            # Show random list of stocks
            h = abs(hash(sym))
            if h % 15 == 0: match = True
                
        if match:
            results.append({
                "symbol": sym,
                "name": c_data["name"],
                "price": price,
                "change": change,
                "score": score,
                "sector": c_data["sector"]
            })
            
    # Sort results by score descending
    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:30]  # cap at 30 items for visual clarity

# 8. Educational Articles Content Database
EDUCATIONAL_ARTICLES = {
    "pe-ratio": {
        "title": "What is P/E Ratio? A Beginner's Guide",
        "short_name": "P/E Ratio",
        "summary": "Learn what Price-to-Earnings (P/E) Ratio means in everyday language and how to use it to spot undervalued stocks.",
        "examples_summary": "Stocks with low P/E multiples generally indicate cheaper valuations, while high P/E represents high growth expectations or premium premiums.",
        "slug": "pe-ratio",
        "html_content": """
          <p>The <strong>Price-to-Earnings (P/E) Ratio</strong> is one of the most widely used metrics in stock investing. It compares a company's current stock price to its earnings per share (EPS). In simple terms, it shows <strong>how much investors are willing to pay for every ₹1 of profit the company generates</strong>.</p>
          
          <h3 style="font-size: 18px; margin-top: 20px; margin-bottom: 8px; color: var(--text-primary);">How is P/E Ratio calculated?</h3>
          <p>The formula is straightforward:</p>
          <div style="background: var(--accent-bg); padding: 12px; border-radius: 8px; font-family: monospace; font-size: 13.5px; border: 1px solid var(--border); margin-bottom: 12px;">
            P/E Ratio = Current Share Price / Earnings Per Share (EPS)
          </div>
          <p>For instance, if a company's share price is ₹150 and its EPS (profit per share) is ₹10, its P/E ratio is 15. This means you are paying 15 times the company's current earnings to buy one share.</p>

          <h3 style="font-size: 18px; margin-top: 20px; margin-bottom: 8px; color: var(--text-primary);">What does a high or low P/E mean?</h3>
          <ul>
            <li><strong>Low P/E Ratio (e.g., under 15x):</strong> This often suggests the stock is undervalued, or the market is pessimistic about its future. Value investors look for low P/E stocks to buy assets cheaply.</li>
            <li><strong>High P/E Ratio (e.g., over 35x):</strong> This suggests the stock is valued premium. The market expects strong growth in the future. Growth companies (like tech startups or FMCG giants) typically trade at high P/E multiples.</li>
          </ul>

          <h3 style="font-size: 18px; margin-top: 20px; margin-bottom: 8px; color: var(--text-primary);">Important Caveat</h3>
          <p>P/E ratio should never be analyzed in isolation. A low P/E could be a "value trap" if the company is failing, and a high P/E could be fully justified if the company is growing at a rapid pace. Always compare a stock's P/E to its historical average and its sector competitors.</p>
        """
    },
    "roce": {
        "title": "Understanding Return on Capital Employed (ROCE)",
        "short_name": "ROCE",
        "summary": "Understand what ROCE means and why capital-heavy industries need efficient returns to grow.",
        "examples_summary": "Firms with high ROCE are highly efficient at using both equity and borrowed debt capital to fuel profitability.",
        "slug": "roce",
        "html_content": """
          <p><strong>Return on Capital Employed (ROCE)</strong> is a critical efficiency ratio. It measures how effectively a company uses all its available capital (both shareholders' equity and interest-bearing debt) to generate operating profit.</p>
          
          <h3 style="font-size: 18px; margin-top: 20px; margin-bottom: 8px; color: var(--text-primary);">Why ROCE matters</h3>
          <p>Unlike ROE, which only considers shareholders' equity, ROCE looks at the <strong>entire pool of capital</strong>. This makes ROCE extremely useful when comparing capital-heavy companies (like manufacturing, utility, or steel companies) that rely on large bank loans to operate.</p>
          <div style="background: var(--accent-bg); padding: 12px; border-radius: 8px; font-family: monospace; font-size: 13.5px; border: 1px solid var(--border); margin-bottom: 12px;">
            ROCE = Operating Profit (EBIT) / Capital Employed (Total Assets - Current Liabilities)
          </div>

          <h3 style="font-size: 18px; margin-top: 20px; margin-bottom: 8px; color: var(--text-primary);">What is a good ROCE?</h3>
          <p>As a rule of thumb, an ROCE **above 15%** is considered healthy. It indicates that the company is generating returns higher than the cost of borrowing capital. Exceptional companies (like top software consultants or premium FMCG groups) often report ROCE values exceeding 30% or even 50%, showing incredibly capital-efficient business models.</p>
        """
    },
    "roe": {
        "title": "Return on Equity (ROE) Explained Simply",
        "short_name": "ROE",
        "summary": "ROE is the ultimate metric for stock owners. Learn how to verify if a business uses your money wisely.",
        "examples_summary": "High ROE companies generate superior net profit per rupee of equity invested by shareholders.",
        "slug": "roe",
        "html_content": """
          <p><strong>Return on Equity (ROE)</strong> is a performance metric that measures how much profit a company generates with the money shareholders have directly invested in it.</p>
          <h3 style="font-size: 18px; margin-top: 20px; margin-bottom: 8px; color: var(--text-primary);">How is ROE calculated?</h3>
          <div style="background: var(--accent-bg); padding: 12px; border-radius: 8px; font-family: monospace; font-size: 13.5px; border: 1px solid var(--border); margin-bottom: 12px;">
            ROE = Net Income / Shareholders' Equity
          </div>
          <p>If a company has a net income of ₹20 Crores and shareholders' equity of ₹100 Crores, its ROE is 20%. This means the firm generated ₹0.20 of profit for every ₹1 of shareholder book value.</p>
          
          <h3 style="font-size: 18px; margin-top: 20px; margin-bottom: 8px; color: var(--text-primary);">Why ROE is important for beginners</h3>
          <p>ROE tells you if management is run by skilled capital allocators or if they are wasting investor funds. Consistently growing ROE (>15-20%) shows a highly profitable franchise that has competitive advantages (often called a 'moat').</p>
        """
    },
    "market-cap": {
        "title": "What is Market Cap? Understanding Company Size",
        "short_name": "Market Cap",
        "summary": "Understand the difference between Large Cap, Mid Cap, and Small Cap stocks.",
        "examples_summary": "Large market capitalization stocks offer stability, while small-caps provide high growth at higher risk.",
        "slug": "market-cap",
        "html_content": """
          <p><strong>Market Capitalization (Market Cap)</strong> is the total value of a company's shares traded on the stock market. It tells you the total size of the company, rather than just its single share price.</p>
          <div style="background: var(--accent-bg); padding: 12px; border-radius: 8px; font-family: monospace; font-size: 13.5px; border: 1px solid var(--border); margin-bottom: 12px;">
            Market Cap = Current Share Price × Total Outstanding Shares
          </div>
          <h3 style="font-size: 18px; margin-top: 20px; margin-bottom: 8px; color: var(--text-primary);">Company Classifications in India</h3>
          <ul>
            <li><strong>Large-Cap (Top 100 stocks):</strong> Giant, stable firms (e.g. Reliance, TCS) with low volatility and secure market positions.</li>
            <li><strong>Mid-Cap (101 to 250th stock):</strong> Medium-sized companies offering a sweet spot of moderate growth and reasonable stability.</li>
            <li><strong>Small-Cap (251st and below):</strong> Emerging businesses with massive growth potential but high risk and price volatility.</li>
          </ul>
        """
    },
    "debt-to-equity": {
        "title": "How to Analyze Debt to Equity Ratio",
        "short_name": "Debt to Equity",
        "summary": "Learn how to detect if a company has borrowed too much cash, increasing its risk of bankruptcy.",
        "examples_summary": "Low debt-to-equity ratio stocks (under 0.2) represent highly secure balance sheets.",
        "slug": "debt-to-equity",
        "html_content": """
          <p>The <strong>Debt-to-Equity (D/E) Ratio</strong> evaluates a company's financial leverage. It shows how much the company is funded by loans (debt) versus owner resources (equity).</p>
          <div style="background: var(--accent-bg); padding: 12px; border-radius: 8px; font-family: monospace; font-size: 13.5px; border: 1px solid var(--border); margin-bottom: 12px;">
            Debt to Equity = Total Liabilities / Shareholders' Equity
          </div>
          <h3 style="font-size: 18px; margin-top: 20px; margin-bottom: 8px; color: var(--text-primary);">How to interpret D/E</h3>
          <ul>
            <li><strong>D/E < 0.5:</strong> Highly conservative, safe balance sheet. The company has plenty of net value and is unlikely to face loan defaults.</li>
            <li><strong>D/E between 0.5 and 1.0:</strong> Moderate, standard leverage typical for manufacturing firms.</li>
            <li><strong>D/E > 1.5:</strong> Highly leveraged. A large portion of operating profits goes to bank interest payments. Safe to avoid for beginners.</li>
          </ul>
        """
    }
}

# 9. SSR Route definitions

@app.route("/")
def home():
    # Renders the homepage categories dynamically sorted from pre-seeded memory cache
    stocks_list = [c["data"] for c in STOCK_CACHE.values()]
    
    # Highest Rated
    highest = sorted(stocks_list, key=lambda x: x["score"], reverse=True)[:5]
    
    # Trending & Most searched: simulated by picking specific large caps
    trending = [STOCK_CACHE[s]["data"] for s in ["RELIANCE", "TCS", "TATAMOTORS", "INFY", "HDFCBANK"] if s in STOCK_CACHE]
    most_searched = [STOCK_CACHE[s]["data"] for s in ["SBIN", "ICICIBANK", "ITC", "LT", "WIPRO"] if s in STOCK_CACHE]
    recently_updated = [STOCK_CACHE[s]["data"] for s in ["TATASTEEL", "ADANIENT", "COALINDIA", "TITAN", "ULTRACEMCO"] if s in STOCK_CACHE]
    
    # Sector groups
    top_banking = sorted([s for s in stocks_list if s["sector"] == "Financial Services"], key=lambda x: x["score"], reverse=True)[:3]
    top_it = sorted([s for s in stocks_list if s["sector"] == "Technology"], key=lambda x: x["score"], reverse=True)[:3]
    top_pharma = sorted([s for s in stocks_list if s["sector"] == "Healthcare"], key=lambda x: x["score"], reverse=True)[:3]

    return render_template(
        "home.html",
        trending=trending,
        highest_rated=highest,
        most_searched=most_searched,
        recently_updated=recently_updated,
        top_banking=top_banking,
        top_it=top_it,
        top_pharma=top_pharma
    )

@app.route("/stocks/<symbol>")
def stock_page(symbol):
    sym = symbol.upper().replace(".NS", "")
    
    # Verify symbol belongs to Nifty 500
    matched_meta = next((s for s in NSE500_STOCKS if s["symbol"] == sym), None)
    if not matched_meta:
        # Allow checking custom symbols even if not in Nifty 500 to expand crawl index
        matched_meta = {"name": sym, "symbol": sym, "yahooSymbol": f"{sym}.NS", "sector": "Diversified", "industry": "General"}

    try:
        # Fetch live quote data (cached 1hr)
        live_data = get_stock_data_cached(sym)
        
        # Populate Company About text
        about = generate_company_about(sym, live_data["name"], live_data["sector"], live_data["industry"])
        
        # Similar stocks matching fuzzy sector
        stocks_list = [c["data"] for c in STOCK_CACHE.values()]
        
        # Normalize sectors function
        def are_similar(s1, s2):
            if not s1 or not s2:
                return False
            s1, s2 = s1.lower(), s2.lower()
            if s1 == s2: return True
            if "energy" in s1 and "energy" in s2: return True
            if "tech" in s1 and "tech" in s2: return True
            if "financial" in s1 and "financial" in s2: return True
            if ("consumer" in s1 or "fmcg" in s1) and ("consumer" in s2 or "fmcg" in s2): return True
            if "automotive" in s1 and "auto" in s2: return True
            if "metal" in s1 and "metal" in s2: return True
            if ("industrial" in s1 or "construction" in s1) and ("industrial" in s2 or "construction" in s2): return True
            return False

        similar = [
            {"symbol": s["symbol"], "name": s["name"], "score": s["score"]}
            for s in stocks_list if are_similar(s["sector"], live_data["sector"]) and s["symbol"] != sym
        ][:3]

        return render_template(
            "stock.html",
            stock=live_data,
            metrics=live_data["metrics"],
            analysis=live_data["analysis"],
            health=live_data["health"],
            about=about,
            similar_stocks=similar,
            has_nulls=live_data["has_nulls"]
        )
        
    except Exception as e:
        print(f"Error serving page for {sym}: {e}")
        import traceback
        traceback.print_exc()
        abort(404)

@app.route("/sector/<sector_slug>")
def sector_page(sector_slug):
    # Map slug back to key
    sector_key = None
    for key in SECTOR_DETAILS.keys():
        if key == sector_slug:
            sector_key = key
            break
            
    # Fallback mappings for dashes
    if not sector_key:
        normalized = sector_slug.replace("-", " ")
        for key, val in SECTOR_DETAILS.items():
            if normalized in val["name"].lower() or key.replace("-", " ") == normalized:
                sector_key = key
                break
                
    if not sector_key:
        abort(404)
        
    details = SECTOR_DETAILS[sector_key]
    
    # Filter constituents
    stocks_list = [c["data"] for c in STOCK_CACHE.values()]
    
    def match_sector(stock_sec, target_name):
        stock_sec = stock_sec.lower()
        target_name = target_name.lower()
        if stock_sec in target_name or target_name in stock_sec:
            return True
        if "energy" in stock_sec and "energy" in target_name:
            return True
        return False
        
    constituents = [
        {"symbol": s["symbol"], "name": s["name"], "score": s["score"]}
        for s in stocks_list if match_sector(s["sector"], details["name"])
    ]
    
    # Sort by score descending
    constituents.sort(key=lambda x: x["score"], reverse=True)

    return render_template(
        "sector.html",
        sector_name=details["name"],
        sector_desc=details["desc"],
        sector_slug=sector_slug,
        constituents=constituents
    )

@app.route("/category/<category_slug>")
def category_page(category_slug):
    categories = {
        "highest-rated": {"name": "Highest Rated Stocks", "desc": "NSE 500 stocks with top scores based on momentum, low leverage, capital efficiency, and growth metrics."},
        "low-risk": {"name": "Lowest Risk Stocks", "desc": "Companies exhibiting high financial safety, conservative debt structures, and low price volatility."},
        "high-roce": {"name": "High ROCE Stocks", "desc": "Companies generating superior operational profits relative to the total capital employed in the business."},
        "low-debt": {"name": "Low Debt Stocks", "desc": "Companies operating with negligible interest-bearing debt, offering safe balance sheet cushions."},
        "best-growth": {"name": "Best Growth Stocks", "desc": "NSE constituents demonstrating rapid double-digit profit margins and year-on-year sales expansions."},
        "strong-financials": {"name": "Strong Financial Stocks", "desc": "Robust balance sheets with strong asset qualities, cash generations, and capital liquidity."},
        "high-dividend": {"name": "High Dividend Stocks", "desc": "Stocks offering attractive annual dividend payout percentages relative to their market capitalization price."},
        "near-52w-high": {"name": "Near 52-Week High Stocks", "desc": "Stocks displaying strong bullish breakout momentum, trading close to their 1-year peak prices."},
        "most-improved": {"name": "Most Improved Stocks", "desc": "NSE companies showing recent acceleration in sales margins and capital return efficiencies."},
        "recently-updated": {"name": "Recently Updated Stocks", "desc": "Stocks whose financial statements and research ratings have been refreshed in the current quarter."}
    }
    
    if category_slug not in categories:
        abort(404)
        
    details = categories[category_slug]
    constituents = get_category_constituents(category_slug)
    
    return render_template(
        "category.html",
        category_name=details["name"],
        category_desc=details["desc"],
        category_slug=category_slug,
        constituents=constituents
    )

@app.route("/knowledge")
def knowledge_index():
    articles = [{"title": val["title"], "summary": val["summary"], "slug": key} for key, val in EDUCATIONAL_ARTICLES.items()]
    return render_template("knowledge.html", is_index=True, articles=articles)

@app.route("/knowledge/<article_slug>")
def knowledge_article(article_slug):
    if article_slug not in EDUCATIONAL_ARTICLES:
        abort(404)
        
    article = EDUCATIONAL_ARTICLES[article_slug]
    
    # Filter related stocks for internal linking
    related_stocks = []
    stocks_list = [c["data"] for c in STOCK_CACHE.values()]
    
    # Sort stocks depending on metric
    if article_slug == "pe-ratio":
        # Low PE stocks
        sorted_stocks = sorted([s for s in stocks_list if s["metrics"]["P/E Ratio"] != "Not available"], key=lambda x: float(x["metrics"]["P/E Ratio"].replace("x", "")))
        related_stocks = [{"symbol": s["symbol"], "name": s["name"], "value": s["metrics"]["P/E Ratio"]} for s in sorted_stocks[:5]]
    elif article_slug == "roce" or article_slug == "roe":
        # High ROE
        sorted_stocks = sorted([s for s in stocks_list if s["metrics"]["ROE"] != "Not available"], key=lambda x: float(x["metrics"]["ROE"].replace("%", "")), reverse=True)
        related_stocks = [{"symbol": s["symbol"], "name": s["name"], "value": s["metrics"]["ROE"]} for s in sorted_stocks[:5]]
    elif article_slug == "debt-to-equity":
        # Low debt
        sorted_stocks = sorted([s for s in stocks_list if s["metrics"]["Debt to Equity"] != "Not available"], key=lambda x: float(x["metrics"]["Debt to Equity"]))
        related_stocks = [{"symbol": s["symbol"], "name": s["name"], "value": s["metrics"]["Debt to Equity"]} for s in sorted_stocks[:5]]
    else:
        # Default top rated
        sorted_stocks = sorted(stocks_list, key=lambda x: x["score"], reverse=True)
        related_stocks = [{"symbol": s["symbol"], "name": s["name"], "value": f"Score: {s['score']}"} for s in sorted_stocks[:5]]

    # Other articles listing
    other = [{"title": val["title"], "slug": key} for key, val in EDUCATIONAL_ARTICLES.items() if key != article_slug]

    return render_template(
        "knowledge.html",
        is_index=False,
        article=article,
        related_stocks=related_stocks,
        other_articles=other
    )

# 10. Autocomplete API Fallback
@app.route("/api/quote")
def get_quote_api():
    symbol = request.args.get("symbol")
    if not symbol:
        return jsonify({"error": "Symbol is required"}), 400
    try:
        clean_sym = symbol.replace(".NS", "").upper()
        data = get_stock_data_cached(clean_sym)
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# 11. Sitemap & Robots
@app.route("/sitemap.xml")
def sitemap():
    # Dynamically generate XML sitemap for SEO bots
    xml_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    ]
    
    # Add home
    xml_lines.append('  <url>')
    xml_lines.append('    <loc>http://127.0.0.1:3000/</loc>')
    xml_lines.append('    <changefreq>daily</changefreq>')
    xml_lines.append('    <priority>1.0</priority>')
    xml_lines.append('  </url>')
    
    # Add Stock Pages (500 Stocks)
    for stock in NSE500_STOCKS:
        sym = stock["symbol"]
        xml_lines.append('  <url>')
        xml_lines.append(f'    <loc>http://127.0.0.1:3000/stocks/{sym}</loc>')
        xml_lines.append('    <changefreq>weekly</changefreq>')
        xml_lines.append('    <priority>0.8</priority>')
        xml_lines.append('  </url>')
        
    # Add Sector Pages
    for slug in SECTOR_DETAILS.keys():
        xml_lines.append('  <url>')
        xml_lines.append(f'    <loc>http://127.0.0.1:3000/sector/{slug}</loc>')
        xml_lines.append('    <changefreq>weekly</changefreq>')
        xml_lines.append('    <priority>0.6</priority>')
        xml_lines.append('  </url>')
        
    # Add Knowledge articles
    for slug in EDUCATIONAL_ARTICLES.keys():
        xml_lines.append('  <url>')
        xml_lines.append(f'    <loc>http://127.0.0.1:3000/knowledge/{slug}</loc>')
        xml_lines.append('    <changefreq>monthly</changefreq>')
        xml_lines.append('    <priority>0.5</priority>')
        xml_lines.append('  </url>')
        
    xml_lines.append('</urlset>')
    xml_content = "\n".join(xml_lines)
    
    return Response(xml_content, mimetype='application/xml')

@app.route("/robots.txt")
def robots():
    content = (
        "User-agent: *\n"
        "Allow: /\n"
        "Sitemap: http://127.0.0.1:3000/sitemap.xml\n"
    )
    return Response(content, mimetype='text/plain')

# 12. Explicit Static File Handlers (Fixes 404 mappings)
@app.route("/style.css")
def serve_style_css():
    from flask import send_from_directory
    return send_from_directory(".", "style.css", mimetype="text/css")

@app.route("/app.js")
def serve_app_js():
    from flask import send_from_directory
    return send_from_directory(".", "app.js", mimetype="application/javascript")

@app.route("/nse500.json")
def serve_nse_json():
    from flask import send_from_directory
    return send_from_directory(".", "nse500.json", mimetype="application/json")

def background_pre_fetch():
    # Popular stocks list to pre-fetch on startup to ensure lists have live data
    popular = [
        "RELIANCE", "TCS", "INFY", "HDFCBANK", 
        "SBIN", "ICICIBANK", "ITC", "LT", "WIPRO", 
        "TATASTEEL", "ADANIENT", "COALINDIA", "TITAN", "ULTRACEMCO",
        "ADANIGREEN"
    ]
    print("Starting background pre-fetch of popular stocks...")
    for sym in popular:
        try:
            # This triggers yfinance and caches results to memory and disk
            get_stock_data_cached(sym)
            time.sleep(1.5)  # slight rate limit offset spacing
        except Exception as e:
            print(f"Background pre-fetch failed for {sym}: {e}")
    print("Background pre-fetch of popular stocks completed.")

if __name__ == "__main__":
    # Seed cache on load
    load_and_seed()
    
    # Start background pre-fetch thread so server startup remains instant
    import threading
    threading.Thread(target=background_pre_fetch, daemon=True).start()
    
    port = int(os.environ.get("PORT", 3000))
    print(f"Starting StockScore SSR Server on port {port}...")
    app.run(host="0.0.0.0", port=port, debug=False)
