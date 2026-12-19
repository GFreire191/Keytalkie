# MicAI-Orchestrator

Dictation for Windows that runs entirely on your PC. Hold a key, speak, and let go: your words are typed wherever your cursor is, terminals included.

It also works with the Claude desktop app. Each Claude Code session can have its own shortcut, so you can dictate into it from any window without clicking there first.

![The indicator shown while you speak, naming the Claude session your words are going to](docs/pill.png)

## What it does

- **Any key you like.** Use a single key, a combination or a mouse side button.
- **Hold, click, or both.** Hold the key while you speak, or click once to start and again to stop.
- **A shortcut for each Claude session.** Add as many as you want. The indicator shows which session your words are going to.
- **Shortcuts for new sessions.** Start one in any project or environment in Claude's sidebar, with your words already typed in. You press Enter to send.
- **100 languages.** Choose the ones you speak, and it picks between them each time you dictate.
- **Tidier text.** It removes "um", "uh" and repeated words, and applies your own corrections for names it mishears.
- **Memory back when idle.** The speech model unloads after a quiet spell that you choose.

![The Settings window, with shortcuts for two sessions, a new session and a new chat](docs/settings.png)

## What you need

- Windows 10 or 11, 64-bit (tested only on Windows 11)
- A graphics card that supports DirectX 12, with about 2.5 GB of memory free. Without one it still works, but a sentence takes about 15 seconds and 8 GB of memory, so I don't recommend it.
- About 2 GB of disk space
- The Claude desktop app, only for the Claude shortcuts

I've only used it on one PC, with an AMD RX 5700 XT on Windows 11. If it works on yours, or doesn't, please [tell me](https://github.com/GFreire191/MicAI-Orchestrator/issues).

## Install

1. Download **MicAI-Orchestrator-Setup.exe** from the [latest release](https://github.com/GFreire191/MicAI-Orchestrator/releases/latest) and open it. It doesn't need administrator rights.
2. Windows may say it protected your PC, because the installer isn't signed. If you're happy to go ahead, click **More info**, then **Run anyway**.
3. When the app opens, click **Download** to get the speech model (1.6 GB). You only do this once.

The installer is built by [GitHub Actions](.github/workflows/build.yml) from the code in this repo. You can compare your download with the `.sha256` file beside it. It contains the official Python runtime and the app's own code, which you can read after installing.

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
- If you mix languages in one sentence, it picks one for the whole sentence.
- Accuracy varies by language. I've only measured English, and used Portuguese. Whisper is generally weaker in languages with less recorded speech.
- The app's own menus and messages are in English.
- Bluetooth microphones take a moment to open, so pause briefly before you speak.
- The Claude shortcuts work with the desktop app. For Claude Code in a terminal, use the cursor shortcut.
- New-session shortcuts need Claude's sidebar to be showing.
- The Claude shortcuts rely on parts of the desktop app that aren't a public interface, so a Claude update could break them. Ordinary dictation wouldn't be affected.

## Update or remove

**Update:** quit the app, then run the new installer. Your settings are kept.

**Remove:** quit the app, then uninstall MicAI-Orchestrator in Windows' **Settings > Apps > Installed apps**. It asks whether to delete your settings and the speech model too.

## How it works

| File | Job |
|---|---|
| `app.py` | Connects everything: recording, writing, the indicator and the tray icon |
| `keys.py`, `win.py` | Shortcuts, typing, and finding windows and sessions in Claude |
| `audio.py` | Captures the microphone, which is made ready in advance so your first sound isn't lost |
| `early.py` | Starts writing while you pause, so the text is nearly ready when you stop |
| `worker.py` | Runs Whisper in a separate process that closes when idle |
| `model.py`, `welcome.py` | Download the speech model the first time, and check it |
| `languages.py` | The languages it can write |
| `cleanup.py` | Removes filler words and applies your corrections |
| `sessions.py`, `settings.py` | The session list and the Settings window |

### Run it from source

You need [Git](https://git-scm.com/) and [uv](https://docs.astral.sh/uv/). This sets up Python, the packages and the speech model in `.micai-orchestrator` in your user folder, and adds shortcuts. Run `install.ps1` again after changing the code.

```powershell
git clone https://github.com/GFreire191/MicAI-Orchestrator.git
cd MicAI-Orchestrator
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

### Run the tests

Run these from the `MicAI-Orchestrator` folder:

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
