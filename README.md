# Radio Swap VI

![Radio Swap VI: replaces the game's own stations](docs/art.png)

**It replaces, it doesn't add.** The other GTA VI radio mods we know of add new stations to the wheel, or play
music over the game's stations while you listen. Radio Swap VI is the only one we know of that swaps the songs inside the game's own
stations: yours are written into the original song slots, so the DJs, ads, NPC cars and clubs keep working around them.

Put your own music on GTA VI's radio stations, on the PC ports of the Xbox Series build 1.0.2.1.
Pick a station and a folder of your songs. The tool fits them into the station's song slots and writes
them into your `audio.rpf`, after backing up the originals. Optionally it also renames the station, shows
your song titles in the radio wheel and swaps the station logo.

> No game content and no music are in this repository. You need your own copy of the game and your own
> audio files. Not affiliated with Rockstar Games or Take-Two Interactive.

## The easy way: RadioSwap.exe

Download the release zip, extract it and open **RadioSwap.exe**. Pick your port's folder, the game folder, a
station and your songs, then install. It needs no Python, no ffmpeg and no patched runner: the station name, titles
and logo are served by a small native mod (`mods\RadioSwap.dll`) that the port loads by itself. Several stations can
be swapped, and each can be undone. The window is in English and Portuguese (it follows Windows; a button switches it); the steps are in `LEIA-ME.txt`.

![The RadioSwap window](docs/window.png)

- **Clubs:** The Vault (its secret station shares the audio) and the Bodega the DJ set of Vice City Rap Radio. These
  are long mixes stored in three layers: music, crowd and room. Your songs go in as one crossfaded mix, in the music
  layer only.
- **Updates:** when a new release is out, an update button shows up. It downloads `RadioSwap-update.zip` from this
  repository's releases, checks its SHA-256 and restarts.
- **Few songs:** they repeat. No original song is left on a swapped station.
- **Testing so far:** names, titles and logos are confirmed in the running game on bogdy 3.1.1 and VODKA Continued
  1.1.4 Beta 3 (Legacy renderer). Native engines (VODKA Native, bogdy DELUXE, Darner) and the clubs are only tested
  outside the game so far: reports are welcome.
- **The mod** (`mod/`, Rust): it wraps the DirectStorage interface the runner gives the game and answers reads of
  the replaced chunks from memory. On native engines, where the game never asks for DirectStorage, it takes the
  place of the game's own file-reading functions and reads the chunks from its files. It writes no game file. Build and package with `empacotar.ps1`.
- **Ports:** VODKA and VODKA Continued (Legacy and Native), bogdy (3.x and DELUXE) and Darner: it needs a port that
  loads `mods\*.dll`, with mods on. The command line below works everywhere.
- **With the Real Car Logos mod:** the station names go into that mod's own text tables, so both work together. Open
  RadioSwap once after adding or removing it.

## Features

- **Any station, any songs:** MP3, FLAC, M4A, OGG, WAV and more, through ffmpeg.
- **Exact fit, no archive rebuild:** songs are encoded exactly like the game's own, so they drop into the
  existing slots byte for byte. Nothing else in `audio.rpf` moves.
- **Automatic slot planning:** each song goes to the slot whose length suits it best. Two short songs can
  share a long slot. A song longer than its slot is cut with a 4-second fade. Volume is matched to the
  stations (about -14 LUFS).
- **Backup and restore:** the original bytes of every slot you change are saved first, and `restore`
  puts them back.
- **Optional extras:** station name, song titles and artists in all 11 languages, and the station logo.
  These need a runner with stream replacement (see [Extras](#extras-name-titles-logo)).

## Works on

| | Songs | Name, titles, logo |
|---|---|---|
| **larp-amd 4.6.1** (Windows, RX 9070 XT) | Tested | Tested, with the patch in `patches/` |
| **bogdy 3.1.1**, **VODKA Continued 1.1.4 Beta 3** (Legacy) | Tested | Tested, with RadioSwap.exe |
| VODKA Native, bogdy DELUXE, Darner | Expected to work | With RadioSwap.exe, not confirmed in the game yet |
| Other ports (LarpCity, VIctory forks…) | Expected to work: only the audio data in `audio.rpf` changes | Need a stream replacement like `LARP_REPLACE_STREAMS` |

Only the Xbox Series build **1.0.2.1** is supported. The tool checks the file sizes and refuses others.

## Requirements

- Your own GTA VI dump, build 1.0.2.1 (the folder with `audio.rpf`, `data.rpf` and `game_scarlett_master.exe`).
- **Python 3.10+** with `numpy` and `Pillow`: `pip install -r requirements.txt`.
- **ffmpeg built with libopus** on PATH, or passed with `--ffmpeg`. The "full" builds from gyan.dev or
  BtbN have it.
- About 100 MB free for the backups of a whole station.

## Install

Download the release zip and extract it anywhere, or clone the repository. Then:

```
pip install -r requirements.txt
```

## Use

Close the game first: the tool writes into `audio.rpf`.

```
# 1. Stations, and how many of their songs can be swapped
python -m radioswap stations --game "D:\GTA6"

# 2. Fit your songs into a station (by name or slug): writes plan.json and shows the fit
python -m radioswap plan jazz "C:\Music\My Album" "C:\Music\Singles" --game "D:\GTA6" -o plan.json

# 3. Write them into the game (originals go to D:\GTA6\radioswap-backup)
python -m radioswap apply plan.json --game "D:\GTA6"

# 4. Optional: station name, titles, logo (see Extras)
python -m radioswap extras plan.json --game "D:\GTA6" --name "My Radio" --logo cover.jpg -o extras

# Undo everything
python -m radioswap restore --game "D:\GTA6"
```

**Tuning `plan.json`:** before `apply` you can edit each song's `title`, `artist`, `start` and `end`
(seconds, for example to skip a music video's intro). Set `priority` to 1 for a song that must get in,
or 3 for one that may be left out, then run `plan` again. `--fill` puts a song in every slot and cuts
more where needed. `--max-cut` sets how many seconds a song may lose otherwise (default 15).

**Checking a slot by ear:** `python -m radioswap listen --game "D:\GTA6" --slot 0x1b321b000 -o check.ogg`.

## Extras: name, titles, logo

The extras change text tables in `data.rpf` and the logo in `data/ttdb/ui/ttdb_ui.ttpf`.
**These files are never written.** A rebuilt `data.rpf` makes larp-amd hang at a black screen, so the
tool writes small replacement blocks of the same size instead. The runner serves them in place of the
originals when the game reads them.

- **Patch for larp-amd:** `patches/larp-amd-4.6.1-replace-streams.patch` adds `LARP_REPLACE_STREAMS`. It
  applies cleanly to the official `amd-4.6.1` tag (`git apply`, then build larp as usual).
- **The env line:** `extras` prints a `set "LARP_REPLACE_STREAMS=..."` line and also saves it in
  `extras\LARP_REPLACE_STREAMS.txt`. Put it in your launcher before larp starts. If you already use the
  variable, join the two lists with `;`.
- **Titles:** they go into the space the replaced songs' old titles used. The string page is laid out
  again, so the totals must fit, and very long titles may not. Keep titles short, or drop "(Remastered)"
  and "feat." tails (`plan` already drops them).
- **Station names:** known for 20 of the 25 stations. For the others, pass the labels with `--label`.
- **Logos:** 19 of the 25 stations use BC1 logos, which can be replaced. The image is center-cropped to
  a square. Five more (AfroBank, Gloriana Blues, The Sniper, Stockyard, Vice City FM) are BC7 and work too.
  Only The Vault's is not supported.

## Limits

- **Fixed slot lengths:** a slot keeps its original length. A shorter song ends in silence before the
  next item. A longer one is cut with a fade.
- **DJ talk:** the station DJ can still talk over the intro and outro windows of the original song.
- **Song order:** the game decides the order and the ad breaks. The first song after tuning in starts at a
  random point.
- **Talk stations:** they work the same way, but their segments are long.

## How it works

- **Audio:** every radio song is an AWC container in `audio.rpf` holding one Opus stream. The format is
  CELT fullband, 20 ms, stereo, hard CBR at 320-byte packets (128 kbps), six packets to a 2 KB page.
  ffmpeg's libopus produces exactly that format (`-b:a 128k -vbr off -application lowdelay
  -frame_duration 20`), so each new packet replaces one old packet. Headers, page tables, sample counts
  and the DJ markers stay untouched.
- **Station and song index:** song offsets come from the station index of
  [leonida-radio](https://github.com/Csence/leonida-radio) (MIT).
- **Text tables:** the format follows vicerpf's notes. Values point at strings by byte offset, so the
  page is rebuilt with every text and the values are repointed. The chunk keeps its exact size.
- **Logos:** BC1 blocks in the store's 4 KB tile order, the layout worked out in leonida-radio.

## Troubleshooting

- **"ffmpeg made a different Opus mode" / "packets are not 320 bytes":** your ffmpeg lacks libopus or is
  very old. Use a current full build.
- **"audio.rpf is … bytes, the supported build's is …":** this is not build 1.0.2.1.
- **The game shows old titles:** the env line is missing from the launcher, or the runner has no stream
  replacement. The songs themselves still play.
- **Something sounds wrong:** check a slot with `listen`, then `restore` and try again.

## Credits

- [leonida-radio](https://github.com/Csence/leonida-radio) by Csence (MIT): radio format notes, the
  station index (`radioswap/data/leonida_index.json`) and logo layouts.
- vicerpf: the text table layout.
- [larp-amd](https://github.com/iceboerg00/larp-amd) (GPL-3.0): the runner the stream-replacement patch is
  for.

## Licence

The tool is under the [MIT License](LICENSE). The files in `patches/` modify larp-amd and are under its
GPL-3.0. Third-party notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Português

**Troca, não adiciona:** os outros mods de rádio que conhecemos criam estações novas ou tocam música por cima
das rádios do jogo. Este é o único que conhecemos que troca as músicas dentro das próprias rádios do jogo.

**Como usar:** coloque suas músicas numa pasta e rode `plan`, que encaixa as músicas nas vagas da rádio.
Depois rode `apply`, que grava no `audio.rpf`, guardando os originais. O `restore` desfaz tudo.

**Extras:** o `extras` troca o nome da rádio, os títulos e o logo. Ele precisa de um runner com
`LARP_REPLACE_STREAMS`; o remendo para o larp-amd está em `patches/`.

**Conteúdo:** nada do jogo nem música vem junto: use os seus próprios arquivos.
