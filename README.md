# Local Finance Dashboard

A local Flask/SQLite dashboard that fetches transactions through Plaid for multiple institutions, subject to your Plaid application's access and account eligibility.

## Run

    ./setup.sh
    ./finance.sh

Set `PLAID_CLIENT_ID`, `PLAID_SECRET`, and `PLAID_ENV` in this project's `.env`. A home `~/.env` is also supported as a fallback; environment variables and project settings take precedence.

The launcher syncs every connected institution, then opens http://127.0.0.1:8766. The dashboard offers account filtering and each institution's last successful sync and errors. Fetching runs on launch, not on a background schedule. Restart `./finance.sh` to fetch new data. Ctrl+C stops the dashboard.

## Add an institution

1. Open **Connected accounts** in the dashboard.
2. Click **Add institution**, search for the provider in Plaid, and authorize the accounts you want to share.
3. Repeat for each institution, then restart `./finance.sh` to fetch their transactions. Initial Plaid history may take time to become available; run it again if the first sync is empty.

Alternatively, run `.venv/bin/python connect_plaid.py` and open http://127.0.0.1:8765.

Use **Reconnect** for an existing connection when Plaid requests renewed authentication. This preserves its token and sync cursor. Adding the same accounts again as a new connection can duplicate transactions, so use Reconnect instead.

For Schwab, use a desktop browser and allow bank sign-in popups. Plaid application approval for Schwab may be required separately from having valid API credentials. This desktop Link flow does not require a redirect URL. See https://plaid.com/docs/link/oauth/.

## Data and migration

Existing `state/plaid_item.json`, `state/cursor.json`, and legacy transactions are preserved. New connections are stored atomically with owner-only permissions in `state/plaid_items.json`. Legacy sync progress is adopted on the first successful sync; subsequent per-institution cursors are stored in SQLite alongside transactions in a single database commit. Failed institutions do not prevent others from syncing. Concurrent sync launches are serialized.

Keep the entire `state/` directory private. Back up `state/finance.db` before moving or resetting data. Do not reuse these state files with a different Plaid environment.

## Scope

Plaid product availability depends on your configuration and institution. The institution's advertised product coverage does not guarantee every account subtype will return transaction data.

Existing `rules.json` exclusions are retained. Configured brokerage transfers are excluded in either direction using `own_brokerage_transfers` rules. Historical records are reclassified on every sync. Transfers now default to internal; use transaction overrides for external payments. Ordinary peer-to-peer Venmo payments should not all be excluded as internal transfers.

## Tests

    .venv/bin/python -m unittest test_tracker -v

Tests use temporary databases and mocked Plaid responses; they do not call Plaid or modify personal data.

## Spending guide

The spending guide uses all accounts, even when the transaction dashboard is filtered to one account. Defaults allocate 80% of planned take-home income to spending and reserve 20% for savings or extra debt payments. Edit income and category percentages in the dashboard. Automatic income is the median of the three preceding calendar months of Plaid INCOME_WAGES / INCOME_SALARY deposits; bonuses and missing data can still affect this estimate, so check it or enter a manual baseline. Month-to-date spending is compared with full-month limits. Headroom is not measured savings.

Transfers default to internal exclusions, except recognized taxes and cash withdrawals. Use the review table to count external payments as expenses, exclude transfers, or restore automatic treatment. Overrides persist across syncs. Review assumed transfers, especially payments through Venmo, before relying on the totals.

Expenses use categories only. Previously trip-assigned expenses are migrated once to Entertainment / travel. You can change categories directly in the spending guide; corrections survive sync.

Run all tests with `.venv/bin/python -m unittest discover -v`.

Personal `rules.json` is ignored by Git. For a new checkout, optionally copy `rules.example.json` to `rules.json` and customize exclusions.

## Shared expenses

Incoming Venmo payments can be linked to an original expense in the dashboard. Linked amounts reduce spending in the original purchase month, and are not counted as income. Raw transactions remain unchanged. Unique exact merchant-name matches within seven days are linked automatically. Ambiguous notes need review; each receipt can link to one expense and repayments cannot exceed its amount. Unlinking suppresses future automatic matching for that receipt.

## Investments and Actions

