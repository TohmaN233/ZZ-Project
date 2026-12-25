# Installation Guide

[Chinese overview](README.md) | [日本語 overview](README.ja.md) | [English overview](README.en.md)

## Current release: v0.8.4

The v0.8.4 package links below target its [GitHub Releases page](https://github.com/TohmaN233/ZZ-Project/releases/tag/v0.8.4).
See [PUBLIC_RELEASE_MANIFEST.json](PUBLIC_RELEASE_MANIFEST.json) for package
sizes and SHA-256 values. The Windows build stores decks in
`<installation directory>/data/decks/` and migrates decks from the legacy
per-user directory on first launch. Card selection during the opening mulligan no longer
obscures neighboring cards, startup failures display diagnostic information,
and uninstall may leave some program resources behind to protect player data.

Online play requires both players' clients and the connected server to report
exactly the same `applicationVersion`. Check all three before connecting; the
same requirement applies to self-hosted servers.

## Historical release notes: v0.4.2 and earlier

The historical v0.4.2 release adjusted the proportions of the end-turn button
and combined prompts with controls in a compact action bar, while retaining
automatic hand scaling. The earlier v0.4.1 release fixed an online issue that
could freeze a match after the opponent confirmed the opening mulligan. At
v0.4.2, the online handshake required the client and server
`applicationVersion` values to match exactly, so both players and the server,
including self-hosted servers, had to use v0.4.2. The large media pack remained
separate from program packages; desktop clients can download and install it on
first launch.

### Automatic asset setup introduced in v0.4.0

The v0.4.0 desktop client checks for a complete `asserts/` directory before
starting the game. If it is missing, it asks whether to download `asserts.7z`
from the
[ZZ resource folder](https://drive.google.com/drive/folders/1R8NwBsR2QBvDHUwynZqLooZYI8TlX8TZ).
The current archive is 1,535,230,963 bytes (1.54 GB / 1.43 GiB).
Its files total 1,577,650,106 bytes (1.58 GB) after extraction, including
`Eng-cards/`. Reserve at least 3.2 GB of free space during installation; this
bundle includes the English card faces. Accepting displays download and
extraction progress, checks the archive CRC, and installs `asserts/` beside
the executable (or at the source project root). Cancelling exits without
starting the game. 7-Zip is bundled with the client.

The destination must be writable and have enough space for both the compressed
archive and its extracted files. Installation errors are shown with a retry
option. Existing complete resources skip downloading; an incomplete existing
directory is preserved and reported, so move it aside or complete it manually.
If card or token images are missing, existing players should close the game, rename their old
`asserts/` directory as a backup, and restart to download the latest resource
pack, or manually extract it. Keep `data/`, which contains decks and replays.
`ZZ_ASSET_ROOT` or `ZENONZARD_ASSET_ROOT` can explicitly select another resource
location. Changing the published archive requires updating
`electron/asset-source.json` in a new client build.

## 1. Choose a distribution

Download the package for your platform:

- [ZZ-Project-v0.8.4-Windows-Setup.exe](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.4/ZZ-Project-v0.8.4-Windows-Setup.exe)
- [ZZ-Project-v0.8.4-Linux.tar.gz](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.4/ZZ-Project-v0.8.4-Linux.tar.gz)
- [ZZ-Project-v0.8.4-source.zip](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.4/ZZ-Project-v0.8.4-source.zip)
- [ZZ-Multiplayer-v0.8.4.tar.gz](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.4/ZZ-Multiplayer-v0.8.4.tar.gz)
- [SHA256SUMS.txt](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.4/SHA256SUMS.txt)

- **Windows players:** use the installable desktop package. It includes
  Electron, the frozen Python server, the EX03 and PC04 rules runtime, the current
  runtime models, and the desktop home background `image.png`.
- **Linux players:** use the portable `tar.gz` bundle. It includes the source
  runtime, a Torch-free inference model, `image.png`, and an executable
  `launch-electron.sh`. It is not an AppImage or a native distribution package.
- **macOS players and developers:** use the source ZIP or clone the repository.
- **All players:** on first launch, consent to the automatic `asserts.7z`
  download when assets are missing. Manually downloading and extracting the
  archive from Google Drive is optional.

## 2. Requirements

- Windows 10 or Windows 11 for the installer.
- A Linux system that can run the portable launcher. The Linux bundle prepares
  Node.js, Electron, and Python in the user cache on first launch.
- On Mac, install Python 3.10+ with venv support. The launcher prepares Node.js and npm automatically.
- Windows source builds require Python 3.10+ and Node.js 20+.
- Normal play does not require a dedicated GPU.
- Local AI training requires an NVIDIA GPU, compatible drivers, and CUDA
  PyTorch. Training dependencies are not included in the playable packages.

## 3. Windows installer

Run the v0.8.4 Windows installer. Python,
Node.js, and `npm install` are not required. Start the installed game from the
Start menu or the desktop shortcut.

If the `asserts/` directory is missing, the first launch offers to download
and install it. The destination is beside `ZZ-Project.exe`:

```text
<installation directory>/
|- ZZ-Project.exe
`- asserts/
   |- ZENONZARD_CARDLIST/
   |- images/
   `- ...
```

The installer keeps `image.png` inside the application resources and the
frozen server bundle; it is already included and does not need to be copied by
the player. The installer package excludes the large `asserts/` directory.

Windows builds from the current source store saved and edited decks beside the
executable in `<installation directory>/data/decks/`. Copy the JSON files in
that folder to another installation's `data/decks/` to transfer decks. Default
samples are shipped separately in `resources/default-decks/` and are copied
only when initializing an empty deck store; later updates do not replace saved
decks or restore decks the player deleted. The installer makes the deck folder
writable to ordinary users and preserves it during updates and uninstallation.

At first launch, those builds also import decks from the older per-user
`%APPDATA%\zenonzard-clone\game-data\decks\` directory. Original files stay
there as backups; identical decks are not duplicated and conflicting IDs are
imported as separate decks. Settings and Codeman data remain per-user.
Published v0.5.1 and earlier still read the per-user deck directory and do not
gain the new location until a build containing this change is installed.
Private `data/codeman_ai/`, `ai_challenges/`, training traces, and local
Codeman training actors are not packaged.

To protect player data, uninstall may retain some program resources in the
installation directory.

## 4. Linux portable bundle

Extract the v0.8.4 Linux bundle and run:

```bash
tar -xzf ZZ-Project-v0.8.4-Linux.tar.gz
cd ZZ-Project-v0.8.4
./launch-electron.sh --check
./launch-electron.sh
```

The bundle contains `image.png` at its root, so the desktop home screen does
not depend on the external asset pack. If `asserts/` is missing, the client
asks to download it and installs it at the bundle root beside
`launch-electron.sh`. English card faces are included in that resource pack.

On first launch the existing launcher downloads or prepares the user-scoped
Node.js, Electron, and Python runtime. A network connection is therefore
needed for the first bootstrap unless those runtime files are already cached.

## 5. Source launch and macOS

Use the v0.8.4 source ZIP or clone the repository. The source
package contains the release snapshot, runtime models, tests, documentation,
and `image.png`.

On Mac or Linux, open Terminal in the extracted folder and run `./launch-electron.sh`.
The launcher installs missing dependencies automatically. If the ZIP extractor
removed the executable bit, run `chmod +x launch-electron.sh` first.

Only Windows source builds need the following manual installation step:

```powershell
python -m pip install -r requirements-runtime.txt
npm install
```

Then launch with the platform script. On first launch, missing assets trigger
the same download prompt; accepted resources are installed in the project root:

```powershell
# Windows source launch
.\launch-electron.cmd
```

```bash
# Linux or macOS source launch
./launch-electron.sh
```

If Git LFS is used for a clone, run:

```powershell
git lfs install
git lfs pull
```

## 6. Asset pack details

The v0.4.0 resource archive is `asserts.7z` in the [Google Drive asset
folder](https://drive.google.com/drive/folders/1R8NwBsR2QBvDHUwynZqLooZYI8TlX8TZ).
It is 1,535,230,963 bytes (1.54 GB / 1.43 GiB), and expands to 1,577,650,106
bytes (1.58 GB). It includes `Eng-cards/`; there is no separate English faces
archive for this bundle. Reserve at least 3.2 GB of free space while the
archive is downloaded and extracted. The client validates the archive CRC
before extracting it to the application root.

The expected layout is:

```text
ZZ-Project/
|- image.png
|- asserts/
|  |- ZENONZARD_CARDLIST/
|  |- Eng-cards/              # optional English card, Force, and Mana faces
|  |- audio/
|  |- card_back/
|  |- images/
|  `- video/
|- data/
|- electron/
|- zz/
|- launch-electron.cmd
`- launch-electron.sh
```

For a manual installation, extract the archive so the `asserts/` directory is
at the program root, without an extra nested `asserts/asserts/` directory.

## 7. Launch and settings

The Windows installer starts from the Start menu or desktop shortcut. Source
and Linux builds use the launchers above. Once the client is running, the
persistent top bar or Settings can switch between Simplified Chinese, Japanese,
and English, select the battle BGM track, and turn BGM on or off.

The application checks GitHub Releases for newer versions. A failed update
check does not prevent offline play; diagnostics are written to the Electron
log.

## 8. Online play

- **LAN:** create a room in Online Game and let other players join using the
  address shown by the host. No extra server package is required.
- **Internet:** the default personal server is in Canada. Cross-region
  stability has not been fully verified; users in mainland China may need a
  proxy.
- **Self-hosted:** download [ZZ-Multiplayer-v0.8.4.tar.gz](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.4/ZZ-Multiplayer-v0.8.4.tar.gz)
  and follow [docs/ONLINE.md](docs/ONLINE.md).
- **Client compatibility:** the online handshake requires the client and server
  `applicationVersion` values to match exactly. Both players' clients and the
  connected server must report the same value before they can play together.


See [docs/ONLINE.md](docs/ONLINE.md) for the full online-play notes.

## 9. AI and local training

Local training is optional and is not required to play. The current computer AI
was trained only with the PC01 card pool. PC01R, EX01, PC02, and PC02R DIVINE
were not included in the current training data. Do not treat the AI as a
strength guarantee for the newer packs.

Windows and Linux playable packages omit CUDA/PyTorch training dependencies.
Use the source package, install the CUDA-compatible PyTorch build, and use the
tools under `ai_training/` for experiments. Training may require substantial
GPU memory, time, and disk space.

## 10. Troubleshooting

### Resource installation reports `Redirect was cancelled`

If resource installation reports this error, reinstall the v0.8.4 package from
[GitHub Releases](https://github.com/TohmaN233/ZZ-Project/releases/tag/v0.8.4)
and retry resource setup. The in-game version checker does not offer replacement
packages when the application version remains unchanged.

### Missing cards, characters, music, or video

Confirm that `asserts.7z` finished downloading and that the client completed
CRC validation and extraction. Confirm that `asserts/` is directly beside
`ZZ-Project.exe` for Windows or directly inside the Linux/source project root.

The Windows client also writes the selected asset root and Python server errors
to `%APPDATA%\ZZ-Project\server.log`. If the directory layout is correct but
the game is still empty, attach that file instead of moving the asset pack.

### Missing English card faces

The v0.4.0 resource archive includes English card faces. Confirm that
`asserts/Eng-cards/` exists, then retry the asset download or extract the
complete `asserts.7z` archive again.

### High AI reports a model error

For a source clone, run `git lfs pull` and confirm that the model files are not
small LFS pointer files. The playable installers do not include the training
stack.

### Online Game cannot connect

Try LAN mode first to separate local firewall issues from Internet routing.
The public server is in Canada and cross-region connections may be unstable.

## Acknowledgements

Special thanks to theFeri for providing 50+ high-resolution playmat images, and
to **Valkyrie** for providing the English text.
