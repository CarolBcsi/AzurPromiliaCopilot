**| English | [简体中文](README.md) |**

# AzurPromiliaCopilot

Azur Promilia auto script | APC, a bot for Azur Promilia (蓝色星原：旅谣), based on the next generation of the ALAS framework, [Alasio](https://github.com/LmeSzinc/Alasio).

This project is driven by Fable, Opus and Astra. The repo owner only makes wishes and tortures the agents, and the over-defensive parts of the code are GPT's doing, so please don't flame. Someone beg lme to write APAS, I just want a script (

[![CI](https://github.com/X-Zero-L/AzurPromiliaCopilot/actions/workflows/ci.yml/badge.svg)](https://github.com/X-Zero-L/AzurPromiliaCopilot/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/X-Zero-L/AzurPromiliaCopilot?include_prereleases&color=4e4c97)](https://github.com/X-Zero-L/AzurPromiliaCopilot/releases)

![gui](docs/images/gui_en.png)

[![The 04:00 reset, unattended](docs/media/showcase.webp)](docs/media/apc-0400.mp4)

After the 04:00 reset the scheduler restarts the game and works through the login rewards, freebies, homestead, crisis, activity and battle pass with nobody at the controls (recorded on a real device, [full video](docs/media/apc-0400.mp4), 2:32).

## Features

- **Commissions**: Daily Commissions to spend stamina (stage and difficulty of your choice, chained with play again), Weekly Remnant rewards, Crisis, using the game's own auto battle.
- **Stamina potions**: expiring 凝萃原初水滴 are used before they vanish, 原初水滴 can be used when stamina runs short, with a reserve and a daily limit.
- **Rewards**: daily and weekly activity, battle pass, mail, daily sign-in, monthly card, journey record, event tasks, kibo codex, free packs of the shop.
- **Homestead**: collect, replant the farm, cook, feed the kibo, submit orders. Any seed and any food, recognised by the game's own icons.
- **AFK farming**: starts the game, restarts it after the 04:00 reset to claim the monthly card and the sign-in, restarts and reruns a task when the game gets stuck, keeps track of stamina, activity, keys and currencies on the dashboard.
- **Web and desktop**: the Alasio GUI, desktop packages for Windows / macOS / Linux (arm64 boards included), or the web UI alone on a server.

## Install [![](https://img.shields.io/github/downloads/X-Zero-L/AzurPromiliaCopilot/total?color=4e4c97)](https://github.com/X-Zero-L/AzurPromiliaCopilot/releases)

Download the package of your system from [Releases](https://github.com/X-Zero-L/AzurPromiliaCopilot/releases), unzip it and open `AzurPromiliaCopilot`. Python and ADB are included. Later versions update inside the app (0.3.0 needs one manual upgrade).

[Installation guide](docs/INSTALL.md) (in Chinese): desktop app, web mode, running from source.

> **Why an emulator?** The bot takes screenshots and taps through ADB. With the game in an emulator or a cloud phone, it runs in the background and your mouse and keyboard stay yours.

> **Which servers?** Only the official CN server for now. The emulator must run at 1280x720 landscape.

## Using the Scheduler Correctly

- **Tasks and the scheduler**

  Every task runs on its own and sets its own next run when it finishes. Daily Commissions waits for stamina to regenerate, Weekly Remnant waits for Monday 04:00 once its claims are used, reward tasks wait for the 04:00 daily reset.

- **The daily reset**

  At 04:00 the scheduler restarts the game first, the monthly card and the sign-in that pop up at login are claimed, then the other tasks run.

- **The right way**

  The wrong way is to enable one or two tasks and manage them by hand. The right way is to enable every task you find useful, leave them to the scheduler and forget about the game.

## Game Settings

Set these in the game.

| Setting | Value |
| --- | --- |
| 画质 (graphics) | 性能 (performance) |
| 小地图锁定模式 (minimap lock) | 锁定方向 (lock direction) |
| 追踪引导线 (tracking guide line) | 永久开启 (always on) |
| 野外 BOSS 登场演出 (field boss entrance) | 关闭 (off) |
| 操作布局 (control layout) | 默认 (default) |

Your team must be able to clear the chosen difficulty of Daily Commissions, Weekly Remnant and Crisis with the game's auto battle. A commission starts with the character you control in the open world, so switch to the strongest one before leaving APC to it.

## How to Report Bugs

- Make sure you run the latest version.
- Upload the error log: under `log/error` there is a zip named after the time, with log.txt and the latest screenshots. If it is not an error but unexpected behaviour, send the log of the day in `log` and at least one screenshot of the game.
- Screenshots show your UID at the bottom left, cover it before posting.

## Known Issues

- **Official CN server only**, 1280x720 only.
- **No open world yet**: gathering, chests, 3D navigation.
- **When commission enemies spawn out of reach of the auto battle**, the character walks to find them but may still fail on time; it then retries the next day. Being improved.
- **Commission chests are claimed at x1**, cutscenes are not skipped but waited out.
- **The homestead only knows 普通金麦 seeds and 5 foods for now**, all kinds become selectable once it switches to the game-data icons.
- **An unexpected popup** that APC does not know makes a task stuck, the scheduler then restarts the game and reruns the task. Please report it as above.

## Development

- [Development guide](docs/DEVELOPMENT.md) (in Chinese): tasks, pages, assets, OCR and tests, state loops as in ALAS / SRC.
- [Game data](docs/DATA.md) (in Chinese): stages, quests, items, recipes and item icons come from the game's own tables, the extracted data is in [AzurPromiliaData](https://github.com/X-Zero-L/AzurPromiliaData).
- [Roadmap](docs/PLAN.md) (in Chinese). Pull requests are welcome.

## About APC

APC is a mod of Alasio. The scheduler, config, backend, frontend, logs and desktop shell are Alasio's; APC adds what is specific to the game: device, recognition, page routing and tasks. It is written the ALAS and SRC way: every run reads the screen and acts on what is there, nothing half-done is saved, and when the game gets stuck the scheduler restarts it and reruns the task.

## Acknowledgements

- [Alasio](https://github.com/LmeSzinc/Alasio): the framework itself, scheduler, config, backend, frontend and desktop shell.
- [AzurLaneAutoScript](https://github.com/LmeSzinc/AzurLaneAutoScript) (ALAS): where it all started, task scheduling and long-term AFK design.
- [StarRailCopilot](https://github.com/LmeSzinc/StarRailCopilot) (SRC): task structure, page routing and combat flow, part of the code is ported from SRC.

Thanks to [LmeSzinc](https://github.com/LmeSzinc) and all contributors of these projects. Third-party components: [THIRD_PARTY.md](docs/THIRD_PARTY.md).

## License

[GPL-3.0](LICENSE)
