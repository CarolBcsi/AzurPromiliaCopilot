**| English | [简体中文](FEATURES.md) |**

# APC feature reference

What each task does, which setting decides, and whether it is on by default, in the order of the menu on the left. For a short overview see the [README](../README_en.md#features), for setup the [installation guide](INSTALL.md) (Chinese), for technical details the [development plan](PLAN.md) (Chinese).

<<<<<<< HEAD
- **Commissions**: Daily Commissions, 往厄残影 and Crisis are on by default (they spend stamina and the free weekly keys only, never premium currency or stamina purchases). Daily Commissions to spend stamina (supports **up to 3x multi-stamina chest claims** (3x by default: the same stamina buys the same drops in a third of the fights; it steps down when stamina or the day's run limit is short, and can be set to 1x / 2x in Daily Commissions settings; the next visit waits for the stamina of all of them) while keeping weekly quest counters safely at 1x; stage and difficulty of your choice, chained with play again; the stage defaults to Auto: always the stage of what the growth plan lacks most, e.g. 结晶萃取 while the characters are short of experience, automatically stepping down to the highest unlocked lower difficulty whenever a lower-tier exclusive prerequisite material [such as `普通的灵粹` on `千锤百炼 I / II`] blocks gear upgrades, the next one once that is there, with the reason in the log, and 银光闪闪 when the plan lacks nothing; automatically triggers `Grow` once stamina runs complete so newly farmed materials are spent right away). Before entering, the team member of a chosen slot is put on the field; a fight that deals no damage for two minutes is left, one loss at a difficulty never won, or two in a row at one the team won before, lowers it by one (the number of losses is configurable), and when every difficulty is lost another stage of the same tab is used, so the day's stamina is spent; with Highest unlocked a lost difficulty waits until the team is stronger (levels, 灵子, kibo, gear, 星赐) or 14 days, a difficulty you chose is tried again the next day. A weekly plan first runs the 5 武备获取, 5 基础材料 and 5 主线委托 commissions the battle pass asks for (主线委托 replays the cleared stage 1-1 by default; not once the battle pass is at its last level). Weekly Remnant rewards: by default the boss whose star rank material the growth plan lacks, at the highest difficulty the team wins, clearing it first to open the next one, one lower after a loss. Crisis: by default the highest tier the team wins, stages never cleared first, every key held is spent within the week with at least one kept for each day (choose fixed runs to save them), and 异辉晶钥石 for the limited-time surprise stages; a fixed stage and a number of runs a day can be set instead. When Weekly Remnant is enabled and claims remain, Daily Commissions reserves stamina for one weekly reward. Cleared stages use the game's own auto battle; a stage never cleared has no auto battle, so APC fights it by hand (now with red/gold telegraph evade & counter detection, multi-bar boss active-layer HP tracking & true HP-lock ultimate holdback, Phase-2 hidden-bar break-gauge & elemental-mark burst scheduling, and declarative YAML combat rotations): a look at the screen about every 0.25 s and one input a look, playing each member by its own skills from game data, leaving after the first clear (no chest, no stamina) and running it again with auto battle for the chest; boss intros are skipped.
- **日渡尘影**: clears 塑流圜影, 恒溯圜影 and 汐变圜影 stage by stage (off by default). 日渡尘影 has no auto battle, so APC fights by hand, with a perfect dodge at an enemy's red wind-up ring / cross and the kibo joint attack (星结合击) when its button shows; a lost stage ends the day and is tried again the next day. 恒溯圜影 and 汐变圜影 take two teams with no member in common: team 1 is the active squad (only read, never edited), team 2 is the combat preset set by TeamSet to the strongest trio without team 1's members, and each stage puts each team in the room whose recommended elements it has; the growth squads are never edited. Before TeamSet has run, the stage keeps the two teams it has and fills an empty one from preset 01 / 02 (presets are never edited). While 汐变圜影 is open, the second team joins the growth plan. Claims first-clear and star milestone rewards (75 秘虹晶 every 3 stars), fights the lowest stage short of three stars again once a day, and a stage that gained nothing twice waits for the team to level up or two days. Never spends stamina or premium currency.
- **Main quest first clears and three stars** (`MainQuestClear`, on by default): starts with the earliest stage not cleared (the game gives no auto battle there, APC fights by hand; the clear earns the stars and unlocks the next stage), then fights it again with auto battle to take its free first chest; cleared stages missing stars come after, most crystals first (their chest is left). The three star conditions and rewards come from the game data (complete / nobody down / within 90 s, the third star 50-60 crystals); a stage more than 5 levels above the team waits, and a stage lost or won without a new star waits until the team level grows. No stamina spent.
- **Training** (`Training`, on by default): plays the combat lessons of Training in Commissions: reads each step of the lesson's goal line (top left) and does it (switch for the entry / exit skill, skills, the joint attack at the stance gauge, walking to the teleport circle and its 下一阶段, 结束教程 at the end), then claims the star chests of the tab (5 crystals a star). Trial teams, nothing spent; a lesson it cannot do is recorded and skipped for a later version. Switching, dodging, joint attacks and walking to a dungeon marker are reusable combat moves for other fights. 角色训练 (character lessons) finds each card by the character's name, skips those with the CLEAR ribbon and does the character's own moves the steps ask for (heavy and charged attacks, a held guard, attacking while walking, the skill before a charge).
- **Astraxiom offering** (`Oculus`, on by default): when the exploration panel shows more Astraxiom than at the last offering, walks to a star vein node of the region, 织补星律, submits all; each level pays at once (10 levels in Sprout Valley, 7 in Fris: 425 crystals + 215,000 coins); a region with every level paid is not visited again. Spends nothing but the Astraxiom.
- **Field fights never attack a kibo**: open-world combat uses the same per-character kit controller as manual stages (preserving learned team cooldowns across fights, choosing the main dealer by the elite's element, reading HP ratios cleanly past centered digits, skipping KO'd gray side portraits without dead taps, tracking active colored layers across multi-bar World Bosses without false HP-lock burst suppression, ignoring bystander mob bars during boss fights to prevent arena leash resets, and skipping diagnostic HUD OCR by default to maintain ~0.20 s cadence — live 音霸蛙 cleared in 17.4 s); APC only answers enemies that fight it (an HP bar, the COMBO counter, the game's own auto battle) and never starts a fight; a kibo (its name plate) next to a fight releases attacks and is run away from first, a fight it stays next to is left; within 40 m of a special kibo (异色 / 星彩 / 珍迹) no attack input is made at all across every open-world task. Opt-in `WorldFight.CatchBoss` (default off) supports two-stage `catch_hp` weakening + purple/gold boss Star-link throws (strictly excluding `1000091 幻彩`), aborting with zero attacks and saving a masked screenshot if a `异色`/`星彩`/`珍迹` boss appears. The card Kibo → Special Kibo decides what to do with enemies that cannot be told apart: a flash kibo most likely shows its plain name, so only enemy groups the game data marks as unable to spawn a special kibo count as ordinary. Default: fight as usual; with Strict APC attacks nothing else and runs away when attacked: Field Elites and the particle sweep are skipped for the day, the story stops at a fight in the open world, chests, puzzles and minigames guarded by enemies are skipped, and the log names the setting (the scarecrow and mole minigames are not covered yet). The wild and camp spots of the kibo farm do not look at the setting, they always use star-link cards only; the boss of a route has to be weakened before it can be caught and follows the setting.
- **Element particle sweep** (`ParticleFarm`, off by default): reads the nine element particles from the homestead's 元素石炉 (the 拥有数量 of all nine recipe cards, with the material picker as a second reading of earth / water / fire / wind / ice; nothing is crafted), weights each element by how far it is from its target (auto: all nine with the scarcest first, or your own choice; the target is the hold limit by default, estimated as 6000 or the highest amount rounded up to a thousand, or a fixed number), works out from the game's drop tables which particles every wild kibo camp on 新芽山谷 and 弗利斯城邦 drops and how many, plans legs from the teleports and runs them by weighted particles per minute; camps beaten on the way count, cleared camps come back after 10 minutes; a map's big-map scan for special kibo is reused for 30 minutes, and the time limit counts from the first leg. It can switch to the strongest trio and back. It stops on its time limit, at the targets or when the team is low, reads the particles again, and shows progress, the scarcest element and today's gain on the dashboard. 异色 / 星彩 / 珍迹 kibo: the big map is scanned when each map starts and every 30 minutes, camps within 50 m are skipped, and no input is made within 40 m during a fight; at a planned camp only plates whose tag names that camp's species (from the game data, one misread character tolerated) are fought, untagged plates only within the camp's 8 m spawn corridor, any other kibo's plate pauses the fight, and a 异色 / 珍迹 kibo coming near ends the camp at once, mid-fight too; no star-link cards, no currency spent. While the amounts cannot be read (no 元素石炉), the last amounts read weight the elements (evenly if there are none), and it farms once a day.
- **Stamina potions**: expiring 凝萃原初水滴 are used before they vanish, 原初水滴 can be used when stamina runs short, with a reserve and a daily limit.
- **Trial of the Stars** (`WorldTrial`, off by default): plays 群星的试炼 (side quests at 星识 25 / 50 / 60 / 70 / 75) once your level allows, which unlocks higher map levels: tracks the quest, walks to the entrance, taps 进入试炼 and fights the dungeon by hand following its goal line (no stamina). Finishing a trial raises the map level by itself (·一: 新芽山谷 II; ·二: 新芽山谷 and 弗利斯城邦 III, wild enemies up to Lv.70 / 80, bosses stronger too); APC puts each map back at the level you set (default: the level it had before), also after a crash and restart.
- **Rewards**: daily and weekly activity, battle pass (the level-30 5-star 灵子 selector box stays in the bag for you by default), mail, **Pami Post shiny sighting check** (monitors 交游来信 for active shiny/starlight/rare kibo sightings and sends an instant OnePush mobile alert), daily sign-in, monthly card, journey record (claims tasks and 50–260 ticket chests while skipping the 300-point 5-star 灵子 selector box), event tasks (including the daily point rewards of 奇波侦查队), kibo codex, free packs of the shop, achievement milestones, **kibo duels** (the region duelists not beaten yet are played to win, easiest first by recommended level: the highest level kibo goes in first and a free place on the field is filled at once; first wins give kibo exp and items, and a higher region level has its reward claimed for you (100 秘虹晶 a level and more); a duelist lost to twice with the same deck waits until the deck is stronger or a week has passed, one not reached is looked for again the next day (weekly after three tries), whoever holds the region level up is named in the log (a duelist who runs about is tapped again and again while he passes by); the 4 duel lessons of 入门训练 are played too (the guide is followed: its bubbles, the card it points at, then the duel as usual) and their chest is claimed, never visited again once all are cleared, each lesson started twice at most; when none is left, a duel a day and three a week are given up right after the start for the quests; a duel team short of 8 kibo is filled with the highest level kibo). Gift codes: entered for you once listed in the settings, never submitted twice (off by default).
- **Homestead**: collect (when an element particle is at its hold limit, the rest is still collected); the farm plants what the fields can grow until the next run, prioritizing order and cooking-pot shortages (with multi-star seed family matching and an economy-first default filler `金麦 → 云棉 → 月麻`), and buys missing seeds at 栗栗花小铺 with 闪亮的硬币 respecting your current player-level limits (only what the plan plants, name and price checked before each buy, never more than is left to buy today, with a reserve and a daily cap; optionally it buys out every daily seed pack the player level unlocks, about 8300 coins a day, above the daily cap but never below the reserve); fields up to the home level's caps are cultivated (`良田` before `旱田`) and the buildings crafted at the 工作台 follow the full Lv15–45 construction order and are placed on free ground by themselves (tried spot by spot over the building areas of the game data: from where the last one went, an area's far end after a few full spots in a row, then the next area; a ghost that does not fit is walked to free ground seen on the screen; spots found full are remembered and skipped, so it works on any homestead; 开垦田地 stays off by default until this version has run a full round live), a processed material a building lacks (the 尘石砖 of the 奇波展示台) is made by the order production first, the 家园扩建许可 is bought and handed to 栗栗花 once 星识等级 allows; kibo are assigned to the buildings short of workers by work type (manual stations such as 工作台 and 磨坊 do not consume labour demand, and kibo in a combat, riding or ranch squad are never moved; optionally, with the pool full, a kibo of a type with more than its places makes way for one of a type without a worker, 空铁矿场 for example; once a day the building list is checked and a mine or orchard without a kibo is reported in the log); free ranch places get idle kibo that make the ranch goods the order board, the growth plan and the homestead are short of (worn parts, element essence, star fluid, scales ...; kibo told apart by their pixel sprites and checked on their card; kibo in the labour pool or a squad are never taken; with the ranch full, you choose which kibo whose goods are no longer wanted may make way: none (free places only), only the ones APC put there (the default; free places only in the coin guide) or any kibo on the ranch; the kibo you list in Kept kibo, or that one tick of "Keep the kibo on the ranch now" records by species and count on the next run, are never taken off under any setting); once a day 心得 points go to the learnable homestead insight nodes (the ones that open recipes and buildings and raise yields first when points are short); the 10 totems of Shiny Treasures (5000 coins each, the team gets their stat once bought) are bought above the shop's reserve and placed by Homestead build, upgrading them is off by default and still being tested (on: only the totems of the elements of the team being raised and the HP one, with a per-level cost cap and a coin reserve); the one-time fruit-tree seeds of 栗栗花小铺 (two each of 源脉, 星语 and 因子 trees, a permanent limit of 1 apiece) are bought once the player level allows and the coins stay above the farm coin reserve plus a day of seed spending, cheapest first, then by how scarce the fruit is (源脉 fruit comes from the tree only > 因子 > 星语), and planted on 良田 (星语 and 源脉 take one 良田, 因子 a 2x2 block of four, so 因子 is not bought until such a block is known): the 良田 Homestead build cultivated are tried, empty 良田 first, then as "Make way for a tree on a full 良田" says: never, a ripe crop (the default), or also the growing crop with the longest time left (sown last, the least lost), one field per tree (the cleared crop and its seed are lost); trees and crops whose name or time is not read for sure are never touched, and the tree is checked by its name on the crop HUD; the farm-hut kibo water and harvest the trees; Homestead build places everything waiting in the shortcut bar (totems and buildings missed before); feeding and cooking default to 1★–5★ 波波饼, sized to the satiety drain measured between two reads of the hub (kibo on production rows eat per piece, far more than the gathering jobs) until the next run, and the pot keeps that much in stock; 5 pieces of equipment a week are forged at the 锻造铺 (battle pass); the mill (磨坊, on by default) has its flour collected and grinds crops into the flours the dishes use (金麦面粉, 新月薯泥, 狼椒粉, 红茄酱, 玉米粉, 派派粉) and 尘石 into 盐 (up to the stock target only, it sells for less than its 尘石): every flour up to a stock target first (more when the dish of the cooking pot needs it), then the spare crops, best sell gain first; a reserve of every crop is kept, crops the farm or other tasks are short of are never ground, the satiety it burns stays above what the table should hold, crops short of a target go to the farm, and it comes back when its queue (4 rows of 100) is done, so nobody has to check it every day; the order board is read from its top to its end and every ready order is submitted (multi-need and duplicate names told apart); the weekly quests count orders (5 for the weekly activity, 8 for the battle pass), so Make order goods works for the 4 orders done soonest (the stock goes to the soonest first, raw materials are timed by the daily limits of the world shops, the farm, gathering and the pace the ranch goods grow on the board, so a giant order no longer takes all materials and needs), orders that can not be done within a week (ranch goods nobody makes, a building the homestead can not have) are replaced with the board's free refreshes, never premium currency, and the dashboard shows the orders submitted this week; the 熔炼铺, 制革铺, 纺织铺, 料理铺 and the 镜铁 / 空铁 mines, which the 工作台 does not make, are crafted at the 工作室; hatched kibo are collected and hatchery queues kept full (eggs chosen by codex and work type, see Kibo); production at the furnace (on by default; order, forge and building needs are kept before cards and saddles take any material), workbench etc. for what the orders lack, plus on-demand Star-link card (`星结卡`) crafting at 共鸣石台 for basic, blue and boss targets (`auto` prefers ore-free 奇特 and material-efficient 珍贵 while preserving intermediate reserves such as 月麻布 and 青铜锭 for orders, forging and construction, and skipping locked/unreached card recipes cleanly), plus automatic **Mount Saddle** crafting at 工作台 / 工作室 (all 45 saddles from game data prioritized as owned flying > water > ground mounts while respecting material reserves and skipping owned saddles). The building list identifies tiles (including 烹饪锅 / 料理铺, hatcheries, forge, and all production stations regardless of `NO.x` placement order) directly via pixel-art building sprites (resilient to finished-goods bubbles hiding text), counts multi-copy buildings accurately per `NO.x` slot, traverses production buildings in a single ascending pass, and stops dragging lists after 2 unmoved drags without redundant OCR. The cooking pot, the mill, the hatchery and the production for the orders are tasks of their own (Cooking pot, Mill, Hatchery, Make order goods), each back when half of its batches are done, at least half the Home interval apart (a few-second batch no longer brings a run every few minutes). Seeds and food are recognised by the game's own icons. Optional "sell the goods only for sale" (off by default): the 耀目 crops (the game says they cannot be eaten and sell high) are sold at 货品出售, at the boosted price when there is one, after the name, quantity, unit price and weekly allowance are checked.
- **Shops**: every day after 04:00, the exchanges of the 商城 (危机讨伐, 日渡尘影, 星辉重聚, 星轨回归) and 闪亮奇珍 of the home hub: gacha tickets first (纯粹 / 璀璨 / 析光忆痕), followed in 闪亮奇珍 by the weekly 2,000-home-coin 原初水滴 (home coins only — premium shops and 秘虹晶 never buy stamina), then limited goods in ALAS-style filter order (value class always beats refresh period, and permanent limits clear before daily / weekly / monthly ones within a class or via `permanent`; supports compound rules like `permanent`, `eggs-permanent`, or item names, so 闪亮奇珍 clears one-time permanent items before recurring growth materials), the cheapest tier of an item first (expensive repeat periodic tiers are skipped while keeping permanent discount tiers). Scanning reuses full-view detections and skips non-wanted cards and trailing unwanted sections. 闪亮奇珍 spends at most 50000 coins a week on goods other than tickets and keeps 20000 for the homestead. Never premium currency (追忆观测), 秘虹晶 stamina, vehicles, 幻彩的星结卡 or goods without a limit. Every purchase checks the name, quantity and total price first and what is left after. 特殊兑换 (the 村长 of 夏露露村, Mondays, off by default) follows the same rule with 精致的贝壳 by value: 星赐 boxes, then equipment, 回响, 灵粹, eggs last (codex gaps first). World Shops (off by default) visit the town shops and the travelling merchant 缇缇 (百炼 / 杂货 tabs) of 新芽山谷 and 弗利斯, the fruit stall of 夏露露村 and the 伊冬 bookshop every day and buy their limited goods for 尤尼: 星赐 boxes, then kibo growth (源脉果, 回响), 灵粹, the building materials and 月麻 the homestead lacks (月麻布 for the forge) and the experience the growth plan lacks, each only up to the need, then star bond cards; the purple accessories and books are left out by default. 尤尼 is also spent by growth, so the growth reserve and the 尤尼 the growth plan spends within 7 days are kept; one plan covers all shops and only shops with something to buy are visited (NPC positions from the game data, the walk ends facing the NPC), sold-out permanent goods are remembered.
- **Kibo**: reads the codex (星临图志, 215 cards, page by page) every week, the dashboard shows how many are collected; the hatchery hatches eggs of species the codex lacks first, then species with high homestead work scores, random eggs last, a shiny or star-coloured hatch is recorded and pushed, each with the cheapest white / green / blue 星结卡 (the card does not change the kibo; 20 of each kind are kept for catching, the default card is never changed, tolerating inline-icon CloudWeb cost dialogs while strictly blocking chromatic cards), sharing live per-card inventory (`cards`) with 共鸣石台 crafting and open-world catching; if the selected card or its quantity cannot be verified, APC stops the current catch. It only reports a shortage when the available stock is confirmed insufficient. The `KiboCatch` task (on by default: the weekly 20 catches are spread over the days left, at most 20 minutes a run; spots come in the order of APC's own visit log, the ones that usually have kibo first, and a kibo seen on the way is caught too) caps approach sprint steps by name-plate elevation so it never overshoots nearby wild kibos, supports `codex` (including 4-elevation Star-link sweeps covering both ground-walking and hovering plate-less wild species as well as aggroed wild kibos), an optional `CodexHunt` (off by default: while the codex lacks a species 新芽山谷 only has from map level II on, such as 汐灵偶 / 熔岩犰 / 蔓灵偶, the hunt puts 新芽山谷 at II and back afterwards, also after an error), the species farm (`farm`, e.g. 森彩灵蝶 "butterfly farming": the boss, the camps and wild spots of the whole evolution line, with Route Rotation (on) adding the bat cave next to them; every spot keeps its respawn clock (camps ~10 min, the boss its 04:00 spawn plus 5 respawns) and a respawn only shows after a teleport, so respawns are batched into one teleport out and back; right after the 04:00 refresh every spot is visited once (5x special odds then), later the spots go by expected catches per second from APC's own record of each spot; hovering butterflies are faced rather than chased and caught with blue cards; Farm Action "shiny hunt" (off) clears a plain kibo with basic attacks only when its plate reads plain on two frames and no special marker of the big map is near; 异色 / 闪光 / 星彩 kibo are only ever caught with 星结 cards, thrown until caught or out of cards, never attacked (a special boss, which needs weakening, is left alone and notified); each one is recorded, pushed and counted on the dashboard with the catch rate per hour; FarmCount a day, TimeLimit minutes a run, the next run at the next respawn, cards made at home when they run out, a zero-attack stop when the kibo box is full), and `planner` queue execution.
- **Growth plan** (on by default, only reads): every day reads the characters you raise and the bag (including `1m` Uni pill, scrolled material grid and selectable 星赐 boxes), and counts from the game data what they still need for their targets: character levels (experience and 尤尼 via `GrowLine.gold_per_exp`), 灵子 levels and breakthroughs, equipped 5-slot gear enhancements (灵粹, materials and 尤尼), 星赐 rank runes and breakthroughs (accounting for upward `RuneRecipe` crafts and `RuneBox` stock), kibo levels, and the experience of the next 星识 cap. Auto raises the current team to the cap your 星识等级 allows, the weakest first; custom raises any characters you pick (a team slot, the avatar or any character by name across the scrollable roster) with per-part toggles (Level, Soul, Gear, Star, Kibo), in your order. The dashboard shows owned / needed of each material with the days of farming left (from the daily stamina, 往厄残影 and the weekly commission plan) and the progress of each character; Daily Commissions on Auto pick their stage by this plan. The avatar's name is the player's nickname and is never read into the log.
- **Open boxes** (`BagBox`, on by default): every day after the growth plan, opens the boxes in the bag. Random and fixed boxes are opened in full; select boxes (星赐启辉礼盒, 首领星赐秘礼, 清光灵粹礼盒, 曦光回响礼盒, 恒光之蛋·自选, 源金果) stay closed by default (a pick cannot be undone; set select boxes to "plan" to open them), and then only by plan: what the current team lacks is picked, then the next squad Team Setup planned (the runes and gear their own level allows), then the kibo plan (回响, 恒光 eggs, the 源金果 factor). Nothing is opened for what the bag already holds, and runes that spare lower runes can make are made first with 星赐合成 (only runes the bag shows, the synthesis page opens from the rune's own panel). Select boxes no plan needs stay closed, character invitations and gear select boxes are never opened; no box of the game data grows with the account, so no reserve is kept. Every box opened, the item picked and who it is for are logged.
- **Kibo box** (`KiboBox`, off by default, switched on when catching meets a full box): counts all boxes every day and looks through each once a week: reads the six grades and factors of every kibo, judges them by the stats the game recommends for the species (special, high combat grades, training partners for the kibo you use), lists the best 20 with reason and place in the log and locks them; kibo whose score did not change are not read again. Auto release is off by default; choose preview / when nearly full / every run, the highest grade to release, how many of a species stay, species never released and the most per run. The first run after a change only lists. Locked, special, crowned, gold-factor, valuable, used, still planned or not fully read kibo never go whatever the settings; each one is read twice more before it goes and is written to the log.
- **Kibo plan** (`KiboPlanner`, on by default, offline synthesis in <1s, zero device clicks and never releases/sacrifices kibos): `auto` mode synthesizes three pillars (1: active team combat kibos from `Planner`; 2: missing `KiboCodex` species routed via `hunt_plan`; 3: weak homestead work types from `HomeLabour`, preferring small high-floor species), while `custom` mode configures up to 5 slots (`codex`, `combat_build`, `labour_build`, and `factor_farm`, such as boss-only `森彩灵蝶` farming with DNA filters). Computes exact evolution chains (`499xxx`), StarSoul bills (`尤尼`, Echoes, `源脉果`), training supplies only if you set a number of trainings (APC never trains), potential fruit needs (`1700001..6`), and expected card floors with reserve protection (`FruitReserve`, `UniReserve`, `CardReserve`), feeding `card_floors` to `HomeProduce`, `egg_priority` to `HomeHatch`/`Shop`, and `shop_wants` to `Shop` while always keeping gacha tickets first and banning premium/never/rainbow items.
- **Kibo growth** (`KiboGrow`, off by default: it spends 尤尼 and growth items): grows the battle kibo of the active squad as the Kibo Plan names them (the plan reads each character's kibo from the squad record). Evolution is off by default and comes last (potential training needs partners of the same form, so train first), the log names who could evolve. It infuses 源脉 (注能 / 源脉蜕变) up to the plan's stage while keeping 200k 尤尼, stopping when 源脉果 or Echoes run short; feeds factor fruits only for factors the plan asks for or the game recommends, into a free slot, when the kibo has no equal or better factor of that kind; and uses the kibo's factor mutation charges until the target factor appears or the run's limit is used. On a full kibo (8 factors) a mutation replaces a factor only when the new one is better; gold and target factors are never replaced, and the 提示 text is checked before 保持. Levels stay with Grow. Potential training releases its partner kibo and is never done; potential comes from potential fruits. Every action and its cost goes to the log.
- **Kibo skill survey** (`KiboSkill`, off by default): clears the 星临图志 survey tasks "cast the kibo's active battle skill 3 / 10 / 15 / 25 / 50 times" of each species. Each task is 10 survey exp, the survey levels pay 尤尼 and 源脉果, and 调查奖励 is claimed at the end. The casts happen in the daily commission 银光闪闪 I: every kibo is charged when the stage starts and no enemy is needed, so each of the three members casts once and the door leaves the stage. The chest is never claimed, no stamina is spent and the abyss is not touched; one visit takes 30-50 s for 3 casts. The cheapest tasks go first (the first one is 3 casts for 10 exp) and a batch goes on through the 10- and 15-cast tasks; the 25- and 50-cast ones wait until the cheap ones are done, and on equal cost the species whose survey level pays more comes first. Each species' progress is read from its codex page and recorded, a species never read is read before it is chosen. The kibo go on the empty preset chosen in the settings (squad 10 by default, 5-10), which is active only during the casts; the squad active before is made active again at the end. A kibo can be on several presets at once, so your squads do not change. Daily time limit (20 minutes by default).
- **Growth** (off by default): one cheapest level-up a day each of a character, a 灵子 and a kibo for the daily quest 提升1次等级; the team's lowest character and active squad kibos raised to the team's highest, the recommended level of the stages you run, or the 星识等级 cap. Items are picked one by one with reserves always kept (never the game's "fill all"), no premium currency, no buying, every spend logged. Optional (off by default): the team's gear enhanced level by level (stops when a material runs short or 尤尼 reach the reserve; the game's 一键装备 is pressed only for a member with an empty slot by default, or every run, or never, as it breaks sets and puts on weapons of another element), the team's 灵子 levelled with 星脉结晶 (lowest-HP member first), 星赐 runes (supporting `1m` million-Uni balance parsing for skill & talent ranks); only what the bag has, never gacha or releasing. After Daily Commissions, Growth runs only for drops its last run was short of (星脉结晶, 灵粹 or gear, 尤尼), at most once in 3 hours by default (Grow after commissions, hours; 0: after every run).
- **Main story** (in development, off by default): advances the main story 「星之旅谣」 like a player. It reads the current step from the quest tracker (steps with the same text are told apart by the last progress and the distance of the quest marker) and goes there by the game's own quest data: talks to NPCs, enters doors, follows NPCs all the way (by the NPC's quest star on the minimap, which shows where she really stands: about 10 m behind, up stairs and through the city), does multi-part steps (e.g. 「在客厅中四处走走 0/4」) one by one; a target inside a house or an NPC on another map is reached through the free teleport of the quest panel's 前往; dialogues, cutscenes and synopses are skipped, guide cards are paged to their end and closed (by every task); indoors without a map it walks by the quest marker. A step it cannot do is left with a masked capture and tried again on the next run; the progress is saved in config/<config>.story.json, which the walks of other tasks use to know which air walls are down. Areas not opened yet (the companion says "that looks bad") are not forced. No premium currency, no stamina purchase, no team changes.
- **AFK farming**: starts the game, confirms and waits out game resource updates, restarts after the 04:00 reset to claim the monthly card and the sign-in, auto-revives and relocates on open-world team wipes, restarts and reruns a task at once when the game is stuck or not running, skips story dialogues, shows stamina, activity, keys, currencies (including `1m` abbreviated Uni), homestead, hatchery and growth/kibo plans on the dashboard, masks the UID and nickname on error screenshots, updates itself.
- **Two backends (Android ADB / Cloud Game) + native Bilibili Cloud Game protocol**: runs against an Android emulator / phone (ADB + MaaTouch, including Bilibili App Game Center Cloud Trial) **or** directly with **no Android device or emulator required**: **Official Manjuu Web Cloud Game** (local Chrome / Edge CDP), **Bilibili Cloud Game (native protocol)** (speaks Bilibili Cloud Game v2 + Haima HMCP directly with **no Android, no emulator, and no browser required** — sign in by scanning a QR code with the Bilibili mobile App right inside APC), and custom Web Cloud URLs. All modes provide 100% parity with APC templates, OCR, 10-finger multi-touch, and virtual IME input; credentials persist locally under `config/cloud_profile/` and idle sessions exit cleanly automatically.
- **Clean ALAS / SRC 10-domain sidebar & interactive tools**: the sidebar groups all features into 10 intuitive domains (**APC Settings, Daily & Freebies, Commissions & Challenges, Homestead, Open-World Exploration, Kibo System, Growth & Planning, Shops, Main Story, Utilities** — migrating pre-existing SQLite configs 100% seamlessly with zero data loss). Interactive one-shot Tools feature start / stop controls, run state, and live logs right on their cards: One-Click Presets (`PresetApply` — 30-second Casual / Full Auto / Overnight Shiny setup, also via `--preset`; every task a fresh config runs is in Casual, which also opens the daily respawning field chests for the weekly "open 10 random field chests"; Growth spends materials and is in no preset, the log says what it is for and where to switch it on; Overnight Shiny switches Kibo Catching to the farm mode for the kibo chosen on the card and needs plenty of star-link cards), **Team Setup** (`TeamSet` — plans two squads from the game's own data and the characters you own, one damage dealer per squad with partners that feed the marks it spends, gives each character the kibo the guides would pick, read from each kibo's special skill and fixed traits (the damage dealer takes what raises its own element, crit for direct damage, overload for overload dealers; supports bring the missing marks and team buffs), never swaps a kibo for a lower-level one and queues a better but lower kibo for leveling instead; a Kibo-only action keeps the characters and a Restore action puts back the kibo of the last backup; fills and confirms the squads, previews or takes a custom list; no names are hard-coded so it never goes stale; a combat preset holds the three highest-level characters in the squad after the growth squads, squad 3 by default, and the open-world challenge pass switches to it before strongholds, guarded chests, purification camps, scarecrow defence and rescue guards and back to the previous squad when the pass ends, at most once each way; an Open-World Exploration option turns it off), **Game Settings Calibration** (`GameSettings` — calibrates in-game Graphics Quality = Performance, Adaptive Graphics = Off, Field Boss Intro = Off, and Minimap Lock Direction in one click or automatically once on a new device's first login, skipping the Graphics tab cleanly on Web Cloud Game), **Exploration Calibration & Region Reset** (`ExploreReset`, right on the Open-World Exploration page), Device check (supports both Android ADB with DPI check and multi-provider Web Cloud Game), Cloud Login (Desktop Window), and the map sweep (全图逛街) below.
- **Full-map Stroll** (全图逛街, a tool, off by default): strolls every reachable map (新芽山谷, 弗利斯城邦, 夏露露村) along parallel lanes with 集中 (100 m scan, optional safe party-swap cooldown refresh), tracks 04:00 daily first-wave high-probability sweeps, and exports coverage heatmap JSON. Special kibo (异色 / 星彩) and rare kibo (珍迹) are never attacked: every sighting across Stroll, field combat, boss catching, and Pami letters saves a UID-masked screenshot and sends an instant **deduplicated OnePush mobile alert** (35 m / 12 h merge), keeping a 40 m zero-attack radius at all times.
- **Open-world exploration & harvesting (off by default)**: big-map teleports (with 38% zoom-locked marker scans so egg/shiny/rare icons never vanish, and automatic combat-aggro clearing before retrying refused teleports), minimap positioning (~0.1 m error), 3D height-layered navigation mesh, 55 bounce-mushroom links, and **universal 3-tier flying mount navigation** (persisting mount stamina profiles with up to **1000 m** direct true-flyer hops, raycasted 3D tunnel-corridor traversal, 3D layer-clamped open-sky cave-mouth & hollow-tree pocket approaches, multi-layer 3D bridge elevation guards against ravine drop-offs, 2-hop hybrid entrance flight, sky-island overhang protection, pre-takeoff heading alignment & U-turn dash gating, 4-band archway hover-sweeps & 7 m slow-flight brake drops onto narrow arches/boulders, un-meshed spire/pillar ballistic lead & roof-to-terrace step-down, spiral-steered high-altitude `fly_land` descent against auto-glide overshoot, permanent airwall routing, walk-span camera lock against 180° bright-sky cone inversions, **configurable Mount Auto-Feed (`坐骑零食袋`)** shared across all open-world riding tasks — monitoring HUD satiety and automatically restocking cooked dishes via `Mount Roulette -> Snack Bag -> One-Click Fill` below the threshold [default 30% full-speed floor] while preserving raw ingredients when out of dishes and suppressing futile sprint taps below 10% satiety — and Web Cloud Game parity). `Chest` and `WorldExplore` (now the primary top card of **Open-World Exploration**) both feature an **intelligent & user-specifiable 10-subregion planner** (`RegionMode`: `auto` skips 100%-completed sub-regions using persisted official in-game Exploration Progress snapshots and prioritizes nearly-complete sub-regions first to unlock regional treasury chests, while `custom` strictly follows user-selected sub-regions and drag-and-drop ordering), a **live `Currently Scanning Region` indicator**, **10 per-subregion visual progress tiles** right on the Open-World Exploration page (showing official `%`, per-category `done/total`, and discrepancy alerts), an **automatic & interactive Exploration Calibration & Region Reset tool (`ExploreReset` + `ResetRegions`)** (reconciling local route records against the official in-game `探索度` panel to reopen any false-positive completions — including inferring unopened field chests/books when explicit counters hit 100% yet regional `% < 100%` — and allowing user-selectable per-region reset across 6 scopes), plus **9 real-time Overview Dashboard cards** (`ExploreOverall` with live sub-region focus, `ExploreChest`, `ExploreFacility`, `ExploreBoss`, `ExploreAstraxiom`, `ExploreWumi`, `ExploreScenic`, `ExplorePuzzle`, `ExploreChallenge` aligned 1-to-1 with non-story official totals). `Chest` defaults to **unrestricted full-map chest sweeping** (removing both the old 10/week cap and the 60 m ground-radius cap across 新芽山谷, 弗利斯城邦, and 夏露露村 to sweep all 83 non-story static chests, 102 monster-guarded/camp/cage/wind/sacred field chests, unopened Golden First-Kill Chests from defeated world bosses, and 97 daily-respawning Silver Chest spots, continuing across skipped leg tails within the same run and automatically resuming within 1–30 minutes whenever unopened or cooling-down chests remain instead of sleeping early until 04:00), supporting both 3D flight harvesting (with up to 220 m sky-arch / floating-island climbs with touch keepalive, 360° annular chest-arrow detection, roofed-alcove terrace step-under, overhanging cliff-shelf landing pads, automatic 3-anchor chain-sealed tower chest & multi-switch energy-door chamber unsealing, chest-lid step-back alignment, and canopy-safe flight retention) and full-map 3D NavMesh ground/glider routing; `Gather` defaults to **109 wild Kibo Egg spots** (11 static + 98 respawning nests + 3D-snapped bigmap egg markers) with 3D flight; `WorldExplore` (with full field-chest sweeping and `AutoContinue` enabled by default) harvests **Astraxiom (rail-moving Astraxiom interception, 4-band arch hover-sweeps, un-meshed spire crown drops, and wrong-layer false-completion guards — 104/104 100% live-verified across all maps) + Wumi (raycasted tunnel traversal, hollow-rim shelf & un-meshed perch ballistic entry, forward-cone alignment, energy-door chamber unlocking, roof-to-terrace step-down, and 4.5 s farewell upload settle — 56/56 100% live-verified) + 45 readable books + 18 Scenic Photo Points (inland upper-plateau landing with 3D obstacle routing, pinnacle drop-land, and camera shutter verification — 18/18 100% live-verified) + 35 World Exploration Facilities (exact signboard positioning, aggro-mob clearing, and common wood/stone/ore check — 35/35 100% live-verified with zero premium currency) + 27 Open-World Bosses (with configurable catchable-boss toggle: `catch_missing` [default] / `catch_all` / `kill_only`, multi-bar active-layer HP tracking, boss-arena leash retention, release-before-swap urgent living-teammate switching & KO portrait skip, pre-boss Star-vein aura 100%-HP healing + nearest-waypoint fast-travel, and automatic first-kill Golden Chest claiming) + Kibo/Spirit map puzzles (minimap radar unfinished-icon detection eliminating blind-casting on already-solved monuments + aimed direct-reward puzzle verification + 9-slot skill grid live 9-element badge matching [immune to Homestead-labour auto-equip slot shifts] + wall-mural viewing ledge flight + post-flight on-foot trigger boundary refresh + shiny-safe aggro-mob clearing + 2-step double-chest full-ring unsealing — 184/184 100% live-verified) + 109 wild Kibo Eggs + 27 open-world challenge and minigame types (330 locations in the catalogue, with live testing still in progress)** — prioritizing permanent regional-progress collectibles & challenges ahead of periodic wild Kibo Egg nests (which rest until their next refill, every 3 days at 04:00, once checked empty) while respecting closed world gates and indoor roofs, then runs a closed-loop audit against the official in-game Exploration Progress panel to reopen missed entries and claim unlocked regional Exploration Treasury rewards; plus advanced homestead economy planners, 70 side-quest DAG classifiers, sandboxed community strategy packs, and an 8-hour overnight soak gate harness.
- **Daily chest runs** are available under Open World → Field Chests → Daily Respawns Only. The task checks selected regions even at 100% exploration or after the weekly goal, then waits for the 04:00 UTC+8 reset. If the next run is scheduled for next week, run once now to start the daily schedule. This setting only affects Field Chests. Other exploration tasks keep their own settings.
- **Exploration challenges** prioritize the 292 locations that match the nine regional totals, ranked by observed success rate. Separate rewards come later and story encounters are skipped. APC loads the recorded flight type before planning the first stop and uses the teleport status verified during the same exploration run. Enable **Limit Minigames to Regional Challenges** under Open World to skip bonus activities while keeping unverified three-star rewards on the route. Other exploration categories stay unchanged. After six failures without a clear that day, a challenge type rests until the 04:00 reset.
=======
- Tasks marked "off by default" have to be switched on by you. All others are on in a new config.
- Every setting is explained right below it in the interface. This page only covers the main points.
- Game terms without an English name are kept in Chinese, as in the interface.
>>>>>>> mg-next

## True for every task

- APC never spends 秘虹晶 (premium currency), never pulls gacha and never buys stamina with premium currency.
- It never attacks a kibo it has recognized as off-color, flash, star-color or rare. At most it throws star-link cards at one. For enemies it cannot tell apart, see [Special Kibo](#special-kibo).
- It never releases a kibo, unless you switch releasing on under Kibo Box Organizer.
- It never uses the 幻彩 star-link card.
- Your UID and nickname are blacked out in the screenshots of error records.

## APC Settings

**Platform**
- An Android emulator or phone (ADB), with the official CN, Bilibili or JP client.
- Or no emulator at all: the official web cloud game, or Bilibili cloud gaming (scan a code with the phone app). Log in on the cloud game page on the left.
- An idle cloud session is closed, so it does not use up your play time ("Exit Cloud Session When Idle").

**Running unattended**
- Starts the game, waits for resource updates, and restarts after 04:00 to claim the monthly card and the sign-in.
- Skips story dialogues, and revives the team when everyone is down in the open world.

**Error Handling**
- Unknown dialogs are only left by close, cancel or back. APC never confirms them and never presses a button with a price.
- A stuck task first goes back to the main screen. If that fails, the game is restarted and the task tried again.
- A task that keeps failing is paused alone (30 minutes, 2 hours, then until 04:00) while the others go on. Shops, Special Exchange, World Shops and Character Affinity spend currency, so they are not retried and rest until 04:00 at once.
- Running the task by hand or updating APC ends the pause.
- During game maintenance APC waits and goes on by itself afterwards.
- APC only stops when several tasks fail in a row or when it needs you, and then says why and what to do.
- With "Enable Exception Handling" off, it stops at the first error.

**Taking Turns**
- Exploration, gathering, field chests, particles, the map stroll and kibo farming have no fixed end. They take turns once everything else is done. "Share of World Exploration" sets how much more time exploration gets.
- The main story comes last.

**Notifications** (nothing is sent until you choose a Channel)
- Bark, ServerChan, PushPlus, WeCom, DingTalk, Lark, Telegram, Discord and ntfy. Start sends a test message.
- Five kinds of messages, each with its own switch: APC Stopped, Task Paused / Maintenance, Needs You (the kibo box is full, a mine at home has no kibo; at most once a day), Special Kibo and Daily Report.
- The key stays on your computer.

**Daily Report**
- At the "Hour" you set (22 by default), the log gets the day's activity, runs, income and spending, and what was not done and why. It can be sent to your phone too. Start shows it at any time.

## Daily & Rewards

**Daily Activity, Battle Pass**
- Claims quests, activity chests, battle pass experience and level rewards.
- The 5-star 灵子 selector box of level 30 is left to you. With "Choose the battle pass 灵子" on, APC picks for the class most of your team has.

**Freebies**
- Mail, sign-in, journey record, events, codex survey, achievements and free shop packs, each with a switch.
- Checks the letters at the Pami Post and sends you a message when one reports a special kibo.
- Only takes what is free and never taps a price. The 5-star 灵子 selector box at 300 journey points is left to you.

**Gift Codes** (off by default)
- Redeems the public codes that ship with APC while they are valid ("Public Codes"), and the ones you enter.
- Each code is submitted only once. APC does not look for codes online.

## Commissions & Challenges

**How it fights**
- Cleared commissions use the game's own auto battle. Where there is none, APC fights by hand with your characters' skills.
- By default it plays the highest difficulty your team wins. After a loss it goes one lower and remembers that, until the team is stronger or 14 days have passed.

**Daily Commissions**
- "Stage" is automatic by default: it farms what your growth plan lacks most. You can also fix one stage.
- "Chest Multiplier" is up to 3x by default: the same stamina with fewer fights.
- Double-drop events come first. Each week it also does the runs the battle pass asks for.
- It keeps stamina for Weekly Remnant while that has rewards left this week.
- "Keep Stamina" and "Max Runs per Day" set limits.

**Stamina Potions**
- Expiring potions (凝萃原初水滴) are used before they run out.
- Normal potions (原初水滴) are not used by default. You can allow them when stamina is short and set how many to keep.

**Weekly Remnant, Crisis**
- Weekly Remnant claims its 3 rewards a week, with the boss chosen by the growth plan.
- Crisis uses up its keys within the week by default. To save keys, set "Use of the Keys" to fixed runs.

**Main Quest Clears, Training**
- Finishes first clears and three stars of main quest stages, and the training lessons. Neither costs stamina.
- Stages far above your team's level wait, and lessons APC cannot do are skipped.

**Sunset Echoes (日渡尘影)** (off by default)
- Plays stage by stage, fills in missing stars and claims the rewards. Costs no stamina.
- Some stages need two teams. Run Team Setup once and APC builds the second one without touching your growth squads. Otherwise it uses the preset teams set under "Two Teams".
- Stops for the day after 3 fights without a gain ("Tries Without a Gain").

**Trial of the Stars** (off by default)
- Plays each trial once your level allows it, which unlocks higher map levels. Costs no stamina.
- The game raises the map level afterwards. By default APC sets it back.

**Field Elites** (off by default)
- Fights as many as the daily, weekly and battle pass quests need. "Extra Elites a Day" adds more.
- "Weaken and Catch Boss" is off by default. When on, catchable bosses are weakened and caught.
- Does not fight when the whole team is low on health, and uses no revive items.

**Element Particle Sweep** (off by default)
- Defeats camps of wild kibo for element particles, the scarcest element first. You can choose the elements and a target amount.
- Leaves camps near a special kibo alone, and uses no star-link cards.
- By default the three highest-level characters fight, and your own squad is put back afterwards ("Use the combat squad").

## Homestead

APC visits the homestead every few hours ("Run interval", 4 by default) and does the following in one trip. Each part has its own switch.

**Collect and Farm**
- Collects everything. Plants what orders and cooking need first, then fills the fields by "Filler crops".
- Buys missing seeds with 闪亮的硬币 (homestead coins), within "Seed spending a day" and keeping "Coins to keep".
- "Buy out the daily seed packs" is off by default.

**Fruit trees**
- Buys the fruit tree seeds that are sold only once and plants them on 良田.
- If no 良田 is free, it only clears ripe ordinary crops by default, and never a fruit tree.

**Cultivate fields** (off by default)
- Expands the homestead, cultivates fields, and places finished buildings and totems.
- Uses free ground only. It never moves or puts away what you placed.

**Food table, Kibo labour**
- Refills the table by what the working kibo eat, only with the "Foods to use".
- Sends the best idle kibo to work that lacks hands. Kibo in squads, on the ranch or used as mounts stay where they are.
- When all places are taken, nobody is swapped by default. "Balance the work types" and "Swap in better kibo (trial)" are up to you.
- A mine or other gathering building without a kibo is reported in the log once a day.

**Ranch**
- Free places get kibo that make the materials you lack.
- "Replace kibo on the ranch" decides who may be swapped on a full ranch. By default only kibo APC put there.
- Kibo listed under "Kept kibo" are never taken off, whatever the setting.

**Insights, Totems, Forge**
- Spends insight points every day.
- Buys the 10 totems at 5000 闪亮的硬币 each. "Upgrade totems" is off by default and also needs "Cultivate fields".
- Forges 5 pieces of gear a week for the battle pass.

**Order board, Make order goods**
- Hands in orders that are ready and makes what the others lack, the quickest first.
- Orders that cannot be done within a week are replaced with the free refreshes.
- With materials to spare, it tops up star-link cards to the target stock and makes the mount saddles you do not have.
- Processed goods in stock are used for orders too. If you save them for buildings, switch "Make order goods" off.

**Cooking pot, Mill, Hatchery**
- The pot cooks the chosen recipe up to the target stock. The mill makes the flour and salt cooking needs, then grinds spare crops, keeping "Crops kept" of each.
- The hatchery starts with species your codex lacks, then those best at homestead work. Each egg takes the cheapest white, green or blue card, and at least 20 of each kind are kept.

**Homestead coin guide** (off by default)
- Plants, mills and produces to earn homestead coins with gold dishes instead.
- "Sell boosted finished goods" is a switch of its own, off by default, and only works in this mode.

**Sell the goods only for sale** (off by default)
- Sells mutated crops that cannot be eaten. Does not need the coin guide.

## Open World

**Open-World Collectibles** (off by default)
- Collects Astraxiom, Wumi, books, scenic points, facilities, world bosses, puzzles, kibo eggs and field chests to raise each region's exploration. "Categories" decides which.
- By default it finishes the regions with the least left first. You can choose the regions and their order.
- World bosses missing from your codex are caught, the others defeated. "World Boss Strategy" can be set to never use cards.
- Bosses that need main story progress are left for later. The region card on the overview names the quest they wait for.
- Building facilities uses your wood, ore and similar materials. A facility you lack materials for is skipped.
- If the game shows a region as incomplete, APC goes back for what it missed.

**Exploration challenges and minigames**
- Part of the exploration: played from easy to hard for three stars once the other collectibles are done. To leave them out, set "Exploration Challenge & Minigame Mode" to Disabled.
- Still being improved, some games and spots cannot be won yet. A spot lost 3 times in a row waits for a better solution in an APC update. Those with fights are also tried again when your 星识等级 goes up.
- For challenges with fights, the three highest-level characters step in and your squad is put back afterwards.

**Mount Auto-Feed**
- Puts dishes into the snack bag of a hungry mount. When the dishes run out, raw ingredients are not used by default.

**Astraxiom Offering**
- Offers newly collected Astraxiom and claims the level rewards.

**Field Chests** (off by default)
- Opens every chest in the chosen regions by default. With "Open All Field Chests" off, it stops at 10 a week.
- "Daily Respawns Only" checks only the spots that refill every day.

**Open-World Gathering** (off by default)
- Gathers what you choose, by default building materials and wild kibo eggs. What your orders lack is a choice too.

**Activate Teleports** (off by default)
- Walks to teleports that are not active yet and activates them.

**Exploration Calibration & Region Reset** (run by hand)
- Checks APC's records against the exploration shown in the game, or clears a region's records so it is scanned again. Your game progress is not touched.

## Kibo

### Special Kibo

- A flash kibo most likely shows its plain name, so the name does not give it away. "Enemies that cannot be told apart" decides what to do, for every fight in the open world.
- "Fight as usual" (default): attacks when nothing looks special. The chance of hitting such a flash kibo is below 0.1%.
- "Strict": attacks only enemies that can never be special. The price: Field Elites and the particle sweep are skipped all day, and so are many story fights, chests, puzzles and minigames.
- Two exceptions: while APC leaves, the game's own auto battle may hit what stands next to you, and the minigames 守护稻草人 and 阻止捣乱的地息灵 still attack.

**Kibo Catching**
- By default it fills codex gaps: species you lack come first, 20 a week, spread over the days.
- "Targeted Species / Boss Farm" keeps catching one species and its evolution line (e.g. 森彩灵蝶). Wild ones are only caught with cards, never attacked. Bosses have to be weakened first.
- With "Farm Action" set to "Shiny hunt", the four butterfly species are cleared when they are surely plain, so they respawn. Everything else is caught with cards.
- "Card Reserve" of each card is kept. Catching stops when cards run short or the kibo box is full.
- From a special boss APC retreats at once and tells you. It can also be set to throw cards only.

**Kibo Duel**
- Challenges duelists you have not beaten, claims region level rewards and does the daily and weekly duels.
- A duelist who beat you twice waits until your deck is stronger or a week has passed. With nobody left to beat, APC starts a duel and gives up, which counts too.

**Kibo Box Organizer** (off by default)
- Counts your kibo and locks precious ones (off-color, gold genes, crowns and so on). It never unlocks any.
- "Auto-Release Excess Common Kibos" is a separate switch, off by default. It only releases plain duplicates beyond "Reserve Per Species". Kibo that are locked, precious, in a squad, at work or not read clearly are always kept.

**Kibo Codex**
- Reads the codex every week. Hatching, catching and the shops use it to fill gaps.

**Kibo Skill Survey** (off by default)
- Casts kibo skills in a commission without spending stamina, for the codex cast tasks and their 尤尼.
- Uses the empty squad you choose and switches back to your own afterwards.

## Growth & Planning

**Growth Plan**
- Works out what your team still needs and how many days that takes. Daily Commissions, Weekly Remnant and the shops go by it. It only reads and spends nothing.
- Plans the current team by default, or up to four characters you choose.
- "Plan the better squad" is off by default. With it on, materials are also gathered for the characters Team Setup suggests raising.

**Open Boxes**
- Opens all random and fixed boxes.
- Select boxes stay closed by default, because the choice is final. Set to "By plan", they are opened for what you lack. Boxes that offer a character or gear are never opened.

**Growth** (off by default, spends experience items and 尤尼)
- Levels one character, one 灵子 and one kibo a day for the activity quests, then raises the characters and kibo of the team that lag behind.
- Gear, 灵子 and 星赐 have their own switches, all off by default.
- Always keeps the amounts you set.

**Kibo Plan**
- Lists which kibo to catch and raise next and what that takes. It only calculates.

**Kibo growth** (off by default, spends 尤尼 and growth items)
- Does 源脉, factor fruits and factor mutation for your battle kibo by the plan, keeping at least 200,000 尤尼.
- "Evolve" is off by default because it cannot be undone.
- Never does potential training, because that uses up the partner kibo.

**Character Affinity**
- Claims affinity rewards and gives gifts to the characters who like them.
- Buys missing gifts with 闪亮的硬币, at most 80,000 a week and keeping 100,000. Switch "Buy gifts" off to spend nothing.

## Shops

**Shops**
- Visits 危机讨伐, 日渡尘影, 星轨兑换 and 闪亮奇珍 every day, each with its own switch and classes to buy.
- Gacha tickets first, then goods with a purchase limit in the order you set.
- 闪亮奇珍 spends at most 50,000 闪亮的硬币 a week by default (tickets not counted) and keeps 20,000. The weekly 原初水滴 is bought here with coins.
- Never buys goods without a limit, vehicles or the 幻彩 star-link card.

**Special Exchange**
- Trades 精致的贝壳 (shells) for limited goods every week. "Shells to keep" sets a reserve.

**World Shops** (off by default)
- Walks to the town shops and the travelling merchant and buys limited goods with 尤尼, after setting aside what growth needs.
- Homestead materials and experience items are only bought when you lack them. Purple accessories and books are not bought by default.

## Main Story

**Main Story** (in development, off by default)
- Advances the main story like a player: follows the quest, talks, fights, hands items in and skips the scenes.
- Stops at a step it cannot do and tries again next time.
- Does not change your team.

## Tools

Press Start and they run once.

- **One-Click Presets**: Casual Dailies, Full-Auto Farming and Overnight Shiny Hunter. "Preview Only" lists what would change. Accounts, notifications and spending settings are never touched, and Growth is not switched on.
- **Team Setup**: builds the two strongest squads at your characters' present levels and picks a kibo for each member. Squad 1 fights by default ("Active squad"). If raising someone would make a better squad, the log only tells you whom. You can enter your own lineup, change the kibo only, preview, or restore the last kibo. Kibo at work in the homestead are left there by default.
- **Game Settings Calibration**: sets graphics, minimap and so on the way APC needs them. Runs by itself at the first login on a new device.
- **Device check**: checks connection, resolution and screenshot speed, and tells you what to change.
- **Full-map Stroll**: rides across the maps, notes chests and tells you about special kibo. It gathers and opens nothing and only fights back when attacked. With its switch on, it runs once when APC is idle.
- **Feedback Pack**: packs the log, error records and changed settings into a zip without your UID and keys. Nothing is uploaded, you send it yourself.

## Interface

- "Now running" on the overview shows the current task, its step and what comes next. If APC stopped by itself, it says why and what to do.
- The dashboard shows stamina, activity, currencies and progress.
- Desktop apps for Windows, macOS and Linux, a web mode and Docker. APC updates itself.
- Settings can be exported and imported when you change computers, without accounts and keys.
