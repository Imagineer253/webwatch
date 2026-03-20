"""
WebWatch — Automated Website Change Monitor & Alert System
==========================================================
Author: Sarabjeet C.
Description:
    Monitors web pages for content changes (prices, stock status, text updates)
    and sends desktop notifications + logs changes to SQLite and JSON.

Usage:
    python web_monitor.py --url <URL> --selector <CSS_SELECTOR> [options]
    python web_monitor.py --demo
"""

import argparse
import json
import logging
import os
import signal
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# ── Optional: desktop notifications via plyer ─────────────────────────────────
try:
    from plyer import notification as plyer_notification
    PLYER_AVAILABLE = True
except ImportError:
    PLYER_AVAILABLE = False

# ── Optional: email alerts (see --email flag) ─────────────────────────────────
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# =============================================================================
# CONFIGURATION
# =============================================================================

DB_PATH       = Path("monitoring_history.db")
JSON_LOG_PATH = Path("change_log.json")
LOG_FORMAT    = "%(asctime)s  [%(levelname)s]  %(message)s"
DATE_FORMAT   = "%Y-%m-%d %H:%M:%S"

# Demo target — books.toscrape.com (scraping-friendly sandbox site)
DEMO_URL      = "https://books.toscrape.com"
DEMO_SELECTOR = "article.product_pod p.price_color"  # all book prices on homepage

# ── REQUEST SETTINGS ──────────────────────────────────────────────────────────
REQUEST_TIMEOUT = 15          # seconds before a request is abandoned
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    )
}

# =============================================================================
# LOGGING SETUP
# =============================================================================

