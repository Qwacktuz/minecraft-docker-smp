# Anti-xray

[AntiXray](https://modrinth.com/mod/anti-xray) by DrexHD (a Fabric port of
Paper's anti-xray) hides ores in the chunk data sent to players. The world on
disk keeps its real ores. It runs with its defaults, so there is no file in
`config/`:

- **Overworld: engine mode 3.** Hidden stone is filled with fake ores, so an
  x-ray view shows noise everywhere. Mode 1 would hide only ores fully
  enclosed in stone, which leaves every ore that touches a cave visible.
- **Nether: engine mode 1.** It hides ancient debris, quartz and gold ore.

**Chests are on the hidden list too** (the default), so x-ray can't find
buried bases. A chest is disguised only when all six neighbours are full,
opaque blocks. Air, glass, slabs, carpet and other chests all count as open, so
any chest a player can see or open arrives as a real chest. Checked on
2026-12-03 with a real client on 26.3, mode 3, standing next to each case:

| Case | What the client received |
|---|---|
| Chest sealed in stone on all six sides | a fake ore (`emerald_ore`) |
| Air in front, air above, glass in front, carpet on top | chest |
| Double chest otherwise sealed in stone | chest (each half) |
| The sealed chest after the stone in front was mined | chest, sent at once |

If players with high ping see fake ores flicker while mining, raise
`updateRadius` from 2 to 3 in `config/antixray.toml` (see the mod's page for
the full file).

## Why Fast Noise is gone

Fast Noise (`zfastnoise`) declares `"breaks": {"antixray": "*"}`, so Fabric
refuses to start with both. Both change how chunk sections store blocks:
AntiXray adds its fake blocks to every section when the section is created,
and Fast Noise writes freshly generated blocks into its own packed storage,
skipping that step. Only one of the two authors could fix that.

Meow Anti-Xray, used before, was removed on 2026-11-20: it showed chests as
stone even to players standing next to them.

## What it costs (measured 2026-12-03)

The setup:

- **Machine:** a 4-vCPU, 15 GB cloud container (shared CPUs), so the
  differences count more than the absolute numbers.
- **Server:** the pinned mod list without BlueMap, Java 25, `-Xmx5G`.
- **World:** a fresh one with a fixed seed.
- **Order:** the setups were run interleaved.

**World generation**: Chunky, overworld radius 1200 (22,801 chunks) and
Nether radius 600 (5,929), 3 runs each:

| Setup | Overworld CPU | Nether CPU | MSPT while generating |
|---|---|---|---|
| Fast Noise (before) | 461 s | 71 s | 0.6 ms |
| AntiXray mode 1 | +3% | +9% | same |
| AntiXray mode 3 | +4% | +14% | same |

Runs varied by about ±5%, so the overworld difference is barely above noise.
Fast Noise's own 10–18% gain didn't show beside C2ME.

**Sending chunks to players**: a pregenerated world, 8 bot clients, each
teleported to a random spot in 2,000 × 2,000 blocks every 10 s for 4 minutes
(about 124k chunks sent per run), 2 runs each.

- **Bots:** they joined as 26.1 clients through ViaFabric and ViaBackwards,
  the same in every setup. Carpet fake players can't be used for this: they
  never confirm chunk batches, so the server barely sends them anything.
- **Results:**

  | Setup | Server CPU per chunk sent | MSPT avg |
  |---|---|---|
  | Fast Noise (before) | 3.9 ms | 24 ms |
  | AntiXray mode 1 | +10% | 25 ms |
  | AntiXray mode 3 | +21% | 24 ms |

  The MSPT figures are high because of the deliberately extreme load.
  AntiXray's work runs off the main thread, so they don't change.
- **In practice:** a fast elytra flyer costs roughly 2–3% of one CPU core in
  mode 3.

**Not tested:** the real world, Hetzner hardware, and real clients.

## Undoing it

Revert the commit. `REMOVE_OLD_MODS` deletes the jar at the next start.

- **World data:** the only trace AntiXray leaves on disk is a few unused
  entries in chunk sections' block lists, which are harmless without the mod.
- **Terrain:** Fast Noise generates the same terrain as vanilla, so putting it
  back changes nothing.
