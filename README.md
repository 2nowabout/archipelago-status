# Archipelago Status

A status client for a self-hosted Archipelago server.

THIS HAS BEEN CREATED WITH AI AND ONLY TESTED IF IT WORKS. USE AT YOUR OWN RISK.

The official website tracker shows every player's checks, but that page needs WebHost. A plain `MultiServer` does not serve it. Archipelago Status opens the standard Archipelago client window, the same kind of window as the Text Client and Universal Tracker. Connect in that window, then open the **Tracker** tab to see every player's checks done, total checks, completion percentage, and DeathLink deaths.

Connect with any slot name from the room. The Tracker tab lists every player, including people who are offline.

## What it shows

- Every player in the room, not only the slot used to connect
- Checks done and total checks for each game, plus a completion percentage
- Whether each player is connected or offline
- Deaths per player, and a total for the room

## Requirements

- Archipelago 0.6.2 or newer
- A self-hosted Archipelago server

Open the client from the Archipelago Launcher. That install already includes the client window.

## Install

A built APWorld is already in `dist/archipelago_status.apworld`. To rebuild it:

```bash
python3 scripts/build_apworld.py
```

Put `dist/archipelago_status.apworld` in your Archipelago custom worlds folder:

- Windows: `C:\ProgramData\Archipelago\custom_worlds\`
- Linux AppImage: `~/Archipelago/worlds/`
- Linux, if Archipelago is in a folder you can write to: the `custom_worlds` folder next to the launcher

If an older `archipelago_status.apworld` is already installed, install this one over it. This build is version 1.3.0, so Archipelago loads it instead of an older copy. Restart the Archipelago Launcher, then open **Archipelago Status**.

## Use

1. Start your Archipelago server.
2. Open **Archipelago Status** from the launcher. The standard client window opens.
3. Enter the server address in the bar at the top, for example `localhost:38281`, and click **Connect**.
4. When the client asks, enter any slot name from the room in the command box. If the room has a password, enter that too.
5. Open the **Tracker** tab to see every player.

The slot name is only used to join the room. The Tracker tab still lists every player.

You can also type the slot name in the server bar as `SlotName@localhost:38281`.

## Deaths and reconnects

Deaths are counted from DeathLink. The status client joins with the DeathLink tag so it can hear those events, and it does not send deaths of its own. A death is counted only when that player's game sends DeathLink.

Check counts come back from the server after a reconnect. If the connection drops, the client reconnects on its own.

Archipelago does not store deaths by itself. To keep counting while the status client is closed, run the counter on the server machine and leave it running:

```bash
python3 -m archipelago_status.counter --server 127.0.0.1:38281 --slot YourSlotName
```

Add `--password` if the room has one. The counter saves the death count in the room, and the status client reads it when you connect. Start the counter again after a server restart. Deaths that happen while both the counter and the status client are closed are still missed.

The counter is a command-line program. It does not open the client window.

## How it works

The client joins as a tracker, so it does not send location checks. It asks the server for `!status` once after connecting, which fills in every player's checked and total locations. After that it listens for item-send events and adds each new check to that player's count.

## Tests

```bash
python3 -m unittest discover -s tests
```