The navigation includes Spending, Investments, and Actions. Existing Schwab/IBKR
connections need investment consent: open Connected accounts, choose Enable
investments, complete Plaid, and then Refresh holdings on Investments. Use Add
investment institution for Fidelity; availability depends on the Plaid app's
Fidelity and Investments access. Investment-only connections do not initialize
spending transaction sync.

Holdings snapshots are private SQLite data. Failed refreshes retain the last
successful snapshot and show an error. Currencies are presented separately;
sector/industry metadata comes from Plaid, and fund look-through is explicitly
unknown. Basic fund-name estimates and optional user-saved estimates identify
S&P 500/China exposure, with unclassified amounts shown. Derivative risk is not
modeled. Allocation scenarios are editable illustrations, not trade instructions.
The local portfolio question helper does not send holdings to an AI provider.

Daily market watch caches BBC Business, Federal Reserve monetary policy, BLS CPI,
and BLS employment headlines. It refreshes on the first visit each UTC day and
checks hourly while open; no background work occurs while the app is stopped.
Publication dates, source links, cached-feed failures and general relevance are
shown. No portfolio data is sent to news publishers.

Actions shows up to five priorities followed by other recommendations, recomputed
from current spending and saved data. Refresh account checks fetches current
account metadata; normal spending refresh also saves available account balances.
Account cleanup requires recent zero-balance deposit-account data plus six months
without observed transactions. The app never closes accounts or places trades.

Run checks with `.venv/bin/python -m unittest discover`.

### AI financial reviews

Set `OPENAI_API_KEY` in `~/.env` or the project `.env`, then restart the server. `OPENAI_REVIEW_MODEL` defaults to `gpt-5.4`. In either tab, use **Recommended action items → Refresh AI review**. One call reviews both spending and investments; results are cached per selected spending month. Page visits and ordinary data refreshes never make paid AI calls. Changed data/context marks the saved assessment stale.

Reviews send seven months of category totals, recorded wages, configured targets, investment exposures, largest ticker positions, anonymized account types and user-entered context to OpenAI's Responses API with `store: false`. Credentials, account IDs/numbers/nicknames, individual payment messages and raw transactions are excluded. Review data and answers are retained locally in SQLite. API billing is separate from ChatGPT. No trades or account changes are made. Failure preserves the previous review; supporting aggregate data can be expanded for each critique. The model has no live news browsing and cannot establish full net worth, investment returns or complete data coverage.

### Focused AI helpers and token budget

- **Spending questions / Portfolio questions:** a free-text question with four months of spending aggregates or a compact portfolio summary plus partial fund overlap. Independent questions do not resend a growing conversation history. Named holdings are retrieved locally, even when outside the top 15.
- **Daily market watch → Explain relevant news:** selects up to three relevant headlines from at most 12 cached sources published in the last 14 days, with portfolio percentages. Links are supplied locally, never invented by the model. Headlines are not full-article evidence or forecasts.
- **Payments/Expenses to resolve → Suggest a category with AI:** inspect/edit the short note before sending. Only that note, amount, receipt date and category list go to OpenAI. Suggestions never write a reimbursement. Use the category in the existing editor, confirm the spending month and save normally. No original-expense match is required.

All calls require an explicit button press. The shared client uses exact-content/model/schema caching, rejects concurrent duplicate requests, uses compact JSON and validates structured responses. Changing the evidence, question, note, model or prompt invalidates its cache. Input/output token counts reported by OpenAI are stored in `llm_usage` and displayed on answers; cached answers use zero additional API tokens. Token ceilings are 450 for payment suggestions, 1,200 for questions, 1,600 for news and 6,000 for full reviews. These are ceilings, not expected usage or dollar estimates. `OPENAI_ASSIST_MODEL` can override the model for focused helpers.

Further token reductions are possible: narrower context, shorter answers, fewer sources or no LLM. Those trade away trend evidence, relevance, nuance or uncertainty. Calculations, source filtering, retrieval, validation, cache lookup and transaction updates stay in Python/JavaScript and use no model tokens. No multi-agent or extra LLM routing calls are used.


### Planning, corrections and progress

