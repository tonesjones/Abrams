# Checkpoint: Sully Abrams

## Start here: MVP framing (2027-01-01, loading screen seen in game, MVP screen not yet)

`release/rich/Sully_Abrams_Rich.zip` is `v1.0.5` with one change: the camera of `maps/ui/hero_prefabs/abrams`, which the MVP
screen and the loading screen share. The user's MVP screenshot (2000x1128) had the horn tips 18.6% below the top, an empty band
above them, and arms and body that looked small next to the head. `release/rich/framing_mvp.png` shows both screens through the
old camera (left) and the new one (right).

- VPK SHA256: `32aa405f2d7942feb4715757152cf9503c6b88dd8170e0a064739d607f7254e1`
- Zip SHA256: `24a45ba846a192def7ac3079083959c90cb7369048de7a798c2b01d3eb8a074e`
- To undo it: `git checkout 17fffe6 -- tools/scenes.py release/rich/Sully_Abrams_Rich.zip`, or install the zip from release `v1.0.5`

| Camera | Origin | Pitch | Yaw, roll |
|---|---|---|---|
| Stock | 62.179 -208.217 30.424 | -14.39 | unchanged |
| `v1.0.2` to `v1.0.5` | 65.631 -239.484 37.52 | -12.64 | unchanged |
| This build | 59.324 -225.068 65.0 | -4.58 | unchanged |

**The camera looks up at him.** In Source a negative pitch tilts up, and the old camera sat at 37.5 inches, about hip height, 12.6 degrees
up. In the projection, lowering the camera 10 inches makes his shoulders smaller next to his head (0.49 of its height instead of 0.52),
and raising it 20 inches makes them larger (0.61). So "lower the camera" would have made the arms smaller. This build raises it 27.5 inches, tilts it up 4.6 degrees
instead of 12.6, and moves it 21 inches closer to his head (214 instead of 235). Raising it further makes the arms larger still, but
pushes the loading screen's pistol down and left: at 80 inches it would run off the bottom.

**Numbers**, from ui_pose and the `v1.0.5` mesh, 16 degree vertical field of view:

| | Before | After |
|---|---|---|
| MVP: horn tips below the top | 18.6% | 5.0% |
| MVP: head height on screen | 48% | 48% |
| MVP: head, across | 58.9% | 61.6% |
| MVP: neck, down | 53% | 41% |
| Shoulder width / head height | 0.52 | 0.62 |
| Gun arm length / head height | 0.42 | 0.51 |
| Book arm length / head height | 0.69 | 0.73 |
| Loading: horn tips below the top | 6.0% | **-9.4% (cut off)** |
| Loading: pistol's left edge (name ends at 31%) | 32.2% | 32.5% |
| Loading: pistol, top to bottom | 46% to 93% | 47% to 97% |

- **MVP mapping.** With the 16 degree calculation the old camera puts the horn tips 9.7% below the top, not the 18.6% of the
  screenshot. The previews add a plain 8.9% downward shift, fitted to that one point. If the screen also scales him, the 5% target
  may land a few percent off.
- **Loading mapping.** The correction in the section "Summary card fix and loading screen reframing" is 1.14 times larger measured from the
  top-left corner, then 4% left and 5% up. That reading reproduces its numbers for the old camera (pistol at 32%, horns at 6%).
- **Known conflict: the loading screen will very likely cut off his horns.** Both screens use one camera, so raising the MVP horns
  by 13.6% of the screen raises the loading horns by about 15.5%. Keeping them in frame on the loading screen means leaving the
  MVP horns at about 15%. A camera with the same height and proportions that does that: origin `59.023, -224.398, 65.0`, pitch
  `-6.21` (MVP horns at 15%, loading horns at 2%, loading pistol 58% to 109% down).
- Only `maps/ui/hero_prefabs/abrams/entities/default_ents.vents_c` differs from `v1.0.5` inside the VPK; the summary tile's scene,
  the model, abilities and sounds are the same bytes. `python tools/build_skin.py --skin rich` at `17fffe6` rebuilt the `v1.0.5` VPK
  byte for byte before the change. `preview.py check` passes.
- `python tools/check_camera.py 17fffe6` proves it: it stops if any other file, entity or key changed, or the camera's yaw or roll.
- The projection and preview scripts are not in the repo. They pose ui_pose with `clips.py`, place the model at the scene's `hero_root`
  (origin 0, 0, 2.969, yaw 234.872) and draw with `preview.py`'s renderer.

