# Gesture Control – contactless laptop control with your webcam

A native Windows desktop app. It tracks your hand with MediaPipe, entirely on your PC, and injects **real** mouse and
keyboard input through the Win32 `SendInput` API. It is not a web demo. No video is saved or sent anywhere.

## Install (once)
1. Install **64-bit Python 3.10, 3.11 or 3.12** from python.org and tick **"Add python.exe to PATH"**.
   (MediaPipe has no wheels for 3.13+.)
2. Double-click **`setup.bat`**. It creates a virtual environment and installs the packages (needs internet once).
3. Double-click **`run.bat`** to start the app.

Optional: `build_exe.bat` builds a standalone `GestureControl.exe`.

## First run (5 minutes)
1. Turn on **Practice mode**, then turn on **Gesture control**. Nothing real is clicked. Watch the preview and try the gestures.
2. Open **Tuning** and run **Calibration wizard**. It learns your pinch size and your comfortable reach box in about a minute.
3. Turn Practice mode off when you are comfortable.

Sit about 40–80 cm from the camera, with light on your hand rather than behind it.

## Gestures
| Gesture | Action |
|---|---|
| Index finger up | Move the cursor |
| Quick pinch (thumb + index) | Left click; two quick pinches = double-click |
| Pinch and hold, or pinch and move | Drag and drop |
| Thumb touches middle finger (index stays up) | Right click |
| Two fingers up, move hand up/down | Scroll |
| Pinch with **both** hands, spread/close | Zoom in/out (Ctrl+wheel: browsers, PDF, Office, images) |
| Three fingers up, move hand up/down | One-hand zoom |
| Open palm, pause briefly, swipe right/left | Switch window (Alt+Tab / Alt+Shift+Tab) |
| Open palm, pause briefly, swipe up/down | Maximize / restore, then minimize |
| Four fingers (thumb tucked), hold still ~1.2 s | App launcher: hold 1–5 fingers to pick an app; fist cancels |
| Thumb up / down fist, hold | Volume up/down |
| Index + pinky, hold | Play/pause (swipe right/left = next/previous track) |
| Thumb + pinky, hold | Mute |
| Fist or hand out of view | Rest: nothing happens |

Launcher slots default to Chrome, File Explorer, Word, Excel and Notepad. Change them in the **Apps** tab. A slot can be a
program name, a full path to an .exe/.lnk/file, or a folder.

## Safety
- **Emergency stop:** the red button, **Ctrl+Alt+X** (works from any app), or both open palms held for 2.5 s.
  It releases every held mouse button and modifier key.
- **Ctrl+Alt+G** toggles control on/off from anywhere.
- If your hand leaves the frame for 0.5 s, any held button is released.
- Commands need a held pose and a deliberate swipe, and the return stroke of a swipe is ignored.

## How it avoids accidents
Poses must be stable across several frames. Clicks only start from the pointing context. Pinches use hysteresis and
debouncing. Swipes need the hand to pause first. Ending a two-hand zoom never clicks.

## Limitations
- Windows blocks injected input into **elevated (administrator) windows** and UAC prompts. Run the app as administrator if you need that.
- The lock screen and secure desktop cannot be controlled.
- Only the primary monitor is mapped.
- Accuracy depends on your webcam and lighting. The app auto-brightens dark frames, but a visible hand helps most.

## Files
`main.py` entry · `app_ui.py` UI · `engine.py` gesture state machine · `gestures.py` pose analysis · `winput.py` Win32 input ·
`tracker.py` / `camera.py` vision · `calibration.py` wizard · `overlay.py` HUD and launcher · `test_logic.py` offline tests
(`python test_logic.py`, 43 checks).

Settings are stored in `%APPDATA%\GestureControl\config.json`.