# Force UTF-8 on Windows consoles (avoids cp1252 encode errors with £ signs)
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    datefmt=DATE_FORMAT,
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("webwatch.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger("webwatch")


# =============================================================================
# DATABASE
# =============================================================================

def init_db(db_path: Path) -> sqlite3.Connection:
    """
    Initialise (or open) the SQLite database and ensure the schema exists.

    Columns
    -------
    id          : auto-increment primary key
    timestamp   : ISO-8601 datetime of the detected change
    url         : the monitored URL
    selector    : CSS selector used for extraction
    old_value   : content before the change
    new_value   : content after the change
    """
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS monitoring_history (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp   TEXT    NOT NULL,
            url         TEXT    NOT NULL,
            selector    TEXT    NOT NULL,
            old_value   TEXT,
            new_value   TEXT
        )
        """
    )
    conn.commit()
    logger.debug("Database ready at %s", db_path)
    return conn


def save_to_db(
    conn: sqlite3.Connection,
    url: str,
    selector: str,
    old_value: str,
    new_value: str,
) -> None:
    """Persist a detected change record to the SQLite database."""
    ts = datetime.now().strftime(DATE_FORMAT)
    conn.execute(
        "INSERT INTO monitoring_history (timestamp, url, selector, old_value, new_value) "
        "VALUES (?, ?, ?, ?, ?)",
        (ts, url, selector, old_value, new_value),
    )
    conn.commit()


# =============================================================================
# JSON CHANGE LOG
# =============================================================================

def save_to_json_log(
    log_path: Path,
    url: str,
    selector: str,
    old_value: str,
    new_value: str,
) -> None:
    """
    Append a change record to the JSON snapshot log.
    Each entry stores url, selector, old/new values, and a timestamp.
    """
    entry = {
        "timestamp": datetime.now().strftime(DATE_FORMAT),
        "url": url,
        "selector": selector,
        "old_value": old_value,
        "new_value": new_value,
    }

    records: list = []
    if log_path.exists():
        try:
            records = json.loads(log_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            logger.warning("JSON log was corrupt — starting fresh.")

    records.append(entry)
    log_path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.debug("Change appended to %s", log_path)


# =============================================================================
# NOTIFICATIONS
# =============================================================================

def send_desktop_notification(title: str, message: str) -> None:
    """
    Fire a native desktop notification using plyer.
    Falls back to a console warning if plyer is unavailable.
    """
    if PLYER_AVAILABLE:
        try:
            plyer_notification.notify(
                title=title,
                message=message[:256],   # plyer caps at 256 chars on some platforms
                app_name="WebWatch",
                timeout=8,
            )
            logger.info("Desktop notification sent: %s", title)
        except Exception as exc:
            logger.warning("Desktop notification failed: %s", exc)
    else:
        logger.warning(
            "[NOTIFICATION — plyer not installed] %s | %s", title, message
        )


# =============================================================================
# EMAIL ALERT  (configure credentials below)
# =============================================================================
# ┌─────────────────────────────────────────────────────────────────────────┐
# │  TO ENABLE REAL EMAIL ALERTS                                            │
# │  1. Fill in SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS below.          │
# │  2. For Gmail use smtp.gmail.com:587 with an App Password.              │
# │  3. Run the script with --email to activate email sending.              │
# └─────────────────────────────────────────────────────────────────────────┘

SMTP_HOST      = "smtp.gmail.com"           # ← replace with your SMTP host
SMTP_PORT      = 587                        # ← 587 for TLS, 465 for SSL
SMTP_USER      = "your_email@gmail.com"     # ← your sender address
SMTP_PASS      = "your_app_password_here"   # ← App Password / SMTP password
ALERT_FROM     = SMTP_USER
ALERT_TO       = "recipient@example.com"    # ← recipient address


def send_email_alert(subject: str, body: str, enabled: bool = False) -> None:
    """
    Send an email alert when a change is detected.

    Parameters
    ----------
    subject : str   — email subject line
    body    : str   — plain-text email body
    enabled : bool  — only sends when True (activated via --email flag)
    """
    if not enabled:
        logger.info("[EMAIL DISABLED] Would have sent: %s", subject)
        return

    # ── Build the message ────────────────────────────────────────────────────
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = ALERT_FROM
    msg["To"]      = ALERT_TO
    msg.attach(MIMEText(body, "plain"))

    # ── Transmit via SMTP with STARTTLS ───────────────────────────────────────
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.ehlo()
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.sendmail(ALERT_FROM, ALERT_TO, msg.as_string())
        logger.info("Email alert sent to %s", ALERT_TO)
    except Exception as exc:
        logger.error("Email send failed: %s", exc)


# =============================================================================
# PAGE FETCHING & CONTENT EXTRACTION
# =============================================================================

def fetch_page(url: str) -> BeautifulSoup | None:
    """
    Download a webpage and return a parsed BeautifulSoup object.

    Returns None on any network or HTTP error, allowing the caller to skip
    the current cycle gracefully rather than crashing the monitor loop.
    """
    try:
        response = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        # Honour the charset declared in the HTTP headers; fall back to UTF-8
        # so that pound signs and other non-ASCII chars render correctly.
        if response.encoding and response.encoding.lower() in ("iso-8859-1", "latin-1"):
            response.encoding = "utf-8"
        return BeautifulSoup(response.text, "html.parser")
    except requests.exceptions.Timeout:
        logger.error("Request timed out after %ds for URL: %s", REQUEST_TIMEOUT, url)
    except requests.exceptions.ConnectionError:
        logger.error("Network error — could not reach %s", url)
    except requests.exceptions.HTTPError as exc:
        logger.error("HTTP error %s for URL: %s", exc.response.status_code, url)
    except requests.exceptions.RequestException as exc:
        logger.error("Unexpected request error: %s", exc)
    return None


def extract_content(soup: BeautifulSoup, selector: str) -> str | None:
    """
    Apply a CSS selector to a parsed page and return the joined text content
    of all matched elements.

    Returns None when the selector matches nothing (selector may be wrong or
    the element may not be present in the current page state).
    """
    try:
        elements = soup.select(selector)
        if not elements:
            logger.warning("Selector '%s' matched no elements.", selector)
            return None
        return " | ".join(el.get_text(strip=True) for el in elements)
    except Exception as exc:
        logger.error("CSS selector error for '%s': %s", selector, exc)
        return None


# =============================================================================
# CHANGE DETECTION
# =============================================================================

def has_changed(current: str | None, previous: str | None) -> bool:
    """Return True when the current content differs from the previous snapshot."""
    if current is None:
        return False
    return current != previous


def handle_change(
    url: str,
    selector: str,
    old_value: str | None,
    new_value: str,
    conn: sqlite3.Connection,
    email_enabled: bool,
) -> None:
    """
    Coordinate all alert and persistence actions when a change is detected:
      1. Log the diff to stdout / webwatch.log
      2. Save record to SQLite
      3. Append to JSON change log
      4. Fire desktop notification
      5. Send email alert (if --email is active)
    """
    ts = datetime.now().strftime(DATE_FORMAT)

    # ── Console/file log ─────────────────────────────────────────────────────
    logger.info("-" * 60)
    logger.info("*** CHANGE DETECTED at %s ***", ts)
    logger.info("URL      : %s", url)
    logger.info("SELECTOR : %s", selector)
    logger.info("OLD      : %s", old_value or "<no previous value>")
    logger.info("NEW      : %s", new_value)
    logger.info("-" * 60)

    # ── Persist ───────────────────────────────────────────────────────────────
    save_to_db(conn, url, selector, old_value or "", new_value)
    save_to_json_log(JSON_LOG_PATH, url, selector, old_value or "", new_value)

    # ── Notify ────────────────────────────────────────────────────────────────
    notif_body = f"OLD: {(old_value or 'N/A')[:120]}\nNEW: {new_value[:120]}"
    send_desktop_notification("WebWatch — Change Detected", notif_body)

    email_subject = f"[WebWatch] Change detected on {url}"
    email_body = (
        f"Timestamp : {ts}\n"
        f"URL       : {url}\n"
        f"Selector  : {selector}\n\n"
        f"OLD VALUE :\n{old_value or 'N/A'}\n\n"
        f"NEW VALUE :\n{new_value}\n"
    )
    send_email_alert(email_subject, email_body, enabled=email_enabled)


# =============================================================================
# CORE MONITOR LOOP
# =============================================================================

def monitor(
    url: str,
    selector: str,
    interval: int,
    conn: sqlite3.Connection,
    email_enabled: bool,
    max_cycles: int | None = None,
) -> None:
    """
    Main monitoring loop.

    Parameters
    ----------
    url           : page to watch
    selector      : CSS selector for the content element(s)
    interval      : seconds between checks
    conn          : open SQLite connection
    email_enabled : forward changes to SMTP if True
    max_cycles    : stop after N checks (None = run forever)
    """
    previous_content: str | None = None
    cycle = 0

    logger.info("WebWatch started")
    logger.info("  Target   : %s", url)
    logger.info("  Selector : %s", selector)
    logger.info("  Interval : %ds", interval)
    logger.info("  Email    : %s", "enabled" if email_enabled else "disabled (placeholder shown)")
    logger.info("Press Ctrl+C to stop.\n")

    while True:
        cycle += 1
        logger.info("-- Cycle %d --- %s", cycle, datetime.now().strftime(DATE_FORMAT))

        soup = fetch_page(url)
        if soup is None:
            logger.warning("Skipping cycle %d — page could not be fetched.", cycle)
        else:
            current_content = extract_content(soup, selector)

            if current_content is None:
                logger.warning("No content extracted this cycle.")
            elif previous_content is None:
                # First successful read — establish baseline
                logger.info("Baseline captured (%d chars). Watching for changes...",
                             len(current_content))
                previous_content = current_content
            elif has_changed(current_content, previous_content):
                handle_change(url, selector, previous_content, current_content,
                               conn, email_enabled)
                previous_content = current_content
            else:
                logger.info("No change detected. Content: %s",
                             current_content[:120] + ("..." if len(current_content) > 120 else ""))

        if max_cycles and cycle >= max_cycles:
            logger.info("Max cycles (%d) reached - exiting demo mode.", max_cycles)
            break

        if not max_cycles or cycle < max_cycles:
            logger.info("Next check in %ds...\n", interval)
            time.sleep(interval)


# =============================================================================
# CLI
# =============================================================================

def build_parser() -> argparse.ArgumentParser:
    """Construct and return the argument parser for WebWatch."""
    parser = argparse.ArgumentParser(
        prog="web_monitor.py",
        description=(
            "WebWatch — monitor a webpage for content changes and receive alerts."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
examples:
  # Demo mode — monitors books.toscrape.com for 3 cycles
  python web_monitor.py --demo

  # Monitor an Amazon product price (use real selector)
  python web_monitor.py --url "https://example.com/product" \\
                        --selector ".price" --interval 300

  # Monitor with email alerts enabled
  python web_monitor.py --url "https://example.com" \\
                        --selector "h1" --email
        """,
    )
    parser.add_argument(
        "--url", type=str,
        help="URL of the page to monitor",
    )
    parser.add_argument(
        "--selector", type=str,
        help="CSS selector targeting the content to watch (e.g. '.price', '#stock')",
    )
    parser.add_argument(
        "--interval", type=int, default=60,
        help="Check interval in seconds (default: 60)",
    )
    parser.add_argument(
        "--demo", action="store_true",
        help=(
            f"Run in demo mode: monitors {DEMO_URL} "
            "for book prices over 3 cycles (5s interval)"
        ),
    )
    parser.add_argument(
        "--email", action="store_true",
        help=(
            "Enable email alerts. Update SMTP_* constants in the script "
            "with real credentials before using."
        ),
    )
    parser.add_argument(
        "--cycles", type=int, default=None,
        help="Stop after N check cycles (useful for testing; default: run forever)",
    )
    return parser