**Seen in game, loading screen (user's screenshot, 2000x1135).** Both horns are in frame: the right horn's tip touches the top edge and
its glow reaches it, and the left horn's tip sits about 5% down. So the prediction of horns 9.4% past the top was wrong, and the loading
correction above does not hold for this camera. The pistol starts at about 33% across, right of the name and the ability icons. The glow
round its muzzle touches the fourth icon, but the pistol does not cover it. The pistol spans about 44% to 86% down, not the predicted
47% to 97%. His head is centred about 72% across. The book shows at the right edge, partly behind his shoulder.

To check in game: MVP screen and loading screen. On the MVP screen, the horn tips near the top and his shoulders and arms larger next
to the head. On the loading screen, whether the horns are cut off, and whether the pistol still clears the hero name.

## The portrait's head and grin (`v1.0.5`, published on 2026-12-29, not yet seen in game)

The user asked for the face of the hero select portrait: a long head that widens down to a big chin, with its smile and teeth.
`release/rich/head_shape_before_after.png` shows the portrait, then the last build and this one, close and from 300 inches.

- VPK SHA256: `976e3a85ce8f4bd6f11981d46b2700708254ffced3971ff8fc4b3653b29fce64`
- Zip SHA256: `1979455b96668b46e20d23b8a46c51110cff55c5ec9d856a1110903121e6aae7`
- To undo it: `git checkout 45117ae -- release/rich model_work/rich tools/fur`

The face is now made in three steps from `v1.0.4`'s donor. Each runs once, so to retune anything start again from the first line:

    git checkout 4fca099 -- model_work/rich/donor.vmdl_c
    python tools/fur/shape.py
    python tools/fur/smile.py
    python tools/fur/expression.py
    python tools/build_skin.py --skin rich

- **`shape.py` (new).** `WIDTH` fills out the temples and widens the jowls by up to 3 inches a side. The lower lip drops 1.6 inches (`OPEN`), and
  the chin 2 more and 1.1 forward. The lower teeth follow only 40% of the lip's drop, so the row shows. The tongue sinks out of sight.
  Points move by their share of weight on the head and face bones, so the chest behind the chin stays put.
- **`smile.py`.** The lower lids turn 13 degrees, not 27. The old turn cut a flat line across the irises and left bare patches under the eyes.
- **`expression.py`.** The higher corner is now his right, as in the portrait, and rises 1.45 inches. His left brow lifts half an inch.
- **Known fault, older than this build:** in the heavy melee and the charge his left arm passes through his head, and its fur shows in his
  mouth. The deeper mouth shows more of it. It comes out past his teeth, so the dark wall behind them cannot hide it.
- `preview.py check` passes. Hitboxes, the skeleton, textures, abilities and sounds did not change. The mesh bounds were not recomputed.

To check in game: the face up close, talking and blinking, the chin when he looks down, and the mouth in the charge.

## His own smile (2026-12-29, replaced by the build above)

`release/rich/Sully_Abrams_Rich.zip` is the Duchenne smile build below, made more like him. `expression_stages.png` (in commit `45117ae`)
shows the four stages side by side, up close and from 300 inches: the smile build, brows lowered, then the asymmetry, then the lid polish.

- VPK SHA256: `53bca5ac31a6fcfb561a27ff6c05d3b0e0e0596d0d980340b0d88ffbe04b393d`
- Zip SHA256: `44d95e4b90475808071b0f6bfb96027225925ab4f7f4729c0f4d4a9d97f5bf44`
- To undo it: `git checkout 5cab72d -- release/rich model_work/rich`

`tools/fur/expression.py` runs after `smile.py` on the same donor, the same way: one smooth field moves skin, fur and mouth, and it runs once.
`python tools/fur/expression.py brows asymmetry` applies only some parts.

- **Brows.** The inner ends come down 1.1 inches and in a little, and the outer ends lift 0.3, so the brows tilt down to the middle
  and agree with the smile. Before, the raised inner brows made the grin read as worried.
- **Asymmetry, his left side only.** The left mouth corner rises 0.85 inches further, a small dimple dents the cheek just outside it,
  and the left cheek and lower lid push up further (10 degrees more lid turn), so that eye squints more.
- **Lid polish.** The fur below each lower lid slides up 0.4 inches over the bare lid's edge, so the lid band reads narrower. It moves
  only across the face. Sliding towards the eye's centre sank the fur into the cheek and opened bare patches.
- **Mouth-line fur: not changed.** The gaps above the upper lip come from too few strands, not misplaced ones. Moving that fur only sank it
  into the muzzle. Fixing it means growing more strands in `enrich.py`.
- `preview.py check`: close skin 3.34% faces against their normals (was 3.36%), close fur 0.38% (was 0.29%).
- The flat-looking patches on the cheeks below the eyes were there before this build. The lid polish does not remove them.
- The portraits in hero select, the top bar and the summary card are painted art, not renders of the model, so they do not show this
  smile. Replacing them with renders would change their style.

To check in game: the face up close and at normal distance, blinking with the squinted left lid, and the brows in the face animations.

## Duchenne smile (2026-12-27, built, replaced by the build above)

`release/rich/Sully_Abrams_Rich.zip` is `v1.0.4` with a fuller smile: the cheeks rise until the lower lids push up over the bottom of
the irises, and the mouth corners sit further out and higher, about 20% past the reference, because the grin reads smaller at game
distance. `smile_before_after.png` (in commit `5cab72d`) shows `v1.0.4` (left) and this build (right), close up and from 300 inches.

- VPK SHA256: `044ae90fb49928ceacbd3a013a8ccea14badd4ec2544899d4edec30cf8ab58f6`
- Zip SHA256: `e02a2e4135cfb89343788e90cac1832df6e41711725717f5f13fcba2cc7e6a47`
- To undo it: `git checkout 4fca099 -- release/rich model_work/rich`, or install the zip from release `v1.0.4`

`tools/fur/smile.py` moves the finished rich donor's vertices through one smooth field, so the coat is not grown again and fur goes
where the skin under it goes. Only the skin, fur and mouth (detail) meshes of the four levels change. The eyeballs, horns, glow, pistol,
weights, textures, abilities and sounds are the same as `v1.0.4`. It runs once; restore `model_work/rich/donor.vmdl_c` from git to retune.

- **Lower lids** slide up over the eye by one arc (`LID_TURN`), not a rigid turn: turning skin 4 inches out by the same angle tore the
  bridge of the nose. They fade out towards the nose (`LID_INNER`), and stand `LID_LIFT` further off the eye so the rim clears the
  iris. Pushing every point out to one radius instead folded the rim tucked under the iris over the outside (76 flipped triangles).
- **Cheeks** (`CHEEK_MOVE`) and **mouth corners** (`CORNER_MOVE`) are Gaussian moves around fixed points.
- `preview.py check` passes. Faces against their normals: close skin 3.36% (was 3.29%), close fur 0.29% (was 0.17%).
- The mesh bounds and bone boxes were not recomputed. Nothing moves more than 1.8 inches, all of it on the face, well inside the head's box.
- The portraits (hero select, top bar, summary card) are still pictures of the old smile.

To check in game: the face up close and at normal distance, blinking (the lid bones still move the turned lids), and the summary card.

## `v1.0.4`, published on 2026-12-27

`release/rich/Sully_Abrams_Rich.zip` was `v1.0.3` with a new coat of fur, and a fix to the foot of the match summary card. It is the
published file, and the user approved both changes in game.

- VPK SHA256: `8354dc1c05690eb97a302d04e84569fa54199acd14287b74aefe8be70d05a2e3`
- Zip SHA256: `a239c3df58f226e8332b6b76904d21a52f8ca80087e621e6536344d01430c839`
- To undo it: `git checkout 3874619 -- release/rich model_work/rich tools`, or install the zip from release `v1.0.3`

Against `v1.0.3`, the summary card's scene, the fur and skin meshes and three textures differ (fur, skin, and a trace in the mouth's shadows). Abilities, sounds, poses, pistol,
glow and materials are the same files. Triangles: 242,057 up close (241,853 before), and the same as before at the other three levels.

