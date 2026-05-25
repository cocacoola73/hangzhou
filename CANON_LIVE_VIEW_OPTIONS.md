# Canon EOS Utility Live View on Kiosk

Goal: show guests that the Tech Rider selection is connected to what they see on the Kiosk, and optionally show Canon EOS Utility Remote Live View.

## Current Implemented Behavior

The Tech Rider stores the currently selected background in `runtime_state.json`.

The Kiosk reads that state through `/api/display` and shows:

- selected background label
- selected background preview when no active job is running
- current job image once a photo has been selected

This gives guests immediate feedback before shooting:

```text
Tech Rider selects Haeundae
Kiosk shows "테크라이더 선택: 해운대 백사장"
```

## Canon Live View Options

### Option A: Keep EOS Utility Window on the Kiosk Monitor

Simplest and most stable for the event.

1. Put the Kiosk browser in one area of the second monitor.
2. Put EOS Utility Remote Live View beside or above it.
3. Use Windows display arrangement to keep both visible.

Pros:

- No extra software.
- Lowest risk.
- EOS Utility remains official and stable.

Cons:

- Not embedded inside the browser.
- Needs careful window placement before the event.

### Option B: OBS Window Capture + Projector

Recommended if the Live View must look like part of the Kiosk.

1. Add EOS Utility Remote Live View as a Window Capture source in OBS.
2. Add browser source or display capture for the Kiosk if desired.
3. Use OBS Fullscreen Projector on the guest monitor.

Pros:

- Polished guest-facing composition.
- Can place Live View, Kiosk status, and brand layout together.
- Does not require browser hacks.

Cons:

- Adds OBS as one more running app.
- Must be tested for two-day stability.

### Option C: OBS Virtual Camera into Browser

Possible, but not recommended unless needed.

1. Capture EOS Utility in OBS.
2. Output OBS Virtual Camera.
3. Build a Kiosk browser camera preview using `getUserMedia`.

Pros:

- Live View appears inside the Kiosk web page.

Cons:

- More moving parts.
- Browser camera permissions can be fragile.
- Virtual camera selection may break after reboot.

## Recommendation

For the event:

1. Use the implemented Tech Rider background selection feedback in the Kiosk.
2. If live camera preview is needed, use OBS Window Capture + Fullscreen Projector.
3. Avoid trying to directly embed the EOS Utility Remote Live View window into the browser.

Direct embedding of another Windows application window into a local browser page is not a stable path for the event.
