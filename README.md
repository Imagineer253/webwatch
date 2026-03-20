# WebWatch — Automated Website Change Monitor & Alert System

> Never miss a price drop, stock update, or competitor change again.

WebWatch is a lightweight, configurable Python bot that continuously monitors any webpage for content changes. When something changes, it logs the diff, saves a JSON snapshot, stores the event in a local SQLite database, and fires a desktop notification — with optional email alerts.

---

## Use Cases

| Scenario | Example |
|---|---|
| **Price monitoring** | Track product prices on e-commerce sites and get alerted when prices drop |
| **Stock / availability tracking** | Know instantly when an out-of-stock item comes back |
| **Competitor monitoring** | Watch a competitor's pricing page or announcement section |
| **Job posting alerts** | Monitor a careers page and be notified the moment a new role is listed |
| **Content updates** | Track news sites, government pages, or documentation for any updates |
| **Real estate & rentals** | Watch listing pages for new properties or price reductions |

---

## Features

- **CSS Selector targeting** — pinpoint exactly which element(s) to watch on any page
- **Configurable interval** — check as often as every few seconds or as rarely as once a day
- **Change diffing** — clearly logs old vs. new value with timestamp on every detected change
- **SQLite history** — every change event is stored in a local database for later review
- **JSON change log** — human-readable `change_log.json` snapshot of all detected changes
- **Desktop notifications** — instant native OS alerts via the `plyer` library
- **Email alert scaffold** — drop in your SMTP credentials to activate email notifications
- **Demo mode** — one-flag quickstart that monitors `books.toscrape.com` out of the box
- **Graceful error handling** — network failures, timeouts, and bad selectors are caught and logged without crashing the loop
- **Clean logging** — timestamped console + persistent `webwatch.log` file

---

## Tech Stack

| Library | Purpose |
|---|---|
| `requests` | HTTP page fetching |
| `beautifulsoup4` | HTML parsing & CSS selector extraction |
| `plyer` | Cross-platform desktop notifications |
| `sqlite3` | Built-in Python — local change history database |
| `smtplib` | Built-in Python — email alert delivery |
| `argparse` | CLI argument parsing |
| `json` | JSON snapshot logging |
| `signal` | Graceful Ctrl+C shutdown |

---

## Setup

### 1. Clone / download the project

```bash
git clone https://github.com/yourusername/webwatch.git
cd webwatch
```

### 2. Create a virtual environment (recommended)

```bash
python -m venv venv
# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

---

## Usage

### Quick demo (no configuration needed)

Monitors `books.toscrape.com` for book price changes over 3 cycles at 5-second intervals:

```bash
python web_monitor.py --demo
```

### Monitor a specific element on any page

```bash
python web_monitor.py --url "https://example.com/product" --selector ".price"
```

### Set a custom check interval (in seconds)

```bash
# Check every 5 minutes
python web_monitor.py --url "https://example.com/product" --selector ".price" --interval 300

# Check every hour
python web_monitor.py --url "https://jobs.example.com/careers" --selector ".job-listing" --interval 3600
```

### Run for a fixed number of cycles then stop

```bash
python web_monitor.py --url "https://example.com" --selector "h1" --cycles 10
```

### Enable email alerts

```bash
python web_monitor.py --url "https://example.com/product" --selector ".price" --email
```

> **Note:** Before using `--email`, open `web_monitor.py` and fill in the `SMTP_*` constants at the top of the file with your credentials.

### Combine flags

```bash
python web_monitor.py \
  --url "https://example.com/shop/item" \
  --selector "span.price" \
  --interval 120 \
  --email \
  --cycles 50
```

---

## Configuration Guide

### Email alerts

Open `web_monitor.py` and update these constants near the top of the file:

```python
SMTP_HOST  = "smtp.gmail.com"          # Your SMTP server
SMTP_PORT  = 587                       # 587 for TLS, 465 for SSL
SMTP_USER  = "your_email@gmail.com"    # Sender email address
SMTP_PASS  = "your_app_password_here"  # App password or SMTP password
ALERT_TO   = "recipient@example.com"  # Where to send alerts
```

For **Gmail**, generate an [App Password](https://support.google.com/accounts/answer/185833) (requires 2FA enabled).

### Finding the right CSS selector

Use your browser's DevTools:
1. Right-click the element you want to monitor → **Inspect**
2. In the Elements panel, right-click the highlighted tag → **Copy → Copy selector**
3. Paste it as your `--selector` value

Common examples:

```bash
# Amazon product price
--selector "#corePriceDisplay_desktop_feature_div .a-price-whole"

# A stock status badge
--selector ".product-availability span"

# A job listing count
--selector ".jobs-count"

# A page heading
--selector "h1.entry-title"
```

### Change the request timeout or User-Agent

Edit these constants in `web_monitor.py`:

```python
REQUEST_TIMEOUT = 15    # seconds

HEADERS = {
    "User-Agent": "Your custom user-agent string here"
}
```

---

## Output Files

| File | Description |
|---|---|
| `webwatch.log` | Timestamped log of all monitor activity |
| `change_log.json` | JSON array of every detected change event |
| `monitoring_history.db` | SQLite database — query with any SQLite browser |

### Querying the SQLite database

```bash
sqlite3 monitoring_history.db "SELECT * FROM monitoring_history ORDER BY timestamp DESC LIMIT 20;"
```

---

## Project Structure

```
webwatch/
├── web_monitor.py        # Main monitoring script
├── requirements.txt      # Python dependencies
├── README.md             # This file
├── webwatch.log          # Generated at runtime
├── change_log.json       # Generated at runtime
└── monitoring_history.db # Generated at runtime
```

---

## License

MIT — free for personal and commercial use.

---

*Built by Sarabjeet C.*