- **Foot of the summary card (2026-12-27, confirmed in game).** The art's fade to black ended in a straight line above the stats, with the tile's dotted
  backdrop below it. The material is either solid or see-through, so the art cannot fade into the backdrop. `corners()` in `scenes.py` now has a third row of
  points that carries the black past the tile's bottom edge. The portrait's place, size and texture did not change. Ending the black in strands of fur
  was tried in a mockup: it looked like gashes behind the stats.
  The build without this fix, whose fur the user approved in game, is in commit `12032bc` (zip `fa5d23f52f3453470ad39fdd73fe3a07b3a4732ac53228d03b621d503a60ecbe`).
- **Back of the head.** Its fur was wide tufts with square ends. `NAPE` and `CROWN` in `enrich.py` lay down narrow strands that end in a point, and
  they get short and flat towards the horns.
- **The rest of the coat** is grown again the same way as before. Fur that is never seen is left out (`budget.py`).

In `review.py` less bare skin shows overall in all six poses (6.8 to 8.0%, before 7.1 to 8.2%). The neck shows a little more in the idle, run, leap and
reload (at most 5.5%, before 4.7%), and the crown in the melee (2.1%, before none).

**Seen in the user's recording of this build:** the back of his head is combed fur, standing and running. Siphon, charge and leap draw as in stock. No bare
neck shows in the frames of the leap. The user then said to merge. They did not comment on smoothness or sound.

Cloud sessions cannot create releases. Publish from the user's computer with `gh release create`, once they say to.

**`v2.0` was tried and dropped (2026-12-27).** The user played it and saw no improvement. It is in commit `9748ec0`. What it taught:

- **Recoloured ability effects failed.** With the 70 files of `effects.py` installed, siphon drew nothing at all, though it did its damage. The files matched
  stock field by field, so the likely cause is the rewritten encoding, but that is not proven. The two pistol effects from `gun.py` are written the same way and do
  work. Do not ship rewritten stock effects without a test in game.
- **Replaced sounds load.** The game plays files made by that commit's `sounds.py`. The user called the gun sounds a downgrade and wants stock sounds.
- **A lighter coat looks worse.** At 160,000 triangles most tufts are single blades, which look like leaves on his lower back in game. A blind review scored it
  5.5 against 6.1 for `v1.0.3`. Keep `BUDGET` at 242,160.
- The game plays `models/heroes_wip/abrams/clips/*.vnmclip_c`, not the clips inside the model. `animation.py` in that commit reads and writes them. Its hero pose
  and reload were never confirmed in game.
- `F_SHEEN`, or any shader switch that `v1.0.3` lacks, could stop him being drawn. Leave them alone.

**Seen in the user's recording, not fixed:** below his waist, wide flat tufts look like plates from behind. `v1.0.3` has them too: `region()` in `enrich.py` stops the
new strands at a height of 63 inches.

**Confirmed in game by the user, 2026-12-26 and 27**

