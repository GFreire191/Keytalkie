# MicAI-Orchestrator

Dictation for Windows that runs entirely on your PC. Hold a key, speak, and let go: your words are typed wherever your cursor is, terminals included.

It also works with the Claude desktop app. Each Claude Code session can have its own shortcut, so you can dictate into it from any window without clicking there first.

![The indicator shown while you speak, naming the Claude session your words are going to](docs/pill.png)

## What it does

- **Any key you like.** Use a single key, a combination or a mouse side button.
- **Hold, click, or both.** Hold the key while you speak, or click once to start and again to stop.
- **A shortcut for each Claude session.** Add as many as you want. The indicator shows which session your words are going to.
- **Shortcuts for new sessions.** Start one in any project or environment in Claude's sidebar, with your words already typed in. You press Enter to send.
- **English and Portuguese.** It picks the language each time you dictate, or you can fix it to one.
- **Tidier text.** It removes "um", "uh" and repeated words, and applies your own corrections for names it mishears.
- **Memory back when idle.** The speech model unloads after a quiet spell that you choose.

![The Settings window, with shortcuts for two sessions, a new session and a new chat](docs/settings.png)

## What you need

- Windows 10 or 11, 64-bit (tested only on Windows 11)
- A graphics card that supports DirectX 12, with about 2.5 GB of memory free. Without one, the model runs on the processor, which I haven't tested and expect to be slow.
- About 2 GB of disk space
- [uv](https://docs.astral.sh/uv/), which sets up Python for you
- [Git](https://git-scm.com/), to download the code
- The Claude desktop app, only for the Claude shortcuts

## Install

1. If you don't have uv, install it, then open a new PowerShell window:

   ```powershell
   winget install astral-sh.uv
   ```

2. Download the code and run the installer. The first time, it downloads about 1.7 GB, mostly the speech model.

   ```powershell
   git clone https://github.com/GFreire191/MicAI-Orchestrator.git
   cd MicAI-Orchestrator
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```

3. Open **MicAI-Orchestrator** from your desktop or the Start menu.

To start it when you sign in, tick **Start with Windows** on the General tab in Settings.

## Use

| Shortcut | Default | What it does |
|---|---|---|
| Type where my cursor is | Left Ctrl + Left Win | Types into any app |
| Type into the Claude session showing | Left Alt + Left Win | Types into the session you can see in Claude, and returns to it if you switch away while speaking |
| Your Claude shortcuts | You choose | Each opens its own session, or starts a new one, and types there |
| Cancel | Esc | Types nothing |

Closing Settings doesn't stop the app. Click the orange microphone near the clock to open Settings again, or right-click it for **Copy last dictation** and **Quit**.

The first dictation after the model has unloaded takes about 5 seconds longer, because the model has to load again. To avoid that, raise **Free the memory after** on the General tab.

## Privacy

- **Your voice stays on your PC.** Once installed, the app doesn't send audio or text anywhere itself. Words typed into Claude or another app are handled by that app as usual.
- **Nothing you say is saved.** The log, `.micai-orchestrator\log.txt` in your user folder, holds only times and errors. Your last dictation is kept in memory until you quit, so you can copy it.
- **The microphone** captures sound only while you're dictating.
- **Your keyboard:** to notice your shortcuts in any app, it has to see every key press. It doesn't record them. The code is in [keys.py](keys.py) and [win.py](win.py).
- **Claude's files:** to list your sessions, it reads their names, folders and dates from the Claude app's files on your PC. It never changes them.

## Limits

- It can't type into apps running as administrator.
- If you mix English and Portuguese in one sentence, it picks one language for both.
- Bluetooth microphones take a moment to open, so pause briefly before you speak.
- The Claude shortcuts work with the desktop app. For Claude Code in a terminal, use the cursor shortcut.
- New-session shortcuts need Claude's sidebar to be showing.
- The Claude shortcuts rely on parts of the desktop app that aren't a public interface, so a Claude update could break them. Ordinary dictation wouldn't be affected.

## Update or remove

**Update:** quit the app, run `git pull`, then run `install.ps1` again. Your settings are kept.

**Remove:** untick **Start with Windows**, quit the app, then delete the `.micai-orchestrator` folder in your user folder and the two **MicAI-Orchestrator** shortcuts, on your desktop and in the Start menu.

## How it works

| File | Job |
|---|---|
| `app.py` | Connects everything: recording, writing, the indicator and the tray icon |
| `keys.py`, `win.py` | Shortcuts, typing, and finding windows and sessions in Claude |
| `audio.py` | Captures the microphone, which is made ready in advance so your first sound isn't lost |
| `early.py` | Starts writing while you pause, so the text is nearly ready when you stop |
| `worker.py` | Runs Whisper in a separate process that closes when idle |
| `cleanup.py` | Removes filler words and applies your corrections |
| `sessions.py`, `settings.py` | The session list and the Settings window |

### Run the tests

After installing, run these from the `MicAI-Orchestrator` folder:

```powershell
& "$HOME\.micai-orchestrator\venv\Scripts\python.exe" tests\test_logic.py
```

`tests\e2e.py` tests the whole app by pressing real keys and typing into a test window, so quit MicAI-Orchestrator and leave the PC alone while it runs. It needs `psutil`, and a clip that you make first with `tests\make_clip.ps1`:

```powershell
uv pip install --python "$HOME\.micai-orchestrator\venv\Scripts\python.exe" psutil
powershell -ExecutionPolicy Bypass -File tests\make_clip.ps1
& "$HOME\.micai-orchestrator\venv\Scripts\python.exe" tests\e2e.py .
```

## Credits

- Speech model: OpenAI's [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo), in the [ONNX version](https://huggingface.co/onnx-community/whisper-large-v3-turbo) by onnx-community
- Speech runtime: [onnx-asr](https://github.com/istupakov/onnx-asr) and [ONNX Runtime](https://onnxruntime.ai/)

This is an independent project. It isn't made or endorsed by Anthropic or OpenAI.

## Licence

[MIT](LICENSE). The speech model and the packages it uses have their own licences.
