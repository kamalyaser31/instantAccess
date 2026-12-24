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

Second tester report (2026-12-23): recording keys, the program filter, m under the Arabic keyboard, Choose app and file paths passed. Retest the fixes on `fix/2026.8-tester-feedback`:

- [ ] First, with the default keys: open and close the mode twice with NVDA+E, then press NVDA+Shift+E. All of them answer.
- [ ] Start NVDA with NVDA+A added and NVDA+E removed in Input gestures: NVDA+E does nothing. If it still works, ask for `gestures.ini`.
- [ ] Then give NVDA+E to an item: NVDA+A, NVDA+E runs it.
- [ ] Type a three-line text in Telegram: one unsent message with three lines. If it is sent, ask for the Telegram program and version and the debug log line `typing line breaks in`.
- [ ] Duplicate a Websites action in an item: one key opens two tabs.
- [ ] Type a two-line text in a browser chat: no early send.
- [ ] Next release: shorten the guide (asked for twice by the tester).

Then: merge #27, #29, #30, #31 and `release/2026.8`, set the release date in both changelogs, tag `v2026.8`, and submit to the Add-on Store.

- [ ] zh_CN: 2026.8 adds new strings and changes the guide; ask Cary Rowen for an update.
- [ ] Later release: stop keystrokes and typing when the foreground program changes (idea from nvdaMacroManager; compare process, not window, because Shift+F10 opens a menu window).
