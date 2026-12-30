# The browser journal

A personal paper-trade journal that runs entirely in your browser. No account, no server, no uploads, no trading signals. It is optional: the `msn` command-line tool works as before.

It is the `journal.html` page of the [live demo](https://waltermustang.github.io/market-structure-notes/journal.html), linked from **Try a sample journal** as **Start my own journal**. The sample page is separate: its numbers are invented, it saves nothing, and none of it enters your journal.

## What you can do

- Create a note from any template in `templates/`. The note ID and text are what `msn new` would write.
- List, search and filter notes by status.
- Edit the note text (field by field, or as Markdown), status, direction, entry, stop, target, exit, result and tags. R values are calculated the way `msn` calculates them, and you can type your own.
- Download one note as Markdown.
- Delete a note, after a confirmation.
- Back up everything, and restore or import with a preview.

It is not the whole CLI: there is no weekly review, share copy or `$EDITOR` support here.

## Compare charts

Open a note and scroll to **Chart comparison**. Choose a local still PNG, JPEG or WebP and check the preview. Add an optional caption (120 characters), then press **Save Before**. After recording the outcome, do the same with **Save After**. Open the note from the list or Setup Scorecard to compare both images. Choose another file and save to replace one, or press **Remove Before** or **Remove After** to clear that slot immediately. Deleting a note deletes its chart references too.

Save charts separately. File selections and caption edits are temporary previews and are not part of text drafts. Saving note text keeps the previews on screen. Save each chart before leaving the editor. A chart save checks the note revision and leaves trade fields, timestamps and R calculations alone. No image URL is requested. Neither Markdown download includes attachments or captions. Text you type into the note itself still exports as usual.

- Input limit per image is 8 MiB, 4096 pixels per side and 12 million pixels. The browser checks the header and decodes the image, paints it on white and writes a fresh PNG without original file metadata, shrinking to fit 1280 pixels per side and 1 MiB. **Visible names and account details remain visible.** Crop them out first.
- Up to 100 slots and 16 MiB of base64 chart data (about 12 MiB of PNGs) across all notes. Browser quota may be lower. Charts require a modern secure context such as HTTPS or localhost with IndexedDB, Web Locks and Web Crypto.
- The existing `msn.journal.v1` local keys hold notes, drafts and small chart references. Pixels live in `WalterMustang.market-structure-notes.journal.charts.v1` in IndexedDB. New pixels are written before changing the note. Unreferenced pixels are collected after changes and on the next chart write if interrupted. This is not secure erasure. Names prevent accidental collisions only. Other scripts sharing the GitHub Pages origin can read, modify or erase both stores.

## Setup Scorecard

Open **Setup Scorecard** above the note list. It replaces search and status filters while open. Choose any combination of exact, case-sensitive tag, template, symbol and timeframe. Date bounds include both endpoints and use the first recorded close (`closed_at`) in UTC, just like filtered `msn stats`. Offset-free timestamps are UTC. With a date filter, notes without a readable close date are listed separately by ID.

Open a matching card to review the original note. Return to the list after saving, deleting or importing to see updated numbers. Only saved closed notes count. **Clear filters** shows all closed trades. Closing the panel restores normal search. While open, the filters survive reload in the same tab when session storage is available. They stay out of backups.

- Win rate is wins divided by recorded wins, losses and breakevens. A missing result stays unknown, even with a recorded return.
- Average realized R (expectancy) and total R use only recorded finite returns, including genuine zeroes. Planned R:R never fills a gap. For example, +2R and −1R total +1R and average +0.50R. Without returns both figures are unknown.
- Price-derived returns use the editor's entry, stop, direction and exit calculation before fees. Inconsistent derived values are flagged and excluded from returns. Manual and unspecified values are used as recorded. Their fee treatment is unknown. Interpret totals only for comparable definitions of risk and costs. Total R is a sum of risk multiples, not a cash profit.
- The small sample label appears below ten recorded results or ten valid returns. This is a reminder about sample size only.

## Where your notes are, and how to lose them

Notes are stored in this browser's `localStorage`, on this device only. Nothing syncs. **A backup file is the only way to recover erased notes.** Notes can be erased by:

- clearing browsing or website data;
- using a private window;
- the browser reclaiming space. Safari may also delete a site's data after about a week of Safari use without a visit to it.

Other things to know:

- A Home Screen copy of the page on iPhone keeps a journal separate from Safari's.
- On GitHub Pages, every page under the same `github.io` account shares one storage area, so another page there could read or erase the journal.
- Stored notes and backup files are not encrypted.
- Storage is limited (about 5 MB per site in most browsers).
- The page needs a connection to load. After that it works offline.

## Back up and recover

**Back up:** open **Backup & restore**, check **Private backup including charts and captions** for a complete copy, then **Download backup**. The default backup omits charts and captions. Both files contain unredacted note text. On iPhone, tap **Download** in the prompt; the file is in **Files › Downloads**. Move a copy somewhere safe, such as iCloud Drive. The page shows how many notes changed since the last backup file it created. It cannot tell whether you kept the file.

**Recover:** open the page in the browser you want to use, then **Backup & restore → Files to import**, choose the newest `msn-journal-backup-private-YYYY-MM-DD.json` (or a notes-only `msn-journal-backup-YYYY-MM-DD.json`), read the preview and apply it.

**Unsaved edits** are kept as a draft, one per note, so switching apps does not lose them. If storage is full or blocked, they last only while the page stays open. They are not in backups until you press **Save**.

## When a save is refused

Nothing stored is changed, and your edits stay on screen:

- **The note changed elsewhere** (another tab or an import). Load the saved version, download yours, or explicitly replace it.
- **Storage is full or blocked.** Use **Download .md** to keep the text.
- **A value is over a limit** (note text 200,000 characters, each tag 200) or a number cannot be read.

If the stored data itself cannot be read, the journal does not write over it. It offers the raw data as a download, and only then lets you set it aside and start empty.

## Import rules

Files are read in the browser and checked before anything changes. The preview sorts every note into:

| Preview group | What happens when you apply |
|---|---|
| New | Added. |
| Already here and identical | Nothing. |
| Different from a note you have | **Keep mine** (the default), or **Use the file's version**, which asks once more. |
| Cannot be imported | Nothing. The reason is shown (bad ID, unreadable value, unsupported version, two files for one note). |

The chosen changes are written in one step: all of them, or none. If your notes changed after the preview was built (another tab), nothing is imported and you get a new preview.

## Private backup format (version 2)

The opt-in file uses the same format name and note fields as version 1 below, with `version: 2`, `private: true` and a required `charts` object on each note. Optional `before` and `after` entries each contain just `caption` and `png` (base64 PNG bytes). There are no external references. Import checks and rasterizes images before preview. The selection limit is 32 MiB. A chart difference creates a conflict even when text matches. **Use the file's version** replaces both slots, clearing any absent ones. Version 1 and Markdown imports preserve existing charts. Older journal releases cannot restore version 2.

## Backup format (`msn-browser-backup`, version 1)

This is the journal's own format. **The `msn` CLI cannot import it.** UTF-8 JSON:

```json
{
  "format": "msn-browser-backup",
  "version": 1,
  "exported_at": "2026-03-12T09:00:00.000000Z",
  "count": 1,
  "notes": [
    {
      "id": "2026-03-10-DEMOA-4H",
      "meta": {
        "id": "2026-03-10-DEMOA-4H",
        "status": "closed",
        "symbol": "DEMOA",
        "timeframe": "4H",
        "template": "minimal",
        "template_hash": "0123abcd",
        "pnl": {
          "direction": "long", "entry": 100, "stop": 95, "target": 110, "exit": 110,
          "rr": 2, "rr_source": "derived", "realized_r": 2, "realized_r_source": "derived",
          "result": "win"
        },
        "tags": ["practice"],
        "created_at": "2026-03-10T09:00:00.000000Z",
        "updated_at": "2026-03-10T09:05:00.000000Z",
        "closed_at": "2026-03-10T09:05:00.000000Z"
      },
      "markdown": "# Minimal Structure Note\n..."
    }
  ]
}
```

Each entry of `notes` has the same shape as in `msn export --format structured`, and `meta` is the record `msn` keeps in `notes/.msn.json`. Unknown metadata keys are kept. A file is refused as a whole if it is not valid JSON, has another `format` or `version`, or is over 32 MB. A single `.md` file can be up to 5 MB.

## Moving between the journal and `msn`

### From `msn` to the journal

Either of these imports:

- `msn export --format structured` → import `export-structured.json`. Every metadata field comes across.
- `msn export --format markdown` → import the files in `export/markdown/`. Frontmatter does not carry `template_hash`.

A plain `.md` note (no frontmatter) also imports, with metadata detected as `msn` does it. Replacing an existing note with a plain file changes only its text.

### From the journal to `msn`

`msn` cannot import the JSON backup. Move notes one at a time. In the note:

1. **Download for msn import** gives `<ID>.msn.md` (the note with `msn` frontmatter). Put it in an empty folder and run `msn import --from <that folder>`.
2. **Download .md** gives `<ID>.md` (the note itself). Put it in `notes/`.

Keep this order and run no other `msn` command in between. Otherwise `msn` creates default metadata for the new file first, treats it as newer, and skips your import.

What to expect:

- `msn import` keeps the store's record if it is the same age or newer than the file's `updated_at`.
- Copying `<ID>.md` over an existing note replaces its text. Compare the two first.
- `template_hash` is not carried by frontmatter.

Both directions are checked against the real CLI in `tests/test_browser_journal.py`, using two fictional trades.

## How it was tested

`demo/e2e/journal.mjs` runs the whole flow in Chromium at iPhone width (390px) and on a desktop viewport. It has not been run on a real iPhone or in Safari.