- The card shows the flat portrait, bright, with the stats readable below his chin. The frame cuts off a little of the
  horn on the right, as placed. The "MVP" label covers the left horn but not his
  face, and five stats fit below. "Key Player" uses the same strip and has not been seen on his card.
- The MVP screen looks right: his whole face and both horns show, and the hero name sits below his chin. The pistol is behind
  the stats, which stay readable, and a warm light turns one shoulder yellow. Leave both: the loading screen very likely
  shares this camera.
- The game ran smoothly. Performance on slower computers is untested.
- The dark slits are gone up close, and the cuff and back spikes look right from behind.
- From the player's view the trigger does not show through his finger. That item is closed.

## Flat portrait on the match summary card, third attempt (2026-12-26, approved in game, released as `v1.0.3`)

`release/rich/Sully_Abrams_Rich.zip` is this build.

- VPK SHA256: `baa1a7e027c497d691de2720d799c5f4d9d852ae8a177bfadd3a9ef6ee463e43`
- Zip SHA256: `c4f12d0684ccf724fd16b76a63f02eff8d9946ead47bdffc145a4ee15827fa37`
- To undo it: `git checkout 83f191b -- release/rich/Sully_Abrams_Rich.zip tools/scenes.py tools/build_skin.py`, delete
  `model_work/scenes/card.vpk`, or install the zip from release `v1.0.2`

**What `v1.0.2` showed in game.** Both horns fit, the orange cast is gone, and the pistol clears the hero name on the
loading screen. The card's face is too dark, and the user wants the flat portrait.

**What is different this time.** The first two attempts replaced the hero entity's model, and the 3D model still
showed. This build leaves that entity alone.

- The scene's floor shadow is a static mesh in the map, not an entity. `scenes.py` turns it into a rectangle with
  the portrait on it, inside Valve's own compiled mesh file.
- The camera keeps the PR #12 position, which worked in game, but faces the other way. The hero is 186 inches behind it.
- The map's bounds in `world.vwrld_c` now enclose the card. Without that the game may not draw it.
- The placement allows for the 1.18 times enlargement measured in game.
- `card.vpk` holds the material and textures that `tools/card.py` compiled in commit `d2ca7cf`. The light patching
  is gone from `scenes.py`; it is in commit `83f191b`.

Against `v1.0.2`, the card's scene changed and four material files are new. `preview.py`'s check passes on this package,
and `build_skin.py --game` builds on the installed game.

If a Deadlock update ever leaves the card empty, suspect the material or the bounds first.

## Rich fur, studio review fixes (2026-12-25, released as `v1.0.2`)

`release/fur/` did not change. `tools/fur/enrich.py`
makes the meshes and textures, and calls the new `tools/fur/studio.py`.

- VPK SHA256: `6a2c959c2fb2e5be4e478c598c05e593dac549873cb87642f13c7441bb4e9f59`
- Zip SHA256: `3a97d2e09c5c849e7c9e8fe4829c00d19af2007d75db23eef0384806641577b0`
- To undo it: `git checkout f6e467b -- release/rich model_work/rich tools/fur/enrich.py tools/fur/compile.py`,
  or install the zip from release `v1.0.1`

**Seen in the user's recordings of this build.** The eyes, upper arm, wrist cuff, glow, charge and leap look right.

**Not confirmed in game.** The user chose to release without these checks: (1) the match summary card (both horns in
frame, no orange cast, face bright enough), (2) the loading screen (the pistol clears the hero name), (3) frame rate.

- **Dark slits.** Most of the dark pixels were bare skin between clumps, not tuft roots. The skin under the fur is lighter
  now. `studio.fill()` casts rays from the skin in four poses and adds strands where the skin shows.
- **Distance models.** Far tufts are 3 triangles that end in a point. The skin, face and glow layers shrink too.
  Triangles at the four levels: 241,853, 102,128, 49,703 and 24,817. Before: 242,160, 152,642, 109,223 and 91,438.
  Stock Abrams: 120,628, 78,403, 39,740 and 17,406.
- **Budget.** The limit is now triangles, not tufts: the close model may not pass 242,160.
- **Shape.** Fingers and feet have short fur. Each back spike has one set of weights, so it cannot bend. The left wrist
  is narrower, so that the stock handcuff shows.
- **Textures.** The glow textures are 512 or 1024 instead of 2048. Roughness varies on the fur, bare skin and pistol.

**Tried and failed in game. Do not repeat:**
- Removing the painted highlights in the eyes. The gloss alone left the pupils flat black.
- Short strands on the lip edge. Their shadows looked like stubble.

**Open:** a small patch of square gaps behind the crown, bare toe undersides in the charge, blunt fur under the chin,
a bare patch under the tail, a few sideways tufts on the lower back, and a close model twice as heavy as stock.
A second independent review graded this fur 6.8/10. The first gave 6.5.

`enrich.py` needs `bpy`, which has no build for Python 3.14. This build used Python 3.13 with `bpy` 5.3.1. It took
under 4 minutes with Deadlock open on a 32 GB computer. `build_skin.py --game` also built on the installed game, and both packages
pass `preview.py check`.

`release/rich/full_before_after.png` and `close_before_after.png` show the `release/fur` build (top) and this one (bottom).

