# Helping with Keytalkie

## Without writing code

**Tell me how it runs on your PC.** I've only used it on one, so [a short report](https://github.com/GFreire191/Keytalkie/issues/new/choose) helps even if everything worked.

## With code

1. For anything bigger than a small fix, open an issue first, so we can agree on it before you spend time.
2. [Run it from source](README.md#run-it-from-source).
3. Make the change. Run `install.ps1` again to try it.
4. [Run the tests](README.md#run-the-tests). `test_logic.py` is quick and also runs on every pull request. `e2e.py` presses real keys, so run it if you changed recording, shortcuts or typing.
5. Open a pull request saying what you changed and which apps and graphics card you tried it with.

New here? Look for issues marked [good first issue](https://github.com/GFreire191/Keytalkie/labels/good%20first%20issue). To support another chat app, follow [these steps](README.md#add-another-chat-app).

## What must stay true

- Audio and text never leave the PC, and the log never holds what was said.
- Keytalkie reads the chat apps' files but never changes them.
