# Checkpoint: Sully Abrams

## Current version (2026-12-22)

`release/fur/Sully_Abrams_Fur.zip` holds the match summary screen fix and the
polish pass, both described below. The fix without the polish is in commit `1b5fc2c`.

The user said "looks good merge it" about this build. They did not say which of the in-game checks
listed under "Polish pass" they had done.

- VPK SHA256: `15fac3e675d9d8cd238a45e35489955422825d64cee7417418f76fd555e2ad14`
- Zip SHA256: `112e80e6c4123e8fa6beb1972103d4ca4ab1c326dde8ec78bcd2bae2019788c1`

## Previous version, for rollback (2026-12-22)

The version the user approved in game is in commit `947c7d4`. To get it back:
`git checkout 947c7d4 -- release/fur/Sully_Abrams_Fur.zip model_work/fur model_work/templates.vpk`.

- VPK SHA256: `ac3801b9938f43f5387219a1459dd1435d4973cb47deda3a1de613b2988b0c31`
- Zip SHA256: `75a8550b80002bfc3bb1221e824f8a89c516dc8aa7904dcfdc7e69bb739a5a24`

The user said "looks good now" after installing it. Over the day they also confirmed the fur color,
the size, the curled tail and the glow. They have not reported on crosshair clearance, hit
registration with the fur model, frame rate, daylight, invisibility, or whether the blue lightning
appears when he shoots. Hit registration was confirmed on the smooth skin, whose hitboxes are built
the same way.

The older smooth skin, `release/repaired/Sully_Abrams.zip`, was confirmed on 2026-12-21.

## Match summary screen fix

The user reported jagged brown fur on the chest and shoulder, and said the face, body and arm
proportions looked off. The closest pose is `ui_pose`, one of the 300 clips inside Abrams' compiled
model. The gun sits a little lower in it than in the screenshot, so the game may adjust the pose.
`tools/fur/refine.py` fixes, on the saved meshes (no source model needed):

- **Shards:** each corner of a tuft followed a different patch of skin, so tufts folded when the arm
  was raised. Each tuft now has one set of weights. Tufts stretched by over half in `ui_pose` went
  from 11.1% to 0.0%. Folded tufts also had normals facing away, which is the likely cause of the brown.
- **Bald neck ring:** the source has fur there, but under the skin. 960 tufts were added to skin that
  shows bare in five poses.
- **Proportions:** head 10% smaller, arms 16% thicker. Joints, hands, gun and hitboxes are unchanged.

`release/fur/summary_before_after.png` shows old (left) and new (right). Still to check in game: this
screen, the color of the shoulder under its orange light, and that normal play looks right. The
pistol still fills the left of the frame, because the camera is close to it.

`refine.py` refuses to run twice. To change its settings, first restore the unrefined
`model_work/fur/donor.vmdl_c` from commit `947c7d4`.

## Polish pass

- `polish.py`: strand normal map for the fur, brighter irises with a painted catchlight, and gloss for
  the eyes, teeth, nose, claws and horns. Like `refine.py`, it runs once; restore
  `model_work/fur/assets.vpk` from `947c7d4` before running it again.
- `mouth_lining` in `refine.py`: a dark wall behind the teeth, so shoulder fur no longer shows through.
  A trace can still show at one mouth corner in `ui_pose`. Deleting those tufts instead left the
  shoulder bald in idle.
- `tools/portraits.py`: every black pixel in the five portraits was transparent (pupils, mouth, neck).
  Only the background is now. It also makes the map icon `bull_mm_psd`, which was still stock Abrams.
  `bull_sm_psd_19f8ca40` is still stock: its color encoding is not understood.
- `preview.py closeup` draws gloss and normal maps. Its lighting is a guess, not Deadlock's.

To check in game: (1) summary screen, (2) proportions in play, (3) eyes, nose and teeth up close,
(4) fur texture near and far, for shimmer, (5) map icon, (6) portraits in hero select and the top bar,
(7) frame rate.

## Rebuild from the source model

The KH3 download is not in git. Unpack its inner `source/sulley.zip` into
`model_work/fur/source/`, install `requirements.txt`, then run, in `tools/fur/`:
`extract.py`, `fit.py`, `geometry.py`, `gun_model.py`, `glow_shells.py`, `compile.py`. Finish with
`python tools/build_skin.py --skin fur` and `python tools/fur/preview.py check`. `compile.py` applies
`refine.py` and `polish.py` itself; that route has not been run since the change, for lack of the source model.

Do not pipe `fit.py` or `refine.py` into `head`: they save at the end, and a closed pipe stops them first.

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
- Before `refine.py`, idle size was 3.03 m by 1.52 m, against 2.91 m by 1.44 m for stock. Hitboxes stay stock size.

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