## Match summary card: closer camera and neutral lights (part of `v1.0.2`, not confirmed in game)

In game the PR #12 build still showed the 3D model on the card. **Renaming `hero_root` to `card_root` failed**, and so
did the flat portrait before it. Do not try to replace the model again. `tools/card.py`, `card.vpk` and the flat
card are gone, and the scene names the stock model again. The PR #12 camera did work on the card.

- VPK SHA256: `19d5e30fb196eb3fde47e4fd8f7b52b8bfe1f18c85eaf7746c3d451fbe2a1b60`
- Zip SHA256: `2d521fdf7a431fc9513551f23d1671329a57eb558391e066dbe32ae569d0dbb6`
- To undo it: `git checkout d2ca7cf -- release/fur/Sully_Abrams_Fur.zip model_work/scenes/card.vpk tools/card.py tools/scenes.py tools/build_skin.py tools/portraits.py`
  (that `build_skin.py` cannot build `--skin rich`)

Against the PR #12 package, the card's scene changed and the five flat card files are gone. Nothing else differs,
and the loading screen's scene is byte-identical. Its PR #12 framing is still not confirmed in game.

| Card scene | Stock | PR #12 | Now |
|---|---|---|---|
| Camera origin | 47.358 59.036 57.440 | 88.212 172.519 43.615 | 75.032 147.375 45.304 |
| Pitch, yaw | -28.27, 225.6 | -12, 243 | -12, 243 |
| Key Light | 191,191,191 at 285 lumens | stock | 191,191,191 at 430 |
| Fill Light | 218,79,0 at 703 | stock | 225,228,235 at 80 |
| Rim Light | 233,59,7 at 2000 | stock | 225,230,240 at 540 |

- **Framing.** Against the user's screenshot of PR #12, the game draws him about 1.18 times larger than a 40 degree
  field of view gives, around a point 39% across and 51.5% down. With that correction his head is 1.2 times
  larger than in PR #12 and his horn tips are 9% below the top. At 1.25 times or more, the tile cuts off his cheek or a horn.
- **Color.** A Blender render with the stock lights shows the screenshot's yellow belly and orange shoulder. The
  Fill lights the belly and the Rim the shoulder. White looks about three times as bright as that orange at the same
  lumens, so the Rim is dimmer too.
- **His face may stay dark.** In the render the Key comes from his right and mostly misses the front of his face.
  If it is too dark in game, turn or move the Key (its origin and angles are text) instead of raising it more.
- **Storage.** Colors are three 32-bit integers in the first buffer. Brightness is three doubles in the second one:
  lumens, the same in an older unit, and the log2 of that.
- `build_skin.py --game` ran with this change on 2026-12-25 and passed `preview.py check`.

`release/fur/summary_card.png` shows PR #12, this build and the rich build as rendered in Blender.

To check in game: (1) both horns and his cheek are inside the card, (2) the orange cast is gone, (3) his face is
bright enough.

## Rich fur, first version (seen in game, replaced by the build above)

In commit `f6e467b`, `release/rich/Sully_Abrams_Rich.zip` is the build in `release/fur/` with new fur.
`tools/fur/enrich.py` made it from `model_work/fur` and saves it in `model_work/rich`.

- VPK SHA256: `95a085e257d50717a21e425f648e1b279aab13db049caa3ba3cb3aa4350a0ba8`
- To go back: install `release/fur/Sully_Abrams_Fur.zip`

In game the clumps, soft spot edges, shading and brightness looked good. Dark slits showed on the upper arm.

- **Clumps.** 5,201 wide tufts on the back, shoulders, upper chest and nape became 5,549 narrower strands that follow
  the skin. Blender's own "Clump Hair Curves" and "Hair Curves Noise" nodes comb them. 552 more tufts fill bare
  skin. The coat has 5% more triangles up close. Bare spots in five poses: 46 before, 39 after.
  The strands reach 3 inches over the belly fur, or a tuft's square root end shows there on the summary card.
- **Shadows.** Cycles measures how open each vertex is, averaged over four poses. The fur shares 64 colour tiles, so
  each tile is now a ramp from dark to light, and a tuft's texture coordinates pick its brightness. The fur's shadow
  slot (`sully_fur_ao`) stays blank. The shadows are fixed and do not follow a pose.
- **Colour.** Darker roots, lighter tips, small random differences, and soft edges on the purple spots.
- In the previews he is 6 to 8% darker than before. To change that, edit `FORM`, `LOCAL` and the `low` and `high`
  lines in `paint()`.
- `enrich.py` took 3 minutes on 4 cores and ran out of memory once at 15 GB, before `apart()` split the work up.

To check in game: (1) overall brightness, indoors and in daylight, (2) the back and shoulders while running and in the leap,
(3) the throat, where the shadow is patchy, (4) the nape, which is still the thinnest part, (5) from far away, for
shimmer and for a thin spike of fur by the tail, (6) frame rate.

## Summary card fix and loading screen reframing (2026-12-25, the card failed in game, replaced by the build above)

Only the two scene files differ from the build below.

- VPK SHA256: `2fc2612788c5a3ae3ac8d5a832210af2320bb087268fc8155f2261d62836d2a3`
- Zip SHA256: `78b91b670fd7f5bb2d473a231ebbe1f59bf994df0aa65d1dee96d13d151abd6c`
- To undo it: `git checkout a40b467 -- release/fur/Sully_Abrams_Fur.zip tools/scenes.py`

