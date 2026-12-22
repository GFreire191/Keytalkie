"""Whole dictations, from the key events to what gets typed, with stand-ins around the edges."""
import tempfile
import threading
import time
import unittest
from pathlib import Path

import fakes
import apps
from dictation import Dictations
from destinations import Destination
from fakes import wait
from settings import Settings

COPY = " Use Copy last dictation."


class Desktop:
    def __init__(self):
        self.did, self.can_type = [], True

    def allow_automation(self):
        pass

    def wait_for_modifiers(self, timeout):
        return True

    def type_text(self, text):
        if self.can_type:
            self.did.append(text)
        return self.can_type

    def press(self, vk):
        self.did.append(vk)


class ChatApp:
    key, name = "claude", "Claude"

    def __init__(self, desktop):
        self.desktop, self.showing, self.problem, self.looked = desktop, {"url": "u1", "title": "Router"}, None, None

    def current_session(self):
        if self.looked:
            self.looked.wait(10)
        return self.showing

    def focus(self, chat):
        self.desktop.did.append(("focus", chat and chat["url"]))
        return self.problem

    def open_new(self, destination):
        self.desktop.did.append(("new", destination.where))
        return self.problem


class DictationTest(unittest.TestCase):
    def make(self, *says, **options):
        self.settings = Settings(Path(tempfile.mkdtemp()) / "settings.json")
        self.settings.change(**options)
        self.recorder, self.speech, self.pill = fakes.Recorder(), fakes.Speech(*says), fakes.Pill()
        self.desktop, self.ready, self.forgot = Desktop(), True, []
        self.app = ChatApp(self.desktop)
        self.d = Dictations(self.settings, self.recorder, self.speech, self.pill, lambda: self.ready,
                            lambda: self.forgot.append(1), self.desktop, lambda key: self.app)

    def press(self, shortcut="dictate"):
        self.d.post("start", shortcut)
        self.assertTrue(wait(lambda: self.pill.now and self.pill.now[0] == "listening"), self.pill.shown)

    def let_go(self):
        time.sleep(0.32)  # anything shorter counts as a slip
        self.d.post("stop")
        self.assertTrue(wait(lambda: not self.d.recording))

    def dictate(self, shortcut="dictate"):
        self.press(shortcut)
        self.let_go()

    def ends_with(self, pill, typed):
        self.assertTrue(wait(lambda: self.pill.now == pill and not self.d._writing), self.pill.shown)
        self.assertEqual(self.desktop.did, typed)

    # --- one dictation
    def test_types_at_the_cursor(self):
        self.make("Um, ask cloud code.")
        self.dictate()
        self.ends_with(None, ["Ask Claude Code. "])
        self.assertEqual(self.pill.shown, [None, ("listening", "Listening"), ("writing",), None])
        self.assertEqual(self.d.last_text, "Ask Claude Code.")

    def test_goes_to_the_chat_that_was_showing(self):
        self.make("hi", auto_send=True)
        self.press("claude")
        self.assertTrue(wait(lambda: self.pill.now == ("listening", "For: Router")))
        self.app.showing = {"url": "u2", "title": "Website"}  # you switch while speaking
        self.let_go()
        self.ends_with(None, [("focus", "u1"), "hi ", 0x0D])

    def test_goes_to_a_chosen_chat_or_a_new_one(self):
        self.make("one", "two", auto_send=True)
        chat = self.settings.add(Destination("chat", "claude", "Mine", url="u9"), [5])
        new = self.settings.add(Destination("new", "claude", "New chat", where="chat"), [6])
        self.dictate(chat.id)
        self.ends_with(None, [("focus", "u9"), "one ", 0x0D])
        self.dictate(new.id)
        self.ends_with(None, [("focus", "u9"), "one ", 0x0D, ("new", "chat"), "two "])  # never sent by itself
        self.assertIn(("listening", "New chat"), self.pill.shown)

    def test_more_keys_change_where_it_goes(self):
        self.make("hi")
        self.press("claude")
        self.d.post("retarget", "dictate")
        self.assertTrue(wait(lambda: self.pill.now == ("listening", "Listening")))
        self.let_go()
        self.ends_with(None, ["hi "])

    def test_a_slow_lookup_does_not_undo_a_change_of_keys(self):
        self.make("hi")
        self.app.looked = threading.Event()
        self.press("claude")
        self.d.post("retarget", "dictate")
        self.assertTrue(wait(lambda: self.pill.now == ("listening", "Listening")))
        self.app.looked.set()
        time.sleep(0.1)
        self.assertEqual(self.pill.now, ("listening", "Listening"))
        self.d.post("cancel")

    def test_esc_cancels(self):
        self.make()
        self.press()
        self.d.post("cancel")
        self.assertTrue(wait(lambda: self.pill.now is None))
        self.assertEqual(self.desktop.did, [])

    # --- when something goes wrong
    def test_a_slip_of_the_keys(self):
        self.make()
        self.press()
        self.d.post("stop")
        self.ends_with(("note", "Hold the keys while you speak."), [])

    def test_silence(self):
        self.make()
        self.recorder.loudness = 0
        self.dictate()
        self.ends_with(("note", "No sound from the microphone. Check it in Settings."), [])

    def test_no_words(self):
        self.make("Um.", "Um.")
        self.dictate()
        self.ends_with(("note", "Didn't catch any words."), [])

    def test_no_model_yet(self):
        self.make()
        self.ready = False
        self.d.post("start", "dictate")
        self.ends_with(("note", "The speech model isn't downloaded yet."), [])
        self.assertEqual((self.forgot, self.recorder.heard_by), ([1], []))

    def test_broken_microphone_then_more_keys(self):
        self.make()
        self.recorder.broken = True
        self.d.post("start", "claude")
        self.d.post("retarget", "dictate")  # already on its way when the microphone failed
        self.d.post("stop")
        self.assertTrue(wait(lambda: self.d._events.empty() and self.forgot))
        time.sleep(0.05)
        self.ends_with(("note", "Couldn't use the microphone. Check it in Settings."), [])
        self.recorder.broken = False
        self.dictate()
        self.assertTrue(wait(lambda: self.desktop.did == ["words "]))

    def test_words_that_could_not_be_delivered_can_be_copied(self):
        self.make("precious")
        self.app.problem = "The Claude app isn't open."
        self.dictate("claude")
        self.ends_with(("note", "The Claude app isn't open." + COPY), [("focus", "u1")])
        self.assertEqual(self.d.last_text, "precious")

    def test_a_failure_does_not_stop_the_next_one(self):
        self.make(RuntimeError(), RuntimeError(), "fine")
        self.dictate()
        self.ends_with(("note", "Something went wrong. Please try again."), [])
        self.dictate()
        self.assertTrue(wait(lambda: self.desktop.did == ["fine "]))

    # --- several at once
    def hold_first(self, *says, **options):
        """One dictation still being written, and another being spoken."""
        self.make(*says, **options)
        self.held = threading.Event()
        self.speech.hold = [self.held]
        self.dictate()
        self.assertTrue(wait(lambda: self.speech.asked))
        self.pill.shown.append(None)
        self.press("claude")
        self.assertTrue(wait(lambda: self.pill.now == ("listening", "For: Router")))

    def test_speaking_while_the_last_is_written(self):
        self.hold_first("one", "two")
        self.held.set()
        self.assertTrue(wait(lambda: self.desktop.did == ["one "]))
        self.assertEqual(self.pill.now, ("listening", "For: Router"))
        self.let_go()
        self.ends_with(None, ["one ", ("focus", "u1"), "two "])

    def test_words_arrive_in_the_order_spoken(self):
        self.hold_first("one", "two")
        self.let_go()
        self.assertEqual((self.pill.now, self.desktop.did), (("writing",), []))
        self.held.set()
        self.ends_with(None, ["one ", ("focus", "u1"), "two "])

    def test_an_earlier_failure_waits_until_you_stop_speaking(self):
        for end in ("stop", "cancel"):
            self.hold_first("one", "two")
            self.desktop.can_type = False
            self.held.set()
            self.assertTrue(wait(lambda: self.d._writing == 0))
            self.assertEqual(self.pill.now, ("listening", "For: Router"))
            self.desktop.can_type = True
            self.let_go() if end == "stop" else self.d.post("cancel")
            self.assertTrue(wait(lambda: self.pill.now == ("note", "Couldn't type here." + COPY)), end)
            if end == "stop":
                self.assertTrue(wait(lambda: self.desktop.did[-1:] == ["two "]))
                self.ends_with(("note", "Couldn't type here." + COPY), [("focus", "u1"), "two "])  # not cut short

    def test_cancelling_shows_that_the_last_is_still_being_written(self):
        self.hold_first("one")
        self.d.post("cancel")
        self.assertTrue(wait(lambda: self.pill.now == ("writing",)))
        self.held.set()
        self.ends_with(None, ["one "])

    def test_each_keeps_its_own_language(self):
        self.hold_first(("今日は", "ja"), ("Hello.", "en"))
        self.let_go()
        self.held.set()
        self.ends_with(None, ["今日は", ("focus", "u1"), "Hello. "])

    def test_changing_the_microphone_takes_effect_at_once(self):
        self.make()
        self.recorder.mic = None
        self.recorder._open()  # made ready in advance
        self.settings.change(mic="Desk")
        self.recorder.mic = "Desk"  # as the app does on every change
        self.dictate()
        self.assertEqual(self.recorder.heard_by, ["Desk"])

    def test_a_second_start_replaces_the_first(self):
        self.make("hi")
        self.press()
        first = self.d._now
        self.d.post("start", "claude")
        self.assertTrue(wait(lambda: self.pill.now == ("listening", "For: Router")))
        self.assertTrue(first.head_start.ended)
        first.head_start.thread.join(2)
        self.assertFalse(first.head_start.thread.is_alive())
        self.d.post("cancel")



