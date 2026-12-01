# Shared Home Actor Dispatch

The public integration boundary is in `module.routine`:

```python
policy = home_actor_policy(config, actor)
report = invoke_home_actor(config, actor, device,
                           progress=saved_state, checkpoint=save_state)
```

`progress` and `checkpoint` are keyword-only. CLI calls must use the named
arguments above, not positional fourth and fifth arguments.

`actor` is `home_food`, `home_production`, or `home_farm`. Bind CLI config to
`DailyRoutine`. Policies use generated PascalCase config fields. Disabled calls
return `home_actor_disabled` without invoking an actor or a device method.

The caller holds the shared routine ledger lock, supplies detached raw actor
state, and persists each checkpoint synchronously. The helper validates policy,
maps native arguments, checks callback acknowledgement, and returns the native
receipt unchanged. It does not own ADB, lifecycle, recovery, or ledger storage.

## Native Mappings

- Food: `FoodConfig(automatic_refill=MaxUnits > 0, target_satiety=TargetSatiety,
  food_reserve_per_item=FoodReserve, max_units=MaxUnits, max_stack=MaxUnits,
  allowed_items=("bread",), max_actions=1)`. Zero units selects observation only,
  with automatic refill off and inert positive internal limits. No consumption
  is authorized by zero; navigation remains actor-owned.
- Production: `settings={"queues": [{"building": "cooking", "recipe": BISCUIT,
  "quantity": TargetCycles}], "material_reserve": MaterialReserve,
  "max_material": MaxMaterial, "max_output": MaxOutput,
  "product_target": TargetStock}`. TargetStock defaults to 20: observed owned
  product at or above the target stops new starts, not collection. Zero cycle
  target gives an empty queue. These are native snake_case keys, not the config
  dictionary.
- Farm: `settings={"queues": [{"seed": "wheat", "quantity": TargetSeeds}],
  "material_reserve": MaterialReserve, "max_per_period": MaxPerPeriod,
  "period_id": current_daily_reset_period}`. TargetSeeds is a per-deposit batch
  in 1..16, not the daily total. MaxPerPeriod is the daily charged cap in 0..1000.
  Only an observed empty queue can be replenished; the actor retains cumulative
  daily charges across retries. Zero limit gives an empty queue, with an inert
  native limit of one.

All three config groups are opt-in and shared between daily and weekly. The
routine runs recurring upkeep in the daily task in food, farm, production order,
before orders. In-flight state must be reconciled before generic recovery. A
native completed step is not completion of recurring upkeep: its due time keeps
the daily routine pending, even with 100 activity points. Material shortages,
unverified queues and future production remain pending, never fabricated stock.

Scheduled dispatch saves its last safe native receipt and policy separately in
`home_upkeep:<actor>`. At a shorter sibling actor's deadline it reuses this
receipt without input or new metrics until its own future `next_run`. A policy
change, raw actor checkpoint change (including CLI work), expired deadline, or
in-flight intent forces native dispatch. The raw actor state is never replaced
by this scheduling cache. New observations without input also receive a raw
checkpoint, so their due time survives process restarts.

Food returns to world itself. Production and farm leave their recognized panel
open; scheduled dispatch preserves the native receipt, then calls the shared
guarded recovery route only when no in-flight intent remains. CLI may preserve
the native final page. Never recover an unresolved intent or quantity modal.
