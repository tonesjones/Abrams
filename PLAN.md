# Plan: v2.0

Details and hashes are in `CHECKPOINT.md`. "Built" means it passes every check that can run without the game.

| Item | Done when | Status |
|---|---|---|
| Back of the head | The player sees combed fur, no square tiles | Built |
| Lighter model | At most 160,000 triangles, and no more bare skin than `v1.0.3` | Built. The neck and crown show slightly more in some poses |
| Chin, lower back, under the tail, toes, soles | No blunt or sideways tufts; soles have a colour of their own | Built |
| Materials | Rim light at Valve's level, light through the fur, better horns, claws and eyes | Built |
| Fur that moves | Chest and rump settle after a landing, and nothing stretches | Built |
| Ability effects | Charge, leap and siphon in blue and violet, with only colours changed | Built |
| Sounds | Shots, reload, footsteps, charge; same length as stock, and never louder to the ear | Built, nobody has heard them |
| Hero-select pose | He fits the loading and MVP screens, and the pistol clears the hero name | Built |
| Reload | The book stays out of his mouth | Built |
| In game | The user has gone through `release/v2/CHECKLIST.md` | **Open** |
| Fine or light fur | The user has compared `v2.0` with the finer-fur build in game. A blind review preferred `v1.0.3` to the light one | **Open** |
| Release `v2.0` | The zip is on the GitHub releases page | Waits for the checks |

Left out on purpose: shop and HUD art, and any change to the glow (the user's choices), and fabric sheen (see `CHECKPOINT.md`).

# Done: v1.0.1

Details and file hashes are in `CHECKPOINT.md`.

| Item | Done when | Status |
|---|---|---|
| Neck fur rows and raised shoulder strands | Previews show no level rows or raised strands | Done, approved |
| Portrait eyes | They match the model's blue | Done |
| Leftover stock icon | `bull_sm_psd_19f8ca40` shows Sully | Done, approved |
| Rebuild after a patch | `build_skin.py --game` builds on the installed game and `preview.py check` passes | Done |
| Face animation | Eyes, lids and brows follow the clips, and no part moves over 2 inches | Done, approved |
| Firing effects on other Abrams | Effects show only with the skin | Closed: they always match the skin |
| Match checks | The user has gone through the list in `CHECKPOINT.md` | Build approved; the user named no single checks |
| Release `v1.0.1` | The zip is on the GitHub releases page | Done |
| Match summary card | The card shows the flat portrait in game, and the user approves it | Done, approved in game on 2026-12-27. Released in `v1.0.3` |
| Closer loading screen | The pistol clears the hero name in game | Done, seen in game on 2026-12-26 |

# Done: studio review fixes for the rich fur

An independent review on 2026-12-25 graded the rich build 6.5/10. Released as `v1.0.2`. All work is in `tools/fur/`, and `release/fur` must not change.
Budget: the close model gets no heavier than the 242,160 triangles it had. This replaces the 8% tuft cap.

| Item | Done when | Status |
|---|---|---|
| Distance models | At most 110k, 50k and 25k triangles (stock: 78k, 40k, 17k), and no square tuft ends. Now 102k, 50k and 25k | Built, no fault seen in the recordings |
| Feet and fingers | Short fur to the claws, only soles and pads bare, and the bare skin no brighter than the fur | Done, seen in game |
| Slits | Less skin visible than now on the arms, back and flanks, then confirmed in game | Done, seen in game |
| Neck and shoulder edges | Strands lie lower and share one direction | Done, seen in game |
| Back spikes | Each spike moves as one piece and its base stays in the fur in the run | Built, no fault seen in the recordings |
| Materials | Roughness varies on fur, bare skin and pistol; the mouth is shaded | Built, no fault seen in the recordings |
| Close-up fur | Thin strands mixed with the wide ones | Built, no fault seen in the recordings |
| Eyes | No painted highlights; the gloss makes them | Reverted: in game the pupils went flat black |
| Lips | The fur edge is broken up | Reverted: in game the short strands looked like stubble |
| Wrist cuff | The ring is visible over the fur | Done, seen in game |
| Glow textures | 1024 or smaller | Done, seen in game |
