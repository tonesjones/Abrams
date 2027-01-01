# Plan: polish for v1.0.1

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

## Open decision

- The book passes through his mouth during the reload. Fix it or leave it?

# Plan: studio review fixes for the rich fur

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

# Plan: v1.0.4

The user wants `v1.0.3`'s abilities and sounds, with only better fur.

| Item | Done when | Status |
|---|---|---|
| Back of the head | The player sees combed fur, no square tiles | Done, seen in game |
| Nothing else changes | Only fur and skin meshes, their textures and the summary card's scene differ from `v1.0.3` | Checked |
| In game | The user has looked at it | Done, 2026-12-27 |
| Foot of the summary card | No line shows between his portrait and the stats in game | Done, seen in game on 2026-12-27 |
| Release `v1.0.4` | The zip is on the GitHub releases page | Done, 2026-12-27 |

# Plan: Duchenne smile

| Item | Done when | Status |
|---|---|---|
| Cheeks push the lower lids up | The lids cover the bottom of the irises with no tears or folds in previews | Built |
| Grin about 20% past the reference | Corners wider and higher, and it still reads from 300 inches | Built |
| Nothing else changes | Only the skin, fur and mouth meshes differ from `v1.0.4` | Built |
| In game | The user has looked at it, blinking included | Not started |
| Portraits | Hero select, top bar and summary card show the new smile | Open: the user has not asked |

# Plan: his own smile

| Item | Done when | Status |
|---|---|---|
| Expression sheet | The stages render side by side, close and from 300 inches | Done, in commit `45117ae` |
| Brows agree with the smile | Inner brows lower than outer, no worried peak | Built |
| Asymmetry | Left corner higher, dimple, tighter left squint | Built |
| Polish | Lid band narrower with no new bare patches | Built. Mouth-line fur not changed: it needs more strands |
| In game | The user has looked at it, blinking included | Not started |

# Plan: the portrait's head

| Item | Done when | Status |
|---|---|---|
| Head outline | One slope from the temples to a wide jaw and big chin, as in the portrait | Built |
| Grin | Deep curve, both rows of teeth and the fangs show, no tongue | Built |
| In game | The user has looked at it | Not started |
| Release `v1.0.5` | The zip is on the GitHub releases page | Done, 2026-12-29 |
| Arm through the mouth | No arm fur in his mouth in the charge and melee | Open, older than this build |

Not done from the original brief: smile lines.

Ideas for later, if the user wants them: finer fur below the waist, the chin and under the tail; the toes and soles; the eyeball that shows under his lids
on the hero screens.

Closed: the trigger does not show through his finger from the player's view (checked by the user on 2026-12-27).

# Plan: MVP framing

| Item | Done when | Status |
|---|---|---|
| MVP framing | On the MVP screen the horn tips sit 3 to 5% below the top, the head is as large as before, and the shoulders and arms read larger next to it | Built |
| Loading screen | The pistol clears the hero name and the horns stay in frame | Seen in game on 2027-01-01: both hold, the right horn just touches the top |
| MVP screen in game | The user has looked at it | Not started |
