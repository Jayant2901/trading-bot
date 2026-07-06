# Simplified Trading Bot — Binance Futures Testnet (USDT-M)

A small, structured Python app for placing MARKET, LIMIT, and STOP orders
on Binance's USDT-M Futures **Testnet**, usable from a CLI or a lightweight
local web UI, with request/response logging, input validation, and a
`--check-auth` diagnostic command for isolating credential and permission
errors.

## Project Structure

```
trading_bot/
  bot/
    __init__.py
    client.py         # HTTP layer: signed REST calls to Binance Futures Testnet
    orders.py         # Order placement logic, response normalization, logging
    validators.py     # CLI input validation (symbol, side, type, qty, price)
    logging_config.py # Rotating file handler + console handler setup
  templates/
    index.html         # Web UI page (form + results)
  static/
    style.css           # Web UI styling
  cli.py               # argparse-based CLI entry point
  webapp.py            # Flask web UI entry point (bonus)
  logs/
    trading_bot.log    # Sample log (see "Sample logs" below)
  .env.example         # Template - copy to .env and fill in your own credentials
  .gitignore           # Excludes .env and __pycache__ from git
  README.md
  requirements.txt
```

Note: `.env` itself is **not** part of this repo — you create it locally
from `.env.example` (see step 3 below), and `.gitignore` keeps it out of
version control so credentials never get committed.

`webapp.py` is a thin UI layer only — it imports and reuses `bot/client.py`,
`bot/orders.py`, and `bot/validators.py` directly, the exact same backend
code `cli.py` uses. No order logic is duplicated between the CLI and the
web UI.

The design keeps three layers separate on purpose:
- **`client.py`** knows about HTTP, HMAC signing, and Binance's endpoint paths. It's the only file that talks to the network.
- **`orders.py`** knows about "placing an order" as a business action — it calls the client, logs a clean summary, and turns the raw JSON response into a small `OrderResult`.
- **`cli.py`** knows about argparse and printing. It never touches HTTP or signing directly.

This means you could swap the client for a different exchange, or add a GUI in front of `orders.py`, without touching the other layers.

## Setup

### 1. Create a Binance Futures Testnet account
1. Go to https://testnet.binancefuture.com
2. Log in with a GitHub account (this is how the testnet handles auth).
3. Once logged in, go to the **API Key** management page on the testnet site and generate an API key + secret.
4. The testnet gives you a starting balance of mock USDT automatically — no real funds are ever involved.

### 2. Install dependencies
Requires Python 3.10+ (uses the `str | None` type hint syntax).

```bash
cd trading_bot
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Provide your API credentials
Two ways to supply credentials, checked in this order of precedence:

1. **CLI flags** (highest priority):
   ```bash
   --api-key YOUR_KEY --api-secret YOUR_SECRET
   ```
2. **Environment variables / `.env` file** (recommended — keeps secrets out of shell history and out of source code):
   ```bash
   cp .env.example .env
   # then edit .env and fill in your real key/secret
   ```
   `cli.py` automatically loads `.env` via `python-dotenv` if present. You can
   also `export BINANCE_TESTNET_API_KEY=...` / `export BINANCE_TESTNET_API_SECRET=...`
   directly instead of using a file.

There is no hardcoded fallback in the source code — `.env` is gitignored, so
your real credentials never get committed, and no secret ever lives in a
file that's tracked by git.

## How to Run

### Market order
```bash
python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.01
```

### Limit order
```bash
python cli.py --symbol BTCUSDT --side SELL --type LIMIT --quantity 0.01 --price 65000
```

### Bonus: Stop-Market / Stop-Limit order
A third order type is supported as the bonus feature — `STOP_MARKET` (market order triggered once price crosses `--stop-price`) and `STOP` (limit order triggered at a stop price):
```bash
python cli.py --symbol BTCUSDT --side BUY --type STOP_MARKET --quantity 0.01 --stop-price 58000
python cli.py --symbol BTCUSDT --side SELL --type STOP --quantity 0.01 --price 64000 --stop-price 64500
```

### Dry-run mode (no credentials or network needed)
Every command above also works with `--dry-run` appended, which simulates a
realistic Binance response locally instead of calling the API. This is useful
for testing the CLI, validation, and logging without touching the network:
```bash
python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.01 --dry-run
```

### Web UI (Bonus)

A lightweight local web interface is included as an alternative to the CLI.
It's a simple Flask app with a form — no separate frontend build step, no
JavaScript framework, just server-rendered HTML.

```bash
python webapp.py
```
Then open **http://127.0.0.1:5000** in a browser. Fill in the order form
(fields for price/stop-price show or hide automatically based on the
selected order type), check "Dry run" if you want to test without touching
the network, and click **Place Order**. A **Check Credentials** button is
also available, which runs the same read-only auth check as `--check-auth`
on the CLI.

The web UI reuses the exact same backend as the CLI (`bot/client.py`,
`bot/orders.py`, `bot/validators.py`) — it's a thin form on top, not a
separate implementation. Your API credentials are read server-side from
`.env` and are never sent to or visible in the browser.

This is a local development tool (Flask's built-in server), not meant to be
exposed to the internet or used as a production deployment.

## Diagnosing credential/permission errors: `--check-auth`
If you're getting `-2015 Invalid API-key, IP, or permissions for action` when
placing an order, run this first:
```bash
python cli.py --check-auth
```
This calls a **read-only** signed endpoint (`GET /fapi/v2/account`), which only
needs the "Enable Reading" permission — so it isolates the problem:
- If `--check-auth` **fails** → the key/secret pair itself is wrong (wrong
  testnet, typo, or the key doesn't exist). Re-generate a key at
  `https://testnet.binancefuture.com` specifically.
