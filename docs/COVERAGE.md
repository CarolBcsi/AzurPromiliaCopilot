# Content Coverage And Release Gates

## Scope And Evidence

This is the P0 coverage inventory, not another stage registry or execution plan.
It does not change `PLAN.md`, configuration, CLI, UI, scheduling, or device state.
The main integration owner wires the API into those surfaces separately.

[`assets/catalogs/content.json`](../assets/catalogs/content.json) contains 47
observed records and 10 explicitly historical candidates: 13 observed
stage/difficulty entries, 20 activity rows, 3 named production buildings, 1
building-navigation tab, 1 selected recipe, and 9 order titles. Eight of the
stage entries have no profile binding. These counts describe the inspected
captures, not the complete game's content or currently unlocked account state.

Observed sources retain the original PNG SHA256, manifest SHA256, capture name,
capture time and client version. Page, tab and difficulty belong to each entry;
null means not applicable or not established, never a guessed selection. No UID,
device serial, original image, private absolute path or account data is bundled.
Two order targets, moon cloth and wolf statue, have report evidence only. They
are NOT presented as captured recipe panels. All historical candidates are
separate entries with pinned table/text-file hashes and revision provenance.

## API Contract

```python
from module.content_catalog import get_by_name, load_catalog

catalog = load_catalog()  # Standard library only; private sources are optional.
stages = catalog.records(kind="stage")
matches = get_by_name(stages[0]["name"], catalog=catalog, difficulty="II")
```

- `load_catalog(path=CATALOG_PATH, *, capture_store=None, report_root=None,
  historical_root=None)` validates the entire document or raises `CatalogError`.
  No environment variable or adjacent private directory is searched by the API.
- Supplying a source root verifies every source of that kind, including manifest
  metadata and original hashes for captures. Missing files, path/symlink escapes
  and mismatches fail loading. Omitted kinds return `integrity="not_checked"`.
  Matching hashes prove consistency, not authenticity or current game state.
- `catalog.records(kind=None, include_historical=False)` returns detached
  descriptors without consulting combat. `catalog.sources` returns detached
  provenance and integrity results. Historical entries are excluded by default.
- `catalog.get_by_name(name, *, kind=None, difficulty=None,
  include_historical=False)` and the module convenience function return a list.
  Matching is exact after NFKC, casefold and whitespace normalization. Names may
  legitimately match several difficulties, aliases or historical candidates;
  callers must disambiguate, not take the first result. No fuzzy matching.
- Each matching profile reference is resolved against
  [`combat.stage_registry()`](../module/combat.py) on EVERY query. The query checks
  stage name, difficulty and mode. Its `binding` reports registry support/reason;
  unknown or mismatched references report unsupported. No cached support status,
  cost, coordinates, control or enable flag is stored in this catalog.
- `authorizes_execution` is always false, even for a supported binding. The
  caller must use the existing combat/config/budget guards. Historical entries
  cannot bind profiles. An observed name or completed activity row proves neither
  a successful APC run nor a calibrated combat profile.
- Entry `id` is a stable APC catalog identifier. `profile_id` is an optional
  reference, not a game ID. Schema 1 requires observed `game_ids={}`; numeric IDs
  are accepted only in explicitly historical candidates. Official current row
  IDs require a future versioned, verified-source extension, not a backfill from
  historical values. Keep recipe family, product, output item and building IDs
  distinct. No current resource version is inferred from capture timestamps.

## Actionable Coverage Matrix

Full-goal release means coverage of all observed, in-scope daily/weekly and home
workflows, with bounded execution for supported unlocked content and explicit
verified reasons/deadlines for locked, exhausted or time-gated content. Reaching
100 activity points, having a name in this catalog, or retaining a historical ID
does NOT satisfy that criterion. Existing profile status remains authoritative
only in the runtime registry; the matrix below lists evidence and remaining work.