class RightChat(unittest.TestCase):
    """Dictations into the real Claude and Cursor classes, on a pretend desktop."""

    def dictate(self, app, desktop, meanwhile):
        settings = Settings(Path(tempfile.mkdtemp()) / "settings.json")
        pill = fakes.Pill()
        d = Dictations(settings, fakes.Recorder(), fakes.Speech("hi"), pill, desktop=desktop, chat_app=lambda key: app)
        d.post("start", app.key)
        self.assertTrue(wait(lambda: d._now and d._now.known.is_set()))
        meanwhile()
        time.sleep(0.32)
        d.post("stop")
        self.assertTrue(wait(lambda: pill.shown[-1] is None and len(pill.shown) > 1 or pill.now[0] == "note"))
        return pill.now

    def setUp(self):
        self.router = fakes.Window("claude.exe", "https://claude.ai/epitaxy/local_router1", "Router - Claude")
        self.site = fakes.Window("claude.exe", "https://claude.ai/epitaxy/local_website", "Website - Claude")
        self.desktop = fakes.Desktop(self.router, self.site)

    def test_switching_while_you_speak(self):
        self.assertIsNone(self.dictate(apps.Claude(self.desktop), self.desktop,
                                       lambda: self.desktop.bring_forward(self.site)))
        self.assertEqual(self.desktop.typed, [(self.router.url, "hi ")])

    def test_not_knowing_the_chat_types_nothing(self):
        self.router.readable = self.site.readable = False

        def readable_again():
            self.router.readable = self.site.readable = True
            self.desktop.bring_forward(self.site)
        note = self.dictate(apps.Claude(self.desktop), self.desktop, readable_again)
        self.assertEqual(note, ("note", "Couldn't tell which session you meant." + COPY))
        self.assertEqual(self.desktop.typed, [])

    def test_cursor_types_into_the_one_showing(self):
        self.desktop.windows = [fakes.Window("cursor.exe", "chat")]
        self.assertIsNone(self.dictate(apps.Cursor(self.desktop), self.desktop, lambda: None))
        self.assertEqual(self.desktop.typed, [("chat", "hi ")])


if __name__ == "__main__":
    unittest.main()