**Match summary tile.** The user's screenshot of the build below still showed the 3D model, with our camera.
`client.dll` looks up the entity `hero_root` in UI scenes, and `heroes.vdata` names Abrams' own model, so the
game very likely puts that model back after the scene loads. `scenes.py` now renames the tile's entity to
`card_root`. The code that looks up `hero_root` checks for a missing entity and skips it. Every stock hero
scene that could be read has a `hero_root`, so a scene without one is untried.

**Loading screen.** In the same test the pistol ran under the hero name and ability icons. The game draws
him 1.14 times larger than the 16 degree calculation, and moves him 4% left and 5% up. With that correction,
the pistol now starts 32% across (the name ends at 31%), the book ends at 99%, and the horn tips are 6% below the
top. His head is about 14% larger than in `v1.0.1`.

To check in game: (1) the summary tile shows the flat portrait and is not empty, (2) the pistol clears the
name on the loading screen, (3) the MVP screen, which probably shares that camera.

## Bigger summary portrait and closer loading screen (2026-12-25, tested in game, replaced by the build above)

Only `maps/ui/hero_prefabs/abrams.vpk` and `sulcrd.vmdl_c` differ from `v1.0.1`.

- VPK SHA256: `02fe4e17b8fa1085bf2a61e137bfd6c988b16dea0970556087cd8f77af6c98aa`
- Zip SHA256: `7c5e8972a2279cd816385891fb17a5e5422a4becf0ad84c29fc5e0e89f41dfc2`
- To undo it: `git checkout 5546063 -- release/fur/Sully_Abrams_Fur.zip model_work/scenes/card.vpk tools/card.py tools/scenes.py`

**Match summary tile.** The user picked the flat blue portrait over a closer 3D view. It is 6% larger, starts
9% down the tile instead of 12%, and sits right of centre, so the tile's edge crops his left horn tip. The
area below his neck stays black.

**Loading and MVP screens.** The camera is about 44 inches closer at the same angle, which makes his head 20%
larger. In `ui_pose`, with a 16 degree vertical field of view, the horn tips are 7.5% below the top. The
pistol starts 21% across and the book ends 88% across. Both screens probably share this camera, so on the MVP
screen the name may cover more of his chest.

In game the tile still showed the 3D model, and the pistol overlapped the hero name on the loading screen.

`build_skin.py --game` also builds on the game as patched on 2026-12-24 at 22:23.

To check in game: (1) the summary tile shows the flat portrait, (2) the horn tips on the loading screen,
(3) the name on the MVP screen.

## Moving face, neck fur, and rebuilding from the current game (2026-12-24, approved by the user, released as `v1.0.1`)

The user said "Looks good, release it" about this build. They did not say which of the in-game checks
listed at the end of this section they had done.

- VPK SHA256: `bb8cd6cc658d18c5bea39b35b606bd010434fec7cd5d38d2ada2c5b454dd7bac`
- Zip SHA256: `b7ff942dcd3ebf330711311b270152f7c8b7e60775d93d75166c353fa2215f50`
- `model_work/fur/donor.vmdl_c` SHA256: `34ffb4815649855c08306bd287762e2af6486ddbe6fd161fb560cd8309a535d1`
- To undo it: `git checkout 48f6e67 -- release/fur/Sully_Abrams_Fur.zip model_work tools`

`release/fur/finish_before_after.png` shows the previous build (top) and this one (bottom).
The gun, glow and particle files did not change. Hitboxes, animations and physics are still stock.

**Face.** `tools/fur/finish.py` ties the irises, eyelids, brows and lower jaw to Abrams' face bones. His
clips hold one expression each and mostly change it between actions, so Sully glances, squints and
shifts his smile. He does not talk.

- Abrams' face bones pivot inside his small head, so each part takes only a share of a bone. Over 1,076
  poses from each of the saved and the current Abrams, no part of the face moves more than 1.6 inches.
- Do not use `eye_L` and `eye_R`. The leap clips turn them by up to 180 degrees, which would move the
  irises 27 inches. The irises follow the lower lids, which match his gaze.

**Fur.** `finish.py` also staggers the level rows on the neck, lays down strands that stood up on the
shoulders, tail and horns, and adds 282 tufts to skin that raised arms uncovered. In the leap, sample
points of bare skin around the armpits fell from 44 to 15. In `compile.py`, `FAR_WIDTH` stops wide tufts
from turning into plates far away. The farthest level now draws 15% of the tufts instead of 10%.

**Portraits.** The green irises are now the model's blue. `bull_sm_psd_19f8ca40` is no longer stock: it is
`bull_sm_psd` as BC7, with brightness as its alpha. `python tools/portraits.py eyes` makes both changes.

**Rebuilding.** `build_skin.py --game` works on the installed game as of 2026-12-24. The new KV3 types 26 and
27 are an unsigned zero and one with no data, and `resource_io.py` adds them to `keyvalues3`. The released
zip still uses the saved September Abrams, because that is the host the user has tested.

