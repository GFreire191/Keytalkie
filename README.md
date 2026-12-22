# Keytalkie

**One key per AI chat. Hold it and talk.**

![Animated demo: F1 and F2 put your words into two existing Claude sessions, F3 starts a new session on this PC, and F4 starts one on a home server](docs/demo.gif)

Keytalkie is dictation for Windows that works like a walkie-talkie. Give each Claude Code session or Codex chat its own key, then talk to any of them from any window, without clicking there first. It also types into Cursor's chat. Another key types wherever your cursor is, in any app, terminals included.

It's free, and your voice is turned into text on your own PC.

## What it does

- **Any key you like.** Use a single key, a combination or a mouse side button.
- **Hold, click, or both.** Hold the key while you speak, or click once to start and again to stop.
- **Works with Claude, Codex and Cursor.** A key for each app types into the chat you can see there, even if you've switched to another window.
- **A shortcut for each Claude session or Codex chat.** Settings lists every chat under its app and project, each with a **Give it a key** button, so making a shortcut is one click and a key press. Each app folds away, and a search box finds any chat. The indicator shows which one your words are going to.
- **Shortcuts for new chats.** Start a Claude session in any project or environment in Claude's sidebar, a Codex chat in any of your Codex projects, or a new Cursor chat, with your words already typed in. You press Enter to send.
- **100 languages.** Choose the ones you speak, and it picks between them each time you dictate.
- **Tidier text.** It removes "um", "uh" and repeated words, and applies your own corrections for names it mishears.
- **Memory back when idle.** The speech model unloads after a quiet spell that you choose.

![The Settings window: Claude unfolded, its sessions grouped by project, some with keys and the rest offering Give it a key](docs/settings.png)

## Is it for you?

It's made for people who keep several AI chats going at once. If you want something else, one of these may suit you better:

| | Keytalkie | [Handy](https://github.com/cjpais/Handy) | [Claude Code's own voice dictation](https://code.claude.com/docs/en/voice-dictation) |
|---|---|---|---|
| Best for | Talking to several AI chats from any window | Dictating into any app, on any system | Dictating inside Claude Code |
| Where your words go | The chat whose key you hold, or your cursor | Your cursor | Claude Code's prompt, in the terminal or VS Code |
| Where speech becomes text | Your PC | Your computer | Anthropic's servers |
| Works on | Windows | Windows, macOS and Linux | Windows, macOS and Linux |
| Without a good graphics card | Slow | Has a model made for that | Fine |

Checked in December 2026. If something here is out of date, please open an issue.

## What you need

- Windows 10 or 11, 64-bit (tested only on Windows 11)
- A graphics card that supports DirectX 12, with about 2.5 GB of memory free. Without one it still works, but a sentence takes about 15 seconds and 8 GB of memory, so I don't recommend it.
- About 2 GB of disk space
- For the chat shortcuts, the app they're for: the Claude desktop app, the Codex desktop app (it comes inside the ChatGPT app on Windows), or Cursor

I've only used it on one PC, with an AMD RX 5700 XT on Windows 11. If it works on yours, or doesn't, please [tell me](https://github.com/GFreire191/Keytalkie/issues/new/choose). It takes a minute, and it's the most useful help right now.

## Install

1. Download **Keytalkie-Setup.exe** from the [latest release](https://github.com/GFreire191/Keytalkie/releases/latest) and open it. It doesn't need administrator rights.
2. Windows may say it protected your PC, because the installer isn't signed. If you're happy to go ahead, click **More info**, then **Run anyway**.
3. When the app opens, click **Download** to get the speech model (1.6 GB). You only do this once.

The installer is built by [GitHub Actions](.github/workflows/build.yml) from the code in this repo. You can compare your download with the `.sha256` file beside it. It contains the official Python runtime and the app's own code, which you can read after installing.

## Use

| Shortcut | Default | What it does |
|---|---|---|
| Type where my cursor is | Left Ctrl + Left Win | Types into any app |
| Type into the Claude session showing | Left Alt + Left Win | Types into the session you can see in Claude, and returns to it if you switch away while speaking |
| Type into the Codex chat showing | You choose | The same, for Codex |
| Type into the Cursor chat showing | You choose | The same, for Cursor |
| Your chat shortcuts | You choose | Each opens its own Claude session or Codex chat, or starts a new one, and types there. Make one with **Give it a key** next to any chat or project in Settings |
| Cancel | Esc | Types nothing |

### Supported apps

| | Claude | Codex | Cursor |
|---|---|---|---|
| Type into the chat showing | Yes | Yes | Yes |
| A key for each chat | Yes | Yes | No: Cursor doesn't let other apps open a chosen chat |
| A key that starts a new chat | Yes, in any project or environment in Claude's sidebar | Yes, in any Codex project | Yes, in its Agents window |
| Chats listed in Settings | Claude Code sessions | All your chats | No |

Claude means the Claude desktop app. Codex means the Codex desktop app, which on Windows comes inside the ChatGPT app.

Closing Settings doesn't stop the app. Click the orange microphone near the clock to open Settings again, or right-click it for **Copy last dictation** and **Quit**.

The first dictation after the model has unloaded takes about 5 seconds longer, because the model has to load again. To avoid that, raise **Free the memory after** on the General tab.

## Privacy

- **Your voice stays on your PC.** Once installed, the app doesn't send audio or text anywhere itself. Words typed into Claude, Codex, Cursor or another app are handled by that app as usual.
- **Nothing you say is saved.** The log, `.keytalkie\log.txt` in your user folder, holds only times and errors, such as why a dictation couldn't reach an app. Your last dictation is kept in memory until you quit, so you can copy it.
- **The microphone** captures sound only while you're dictating.
- **Your keyboard:** to notice your shortcuts in any app, it has to see every key press. It doesn't record them. The code is in [keys.py](app/keys.py) and [win.py](app/win.py).
- **The chat apps' files:** to list your Claude sessions and Codex chats and projects, it reads their names, folders and dates from those apps' files on your PC. It never changes them.

## Limits

- It can't type into apps running as administrator.
- If you mix languages in one sentence, it picks one for the whole sentence.
- Accuracy varies by language. I've only measured English, and used Portuguese. Whisper is generally weaker in languages with less recorded speech.
- The app's own menus and messages are in English.
- Bluetooth microphones take a moment to open, so pause briefly before you speak.
- The chat shortcuts work with the desktop apps. For Claude Code or Codex in a terminal, use the cursor shortcut.
- New Claude sessions in a project need Claude's sidebar to be showing.
- Cursor chats can't have a key each, because Cursor doesn't let other apps open a chosen chat. Use the Cursor key, which types into the chat showing.
- The chat shortcuts rely on parts of each app that aren't a public interface, so an update to Claude, Codex or Cursor could break them. Ordinary dictation wouldn't be affected.

## Update or remove

**Update:** quit the app, then run the new installer. Your settings are kept.

**Remove:** quit the app, then uninstall Keytalkie in Windows' **Settings > Apps > Installed apps**. It asks whether to delete your settings and the speech model too.

## How it works

The code is in [app](app), which both installers copy whole, so a new file there needs no other change.

| File | Job |
|---|---|
| `app.py` | Connects everything, and shows the indicator and the tray icon |
| `dictation.py` | One dictation, from the key press to the words being typed |
| `keys.py`, `win.py` | Shortcuts, typing, and finding windows and their chat boxes |
| `apps.py` | What Keytalkie knows about each chat app: Claude, Codex and Cursor. Add an app here |
| `audio.py` | Captures the microphone, which is made ready in advance so your first sound isn't lost |
| `early.py` | Starts writing while you pause, so the text is nearly ready when you stop |
| `speech.py`, `worker.py` | Runs Whisper in a separate process that closes when idle |
| `model.py`, `welcome.py` | Download the speech model the first time, and check it |
| `languages.py` | The languages it can write |
| `cleanup.py` | Removes filler words and applies your corrections |
| `settings.py`, `destinations.py` | Your options and shortcuts, and where each one sends words |
| `settings_window.py`, `choosing.py` | The Settings window, and choosing a shortcut's keys |

Want to help? Start with [CONTRIBUTING.md](CONTRIBUTING.md).

### Add another chat app

Everything Keytalkie knows about a chat app is one class in [apps.py](app/apps.py). To support another Electron app, such as Windsurf:

1. Write a class like `Codex` or `Cursor` and add it to `APPS`. Set `exe`, `name` and `noun`, then fill in what the app allows:
   - `session_in` says which chat a window shows.
   - `can_reopen` and `reopen` open a chosen chat, usually through the app's own link.
   - `sessions` and `projects` list chats and projects, read from the app's files without changing them.
   - `new_choices` and `open_new` start a new chat.
   - `tells_showing` is `False` if it can't say which chat is showing. Then its key types into whichever one is.
2. Leave out what the app can't do: the defaults turn those features off for it.
3. Add tests to `tests/test_apps.py`, using the pretend desktop in `tests/fakes.py`. Its "chat showing" key appears in Settings by itself.

Typing goes into the app's message box, found through Windows' accessibility interface. Claude, Codex and Cursor all build theirs with ProseMirror, so `win.py` finds them without app-specific code. To see what an app exposes, Windows' free Accessibility Insights tool shows its tree.

### Run it from source

You need [Git](https://git-scm.com/) and [uv](https://docs.astral.sh/uv/). This sets up Python, the packages and the speech model in `.keytalkie` in your user folder, and adds shortcuts. Run `install.ps1` again after changing the code.

```powershell
git clone https://github.com/GFreire191/Keytalkie.git
cd Keytalkie
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

### Run the tests

Run these from the `Keytalkie` folder:

```powershell
& "$HOME\.keytalkie\venv\Scripts\python.exe" -m unittest discover tests
```

`tests\e2e.py` tests the whole app by pressing real keys and typing into a test window, so quit Keytalkie and leave the PC alone while it runs. It needs `psutil`, and a clip that you make first with `tests\make_clip.ps1`:

```powershell
uv pip install --python "$HOME\.keytalkie\venv\Scripts\python.exe" psutil
powershell -ExecutionPolicy Bypass -File tests\make_clip.ps1
& "$HOME\.keytalkie\venv\Scripts\python.exe" tests\e2e.py .
```

## Credits

- Speech model: OpenAI's [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo), in the [ONNX version](https://huggingface.co/onnx-community/whisper-large-v3-turbo) by onnx-community
- Speech runtime: [onnx-asr](https://github.com/istupakov/onnx-asr) and [ONNX Runtime](https://onnxruntime.ai/)

This is an independent project. It isn't made or endorsed by Anthropic, OpenAI or Anysphere.

## Licence

[MIT](LICENSE). The speech model and the packages it uses have their own licences.