| Priority / Surface | Existing evidence and reusable implementation | Smallest next feature | Release acceptance evidence |
| --- | --- | --- | --- |
| P0 / Inventory | 13 stage entries and immutable source references; 8 unbound candidates | Integrate read-only catalog lookup; complete main-device traversal of all daily tabs, crisis difficulties and weekly bosses | Every visible title/difficulty has provenance; list-top/list-bottom or equivalent completion evidence; observed and historical results remain distinguishable |
| P1 / Daily base materials | `stage:daily_silver:ii` binds `daily_silver_ii`; crystal and temper II cards share `daily_catalog` / base-material tab | Calibrate `stage:daily_crystal:ii`, then `stage:daily_temper:ii` using the daily-resource route | Per-stage setup, native-auto battle progression, victory, receipt, return and independent cost/readback evidence; test locked difficulty and insufficient stamina |
| P1 / Other daily tabs | Boss-challenge and equipment-acquisition tabs visible in `daily_catalog` source, but no named entries from those tabs yet | Enumerate names/difficulties on both tabs before adding profiles | Same evidence chain as base materials; tab visibility alone never grants support |
| P1 / Crisis | Herbs II and wind III bind existing profiles; blocked-route II and five other III titles are catalogued without bindings | Finish wind III navigation/victory/settlement calibration; next capture blocked-route II | Registry gates remain in force; correct ticket type/count, result and ticket readback; surprise/time conditions remain separate from normal availability |
| P1 / Weekly remnant | Darkflame I/II have separate entries/profile references; I has claimed-run evidence, II has incomplete evidence | Reuse I flow; obtain native-auto and complete settlement evidence for II; enumerate any additional boss cards | Weekly claim limit verified independently from stamina; setup cannot invent a counter; declined/no-loot results cannot count as claimed rewards |
| P1 / Production | One observed recipe: `recipe:biscuit_small`; 3 named building cards and farming tab | Enumerate cooking All/recovery/battle/survival tabs and workbench/resonance panels; add one order-serving recipe | Selected family and quality/output names, every ingredient, quantity, owned stock, queue identity, duration and collection receipt captured; shortages never trigger substitution/purchase |
| P1 / Orders | 9 observed order names; report-backed moon cloth/wolf statue distinguished from screenshots | Join one verified recipe to a real order deficit before adding a general production planner | Submitted item/count and inventory debit verified; order progress reread; source order refreshed before spending |
| P1 / Daily/weekly activity | All 11 daily and 9 weekly names indexed from originals; weekly report also retained | Connect manufacturing, stamina and remnant deficits to existing actors; preserve full inventory separately from goal fast path | Every in-scope row is supported, time-gated, exhausted or explicitly awaiting a named feature; completion requires current post-action progress and reward receipts |
| P1 / Recurring home | Existing food/farm/production actors and durable intents; no new actor is implemented here | Extend one-unit production to another captured recipe, preserving actor recovery contract | Resume across interrupted starts/claims without duplicate spend; independently verified stocks, reserves and next-run deadlines; 100 activity does not stop required upkeep |
| P2 / Unimplemented activity actors | Upgrade, capture, duel, random-chest and boss/variant objectives are visible catalog rows | Implement one bounded actor at a time, with its own UI and spend policy | Full-goal release cannot silently skip these as done; explicit user scope exclusions must be reported, not counted as coverage |
| P1 / Existing reward surfaces | Mail, sign-in, monthly-card and battle-pass actors are outside this catalog's content expansion | Main integration keeps their regression tests and scheduler wiring | Claim receipts, no-purchase behavior, reset/restart and recurring schedule tests pass alongside expanded content |

The latest inventory report referenced here is
`runs/20261201T101123-536723Z-oz0vbafg.json`: weekly activity was 80/100, orders
4/5. Its outstanding order quantities were wind chime 0/5, dust brick 0/70,
peach-lychee 0/200, wood carving 0/7, eggs 107/200, wolf statue 0/20 and moon
cloth 1/17. These are timestamped observations, not live stock or recipe costs.
The daily full traversal is `runs/20261201T065320-359121Z-yydk5d8t.json`;
`runs/20261201T102652-477714Z-88l25ar5.json` instead uses the 100-point goal fast
path and is not evidence that the full daily list was traversed.

## Metadata Work That Can Be Reused

