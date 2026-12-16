# Dashboard layout preferences

- Group related explanations, settings, and controls with the section they govern. When moving a concept, also move its editor, help text, and related controls; inspect the whole section rather than moving only the text explicitly quoted.
- Monthly spending progress owns planned income, budget targets, savings allocation, budget assumptions, transfer-review caveats, and the collapsed “Edit income and targets” editor.
- Spending guide focuses on category spending comparisons and expense drill-downs. Keep budget configuration in Monthly spending progress.
- Avoid redundant sections and implementation details in the user interface.
- Investing, Spending, Stocks and Accounts share a single responsive frame, horizontal insets and section-navigation grid. Change those dimensions in the shared Hub Finance styles for all three tabs. Keep individual views within the common grid.
- Use spare viewport space for visible primary information. Spending Overview opens with monthly progress and category breakdown together. Patterns starts with the trend and recurring totals. Keep the month picker in a consistent title-row position across Spending. Use disclosures for secondary records and editors.

- Transactions & payments and its first subsection, Payments/Expenses to resolve, start expanded.
- Prefer compact comparison rows and small inline name editors over bulky cards or pie charts for account breakdowns. Keep related short exposure breakdowns side by side on desktop and stacked on mobile.

- All comparison/progress bars use labels and values above a full-width bar, never a label column that takes width away from the bar. Keep account cash, total with currency units, and daily change on the same compact line.
- Keep supporting copy minimal. Prefer concise labels and hover context over repeated gray paragraphs; retain material coverage/estimate distinctions.
- Investment actions must concern connected holdings and include concrete sub-steps. Data-quality, classification and missing-account issues belong in Accounts. Share-count examples must be calculated locally from explicit hypothetical target weights and saved positions, not invented by the model.
- Never perform network I/O on page-render paths or while holding database write transactions. Preserve saved values on refresh failures; keep credentials out of backups and diagnostics.

- Portfolio cash is a smaller adjacent statistic; Biggest movers stay inline in the default portfolio view; By account has a separate screen. Monthly Spending opens to progress; posted totals, budget explanations and editors remain reachable through collapsed disclosures. Investment recommendations sit above Explore your portfolio, with inline topic-specific assessment and visible actions. Avoid disclosure nesting for explanations and feedback.
- Recommendation items are individually collapsed by default in one list; assessments remain inline. Omit the goals/context editor here. Bold the suggested action; use five AI outlook levels separately from sourced analyst views. Keep strategic allocation recommendations separate from event-specific news actions.

- Business areas groups all technology subsectors into one Technology parent bar, expanded by default. Children replace standalone tech rows, use whole-portfolio percentages, and include small tech slices otherwise hidden in Other.

- Business areas now uses a parent-category donut on the left and selected parent/subcategory bars on the right. Hover previews, click/tap pins, keyboard focus previews; mobile stacks the panels. Preserve whole-portfolio denominators and explain fund-specific unresolved portions inline.

- Spending guide uses the same donut/linked-detail layout. Keep budget-used bars distinct from spending-share slices, retain lazy expense editing, and show unallocated category reimbursements separately from subcategory expenses.

- Both donut charts show persistent leader-line labels with parent names and percentages; avoid overlapping labels, preserve hover/pin controls, and keep zero-size categories out of the pie.

- Chart callouts anchor inside their own slice and leave radially before routing outside the circle. Verify crowded small slices, not only evenly sized demo data.


- Pie slices and pointer labels preview on hover/focus and pin on click. Do not render a redundant parent-category legend beneath either chart. The Spending Overview chart omits zero-size slices. Reimbursements stay reflected in the totals, and category settings remain in the budget editor.
- Main financial totals use the shared `explain` macro and load contributors only when opened. Explanations must reconcile to the displayed number and preserve its account, month and currency scope.
- Follow [Home Hub's latency and memory guide](../home-hub/docs/design/PERFORMANCE.md) when changing page loads, caching or background jobs.
- Navigation uses one document, not iframes. Register page-level listeners, timers and observers with `Finance.page` so navigation cleans them up. Use its scoped fetch and `Finance.reload()` for refreshes. Mutation responses and database revision changes invalidate tab caches.
- Reference static assets with `asset_url()` for content fingerprints. Shared UI components belong in canonical sibling Hub theme modules and shared Finance macros; `ui.css` is generated. Page CSS owns content layout only.

- Business-area subcategories expand into asset contributions, collapsed by default. Contributions must sum to the subcategory and distinguish direct positions, fund sector allocations, and identified holdings through funds.

- Shared Melee UI structure and source-track transitions are documented in sibling `home-hub/docs/design/FEATURE-SCREENS.md`. Financial lists use Event Match, configuration uses Options. Edit canonical Hub theme files and rebuild; preserve Finance.page cleanup, calculations, data coverage and app state. Phone section navigation uses the picker.

- UI work must read sibling `home-hub/docs/design/COMPONENTS.md` and current design/workflow documents. Investing, Spending, Stocks and Accounts mount through the same HubFinanceShell; shared geometry belongs only in canonical finance-shell.css. Page-specific CSS owns content, not outer layout. Compare all four routes at identical desktop/phone sizes before completion. Current owner map and validation live in IMPLEMENTATION.md / VALIDATION.md; archived rules are not active instructions.

## Home Hub embedding

Follow [the persistent-app contract](../home-hub/docs/design/PERSISTENT-APP.md) for navigation and script changes. Hub mounts this frontend in a scoped DOM workspace with one shared graphics runtime; standalone entrypoints still work. Preserve lexical document/window/location/history use, original forms, drafts and page lifetimes. Never introduce global-only document assumptions, eval, feature iframes or extra renderers. Rebuild shared sources from Home Hub and verify both mounted and standalone navigation.
