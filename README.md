# Finance Tracker — Project Notes

Personal, single-page finance tracker backed by Google Sheets (Apps Script), a Flask API on Vercel, and a PWA frontend.

> **Status:** Spec updated for the monthly-sheet architecture (including auto-reload after save and desktop left-cards / right-calendar layout). Live Apps Script still runs the legacy flat-tab version (`transactions`, `accounts`, `categories`, `commitments`, `goals`) until cutover choices in Section 6 are confirmed.

---

## 1. Tech Stack & Repo Structure

| File | Role |
|---|---|
| `Code.gs` | Google Apps Script web app (sheet setup, locking, `SUMIFS` formulas, append-only writes, forward balance cascade) |
| `app.py` | Flask serverless proxy (`SCRIPT_URL`, `SCRIPT_TOKEN`, `SECRET_KEY`, optional `APP_PASSWORD` via Vercel env vars) |
| `requirements.txt` | `flask`, `requests` |
| `public/index.html` | Single-page responsive PWA (UI, calendar, modal entry forms, KPI math) |
| `public/sw.js` | Service worker (`CACHE = 'finance-v3'`, network-first shell caching for `/index.html`, `/manifest.json`) |
| `public/manifest.json` | Web app manifest + `icon-192.png` / `icon-512.png` |

**API Routes (`app.py`):**
`GET /` → `/index.html` · `POST /api/login` · `GET /api/data?month=MMM-YYYY` · `POST /api/transaction` · `POST /api/commitment` · `POST /api/account` · `POST /api/budget` · `POST /api/annual` · `POST /api/fund`

---

## 2. Google Sheets Structure

### Master Tabs (5 tabs; `goals` dropped)

| Sheet | Columns | Notes |
|---|---|---|
| `Accounts` | `Bank name \| Opening balance \| Type` | `Type`: `Bank` or `Card`; seed balances for the first month |
| `Budget` | `Category \| Sub-Category \| Amount \| Group` | Sub-category wise budgets; `Group`: `Expense`, `Income`, `Loan`, or `Other` |
| `Annual commitments` | `Category \| Sub-Category \| Amount` | Copied automatically into new monthly tabs; hidden from calendar |
| `Sinking funds` | `Sinking fund \| Total amount available \| Holding Bank` | Updated in place on each entry (not appended as new rows) |
| `Savings schemes` | `Savings scheme name \| Total amount available` | Updated in place on each entry (not appended as new rows) |

### Monthly Tabs (`MMM-YYYY`, e.g. `Dec-2026`, `Jan-2027`)

Rows `1–6` are frozen:
* **Row 1:** Month key + `Last Synced` timestamp (`Asia/Kolkata`)
* **Rows 2–3 (`A2:K3`):** Live `SUMIFS` summary strip (`Income`, `Budget`, `Expense`, `Saved`, `Reserved`, `Loan paid`, `Loan`, `CC`, `Remaining`, `Card spend`, `Check`)
* **Rows 5–6:** Section labels and column headers
* **Three side-by-side data tables starting at row `7`** (blank spacer columns `L` and `R`):

| Block | Range | Columns | Behavior |
|---|---|---|---|
| **Transactions** | `A7:K` | `ID \| Date \| Type \| Category \| Sub-Category \| Amount \| From \| To \| Reserved Fund \| Paid by Reserved \| Note` | Append-only (no edit/delete); `ID` guards against duplicate retries |
| **Commitments** | `M7:Q` | `Category \| Sub-Category \| Amount \| Due Date \| Source` | `Annual` copied on sheet creation (no due date) + `Unique` added from app (with due date). No Paid/Unpaid marks |
| **Account Balances** | `S7:U` | `Account \| Opening Balance \| Closing Balance` | Opening pulls from previous month's Closing; `Closing` uses live `SUMIFS`; back-dated writes cascade forward |

---

## 3. Core Accounting & Save Rules

* **Append-only:** No in-app edit or delete.
* **Auto-reload after save *(new)*:** After any save succeeds (transaction, unique commitment, account, budget, annual commitment, or fund), reload the page automatically (`location.reload()`). Keep the active month in URL query (`?month=MMM-YYYY`) or `sessionStorage` so reloading lands back on the viewed month instead of resetting to the current month.
* **Dynamic setup:** Accounts, categories/sub-categories, annual commitments, sinking funds, and savings schemes are added from the app (`Allocations`), not hardcoded.
* **Regular calendar month (no 20th–19th CC cycle shift):** Transactions save in the tab matching their own date. Credit card spend is computed directly in `index.html` for that month.
* **Loan & Credit Card Bill:** `Type = Transfer` with `To = Loan` or `To = Credit` (or a `Card` account name). No separate `"Credit card bill"` category.
* **Reserved-fund spending (Model A — draft default):** Writing a reserved-funded payment appends **2 rows**:
  1. `Transfer` from `<Fund>` → `<Holding Bank>` (`Reserved Fund = <Fund>`, `Paid by Reserved = Yes`)
  2. `Expense` (or `Transfer` to `Loan`/`Credit`) from `<Holding Bank>` (`Paid by Reserved = Yes`)
  * Deducts from `Sinking funds` in place; excluded from monthly `Remaining` (already counted when moved to `Reserved`).
  * Under Model A, bank `Closing Balance` matches the actual bank balance; spendable cash on the app card is `Closing − Reserved held`.
