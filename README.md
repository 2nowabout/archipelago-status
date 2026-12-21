# Archipelago Status

A status board for a self-hosted Archipelago server.

The official website tracker shows every player's checks, but that page needs WebHost. A plain `MultiServer` does not serve it. Archipelago Status connects to your room and shows the same kind of progress for every player: checks done, total checks for that game, and a completion percentage. It also counts DeathLink deaths.

Connect with any slot name from the room. The board lists every player, including people who are offline.

## What it shows

- Every player in the room, not only the slot used to connect
- Checks done and total checks for each game, plus a completion percentage
- Whether each player is connected or offline
- Deaths per player, and a total for the room
- An OBS overlay with a transparent background

## Requirements

- Python 3
- Archipelago 0.5.0 or newer, for the launcher install
- A self-hosted Archipelago server

The status client uses only the Python standard library.

## Install the status client

A built APWorld is already in `dist/archipelago_status.apworld`. To rebuild it:

```bash
python3 scripts/build_apworld.py
```

Put `dist/archipelago_status.apworld` in your Archipelago custom worlds folder:

- Windows: `C:\ProgramData\Archipelago\custom_worlds\`
- Linux AppImage: `~/Archipelago/worlds/`
- Linux, if Archipelago is in a folder you can write to: the `custom_worlds` folder next to the launcher

Restart the Archipelago Launcher and open **Archipelago Status**.

You can also run it from this folder without the launcher:

```bash
python3 -m archipelago_status
```

## Use

1. Start your Archipelago server.
2. Open **Archipelago Status**.
3. Enter the server address, for example `localhost:38281`.
4. Enter any slot name from the room, and the room password if the room has one.
5. Click **Connect**.

The slot name is only used to join the room. The page still lists every player.

For OBS, add a Browser Source pointed at the overlay URL printed in the terminal, usually `http://127.0.0.1:38282/overlay`. The status page also links to that overlay.

## Deaths and reconnects

Deaths are counted from DeathLink. The status client joins with the DeathLink tag so it can hear those events, and it does not send deaths of its own. A death is counted only when that player's game sends DeathLink.

Check counts come back from the server after a reconnect. If the connection drops, the status client reconnects on its own.

Archipelago does not store deaths by itself. To keep counting while the status page is closed, run the counter on the server machine and leave it running:

```bash
python3 -m archipelago_status.counter --server 127.0.0.1:38281 --slot YourSlotName
```

Add `--password` if the room has one. The counter saves the death count in the room, and the status page reads it when you connect. Start the counter again after a server restart. Deaths that happen while both the counter and the status page are closed are still missed.

## How it works

The client joins as a tracker, so it does not send location checks. It asks the server for `!status`, which already contains every player's checked and total locations, then updates the board as new checks come in.

## Tests

```bash
python3 -m unittest discover -s tests
```
