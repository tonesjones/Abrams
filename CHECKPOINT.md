# Checkpoint: Sully Abrams

## Stable version (2026-12-22)

`release/fur/Sully_Abrams_Fur.zip` is the version the user approved in game and plans to upload as
the mod. Roll back to it if a later change goes wrong.

- VPK SHA256: `ac3801b9938f43f5387219a1459dd1435d4973cb47deda3a1de613b2988b0c31`
- Zip SHA256: `75a8550b80002bfc3bb1221e824f8a89c516dc8aa7904dcfdc7e69bb739a5a24`

The user said "looks good now" after installing it. Over the day they also confirmed the fur color,
the size, the curled tail and the glow. They have not reported on crosshair clearance, hit
registration with the fur model, frame rate, daylight, invisibility, or whether the blue lightning
appears when he shoots. Hit registration was confirmed on the smooth skin, whose hitboxes are built
the same way.

The older smooth skin, `release/repaired/Sully_Abrams.zip`, was confirmed on 2026-12-21.

## Next: match summary screen

On the match summary (MVP) screen the fur on the chest and shoulder breaks into hard-edged, brownish
shards, and the pistol fills the left side of the frame. The face looks fine. The user's screenshot
showed the lit gun strips but no glow layers, so it was probably the build before the layered glow.
Not diagnosed. Things to check first:

- That screen puts the camera very close, and may use a pose this repo has no clip for.
- Tufts are single-sided and follow the nearest skin. A strongly bent shoulder can stretch them or
  show them edge-on.
- The camera angle may come from the `portrait_camera` attachment.

Changing the fur means rerunning the source steps below, so ask the user to attach
`sulley-monsters-inc-kh3.zip` again, plus a fresh screenshot from the stable version.

## Rebuild from the source model

The KH3 download is not in git. Unpack its inner `source/sulley.zip` into
`model_work/fur/source/`, install `requirements.txt`, then run, in `tools/fur/`:
`extract.py`, `fit.py`, `geometry.py`, `gun_model.py`, `glow_shells.py`, `compile.py`. Finish with
`python tools/build_skin.py --skin fur` and `python tools/fur/preview.py check`.

Do not pipe `fit.py` into `head`: it saves at the end, and a closed pipe stops it first.

## What the fur build does

- `fit.py` lowers the T-pose arms onto Abrams' bind pose, straightens the hunched spine (`UPPER`,
  `NECK`), opens the eyes and poses the smile with the model's own bones (`JAW`, `SMILE`), and
  bends the tail along `CURL`. The tail is weighted to `tail_4`..`tail_end`, which Abrams simulates
  as cloth, so the game swings it.
- `geometry.py` cuts the fur strips into opaque tufts, grooms them, and rounds the lips.
- `gun_model.py` and `gun_textures.py` make the original pistol. It has no cylinder, so nothing opens
  during the reload.
- `glow_shells.py`, `glow_textures.py` and `LAYERS` in `gun.py` make the glow: three additive layers
  (rim, veins, smoke) around the pistol and horns.
- `gun.py` also replaces `bull_muzzle_flash.vpcf_c` and `bull_shotgun_tracer.vpcf_c` with short lists
  of Valve's own electric effects.
- Idle size is 3.03 m by 1.52 m, against 2.91 m by 1.44 m for stock. Hitboxes stay stock size.

## Lessons from testing in game

- **Camera:** since October 2026, attachments on `root_motion` must be stored unrotated, or the
  camera never follows the hero
  ([deadlock-mod-manager issue 902](https://github.com/deadlock-mod-manager/deadlock-mod-manager/issues/902)).
- **Hitboxes:** every mesh needs stock's hitbox sets, or shots pass straight through. Never resize them.
- **Smears on the face:** came from corrupt normals in the smooth skin's source model, not its shape.
- **Reversed copies of the tufts:** the fur rendered brown while bare skin beside it was lit normally.
  Removing the copies and brightening the textures fixed it.
- **Blender previews:** they shade the undersides of tufts black. Use `preview.py`.
- **Thin lit strips:** too thin to see at normal distance. Glowing areas must be wide.
- **Starting the book's particle from the model's keyvalues:** showed nothing in game. Use geometry.
- **Stock file names change between patches.** Before pointing at one, check
  `game/citadel/pak01_dir.txt` in SteamDatabase/GameTracking-Deadlock.
- **Deadlock's hero shader is readable** in that same repo:
  `game/citadel/shaders_vulkan_dir/shaders/vfx/pbr.slang`. With `F_TRANSLUCENT` or `F_ALPHA_TEST`,
  opacity is the alpha channel of `g_tColor`.
- **Recompiling Abrams with the CSDK** gives a statue: his animations exist only in Valve's compiled
  file. That is why this project swaps meshes inside it.

## Publishing

The fur skin is built from game art with a doubtful license and shows a Disney/Pixar character. The
user has been told a public upload could be taken down. Keep this repo private.