**Firing effects.** They cannot be limited to one player. Every Abrams uses the one model file that this skin
replaces, and only Abrams' gun uses the two effects, so the effects always match the skin.

**Known flaw.** In `reload_run_round`, Abrams' book passes through Sully's mouth, because his head is much
bigger. The book follows stock animation, so fixing it needs a change to the animation or the book.

To check in game: (1) the eyes and lids in a match, the shop and the reload, (2) the neck and left shoulder,
(3) the tail while running, turning and landing, (4) the armpits in the leap, (5) the coat from far away, for
shimmer, (6) portraits and icons, (7) the loading screen (the horn tips should clear the top by 7% or more),
(8) frame rate, (9) crosshair view and hit registration, (10) the lightning when he shoots, invisibility and daylight.

## Post-match screens (2026-12-23, both screens approved in game)

The user played a match on `v1.0.0` and sent screenshots of both post-match screens. The framing fix from
`744ccf0` works on the match summary tile, but the tile was dark and his head did not fill it. On the MVP
screen the name covered his chest and arms. This build changes both. The Abrams model and the gun, glow and
particle files are byte-identical to `v1.0.0`.

- VPK SHA256: `d0395e2afd24d25745f8f2fc88fb7a95b67d0144c337b1e13bd3191083bb0d82`
- Zip SHA256: `5993ccde3c8240508d23d64bbca76dc2808a44eed57a61ed9fb940a57db5a016`
- To undo it: `git checkout a606e34 -- release/fur/Sully_Abrams_Fur.zip tools/scenes.py tools/build_skin.py`

**MVP screen.** The camera in `hero_prefabs/abrams` tilts down 1.75 degrees, from pitch -14.39 to -12.64,
which should raise him by about 11% of the screen height. The scene stores his turn as 234.872 degrees. With that turn, his head and hands
project close to where the screenshot shows them if the vertical field of view is about 16 degrees. So this
screen very likely uses this scene. The loading screen probably does too, and would move with it.

**Match summary tile.** The tile now shows `bull_card_psd`, the portrait from `templates.vpk`, on a flat
rectangle. `tools/card.py` makes the rectangle with Reduced CSDK 12 and saves it in
`model_work/scenes/card.vpk`. `scenes.py` changes the scene's model name to `sulcrd.vmdl`, which is as long
as `abrams.vmdl` and so fits in place. The card is 60 units from the camera, outside the range of the
scene's spotlights, and its material lights itself.

- The tile camera's 40 degree field of view is vertical. With that value the head bone projects to 49%
  across and 37% down, which matches the screenshot.
- The CSDK reads `.obj` files as y up. `card.py` reorders the axes.
- The CSDK stops on a particle type mismatch unless it gets `-danger_mode_ignore_schema_mismatches`, the
  flag its own launcher uses.
- The CSDK also writes the game's default textures. `card.py` leaves them out, because packing them would
  replace them for every model in the game.

The user checked this build in game and said both screens look good. They did not mention the loading
screen. Still to check there: the horn tips, since it probably shares the MVP screen's camera.

## Shoulder fur and shorter tail (2026-12-22, merged in `5ee937c`, released as `v1.0.0`, seen in game standing only)

This version of `release/fur/Sully_Abrams_Fur.zip` has new body and fur meshes. Inside the VPK only
`abrams.vmdl_c` changed. Its hitboxes, attachments, skeleton, physics and animations, and the gun, face
and glow meshes, are identical to the version below.

- VPK SHA256: `18f4c655b3042eb473c980b09e17457ed2638ab603d0115e9c084527491ef65f`
- Zip SHA256: `76a8bed4c1a79215f14d6224eb5533885bc82e9b71d45eec5018263abd43bf14`
- `model_work/fur/donor.vmdl_c` SHA256: `050d3c9f072656db427d437942b9e3da141e9b428aa4ce4e1709faba83224a30`
- To undo it: `git checkout 744ccf0 -- release/fur/Sully_Abrams_Fur.zip model_work/fur/donor.vmdl_c tools/fur/refine.py`

Previews: `release/fur/shoulder_before_after.png` and `release/fur/tail_before_after.png`.

**Boxy fur.** The strips were tufts that `refine.py` had rebuilt with `flat_tufts()`. 19 of them were on the
left shoulder blade and 2 on the right. Each was a straight board 11 to 17 inches long on a curved back, so
its tip stood about 7 inches off the skin, against 1.8 for the fur around it, and its whole outline showed.
Their width was normal for that area, and `groom()` was not the cause. `strands()` now replaces all 209
rebuilt tufts on the body with 872 narrow ones that follow the skin. `blunt_roots()` finds 34 other tufts on
the shoulder blades whose square root end shows, and covers them with 327 more. `GAP` went from .8 to .65 to
keep skin covered, so the body has about 7% more triangles up close.

**Tail.** `shorten_tail()` makes it 22% shorter along its own curve, with the same thickness and curl angles.
It also moves the weights from `tail_4`..`tail_end` to `tail_4`..`tail_8`. Valve's cloth data pulls
`tail_4` towards the animation with strength .52, `tail_8` with .12 and `tail_end` with .03. The old tip
followed `tail_end` from about 25 inches behind it, so it dropped a long way when that bone hung down.