- If `--check-auth` **succeeds** but shows `canTrade: False` → the key is
  valid but trading permission isn't enabled on it. Re-generate the key with
  trading enabled.
- If `--check-auth` succeeds with `canTrade: True` but placing an order still
  fails → the problem is specific to the order request itself (bad symbol,
  below minimum notional, etc.), not the credentials.

Every run — real or dry-run — prints an **order request summary**, an
**order response summary** (orderId, status, executedQty, avgPrice/price
where applicable), and a final SUCCESS/FAILURE line. Every run also appends
detailed request/response/error entries to `logs/trading_bot.log`.

### Example output
```
Order Request
-------------
Symbol   : BTCUSDT
Side     : BUY
Type     : MARKET
Quantity : 0.01
Price    : -
Stop Px  : -
Mode     : LIVE (testnet)

Order Response
--------------
Order ID       : 4451029384
Status         : FILLED
Symbol         : BTCUSDT
Side           : BUY
Type           : MARKET
Quantity       : 0.01
Executed Qty   : 0.01
Avg Fill Price : 60123.40

SUCCESS: order 4451029384 placed with status FILLED.
```

## Error Handling

The app handles three distinct failure categories, each surfaced clearly instead of a raw traceback:
- **Invalid input** (`bot/validators.py`) — bad symbol format, invalid side/type, non-numeric or non-positive quantity, missing price/stop-price for order types that require them. Exits with code `2` and prints the specific problem.
- **API errors** (`BinanceAPIError` in `bot/client.py`) — Binance rejects the order (e.g. insufficient testnet balance, invalid symbol, filter violation like below minimum notional). The Binance error code and message are surfaced to the user and logged.
- **Network failures** (`NetworkError` in `bot/client.py`) — timeouts, DNS failures, connection refusals. Caught separately from API errors so the two are never confused in the output or logs.

### Common issue: `-2015 Invalid API-key, IP, or permissions for action`
This is a Binance-side rejection, not a bug — it means the key/secret pair
either doesn't exist on this specific endpoint, doesn't have trading enabled,
or is IP-restricted. Common causes:
- The key was generated on the wrong site — Binance has **separate** testnets
  for Spot (`testnet.binance.vision`) and Futures (`testnet.binancefuture.com`),
  with separate keys. This bot needs a Futures Testnet key specifically.
- The key only has "Enable Reading" checked, with no trading permission.
- An IP whitelist on the key doesn't match the machine making the request.

Run `python cli.py --check-auth` first whenever you see this — it isolates
whether the problem is the credentials themselves or specifically the
trading permission (see the dedicated section above).

## Logging

`bot/logging_config.py` sets up a rotating file handler (`logs/trading_bot.log`,
5 files × 2MB) plus a console handler. The **file** captures full request
parameters (with the HMAC signature stripped out before logging) and full
response bodies at `DEBUG` level, so there's always a complete audit trail.
The **console** only shows `INFO`-and-above human-readable lines, so day-to-day
use isn't noisy.

## Sample Logs

`logs/trading_bot.log` in this repo was generated using `--dry-run` (see
Assumptions below for why) and demonstrates both interfaces writing to the
same log, in order:
1. **CLI**: a simulated MARKET order (BTCUSDT BUY, filled)
2. **CLI**: a simulated LIMIT order (BTCUSDT SELL, resting as NEW)
3. **CLI**: a simulated STOP_MARKET bonus-type order (ETHUSDT BUY)
4. **CLI**: a validation-error case (LIMIT order submitted without a price)
5. **CLI**: `--check-auth` (dry-run)
6. **Web UI**: a simulated MARKET order and a simulated LIMIT order, submitted through the Flask form
7. **Web UI**: a credentials check via the "Check Credentials" button
8. A real signed HTTP request to `https://testnet.binancefuture.com/fapi/v1/order` — showing the exact request/response cycle and error handling against the live endpoint URL (this last request was rejected only because the sandbox this project was built in blocks outbound calls to that domain; see Assumptions)

Running any command in this README (CLI or Web UI) without `--dry-run` /
"Dry run" checked, and with a valid testnet API key, will append genuine
testnet request/response entries in the same format to this same file.

## Assumptions & Notes

- **Why the included log has a dry-run mix**: this project was built and tested in a sandboxed environment without outbound access to Binance's domain, so a `--dry-run` mode (`MockBinanceFuturesClient`) was added both as a demonstration tool and as a genuinely useful offline-testing feature. The real `BinanceFuturesClient` is fully implemented and signs/sends requests exactly as Binance's docs specify — the included log's final entries show it attempting a real call against `testnet.binancefuture.com`. Running the app from a machine with normal internet access and a real testnet API key will produce fully live order logs in the same file.
- **Symbol/quantity validation is format-level, not exchange-rule-level.** The app checks that quantity/price are positive numbers and that required fields are present for each order type, but it does not pre-fetch exchange filters (lot size, tick size, min notional) from `/fapi/v1/exchangeInfo`. Those exchange-side rules are still enforced by Binance and any rejection is surfaced as a clear `BinanceAPIError` with Binance's own message.
- **Default order behavior**: LIMIT and STOP orders use `timeInForce=GTC` (Good-Til-Canceled); this isn't exposed as a CLI flag to keep the interface simple, but it's a one-line change in `bot/client.py` if needed.
- **Single-order, not a long-running service**: each invocation of `cli.py` (and each form submission in `webapp.py`) places exactly one order and returns. There's no position tracking, no order book streaming, and no OCO/TWAP execution loop — this matches the "simplified" scope of the assignment.
