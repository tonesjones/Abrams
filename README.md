# Sully Abrams (Deadlock skin)

![Sully Abrams standing in Deadlock with his glowing pistol raised and his book in the other hand](release/fur/in_game.png)

*Screenshot from the game.*

A local skin that turns Abrams into a furry blue monster with an original glowing pistol.
This repo is public and holds meshes and textures converted from game art (see Credits).

**Download:** get the zip from the [latest release](https://github.com/tonesjones/Abrams/releases/latest).

**Current version:** `v1.0.3`, on the releases page. `release/rich/Sully_Abrams_Rich.zip` is the same file. Read `CHECKPOINT.md` before changing
anything. It records how to get the previous version back, what is confirmed in game, what is open, and what has already failed.

**Being tested:** `release/v2/` holds `v2.0`, which nobody has tried in game yet. `Sully_Abrams_v2.zip` has everything;
`Sully_Abrams_v2_safe.zip` leaves out the new effects, sounds, poses and moving fur. If both fail, go back to `v1.0.3`.

**Previous fur:** `release/fur/Sully_Abrams_Fur.zip`. The current version is built from its meshes and textures.

## Install

1. In Deadlock Mod Manager, disable or remove any other Abrams skin.
2. Open the Mods Library, choose **Add Local Mod**, and pick the zip.
3. Fully restart Deadlock.

## Rebuild after a Deadlock patch

This reads the current Abrams from the game and changes nothing in the game folder. It worked on the
installed game on 2026-12-25. Nobody has played a match with a skin built this way yet.

    pip install keyvalues3
    python tools/build_skin.py --skin rich --game "C:/Program Files (x86)/Steam/steamapps/common/Deadlock"

Use `--skin v2` for the version being tested; add `--without effects sounds poses motion` to leave out any of those parts.
To keep the released zip, add `--out` and a folder. Without `--game` it uses the stock Abrams saved
in September 2026. Use `--skin fur` for the previous
fur. Without `--skin` it builds the older smooth skin in `release/repaired/`.

## How it works

`build_skin.py` starts from Valve's compiled Abrams, swaps in new meshes, and leaves his
animations, physics and skeleton untouched. It copies his hitboxes unchanged and converts his
camera anchors to the layout Deadlock has used since October 2026.

| Path | What it is |
|---|---|
| `tools/build_skin.py` | Builds and packs a skin from the saved meshes |
| `tools/fur/` | Makes the fur skin's meshes, textures, pistol and glow |
| `tools/fur/refine.py` | Tidies the fur for close-ups and sets the head and arm proportions |
| `tools/fur/finish.py` | Breaks up fur rows, lays down stray strands, and ties the face to Abrams' face bones |
| `tools/fur/polish.py` | Adds strand detail, gloss and catchlights to the textures |
| `tools/fur/enrich.py` | Makes the v2 fur (and, in commit `51abde5`, the current one): combs the back and shoulders with Blender's hair nodes, bakes shadows, varies the colour. Needs `bpy`, which has no build for Python 3.14 |
| `tools/fur/studio.py` | Used by `enrich.py`: fills bare skin, makes the distance models, stiffens the back spikes, fits the wrist cuff |
| `tools/fur/budget.py` | Used by `enrich.py`: finds which fur is ever seen, and spends the triangles there |
| `tools/fur/review.py` | Draws every pose and angle on one sheet, and scores bare skin, stretching, clipping and triangles |
| `tools/effects.py` | v2: recolours the charge, leap and siphon effects |
| `tools/sounds.py` | v2: makes the pistol, reload, footstep and charge sounds from scratch |
| `tools/animation.py` | v2: reads and changes the game's animation clips. Makes the hero-select pose and the new reload |
| `tools/export_stock.py` | Copies the stock files those three need out of an installed game |
| `tools/scenes.py` | Moves the camera of the loading and MVP screens, and shows the flat hero portrait on the match summary tile |
| `tools/portraits.py` | Repairs the portraits' cut-outs, matches their eyes to the model, and makes the small icons |
| `tools/fur/clips.py` | Reads any of Abrams' animations from his compiled model |
| `tools/fur/preview.py` | Checks the finished package and draws previews of it |
| `tools/SpliceHost/` | Compiled-model reader and writer, and the smooth skin's mesh repair |
| `model_work/fur/` | Saved meshes and materials for the previous fur, which `enrich.py` starts from |
| `model_work/rich/` | The current version's meshes, and the textures that differ from the previous fur |
| `model_work/v2/` | v2: meshes with and without moving fur, textures, and one package each for effects, sounds and poses |
| `model_work/repaired/`, `import_head/`, `fullbody/accepted_baseline/` | Smooth skin: saved mesh, source GLB, September fit |
| `model_work/fullbody/stock/` | Stock Abrams, and his clips for previews |
| `model_work/scenes/` | Stock copies of the two scenes that `scenes.py` changes, and `card.vpk`, the portrait's material and textures |
| `model_work/templates.vpk` | Hero portraits, and compiled files whose formats the build copies |
| `release/v2/`, `release/fur/`, `release/rich/`, `release/repaired/` | Finished zips and previews |

Files from the August and September attempts were removed on 2026-12-22. They are still in the Git
history before that date.

## Credits

- Fur skin mesh and textures: "Sulley Monsters Inc (KH3)", uploaded to Sketchfab by
  guinavarro.al. The page says CC-BY, but also says the model comes from Kingdom Hearts 3, so
  the uploader probably could not license it.
- Smooth skin mesh: "Sully" by Disneyfanatic on Sketchfab, CC-BY-4.0.
- The character belongs to Disney/Pixar. Deadlock and Abrams belong to Valve.
- The pistol, the glow effects and the v2 sounds are original. The v2 ability effects are Valve's, recoloured.
