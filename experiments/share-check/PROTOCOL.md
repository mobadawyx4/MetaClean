# MetaClean Share Check — Manual Measurement Protocol (Phase 1)

**Status:** Phase 1 measurement kit only. No platform behavior is claimed,
predicted, or encoded until Mohamed records real measured runs below and in
[`RESULTS.md`](RESULTS.md).

## Purpose

Determine, by direct measurement, what happens to the metadata of one fixed
synthetic master image (`experiments/share-check/master.jpg`) when it is sent
through specific platform + mode combinations and downloaded by the receiver.

We record **only** what the received file actually contains compared with the
master. Nothing is inferred from documentation, forum posts, or expectations.

## Ground rules (mandatory)

1. **Own accounts / private chats only.** Use only your own accounts, your own
   second account/device, private chats, or "Only me" posts. Never send to
   third parties, public groups, or public walls.
2. **Use one fixed master image for every run.**
   `experiments/share-check/master.jpg`
   SHA-256: `db8f914c98907d3a5639f8902386f5221faff90d4fe36faca83af3cad59f0ef2`
   (must match `experiments/share-check/master_manifest.json`). Do not edit,
   re-save, crop, rotate, or re-encode the master.
3. **Send exactly one file per run, with no caption, filter, crop, or edit.**
   Do not batch multiple files in one message.
4. **Download the received file from the receiver side; never take a
   screenshot.** A screenshot is **INVALID** and the run must be redone.
5. **Never open, edit, crop, annotate, or re-save the download** in a gallery,
   editor, or another messaging app. Do not forward the received media to
   yourself as a workaround; download the copy that arrived in the destination
   chat/post.
6. **Record the original downloaded filename before renaming it.** Then
   byte-copy (not re-encode) the downloaded file to:
   `experiments/share-check/received/<run-id>.<ext>`
   where `<ext>` is the actual downloaded extension (for example `.jpg`,
   `.jpeg`, `.webp`, `.png`). Do not change extensions.
7. **Record date, app version, mode/setting, and quality toggle** for every
   run in `RESULTS.md`.
8. **Screenshots or re-saved downloads are INVALID and must be redone.**
   Delete the invalid candidate from `received/` (or keep it outside
   `received/`), note the invalidation in `RESULTS.md`, and repeat the run.
9. **All outputs stay inside `experiments/share-check/`.** Reports are written
   under `experiments/share-check/reports/`.

## Preconditions

1. Confirm the master hash:
   ```bash
   sha256sum experiments/share-check/master.jpg
   # expected: db8f914c98907d3a5639f8902386f5221faff90d4fe36faca83af3cad59f0ef2
   ```
   On Windows PowerShell: `Get-FileHash experiments\share-check\master.jpg -Algorithm SHA256`
2. Create the received folder:
   ```bash
   mkdir -p experiments/share-check/received experiments/share-check/reports
   ```
3. Open `RESULTS.md` and add one row per valid run after completing it.
4. Note the app version from each app's Settings/About screen before sending,
   and note the exact quality/mode option you selected.

## Measurement matrix

Every row is a separate run with its own run ID. Run IDs map to the saved file
`received/<run-id>.<ext>`.

| Run ID | Platform | Mode label to record | Exact action |
| --- | --- | --- | --- |
| `control-01` | Local (no platform) | `unchanged-control` | Byte-copy `master.jpg` to `received/control-01.jpg` without opening or editing it. This checks the compare pipeline reports a byte-identical file. |
| `wa-photo-01` | WhatsApp | `photo` | Send `master.jpg` as a photo (not a document) with the HD toggle **off**, no caption, to your own private chat / own second account. |
| `wa-hd-01` | WhatsApp | `hd-photo` | Send `master.jpg` as a photo with the HD toggle **on** (confirm the HD indicator before sending), no caption, private chat. |
| `wa-doc-01` | WhatsApp | `document` | Attach `master.jpg` through the **Document** picker (from Files, not Photos) and send as a document in a private chat. |
| `tg-photo-01` | Telegram | `photo` | Send `master.jpg` as a **Photo** (compressed) to your own private chat / Saved Messages / own second account. |
| `tg-file-01` | Telegram | `file` | Send `master.jpg` **as a file** (paperclip → File, not Photo) to your own private chat / Saved Messages / own second account. |
| `fb-post-01` | Facebook | `post` | Create a post with audience **Only me** (or a private group you own) containing only `master.jpg`, no caption; then download the uploaded image from that post while logged into your own account. |
| `fb-msg-01` | Facebook Messenger | `messenger-photo` | Send `master.jpg` as a photo in a Messenger private chat with your own second account / yourself; download it from the received message. |

