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
| Match summary card | The user approves it in game | The flat portrait failed twice and is gone. Closer camera and neutral lights: not tested in game |
| Closer loading screen | The pistol clears the hero name in game | The PR #12 framing is not confirmed in game |

## Open decision

- The book passes through his mouth during the reload. Fix it or leave it?