- Monthly income and wage baselines share the same posted-income calculation. Expand income reconciliation to inspect deposits and correct wages, other income or transfers. Corrections survive provider refreshes; reset restores provider classification.
- Investments includes a recorded net-worth and liquidity view. Linked balances are counted once, retirement assets are separate, and detected joint accounts require an ownership percentage before inclusion. Add dated manual assets (including owned Shareworks equity) and liabilities for missing coverage. Unsupported currencies and missing balances are omitted with warnings; no FX or tax valuation is invented.
- Emergency, tax, travel and purchase reserves earmark identified accessible cash. They reduce unallocated cash, not net worth. Allocations cannot exceed recorded available cash when saved; later balance changes may create a shortfall. Entries can be edited or archived.
- Recommendation feedback supports Done, Not relevant and Incorrect assumption, plus restoration. Corrections and aggregate wealth/reserve context enter subsequent explicitly requested AI reviews. No paid review runs automatically when saving feedback.
- After editing a transaction category, preview an account-specific exact merchant/description rule for similar and future expenses. Individual edits win; refunds and income are untouched. Rules can be disabled.
- Personal progress compares spending with prior completed months (matching elapsed days for the current month). Category reimbursements are month-based, so daily comparisons are approximate. Completed recommendations can capture a baseline and track a chosen metric; spending follow-up waits for a full subsequent month. Changes are observations, not proof the recommendation caused them.
- Portfolio history separates recorded contributions from estimated gains. Linked Modified Dietz returns appear only when all required intervals are usable; incomplete history is not reconstructed as a return.

Manual valuations, ownership shares, reserves and feedback are stored locally. Set these values yourself where coverage is missing. Recorded net worth is not a claim that all assets, debts or taxes have been captured.


Dashboard organization: income sources live inside Monthly overview; Spending patterns contains recommendations and trend analysis. Spending questions sits above exclusions. Investment recommendations, questions, research and performance history live under Explore your portfolio. Nested disclosures start collapsed on page load; explicit Review links expand their ancestors. Ownership, manual assets and reserves are managed on Accounts. Refresh portfolio also updates account balances. The movement percentage is the available-stock price change divided by current portfolio value, not a complete portfolio return.


Cash correction: linked accounts now use full reported balances, including joint accounts. Cash holdings and total-account snapshots are merged independently so a newer balance refresh cannot erase reported cash. Missing cash is unknown, not zero; retirement cash is tracked separately and credit limits are excluded. Legacy ownership settings no longer affect linked totals. Accounts opens with AI account fixes visible; institutions are collapsed. Account reviews send only institution/type/status/date/cash-availability metadata after an explicit click, with no balances or identifiers. Reviews use short titles and separate issue/action text. Manual-entry data is retained locally, but the manual reserves and ownership UI is removed.


Portfolio web research: Find relevant news replaces the RSS list with an inline, cited portfolio-wide brief. Public holding names/tickers and aggregate exposures go to OpenAI; searches must use public topics only. Research missing classifications searches issuer documents for up to ten securities, sends no amounts or account identifiers, and requires Apply classification before filling unknown asset/region labels. Existing classifications are preserved, and fund sector percentages are never invented. Web searches use the Responses web_search tool and retrieved source URLs are validated before results are saved. Both actions are explicit, cached, and incur API/search charges; no paid searches run on page load. Fidelity Spending requests transactions; Investments requests holdings and does not imply a separate cash field is available.


Automatic classifications: on opening Investments, a background job researches up to 12 still-missing securities per day in batches of four, with an OpenAI API key configured. It sends public names/tickers/types, fills only missing labels, preserves manual edits, and retains issuer source links. Paid API/web search charges apply. A visible status reports failures; uncertain classifications remain unknown. Earnings research is inline and explicit, covers owned stocks with confirmed events in the next 30 days, ranks by portfolio weight plus material developments, and separates analyst consensus from retail sentiment. Companies without verified dates are omitted.

### Local performance and recovery

- Pages render saved data without waiting for providers. Quotes refresh in the background every five minutes while Investments is visible; only its overview is replaced. A manual portfolio refresh also forces new quotes.
- Holdings load ten rows per request and category expense details load when expanded. Report results are reused only within one GET request; edits cannot leave a cross-request report cache stale.
- Independent institution syncs use up to three workers; public quotes use up to eight. Cursor and transaction writes remain atomic per institution. Network fetches do not hold quote/fund/region write transactions open.
- `Accounts → Backup & restore` creates and restores local preference backups. One automatic snapshot per day is retained for 14 days; manual and pre-restore backups are retained. Files are private (`0600`) under `state/backups/`. This backs up preferences and manual valuations, **not** transaction history, credentials, external `rules.json`, or the whole laptop. Download backups to another disk for device-loss recovery. Restore always saves a pre-restore copy first.
- Reviews compare previous advice, collapse unchanged items, and send setup/data gaps to Accounts. Optional allocation examples calculate share reductions locally from saved positions. Targets are illustrative; taxes, liquidity restrictions and current execution prices are not known.

