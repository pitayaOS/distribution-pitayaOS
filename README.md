# distribution-pitayaOS

What belongs together: which commit of which project, for which macOS, on which board. It holds no source and no program, only lists. [pitayaOS Installer](https://github.com/pitayaOS/pitayaOS-Installer), a Mac app, builds an installer for macOS from them.

**Release 0.1.1 is experimental**, with a set for macOS 27.3.1 and one for 26.7.5. Both were installed on a Raspberry Pi 5 from the beginning. 27.3.1 was installed on December 31, 2026, with the startup settings in a partition of the drive, which is the default, and with them on a flash chip. Both times it had an earlier kernel and graphics driver; the ones named here were put in afterwards, on the board with the chip. 26.7.5 was installed on December 30 with the settings on a flash chip, and not in a partition yet.

| File | Says |
|---|---|
| `release.json` | the release, the versions of macOS, the boards, and with which macOS each board goes and how well the two are tested |
| `macOS/<build>.json` | for one macOS: what the Mac needs, each project with its commit, Apple's kexts that go with ours, and the start arguments |
| `common.json` | what every board needs of ours |
| `chips/<chip>.json` | what every board with this chip needs, and the files for its own firmware |
| `boards/<manufacturer>/<board>.json` | what only this board has, on which kind of it this was tested, what is missing, and `on`: the files that it stands on |
| `local.json` | yours, never published: folders on your Mac to take instead of the commits (see `local.example.json`) |

## How they add up

A board gets all components and options of the files in `on`, in their order, and then its own. Nothing replaces anything: the same `id` twice is a mistake. A component with `"macOS": {"from": "27"}` or `{"before": "28"}` is only there with those versions, and its option with it. A part that two components name is built once. A board goes only with the macOS that `release.json` names for it, and each part has to be built by a project of that macOS.

## How to read them

- **Status**, of a board with a macOS: `tested` was installed and used there, `experimental` has started there, `untested` never ran. A value of an option can be `planned`: it can't be chosen yet.
- **Components** of a board are needed `always`, or by an `option`. `builds` names their parts. With `only`, a part is in the kernel collection of Recovery (`recovery`) or of the installed macOS (`everyday`) alone.
- **Projects** say which parts they build. `steps` are commands for bash in the project's folder, `products` says where each part lies afterwards, and `uses` names tools of ours that must be in `PATH`. planckBoot has the `maker` `loader` instead: the app builds it itself.
- **Requirements** are `for` an installation, for an `update` of it on the board, or both. `address` is a page where a person gets it, `bytes` the room it takes, `needed` the projects that want it.
- **Apple's kexts** come from the Kernel Debug Kit on your Mac. `leaveOut` names one that must not be there together with a part of ours.
- **Start arguments** have the `stages` they are for: `recovery`, `update` (the installer's second stage), `firstStart` and `macOS`.

Nothing of Apple's and no firmware of a radio chip is in here or may be added.

## Checking

`python3 Tools/check.py` says whether the lists fit together, with `--online` also whether the commits are ours, and with `--against <folder with the lists of before>` what changes for each board.

## A new version

A set becomes a release when it was installed on a board from the published commits alone; there is none yet. `sign.py`, started from a copy of `Tools` outside of this folder, shows what changes and signs it: `SIGNED.json` has its number and the sum of each list, `SIGNED.json.sig` the signature, and that commit gets a tag with the name of the `release`. The app takes only the highest tag, only if our key has signed it, and never an older release than it has had. Without one it has its own copy. `schema` in `release.json` goes up only for a word that limits or replaces something. An app that doesn't know the number keeps its own copy. It also does so if the lists have a chip, a set of parts, a build step, a start argument or a firmware file that it doesn't know; new commits alone are fine. So a board with device trees of its own needs a new version of the app first, and a new chip also its parts in `Tools/check.py` and the app's `ListsCheck.swift`.

## License

Apache-2.0, see [LICENSE](LICENSE). This project is not affiliated with or endorsed by Apple Inc. or Raspberry Pi Ltd. macOS and Mac are trademarks of Apple Inc. Raspberry Pi is a trademark of Raspberry Pi Ltd.
