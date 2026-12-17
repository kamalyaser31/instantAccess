# Task: instantAccess 2026.8

The release is prepared on the local branch `release/2026.8` (PRs #27, #29, #30 and #31). Nothing is merged or published until the live tests pass.

Live tests, in this order, in portable NVDA 2026.2:

- [ ] 1. Install over 2026.7: old items are still there and run.
- [ ] 2. `NVDA+E`, then a key with no item: a message, and the mode stays open. `NVDA+E`, then `Alt+Tab` twice: the second one switches.
- [ ] 3. Browsing on, `NVDA+E`, then `Enter` before moving: "No item selected", and the mode stays open.
- [ ] 4. A punctuation shortcut set under Arabic works under English, and the other way round; `ö` set under German works there.
- [ ] 5. A shortcut that another item uses is refused at once.
- [ ] 6. Record `Windows` alone, `Win+E`, right Ctrl and a keypad key: Start does not open, and the names are right.
- [ ] 7. The "Copy the current line" example in a web page (browse mode) and in an editor.
- [ ] 8. Keystrokes with right Ctrl, right Alt and a keypad key reach the program (PR #26).
- [ ] 9. Paste a two-line snippet in Telegram, WhatsApp and Notepad: both lines stay. In a browser's search field they become one line.
- [ ] 10. Type a two-line snippet in Telegram: the message is not sent.
- [ ] 11. Paste several times in a row: Ctrl does not stay pressed, and the old clipboard text comes back.
- [ ] 12. A `{date}` snippet next to a word gets a space, and inside brackets it does not.
- [ ] 13. Select program: focus, filter, then open WhatsApp from it. Choose app fills a correct name.
- [ ] 14. Notepad from that list with `{file}` as its argument.
- [ ] 15. Program actions `ms-settings:sound` (opens) and a missing program (speaks the reason).
- [ ] 16. Two "keep open" snippets in a row get one space, and switching to another program closes the mode.
- [ ] 17. "Keep open" with Keystrokes and with an NVDA command: both work, and the mode is still open afterwards.
- [ ] 18. On the installed NVDA 2025.3.2 (32-bit): repeat 1, 4, 9, 13 and 17.

Retest after the tester's report (2026-12-17, branch `fix/2026.8-tester-feedback`):

- [ ] Keystrokes with m, f, b, c, d under the Arabic keyboard press the letter (no browser, calculator or volume).
- [ ] Record keys: Ctrl alone is heard on release, a held E once, Ctrl then Shift then 2 as ctrl+shift+2, right Ctrl as right ctrl.
- [ ] Change NVDA+E in Input gestures to NVDA+A and remove NVDA+E: NVDA+E is then free for an item.
- [ ] The program list filter finds a program by typing part of its name.
- [ ] Type the text with two lines in Telegram and in a browser chat: no early send. If Telegram still sends, take the NVDA log at debug level (line `typing line breaks in`).
- [ ] Ask the tester: point 8 (what cannot be changed while open), point 13 (where Choose app was missing), points 21 to 23 (which page should not close, and the settings idea).

Then: merge #27, #29, #30, #31 and `release/2026.8`, set the release date in both changelogs, tag `v2026.8`, and submit to the Add-on Store.

- [ ] zh_CN: 2026.8 adds new strings and changes the guide; ask Cary Rowen for an update.
- [ ] Later release: stop keystrokes and typing when the foreground program changes (idea from nvdaMacroManager; compare process, not window, because Shift+F10 opens a menu window).