* **Status / reconciliation (`#msg`):** Shows `Loading…` while fetching, `Saving` while posting, error text (red) on failure, `Some are pending` (amber) if `Remaining < 0` or `Expense + Saved + Reserved + Loan/CC (acct) + Remaining` differs from `Income` by more than `₹1`, otherwise blank.

---

## 4. KPIs Shown in the App

### Accounts Cards (3 cards in the 9-card summary block)
* **Bank account:** Spendable balance (`Closing − Reserved held in bank`) | Sub: `<Closing> · <Reserved> res`
* **Card account:** Current month card spend (`Expense`, `From = <Card>`) | Sub: `<Closing> bal`

### KPI Cards (6 cards in the 9-card summary block)

| Position (Mobile/Tablet 3×2) | Label | Main Value | Sub Line |
|---|---|---|---|
| `1,1` | **Budget** | Sum of `Budget` sheet `Amount` where `Group = Expense` | — |
| `1,2` | **Expense** | Month `Expense` rows where `Paid by Reserved ≠ Yes` | — |
| `2,1` | **Saved** | Month `Save` rows | — |
| `2,2` | **Reserved** | Month `Reserved` rows | — |
| `3,1` | **Loan paid** | `Loan + CC` (account + reserved transfers) | `loan ₹X · CC ₹Y` |
| `3,2` | **Remaining** | `Income − (Expense + Saved + Reserved + Loan/CC from acct)` | — *(red if `< 0`)* |

---

## 5. App Layout & Responsive Behavior

**Single-page sections:**
1. **Top bar:** `Finance`, active month label, `‹` / `Today` / `›` month navigation
2. **Summary block (9 cards total) + Finance Calendar:**
   * **Mobile & Tablet (`< 1024px`):** Stacked — Accounts row (1–3 columns) → 3×2 KPI grid → Finance Calendar
   * **Desktop (`≥ 1024px`) *(new)*:** Side-by-side 2-column layout:
     * **Left side:** All 9 cards (3 account cards + 6 KPI cards) aligned vertically in one column (`~260–300px` rail)
     * **Right side:** Finance Calendar (`1fr`, taking the remaining width)
3. **Finance Calendar:** Shows all transactions (`Income`, `Expense`, `Transfer`, `Save`, `Reserved`) + `Unique` commitments only (`Annual` excluded). Tapping any date opens a read-only day log + 4-tab add form: **`Expense | Income | Transfer | Commitment`** *(Transfer has `From account | From reserved`; `From reserved` limits destinations to `Account | Loan`)*
4. **Budget vs expense:** Expandable category progress bars (spent vs. sub-category budget sum) with sub-category breakdown
5. **Allocations:** Collapsible sections for `Budget (categories)` (inline budget updates + add form), `Annual commitments`, `Savings schemes`, `Sinking funds`, and `Accounts`

**Breakpoints (`public/index.html`):**

| Viewport | Container | Cards & Calendar | Allocations | Modal |
|---|---|---|---|---|
| **Mobile** (`< 768px`) | `max-width: 560px` | Stacked; Calendar cells `min-height: 58px`, short amounts (`₹2.5k`) + color dots | Single column stacked | Bottom sheet drawer |
| **Tablet** (`768px – 1023px`) | `max-width: 980px` | Stacked; Calendar cells `min-height: 94px`, full `₹` amounts + up to 2 pills (`+N more`) | 2 columns (Budget + Annual \| Savings + Sinking + Accounts) | Centered dialog |
| **Desktop** (`≥ 1024px`) | `max-width: 1240px` | **Split *(new)*:** 9 cards vertical on left · Calendar on right (`min-height: 110px`, full `₹` amounts + pills) | 2 columns | Centered dialog |

*(Theme defaults to `light`; `dark` and `system` CSS tokens are built in via `localStorage` key `finance-theme`, though there is no in-app toggle button yet.)*

---

## 6. Pending Decisions Before Cutover

* **Reserved bank balance:** Keep **Model A** (bank closing = statement balance) or switch to **Model B** (bank closing = spendable cash only).
* **Exact naming:** Confirm whether the card account name in `Accounts` is `Credit` or `Credit card` (and exact `To = Loan`).
* **Secrets:** Move `SCRIPT_URL` / `SCRIPT_TOKEN` to Vercel env vars + Apps Script Properties (and rotate the old token), or keep hardcoded in a private repo.
* **Data cutover:** Start fresh from `Dec-2026` (leaving old tabs archived) or run a one-time migration script.
* **Pending code updates:** Apply **auto-reload on save** (with `?month=` / `sessionStorage` retention) and **desktop vertical 9-card rail + right calendar** to `public/index.html` when generating the final build.
* **Cache bump:** Increment `CACHE` in `public/sw.js` after every `public/index.html` deploy.