Run `.venv/bin/python scripts/benchmark.py` for offline median page timings. Run `.venv/bin/python -m unittest discover -q` for regression tests.

For browser/layout checks, install Playwright and pngjs in your development environment. Start `.venv/bin/python scripts/visual_fixture.py` (synthetic data, port 8882), then run `node scripts/visual_check.cjs`. Set `CHROME_PATH` to an installed Chromium/Chrome executable if bundled browsers are unavailable. Screenshots remain in ignored `state/visual-checks/`. After inspecting them, `node scripts/visual_check.cjs --update` records exposure baselines; subsequent runs compare them at desktop, tablet and phone widths, and check page overflow, lazy holdings, label/bar alignment and tab reuse. These scripts never call OpenAI or financial providers.

### Fund business allocations

The business-area chart prefers dated issuer allocations, then classifies known underlying holdings without scaling incomplete coverage. Unresolved amounts appear as Unmapped remainder, with a per-fund breakdown and source links. Broad technology is kept broad when no verified sub-sector weights exist. Fund cash in this chart describes fund exposure; it does not increase withdrawable account cash.

State Street allocations for SPY, XLE and BIL are fetched directly without AI charges. Other funds use the configured OpenAI key to search official issuer documents, sending only public fund names/tickers. Validated allocations refresh after 30 days; unsuccessful research retries after a cooldown and preserves prior values. Source dates remain visible. Research happens in the background; reload the investment tab after the first research run completes.

### UI architecture and performance checks

The three tabs share a single document. `static/tabs.js` owns navigation, bounded in-memory page caching, data revisions and page lifetimes. Page scripts use `Finance.page.listen`, `.interval`, `.timeout` and `.cleanup`; their fetch is scoped to the page lifetime. Leaving a tab cancels pending reads and removes observers/listeners. Successful mutations and SQLite/WAL revisions invalidate saved HTML. Disclosures, chart selection and view controls are retained on navigation; changed data discards stale field values. Nothing is persisted to a browser disk cache for financial responses.

`ui_runtime.py` fingerprints static assets by content and reports the local database revision. Use the Jinja `asset_url()` helper for scripts/styles. Shared number controls and chart markup live in `templates/ui.html`; shared styles live in `static/ui.css`. Number explanations are fetched on demand from `/number-details`, using the same reports as the visible totals. Plaid's browser library loads only when starting a connection.

Run `.venv/bin/python scripts/profile_dashboard.py` for an offline, synthetic cProfile report (cold and warm route timings plus response sizes). It neither fetches live data nor sends personal data anywhere. On the small fixture, initial measured warm Spending/Investments requests were ~34/28 ms; after date-format and repeated-schema-check cleanup they were ~31/25 ms under profiling. These are local synthetic measurements, not latency guarantees. The larger gain in tab navigation comes from reusing saved HTML when its database revision is unchanged.

Run `.venv/bin/python scripts/visual_fixture.py`, then `scripts/visual_check.cjs` with your Playwright runtime to check desktop/mobile layout, pie interactions, lazy expense loading, number dialogs and document-preserving tab navigation. `--update` accepts intentional screenshot changes; screenshots/baselines are local ignored files.

For real-use measurements, `/diagnostics/performance` returns bounded in-memory timing counters for page rendering and transaction, quote, classification and fund-allocation jobs. Counters contain only fixed operation names and timings—no account names, request arguments, amounts or API credentials—and reset with the server. They add no paid service or background polling.

## Before committing

Run `sh .githooks/install` once per clone. Install Gitleaks before committing.
The hooks scan staged files and outgoing history. New files are ignored by
default. Review them before adding an exact !/path entry to .gitignore,
including !/parent/ entries for any new directories. Review the staged diff for
private data and locally generated assets before publishing.
