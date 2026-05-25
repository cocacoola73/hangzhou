# ITDA Hangzhou Operator MVP

Local Tech Rider app for the Hangzhou K-tourism popup workflow.

Terminology:

- `Tech Rider`: the operator control screen at `/`.
- `Kiosk`: the participant-facing display screen at `/display`.

## What It Does Now

- Watches the `captures/` folder by polling from the browser UI.
- Shows recent DSLR images.
- Lets the operator select one image.
- Creates a recoverable SQLite job record.
- Copies the selected image into `selected/`.
- Creates a local still in `composites/`.
- Creates a print-ready image in `print_ready/` using the selected print template.
- Adds the print-ready image to a local print queue so operators can mark it printed, cancel it, or return it to the queue.
- Creates a placeholder Kling task record without blocking printing.
- Provides a QR/status page for each job.
- Provides a Kiosk display screen for participants.
- Lets the Tech Rider edit Kiosk display copy for later Chinese localization.

## Run

Double-click:

```bat
run_operator_app.bat
```

Then open:

```text
http://127.0.0.1:8765
```

Kiosk display:

```text
http://127.0.0.1:8765/display
```

## Event Folders

- `captures/`: EOS Utility incoming photos.
- `selected/`: operator selections.
- `composites/`: final still image placeholder output.
- `print_ready/`: print files.
- `print_templates.json`: print template definitions used by the operator UI and print queue.
- `videos/`: future downloaded Kling videos.
- `upload_queue/`: future cloud upload handoff.
- `logs/`: app logs.
- `backgrounds/`: five selectable background asset sets.
- `workflows/`: optimized ComfyUI workflow JSON and per-background patches.
- `comfy_input/`: optional handoff folder for ComfyUI input copies.
- `comfy_output/`: optional handoff folder for ComfyUI generated images.
- `failed_jobs/`: future recovery folder for failed job payloads.
- `qr_pages/`: future exported QR/status page assets.

## EOS Utility Setup

Set EOS Utility to save captured photos into:

```text
C:\Users\Joshua\Documents\ITDA_Hangzhou_260530\captures
```

The app reads this folder directly. Do not move files out of it during operation.

## Background Setup

Backgrounds are listed in `backgrounds.json`.

Each background folder expects:

```text
backgrounds/{BackgroundName}/source/back.png
backgrounds/{BackgroundName}/source/front.png
backgrounds/{BackgroundName}/source/mask.png
backgrounds/{BackgroundName}/preview/preview.jpg
```

Only `back.png` is strictly required at first. `front.png`, `mask.png`, and `preview.jpg` can be added as the ComfyUI workflow becomes final.

The empty train/interior background image goes here:

```text
backgrounds/Haeundae/source/back.png
backgrounds/Gamcheon/source/back.png
backgrounds/Sacheon/source/back.png
backgrounds/Yeojwacheon/source/back.png
backgrounds/Ganjeolgot/source/back.png
```

Use the same filename for every background: `back.png`.

The DSLR photo should stay in `captures/`. The operator will select a background in the app, and the job will store that background ID instead of moving the DSLR photo into a background-specific folder.

Current background IDs:

- `Haeundae`: 부산 해운대 해수욕장 백사장
- `Gamcheon`: 부산 감천문화마을
- `Sacheon`: 사천 바다케이블카
- `Yeojwacheon`: 진해 여좌천 벚꽃길
- `Ganjeolgot`: 울산 간절곶 풍차

## Configuration

The app creates `config.json` on first run. Important fields:

- `port`: local web port.
- `event_prefix`: job ID prefix.
- `print.width_px` and `print.height_px`: print-ready canvas size.
- `qr.public_base_url`: status page base URL.
- `comfy.enabled`: currently false for the MVP.

Kiosk display copy is stored in `kiosk_settings.json`.

Kiosk text templates are stored in:

```text
kiosk_text_templates/
```

Current templates:

- `ko_default.json`: Korean default.
- `zh_draft.json`: Chinese draft.

The Tech Rider can apply the current text immediately, save it as a template, or load a stored template. The Kiosk reads all participant-facing copy from this template system.

Print output is fixed to `event_4x6_qr`, a 4x6 portrait template at 1200 x 1800 px.

## Print Templates and Queue

Print templates live in `print_templates.json`. Each template can define:

- `id`: stable template key stored with the job.
- `name`: operator-facing label.
- `width_px` and `height_px`: output canvas size.
- `background`: canvas background color.
- `fit`: `contain` preserves the whole image; `cover` crops to fill the template.
- `margin_px`: inset applied before fitting the image.
- `photo_box`: optional image placement box with `x`, `y`, `width`, and `height`.
- `overlays`: optional logo or QR assets placed over the template. Current event template expects `print_assets/event_logo.png` and `print_assets/download_qr.png`.
- `copies`: default number of copies added to the queue.
- `enabled`: set to `false` to hide a template without deleting it.

When a still is ready, the app writes the template-specific print file and creates a `print_queue` record in SQLite. The operator console shows queued print items and provides actions for printed, cancelled, and retry states.

The default `4x6 행사 로고 + QR` template uses a 1200 x 1800 px portrait canvas: the main photo is placed on the left, while the event logo and replaceable QR image are placed in the right-side boxes.

## Next Build Step

Add the tested ComfyUI workflow adapter so `creating_still` calls the single-branch Qwen workflow through `127.0.0.1:8188`, saves the generated output to `composites/`, and falls back to local still copy if ComfyUI is unavailable.