| Lowest tail fur, inches off the floor | Before | After |
|---|---|---|
| Bind pose | 11.1 | 16.3 |
| Idle clip | 5.2 | 12.7 |
| Run clip | 16.5 | 19.1 |
| Idle, every tail bone hanging straight down | -8.5 | 9.9 |
| Run, every tail bone hanging straight down | -13.7 | 4.8 |

The last two rows are a worst-case estimate, not a cloth simulation.

If the tail still hangs too low in game, lower `TAIL_REACH` first (fewer, steadier bones, less swing), then
`TAIL_LENGTH`. Leave `CURL` in `fit.py` alone: `compile.py` runs `refine.py` too, so changing both would
shorten the tail twice.

**Seen in game (2026-12-22).** The user sent a screenshot of Abrams standing and said the tail looks good and
no longer touches the ground. In the same screenshot the left shoulder blade shows tapered fur and no flat
boards. Two small flaws show there: the fur on the back of the neck sits in even rows, and a few dark
strands stick up along the top of the left shoulder. The user has not asked for changes to either.

Still to check in game: (1) the tail tip while running, turning and landing, (2) that the tail swings and
does not look stiff, (3) both armpits with the arms raised, for bare skin, (4) the summary screen, (5) the
tail and back from far away, where fewer and wider tufts are drawn and an earlier preview showed a fur spike
on the tail, (6) frame rate.

## UI framing fix (2026-12-22, merged in `744ccf0`, not tested in game)

In commit `744ccf0`, `release/fur/Sully_Abrams_Fur.zip` also moves the cameras of two UI scenes. The model,
textures, portraits and particles are byte-identical to the version below.

- VPK SHA256: `e446c902a02e01a0a677a353cfb50888083fa4cef649e8b9c05048d7f2e00bec`
- Zip SHA256: `45facc9298bdb2762f216e58a87c0fb4800ed1d2514902238a3b8fdb5abe8f5c`
- To undo it: `git checkout d2cb22f -- release/fur/Sully_Abrams_Fur.zip`

| Screen | Scene under `game/citadel/maps/ui` | Camera change |
|---|---|---|
| Match summary tile | `hero_postgame_portrait/abrams_postgame_portrait.vpk` | about 175 units from his chest, yaw 225.6 to 243, pitch -28.3 to -12 |
| Loading screen | `hero_prefabs/abrams.vpk` | 60 units back and 10 up, same angles |

`tools/scenes.py` patches only those numbers. It stops if Valve moves either camera. The stock scenes
are saved in `model_work/scenes/`. Previews: `release/fur/framing_tile.png` and `framing_loading.png`
(stock, before, after).

What was learned:

- Both screens show the pose `ui_hero_select.vnmclip`, one static frame that Valve compiled from
  `ui_pose`. The main menu and hero select states in `hero_ui.vnmgraph+abrams` use it too. That is why
  the cameras were moved and not the clip.
- The loading screen's layout asks for the `HeroReveal` scene style. Abrams has no reveal map, so
  `hero_prefabs/abrams` is inferred, not proven. Its render matches the user's description when the
  field of view spans the panel's width. Hero select and other full-size views may use this scene too.
- The tile is 284 by 800. How Deadlock applies the field of view to that shape is not known. The
  new cameras keep his whole head in frame under all the conventions that were tried for each screen.
- From further back, the pistol crosses the tile unless the camera also turns. Yaw 243 leaves it at the edge.
- An addon can replace a scene by shipping `maps/ui/.../<name>.vpk` inside its own VPK. This comes from a
  modding guide by basilisken and has not been tried in this project.
- The lights did not move, so the tile may be lit differently from the new angle.
- **Fixed on 2026-12-24:** `build_skin.py --game` failed on this patch. The current `abrams.vmdl_c` holds
  KV3 value type 27 in its `CTRL` block, which `keyvalues3` 0.7 cannot read. Type 26, seen in the
  loading scene, is an unsigned zero with no data. Builds without `--game` still work.
- `meshoptimizer` has no Windows wheel. `pip install` compiles it with the Visual Studio Build Tools.

To check in game: (1) the summary tile, for his whole face and horns, (2) the tile's lighting, (3) the
loading screen, for the horn tips and the pistol, (4) hero select, the main menu and the MVP screen,
(5) that a match loads normally.

## Previous version (2026-12-22)

In commit `d2cb22f`, `release/fur/Sully_Abrams_Fur.zip` holds the match summary screen fix and the
polish pass, both described below. The fix without the polish is in commit `1b5fc2c`.

The user said "looks good merge it" about this build. They did not say which of the in-game checks
listed under "Polish pass" they had done.

- VPK SHA256: `15fac3e675d9d8cd238a45e35489955422825d64cee7417418f76fd555e2ad14`
- Zip SHA256: `112e80e6c4123e8fa6beb1972103d4ca4ab1c326dde8ec78bcd2bae2019788c1`

## Version approved in game, for rollback (2026-12-22)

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
  `bull_sm_psd_19f8ca40` was still stock in this version.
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
user has been told a public upload could be taken down, and on 2026-12-22 chose to keep this repo public.
Downloads are on the GitHub releases page: `v1.0.0` and `v1.0.1`.
