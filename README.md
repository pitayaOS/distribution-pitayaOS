# distribution-pitayaOS

What belongs together: which commit of which project, for which macOS, on which board. It holds no source and no program, only lists. pitayaOS Installer, a Mac app that is not public yet, builds an installer for macOS from them.

**Release 0.1 is a draft.** Its parts have run on a Raspberry Pi 5, most of them in an installation from zero, but nobody has installed exactly this set yet.

| File | Says |
|---|---|
| `release.json` | the release, the versions of macOS, the boards, and how well each is tested |
| `macOS/<build>.json` | for one macOS: what the Mac needs, each project with its commit, the kexts of Apple's that go with ours, and the start arguments |
| `boards/<manufacturer>/<board>.json` | for one board: its components and options, on which kind of it this was tested (`tested`), and what is missing |
| `local.json` | yours, never published: folders on your Mac to take instead of the commits (see `local.example.json`) |

## How to read them

- **Status.** `tested` was installed and used on that board, `experimental` has started there, `untested` never ran, `planned` can't be chosen yet.
- **Components** of a board are needed `always`, or by an `option`. `builds` names their parts. With `only`, a part is in the kernel collection of Recovery (`recovery`) or of the installed macOS (`everyday`) alone.
- **Projects** say which parts they build. `steps` are commands for bash in the project's folder, `products` says where each part lies afterwards, and `uses` names tools of ours that must be in `PATH`. planckBoot has the `maker` `loader` instead: the app builds it itself.
- **Requirements** are `for` an installation, for an `update` of it on the board, or both. `address` is a page where a person gets it, `bytes` the room it takes, `needed` the projects that want it.
- **Apple's kexts** come from the Kernel Debug Kit on your Mac. `leaveOut` names one that must not be there together with a part of ours.
- **Start arguments** have the `stages` they are for: `recovery`, `update` (the installer's second stage), `firstStart` and `macOS`.

Nothing of Apple's and no firmware of a radio chip is in here or may be added.

## Checking

```sh
python3 Tools/check.py            # do the lists fit together?
python3 Tools/check.py --online   # and are the commits on GitHub?
```

## A new version

A set that was installed from zero on a board gets a tag with the name of its `release`; there is none yet. The app carries a copy of the lists and does not fetch them from here.

## License

Apache-2.0, see [LICENSE](LICENSE). This project is not affiliated with or endorsed by Apple Inc. or Raspberry Pi Ltd. macOS and Mac are trademarks of Apple Inc. Raspberry Pi is a trademark of Raspberry Pi Ltd.