Record the quality/setting column exactly, for example:
`HD off`, `HD on`, `as document`, `as file / original`, `Only me post`,
`Messenger photo`.

## Exact numbered manual steps

Perform these steps once for each run ID in the matrix above.

1. Confirm `experiments/share-check/master.jpg` still matches the master
   SHA-256 shown above; if it does not, stop and report it.
2. Open the platform on your device and sign into **your own account**.
3. For `control-01`: byte-copy `master.jpg` to
   `experiments/share-check/received/control-01.jpg` without opening it, skip
   to step 11, and record the original filename as `master.jpg`.
4. For every other run: open a private chat with your own second account /
   yourself (for `fb-post-01`, compose a post with audience **Only me**).
5. Record the date (`YYYY-MM-DD`) and the app version shown in the app.
6. Attach only `experiments/share-check/master.jpg`. Do not add a caption,
   filter, crop, edit, or send any other file in the same message.
7. Select the exact mode/quality specified in the matrix row (for example HD
   off, HD on, Document, as file, Only me post, Messenger photo). Record what
   you selected.
8. Send the message/post exactly once.
9. On the receiving side (your own second account, or the sent message in your
   own chat / your own Only-me post), use the platform's **Download / Save
   original** action on the received image or file. Prefer desktop/web
   download if the mobile app only offers a gallery save, because gallery saves
   can re-encode.
10. Locate the downloaded file. Write down its **exact original filename**
    (including extension) before renaming. Verify it is a downloaded media
    file, not a screenshot and not a re-saved/re-encoded copy. If it is a
    screenshot or a re-saved copy, mark the run **INVALID** and redo from
    step 4.
11. Byte-copy the downloaded file unchanged to
    `experiments/share-check/received/<run-id>.<ext>` using the real extension
    of the downloaded file. Do not open it in an editor or image app and do
    not rename/convert the extension.
12. Run `compare.py` for that run ID using the command below, replacing the
    placeholders with your recorded values and the actual downloaded
    extension:
    ```bash
    .venv/bin/python experiments/share-check/compare.py \
      --master experiments/share-check/master.jpg \
      --manifest experiments/share-check/master_manifest.json \
      --received experiments/share-check/received/<run-id>.<ext> \
      --run-id <run-id> \
      --platform <platform> \
      --mode <mode-label> \
      --measured-on YYYY-MM-DD \
      --app-version "<recorded app version>" \
      --quality "<recorded quality/mode setting>" \
      --original-received-name "<exact original downloaded filename>" \
      --json-out reports/<run-id>.json \
      --markdown-out reports/<run-id>.md
    ```
    The JSON and Markdown reports are written under
    `experiments/share-check/reports/`. Exit code `0` means a report was
    produced; exit code `2` means the inputs or manifest hash were rejected.
13. Add one row to the Measurements table in `RESULTS.md` with the recorded
    metadata, original filename, saved path, `VALID` status, and report paths.
    Do not edit the report values by hand.
14. Repeat steps 4–13 for the next run ID.

## Validity checklist (all must be true)

- [ ] Own accounts / private chat or Only-me audience only.
- [ ] Sent `master.jpg` itself, one file, no caption/edit/filter.
- [ ] Correct run ID and correct platform mode/quality recorded.
- [ ] Received file downloaded from the platform destination; **not** a
      screenshot.
- [ ] Download not opened, edited, re-saved, or re-encoded by another app.
- [ ] Original filename and extension recorded before renaming.
- [ ] Saved as `received/<run-id>.<ext>` with the true extension.
- [ ] Date, app version, mode, and quality recorded.
- [ ] Compare report produced with `--run-id` and the original filename.

Any failed checkbox marks the run **INVALID**; discard the candidate and redo
the run. Do not use invalid rows to encode Phase 2 profiles.

## What to send back for Phase 2

Send:

1. The filled `RESULTS.md` table for the valid runs.
2. The generated files in `experiments/share-check/reports/`.
3. The received files in `experiments/share-check/received/`.

No Phase 2 profiles will be encoded until those measured runs exist and the
measured claims are approved.

## Phase 2 honesty boundary (for later)

- A profile may only state behavior actually observed in a recorded valid run,
  citing the run ID and measurement date.
- Any platform/mode not measured will display **“not measured yet”** and will
  never be guessed.
- Metadata stripped by a platform cannot be recovered from the received copy.
  Cleaning before sending is the protection; a receiver may keep metadata if a
  platform passes the file through unchanged.