# =============================================================================
# ENTRY POINT
# =============================================================================

def main() -> None:
    """Parse arguments, initialise resources, and start the monitor loop."""
    parser = build_parser()
    args = parser.parse_args()

    # ── Validate arguments ────────────────────────────────────────────────────
    if not args.demo and (not args.url or not args.selector):
        parser.error(
            "You must supply --url and --selector, or use --demo.\n"
            "Run with --help for usage examples."
        )

    # ── Apply demo defaults ───────────────────────────────────────────────────
    url      = DEMO_URL      if args.demo else args.url
    selector = DEMO_SELECTOR if args.demo else args.selector
    interval = 5             if args.demo else args.interval
    cycles   = 3             if args.demo else args.cycles

    # ── Initialise database ───────────────────────────────────────────────────
    conn = init_db(DB_PATH)

    # ── Graceful shutdown on Ctrl+C ───────────────────────────────────────────
    def _shutdown(sig, frame):
        logger.info("\nWebWatch stopped by user.")
        conn.close()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)

    # ── Start monitoring ──────────────────────────────────────────────────────
    try:
        monitor(
            url=url,
            selector=selector,
            interval=interval,
            conn=conn,
            email_enabled=args.email,
            max_cycles=cycles,
        )
    finally:
        conn.close()
        logger.info("Database connection closed. Goodbye.")


if __name__ == "__main__":
    main()