Current official Lua evidence lives in the data repo's
`output/raw-3292500-complete/raw-index.json`. Locate modules by `lua.module_path`
and `bundle_id`, then verify their referenced blob hashes. Numbers below are
bundle IDs, NOT stage, recipe or item IDs. These modules expose schemas and
accessor constants, not decoded native table rows or localized row values.

| Family | Official unpacked module | Fields / join to preserve |
| --- | --- | --- |
| Daily | `configShell/chs/dungeon_material_shell.lua` (465), diff/tag/type (464/466/467) | `id`, `name`, `type`, `diff`, `dungeonId`, visibility/unlock, scalar `stamina`; type to tag |
| Crisis | `dungeon_crisiscrusade_info_shell.lua` (448), `dungeon_crisiscrusade_shell.lua` (449), surprise (450); `src/ui/configTpl/dungeonCrisisCrusadeTpl.lua` (1475) | Difficulty, dungeon ID, show/unlock; numeric-list `stamina` read via `getConsumeType` / `getConsumeNum` |
| Weekly | `configShell/chs/dungeon_weekly_shell.lua` (477) | `dungeongroup`, difficulty, dungeon ID, unlock and composite-list `stamina`; do not reuse scalar daily parser |
| Buildings | `home_building_group_shell.lua` (648), production (651), building (653), type (654) | Building/group IDs, production group, tabs, queue count, labor and `productListype` |
| Products | `products_shell.lua` (878); `src/ui/configTpl/productsTpl.lua` (1698) | Product ID, reward triples, group, ingredient triples/alternatives, unlock, time, limits; `getIdsByGroup`, `getTplByReward` |
| Cooking | `products_multi_quality_shell.lua` (877); `productsMultiQualityTpl.lua` (1697); `moduleProductFormulaCookNew.lua` (3461) | Family ID/name -> grade -> product ID -> reward item ID/name; calculated and uncalculated ingredient groups |
| Ingredients | `products_material_group_shell.lua` (876), `food_material_group_shell.lua` (519), `common_item_shell.lua` (421) | Material alternatives, included items, item identity and localized names |

All abbreviated shell paths above use `configShell/chs/`. Abbreviated configTpl
paths use `src/ui/configTpl/`; the cooking UI module uses `src/ui/pages/product/`.
The data projector currently omits daily/crisis/weekly-specific and production
tables; APC's metadata loader accepts only items/stages/rewards/icons. Extend
both contracts when verified rows exist. This catalog is not that decoder.

Historical `PotRooms/AzurPromiliaData@422f7d9` provides matching candidates:

| Candidate | Historical product -> output item | Treatment |
| --- | --- | --- |
| Dust brick | `120001 -> 351000` | Match against the selected current recipe panel; old material/time values are not copied |
| Moon cloth | `170003 -> 313013` | Same; current order observation does not establish a recipe ID |
| Wood carving | `180001 -> 1200001` | Same; current order title is evidence of demand only |
| Small/medium/large/luxury/supreme biscuit | `910141..910145 -> 355140..355144` | Separate candidates; current selected small biscuit has a quality-prefixed name |
| Workbench / cooking pot level 1 | Building `10000` / `100011`, groups `1000` / `10001` | Historical names/IDs only; no claimed current building identity |

The historical multi-quality schema uses `productRarity/productGroup/needMaterial`;
current accessors expose family-level `calculateNeedMaterial`,
`uncalculateNeedMaterial` and grade-to-product mappings. Historical lookup cannot
repair the missing current VString/native table data. Do not copy those rows
into observed records or map the actor's internal `bread` key to an official ID.

## Verification

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_content_catalog.py
```

Synthetic tests always cover malformed/duplicate data, provenance separation,
name ambiguity, query-time registry changes, unverified profiles, source
absence, hash mismatch and path escapes. Optional tests verify existing private
captures (`APC_CAPTURE_STORE`), local run reports and historical files
(`APC_HISTORICAL_DATA`) when present. They never invoke ADB, OCR, services, Lua,
game execution, or capture generation. Missing private fixtures skip only those
integration checks; matching fixture hashes do not assert gameplay success.

Release acceptance remains with the main owner: CLI/docs/UI wiring, generated
configuration, actor scheduling, resource budgets, restart recovery and the
main-device calibration evidence are intentionally outside these four files.
