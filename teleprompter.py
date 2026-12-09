"""Voice- and gesture-following teleprompter for a selected script file."""

import gc
import json
import queue
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import tkinter.messagebox as messagebox
import traceback
from pathlib import Path

import numpy as np

from script_source import parse_script, alias_map
from script_loader import choose_script_file, resolve_startup_script, script_title
from matcher import Matcher
from scroll_controller import ScrollController
from gestures import GestureReader

HERE = Path(__file__).resolve().parent
VOSK_MODELS = {
    "small": HERE / "vosk-model-small-en-us-0.15",
    "medium": HERE / "vosk-model-en-us-0.22-lgraph",
}
PERF_LOG = HERE / "teleprompter_perf.log"


def input_device_choices():
    """Return 'default' plus numbered input devices for the Mic selector."""
    try:
        import sounddevice as sd
        devices = sd.query_devices()
    except Exception:
        return ["default"]
    return ["default"] + [
        f"{i}: {d['name']}" for i, d in enumerate(devices)
        if d.get("max_input_channels", 0) > 0
    ]


class Teleprompter:
    RMS_GATE = 0.004

    @staticmethod
    def _read_script(path):
        tokens = parse_script(Path(path))
        word_indices = [i for i, token in enumerate(tokens) if token.kind == "word"]
        if not word_indices:
            raise ValueError(f"script contains no narration words: {path}")
        return tokens, word_indices

    def __init__(self, root, script_path):
        self.root = root
        self.script_path = Path(script_path)
        self.tokens, self.word_indices = self._read_script(self.script_path)
        self.root.title(script_title(self.script_path))
        self.root.attributes("-topmost", True)
        self.root.configure(bg="#101010")
        width, height = 1000, 680
        x = max(0, (self.root.winfo_screenwidth() - width) // 2)
        y = max(0, (self.root.winfo_screenheight() - height) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(560, 420)

        self.char_ranges = {}
        self.display_text = ""

        self.matcher = Matcher(self.tokens, alias_map)
        self.matcher_lock = threading.Lock()
        self.generation = 0
        self.gesture_lock = threading.Lock()
        self.controller = ScrollController(600.0, 100.0)
        self.current_index = self.word_indices[0]
        self.target_y = None
        self.current_target = None
        self.running = True
        self.mic_enabled = True
        self.mic_thread = None
        self.mic_generation = 0
        self.mic_index = tk.StringVar(value="default")
        self.voice_model = tk.StringVar(value="small")
        self.mic_choices = input_device_choices()
        self.mic_level = 0.0
        self.event_queue = None
        self.event_queue_size = 0
        self.match_ms = 0.0
        self.tick_ms = 0.0
        self.gesture_frames = 0
        self.gesture_fps = 0.0
        self.last_gesture_log = time.monotonic()
        self.last_preview_update = 0.0
        self.last_partial_feed = 0.0
        self.last_partial_words = ()
        self.gc_ticks = 0
        self.last_gc = 0
        self.paused = True
        self.pause_source = None
        self.started = False
        self.awaiting_first_word = False
        self.gesture = "none"
        self.last_gesture = "none"
        self.last_gesture_frame = time.monotonic()
        self.gesture_candidate = "none"
        self.gesture_candidate_count = 0
        self.voice_fresh = False
        self.total_pixels = 1
        self.last_tick = time.monotonic()
        self.last_match = 0.0
        self.last_voice = 0.0
        self.voice_recent = False
        self.suppress_feed_until = 0.0
        self.countdown_ids = []

        self.font_size = tk.IntVar(value=30)
        self.follow_speed = tk.IntVar(value=600)
        self.fallback_speed = tk.IntVar(value=60)
        self.camera_index = tk.IntVar(value=0)
        self.camera_choice = tk.StringVar(value="0")
        self.status = tk.StringVar(value="press Start / Pause")
        self.section = tk.StringVar(value=self.tokens[0].text)
        self.heard = tk.StringVar(value="")
        self.mic_button_text = tk.StringVar(value="Mic: on")

        self.build_ui()
        self.rebuild_text()
        self.apply_font_size()
        self.highlight(self.current_index)
        self.root.after(16, self.tick)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def build_ui(self):
        top = tk.Frame(self.root, bg="#101010")
        top.pack(fill="x", padx=8, pady=4)
        tk.Button(top, text="Open Script", command=self.open_script,
                  font=("Consolas", 10)).pack(side="left", padx=(0, 8))
        tk.Label(top, textvariable=self.section, fg="#6fd3ff", bg="#101010",
                 font=("Consolas", 12, "bold")).pack(side="left")
        tk.Label(top, textvariable=self.status, fg="#cccccc", bg="#101010",
                 font=("Consolas", 11)).pack(side="right")

        bottom = tk.Frame(self.root, bg="#101010")
        bottom.pack(side="bottom", fill="x")

        preview_box = tk.Frame(bottom, bg="#000000", height=110)
        preview_box.pack(fill="x", padx=8, pady=(4, 0))
        preview_box.pack_propagate(False)
        self.preview = tk.Label(preview_box, bg="#000000", text="camera off",
                                fg="#666666")
        self.preview.pack(expand=True, fill="both")

        tk.Label(bottom, textvariable=self.heard, fg="#9ecbff", bg="#101010",
                 font=("Consolas", 10), anchor="w").pack(fill="x", padx=8)

        controls = tk.Frame(bottom, bg="#181818")
        controls.pack(fill="x", padx=8, pady=6)
        for label, var, lo, hi, callback in (
            ("Text", self.font_size, 24, 96, lambda _: self.apply_font_size()),
            ("Follow", self.follow_speed, 100, 1600, lambda _: None),
            ("Fallback", self.fallback_speed, 10, 600, lambda _: None),
        ):
            box = tk.Frame(controls, bg="#181818")
            box.pack(side="left", padx=6)
            tk.Label(box, text=label, fg="#aaaaaa", bg="#181818").pack()
            tk.Scale(box, from_=lo, to=hi, orient="horizontal", variable=var,
                     command=callback, bg="#181818", fg="#ffffff", length=120).pack()
        tk.Button(controls, text="Start / Pause", command=self.toggle,
                  font=("Consolas", 11, "bold")).pack(side="left", padx=4)
        tk.Button(controls, text="Rewind", command=self.rewind).pack(side="left", padx=4)
        tk.Button(controls, textvariable=self.mic_button_text,
                  command=self.toggle_mic).pack(side="left", padx=4)
        tk.Label(controls, text="Mic in", fg="#aaaaaa", bg="#181818").pack(side="left")
        tk.Spinbox(controls, values=self.mic_choices, textvariable=self.mic_index,
                   command=self.on_mic_device_change, width=14).pack(side="left", padx=4)
        tk.Label(controls, text="Model", fg="#aaaaaa", bg="#181818").pack(side="left")
        tk.Spinbox(controls, values=list(VOSK_MODELS), textvariable=self.voice_model,
                   command=self.on_model_change, width=6).pack(side="left", padx=4)
        tk.Label(controls, text="Cam", fg="#aaaaaa", bg="#181818").pack(side="left")
        self.camera_choice.set("0")
        self.camera_spin = tk.Spinbox(
            controls, values=["0", "1", "2", "3", "4", "none"],
            textvariable=self.camera_choice, width=6)
        self.camera_spin.pack(side="left")
        self.camera_choice.trace_add("write", lambda *_: self.on_camera_source_change())

        frame = tk.Frame(self.root, bg="#101010")
        frame.pack(fill="both", expand=True, padx=8)
        self.text = tk.Text(frame, wrap="none", bg="#101010", fg="#f2f2f2",
                            font=("Consolas", 48), insertwidth=0, spacing3=8,
                            height=14)
        self.text.pack(side="left", fill="both", expand=True)
        self.text.configure(state="disabled")
        self.text.tag_configure("active", foreground="#ffd54a",
                                font=("Consolas", 60, "bold"))
        self.text.tag_configure("centre", justify="center")
        scroll = tk.Scrollbar(frame, command=self.text.yview)
        scroll.pack(side="right", fill="y")
        self.text.configure(yscrollcommand=scroll.set)

        self.countdown = tk.Label(self.root, text="", fg="#ffffff", bg="#101010",
                                  font=("Consolas", 96, "bold"))
        self.countdown.place(relx=0.5, rely=0.5, anchor="center")

        self.text.bind("<Configure>", lambda _: self.refresh_metrics())
        for widget in (self.root, self.text):
            widget.bind("<MouseWheel>", self.on_mouse_wheel)
            widget.bind("<Button-4>", self.on_mouse_wheel)
            widget.bind("<Button-5>", self.on_mouse_wheel)
        self.root.bind("<space>", lambda _: self.toggle())
        self.root.bind("<Home>", lambda _: self.rewind())
        self.root.bind("+", lambda _: self.bump_font(4))
        self.root.bind("-", lambda _: self.bump_font(-4))

    def load_script(self, path):
        """Load a new script, preserving the current one if parsing fails."""
        path = Path(path)
        tokens, word_indices = self._read_script(path)
        restart_mic = (
            self.mic_thread is not None and self.mic_thread.is_alive()
        )
        for after_id in self.countdown_ids:
            try:
                self.root.after_cancel(after_id)
            except Exception:
                pass
        self.countdown_ids.clear()
        self.countdown.configure(text="")
        self.clear_gesture_pause()
        with self.matcher_lock:
            self.generation += 1
            self.mic_generation += 1
            self.tokens = tokens
            self.word_indices = word_indices
            self.matcher = Matcher(self.tokens, alias_map)
            self.current_index = self.word_indices[0]
            self.script_path = path
            self.root.title(script_title(path))
            self.paused = True
            self.pause_source = "manual"
            self.started = False
            self.awaiting_first_word = False
            self.current_target = None
            self.target_y = None
            self.last_match = 0.0
            self.last_voice = 0.0
            self.voice_recent = False
            self.voice_fresh = False
            self.suppress_feed_until = 0.0
            self.last_partial_words = ()
            self.last_partial_feed = 0.0
            self.controller.view_y = 0.0
            self.controller.locked = False
            self.controller.since_heard = 0.0
            self.controller.suppress_remaining = 0.0
        if restart_mic and self.mic_enabled:
            self.start_mic_thread()
        self.rebuild_text()
        self.highlight(self.current_index)
        self.text.yview_moveto(0.0)
        self.section.set(self.tokens[self.current_index].section)
        self.status.set("press Start / Pause")
        self.heard.set("")

    def open_script(self):
        selected = choose_script_file()
        if not selected:
            return
        try:
            self.load_script(selected)
        except Exception as exc:
            messagebox.showerror(
                "Open Script",
                f"Could not load script:\n{selected}\n\n{exc}",
                parent=self.root,
            )

    def apply_font_size(self):
        size = self.font_size.get()
        self.text.configure(font=("Consolas", size))
        self.text.tag_configure("active", foreground="#ffd54a",
                                font=("Consolas", int(size * 1.25), "bold"))
        self.rebuild_text()

    def rebuild_text(self):
        """Lay out the narration with hard newlines.

        Tk returns invalid negative yview fractions when a long Text widget has
        to soft-wrap lines, which makes the view jump stutter. Measuring the
        lines ourselves and inserting explicit breaks avoids that path.
        """
        width = self.text.winfo_width()
        if width <= 1:
            width = 960
        available = max(200, width - 140)
        font = tkfont.Font(font=("Consolas", self.font_size.get()))
        parts = ["\n"]
        self.char_ranges = {}
        offset = 1
        line_width = 0
        for i in self.word_indices:
            word = self.tokens[i].text
            piece = word + " "
            piece_width = font.measure(piece)
            if line_width + piece_width > available and line_width > 0:
                parts.append("\n")
                offset += 1
                line_width = 0
            self.char_ranges[i] = (offset, offset + len(word))
            parts.append(piece)
            offset += len(piece)
            line_width += piece_width
        self.display_text = "".join(parts)
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", self.display_text)
        self.text.tag_add("centre", "1.0", "end")
        self.text.configure(state="disabled")
        count = self.text.count("1.0", "end", "ypixels")
        self.total_pixels = max(1, count[0]) if count else 1
        if getattr(self, "current_index", None) is not None:
            self.highlight(self.current_index)

    def refresh_metrics(self):
        self.rebuild_text()

    def bump_font(self, delta):
        self.font_size.set(max(24, min(96, self.font_size.get() + delta)))
        self.apply_font_size()

    def word_offset(self, index):
        start, _ = self.char_ranges[index]
        if start == 0:
            return 0.0
        result = self.text.count("1.0", f"1.0+{start}c", "ypixels")
        return float(result[0]) if result else 0.0

    def highlight(self, index):
        self.text.tag_remove("active", "1.0", "end")
        start, end = self.char_ranges[index]
        self.text.tag_add("active", f"1.0+{start}c", f"1.0+{end}c")
        font = tkfont.Font(font=self.text.cget("font"))
        line_height = font.metrics("linespace") + 8
        self.target_y = max(0.0, self.word_offset(index) - line_height)
        self.section.set(self.tokens[index].section)

    def on_mouse_wheel(self, event):
        delta = getattr(event, "delta", 0)
        if delta:
            notches = delta / 120.0
        elif getattr(event, "num", None) == 4:
            notches = 1.0
        elif getattr(event, "num", None) == 5:
            notches = -1.0
        else:
            return None
        self.controller.view_y = max(0.0, min(
            self.total_pixels, self.controller.view_y - notches * 120.0))
        fraction = self.controller.view_y / self.total_pixels
        with self.matcher_lock:
            self.matcher.seek_fraction(fraction)
        self.last_match = 0.0
        self.last_voice = 0.0
        self.text.yview_moveto(min(1.0, max(0.0, fraction)))
        return "break"

    def clear_gesture_pause(self):
        self.gesture = "none"
        self.last_gesture = "none"
        self.gesture_candidate = "none"
        self.gesture_candidate_count = 0
        self.last_gesture_frame = time.monotonic()
        if self.started and self.pause_source == "gesture":
            self.paused = False
            self.pause_source = None

    def rewind_active(self, now=None):
        """Return True while a stable point-up gesture is actively rewinding."""
        if self.last_gesture != "up":
            return False
        if now is None:
            now = time.monotonic()
        return now - self.last_gesture_frame <= 0.5

    def step(self, dt):
        """Advance all state by dt seconds. Called from the Tk main loop."""
        now = time.monotonic()
        if (self.gesture == "palm" and self.pause_source == "gesture"
                and now - self.last_gesture_frame > 2.0):
            self.clear_gesture_pause()
        fresh = (now - self.last_match) < self.controller.grace
        self.voice_fresh = fresh
        self.voice_recent = (now - self.last_voice) < 1.0
        suppressed = now < self.suppress_feed_until
        held = self.paused or self.awaiting_first_word
        rewinding = self.rewind_active(now)
        active = not held and self.mic_enabled and fresh and not suppressed
        fallback = not held and not fresh and self.voice_recent and not suppressed
        if rewinding:
            self.current_target = self.controller.view_y
        elif active:
            self.current_target = self.target_y
        elif fallback:
            self.current_target = None
            with self.matcher_lock:
                self.matcher.advance_fallback(2.5 * dt)
        else:
            self.current_target = self.controller.view_y

        self.controller.follow_speed = float(self.follow_speed.get())
        self.controller.fallback_speed = float(self.fallback_speed.get())
        self.controller.update(dt, self.current_target, held or rewinding)
        if rewinding:
            speed = max(120.0, float(self.text.winfo_height()))
            self.controller.view_y = max(0.0, self.controller.view_y - speed * dt)
            fraction = min(1.0, max(0.0, self.controller.view_y / self.total_pixels))
            with self.matcher_lock:
                self.generation += 1
                self.matcher.seek_fraction(fraction)
            self.last_match = 0.0
            self.last_voice = 0.0
            self.target_y = self.controller.view_y
            self.current_target = self.controller.view_y
        fraction = min(1.0, max(0.0, self.controller.view_y / self.total_pixels))
        self.text.yview_moveto(fraction)
        self.update_status()

    def update_status(self):
        if self.rewind_active():
            self.status.set("rewinding - gesture")
        elif self.paused:
            self.status.set("paused" if self.started else "press Start / Pause")
        elif self.awaiting_first_word:
            self.status.set(
                f"listening - speak now (level {self.mic_level:.3f})"
                if self.mic_enabled else "waiting for first word")
        elif not self.voice_fresh and self.voice_recent:
            self.status.set("fallback - searching script")
        elif not self.voice_fresh:
            self.status.set("holding - no voice")
        elif not self.mic_enabled:
            self.status.set("mic off")
        elif self.controller.locked:
            self.status.set("following")
        else:
            self.status.set("holding - no voice")

    def format_perf_line(self, cpu, mem, queue_size, gesture_fps, tick_ms, match_ms,
                         objects=0, collected=0):
        return (f"{time.strftime('%H:%M:%S')} cpu={cpu:.1f}% rss={mem:.0f}MB "
                f"queue={queue_size} gesture_fps={gesture_fps:.1f} "
                f"tick_ms={tick_ms:.1f} match_ms={match_ms:.1f} "
                f"objects={objects} gc={collected}")

    def start_perf_logging(self):
        try:
            import psutil
            self._process = psutil.Process()
            self._process.cpu_percent(interval=None)
        except Exception:
            self._process = None
        self.root.after(1000, self.log_perf)

    def log_perf(self):
        try:
            cpu = self._process.cpu_percent(interval=None)
            mem = self._process.memory_info().rss / 1_000_000
        except Exception:
            cpu, mem = 0.0, 0.0
        now = time.monotonic()
        elapsed = max(0.001, now - self.last_gesture_log)
        self.gesture_fps = self.gesture_frames / elapsed
        self.gesture_frames = 0
        self.last_gesture_log = now
        self.gc_ticks += 1
        if self.gc_ticks % 30 == 0:
            self.last_gc = gc.collect()
        objects = len(gc.get_objects())
        line = self.format_perf_line(cpu, mem, self.event_queue_size,
                                     self.gesture_fps, self.tick_ms, self.match_ms,
                                     objects, self.last_gc)
        try:
            with PERF_LOG.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
            if PERF_LOG.stat().st_size > 200_000:
                lines = PERF_LOG.read_text(encoding="utf-8").splitlines()[-300:]
                PERF_LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError:
            pass
        self.root.after(1000, self.log_perf)

    def tick(self):
        now = time.monotonic()
        dt = min(0.1, now - self.last_tick)
        self.tick_ms = dt * 1000
        self.last_tick = now
        self.step(dt)
        self.root.after(16, self.tick)

    def toggle(self):
        if self.countdown_ids:
            return
        if self.paused and not self.started:
            self.start_countdown()
            return
        self.paused = not self.paused
        self.pause_source = "manual" if self.paused else None
        self.controller.update(0.0, None, self.paused)

    def rewind(self):
        now = time.monotonic()
        with self.matcher_lock:
            self.generation += 1
            self.matcher.current = self.matcher.word_indices[0]
            self.matcher.fallback_fraction = 0.0
        self.controller.rewind()
        self.current_index = self.word_indices[0]
        self.awaiting_first_word = True
        self.suppress_feed_until = now + 2.0
        self.last_match = now
        self.highlight(self.current_index)

    def toggle_mic(self):
        self.mic_enabled = not self.mic_enabled
        self.controller.mic_off(not self.mic_enabled)
        self.mic_button_text.set("Mic: on" if self.mic_enabled else "Mic: off")
        if self.mic_enabled:
            self.start_mic_thread()

    def start_mic_thread(self):
        self.mic_generation += 1
        generation = self.mic_generation
        self.mic_thread = threading.Thread(target=self.mic_loop,
                                           args=(generation,), daemon=True)
        self.mic_thread.start()

    def on_mic_device_change(self):
        if self.mic_enabled:
            self.start_mic_thread()

    def on_model_change(self):
        if self.mic_enabled:
            self.start_mic_thread()

    def note_voice(self, level):
        if self.rewind_active():
            return
        if level >= self.RMS_GATE:
            self.last_voice = time.monotonic()

    def update_heard(self, words, level):
        """Show what the mic picked up, regardless of play state."""
        self.note_voice(level)
        if words:
            text = " ".join(words).strip()
        elif level >= self.RMS_GATE:
            text = "sound detected, no words"
        else:
            return
        self.root.after(0, lambda t=text: self.heard.set("heard: " + t[:100]))

    def feed_transcript(self, words, worker_generation=None):
        """Feed recognised words on the worker thread. Returns (index, generation)."""
        now = time.monotonic()
        if self.paused or not self.mic_enabled or now < self.suppress_feed_until:
            return None
        if self.rewind_active():
            return None
        if len(words) < 2:
            return None
        with self.matcher_lock:
            if self.rewind_active():
                return None
            if (worker_generation is not None
                    and worker_generation != self.mic_generation):
                return None
            result = self.matcher.feed(words)
            if not result.matched:
                return None
            self.last_match = now
            generation = self.generation
        return result.index, generation

    def accept_transcript(self, words) -> bool:
        return self.feed_transcript(words) is not None

    def on_match(self, index, generation):
        if self.rewind_active() or generation != self.generation or self.paused:
            return
        if time.monotonic() < self.suppress_feed_until:
            return
        self.awaiting_first_word = False
        self.current_index = index
        self.highlight(index)
        self.last_match = time.monotonic()

    def start_countdown(self):
        self.started = True
        self._countdown_step(0)

    def _countdown_step(self, step):
        values = ("3", "2", "1", "GO")
        if step >= len(values):
            self.countdown.configure(text="")
            self.paused = False
            self.awaiting_first_word = True
            self.last_match = 0.0
            self.suppress_feed_until = 0.0
            self.countdown_ids.clear()
            return
        self.countdown.configure(text=values[step])
        self.countdown_ids.append(self.root.after(1000, lambda: self._countdown_step(step + 1)))

    def vosk_words(self, result):
        return [w["word"] for w in result.get("result", [])]

    def mic_loop(self, generation):
        """Streaming recognition with Vosk: words arrive as they are spoken."""
        try:
            import sounddevice as sd
            from vosk import Model, KaldiRecognizer, SetLogLevel
            SetLogLevel(-1)
        except Exception as exc:
            self.root.after(0, lambda: self.status.set(f"mic error: {exc}"))
            return
        try:
            model_path = VOSK_MODELS.get(self.voice_model.get(), VOSK_MODELS["small"])
            model = Model(str(model_path))
            recognizer = KaldiRecognizer(model, 16000)
            recognizer.SetWords(True)
            events = queue.Queue()
            self.event_queue = events
            choice = self.mic_index.get()
            device = None if choice == "default" else int(choice.split(":", 1)[0])

            def callback(indata, frames, time_info, status):
                if generation != self.mic_generation:
                    return
                samples = indata[:, 0].astype(np.float32)
                level = float(np.sqrt(np.mean(samples ** 2)))
                pcm = (samples * 32767).astype(np.int16).tobytes()
                if recognizer.AcceptWaveform(pcm):
                    events.put(("final", recognizer.Result(), level))
                elif events.qsize() < 40:
                    events.put(("partial", recognizer.PartialResult(), level))

            with sd.InputStream(device=device, samplerate=16000, channels=1,
                                dtype="float32", callback=callback, blocksize=1024):
                while (self.running and self.mic_enabled
                       and generation == self.mic_generation):
                    self.event_queue_size = events.qsize()
                    try:
                        kind, text, level = events.get(timeout=0.05)
                    except queue.Empty:
                        continue
                    self.mic_level = level
                    self.note_voice(level)
                    data = json.loads(text)
                    if kind == "partial":
                        partial = data.get("partial", "").strip()
                        if partial:
                            self.root.after(0, lambda t=partial: self.heard.set(
                                "hearing: " + t[:100]))
                            parts = tuple(partial.split())
                            now = time.monotonic()
                            if (len(parts) >= 4 and now - self.last_partial_feed >= 0.4
                                    and parts != self.last_partial_words):
                                started = time.monotonic()
                                match = self.feed_transcript(list(parts), generation)
                                self.match_ms = (time.monotonic() - started) * 1000
                                self.last_partial_feed = now
                                self.last_partial_words = parts
                                if match is not None:
                                    index, g = match
                                    self.root.after(0, lambda i=index, gen=g:
                                                    self.on_match(i, gen))
                        continue
                    words = self.vosk_words(data)
                    if words:
                        self.update_heard(words, level)
                        started = time.monotonic()
                        match = self.feed_transcript(words, generation)
                        self.match_ms = (time.monotonic() - started) * 1000
                        if match is not None:
                            index, g = match
                            self.root.after(0, lambda i=index, gen=g: self.on_match(i, gen))
        except Exception as exc:
            self.root.after(0, lambda: self.status.set(f"mic error: {exc}"))

    def on_gesture(self, gesture, frame):
        """Called from the camera thread; marshal every UI write to Tk."""
        self.root.after(0, lambda: self._apply_gesture(gesture, frame))

    def _apply_gesture(self, gesture, frame=None):
        self.gesture_frames += 1
        self.last_gesture_frame = time.monotonic()
        self.gesture = gesture
        if gesture == self.gesture_candidate:
            self.gesture_candidate_count += 1
        else:
            self.gesture_candidate = gesture
            self.gesture_candidate_count = 1
        if gesture == "none":
            self.last_gesture = "none"
        elif self.gesture_candidate_count >= 3 and gesture != self.last_gesture:
            self.last_gesture = gesture
            if gesture == "palm":
                self.paused = True
                self.pause_source = "gesture"
            elif gesture == "fist" and self.started:
                self.paused = False
                self.pause_source = None
        if frame is not None and time.monotonic() - self.last_preview_update >= 0.2:
            self.last_preview_update = time.monotonic()
            try:
                import cv2
                from PIL import Image, ImageTk
                if getattr(self, "preview_image", None) is not None:
                    self.preview.configure(image="")
                    self.preview_image = None
                    self.preview.image = None
                rgb = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                rgb.thumbnail((480, 100))
                photo = ImageTk.PhotoImage(rgb)
                self.preview.configure(image=photo, text="", fg="#ffffff")
                self.preview.image = photo
                self.preview_image = photo
            except Exception:
                pass

    def start_gestures(self):
        self._start_gesture_reader()

    def _start_gesture_reader(self, previous=None):
        with self.gesture_lock:
            if previous is not None:
                previous.stop()
            index = self.camera_index.get()
            if index < 0:
                self.gesture_reader = None
                self.clear_gesture_pause()
                self.root.after(0, lambda: self.preview.configure(
                    image="", text="camera off", fg="#666666"))
                return
            self.root.after(0, lambda: self.preview.configure(
                image="", text="starting camera...", fg="#888888"))
            reader = GestureReader(self.on_gesture, camera_index=index)
            if not reader.start():
                self.clear_gesture_pause()
                message = getattr(reader, "error", "") or f"no camera at index {index}"
                self.root.after(0, lambda text=message: self.preview.configure(
                    image="", text=text, fg="#666666"))
            self.gesture_reader = reader

    def on_camera_source_change(self):
        choice = self.camera_choice.get()
        self.camera_index.set(-1 if choice == "none" else int(choice))
        self.restart_gestures()

    def on_camera_change(self):
        self.restart_gestures()

    def restart_gestures(self):
        previous = getattr(self, "gesture_reader", None)
        threading.Thread(target=self._start_gesture_reader,
                         args=(previous,), daemon=True).start()

    def close(self):
        self.running = False
        self.mic_enabled = False
        for after_id in self.countdown_ids:
            try:
                self.root.after_cancel(after_id)
            except Exception:
                pass
        reader = getattr(self, "gesture_reader", None)
        if reader is not None:
            reader.stop()
        self.root.destroy()


def main(argv=None):
    script_path = None
    try:
        args = list(sys.argv[1:] if argv is None else argv)
        root = tk.Tk()
        root.withdraw()
        script_path = resolve_startup_script(args, choose_script_file)
        if script_path is None:
            root.destroy()
            return
        app = Teleprompter(root, script_path)
        root.deiconify()
        root.update()
        app.refresh_metrics()
        threading.Thread(target=app.start_gestures, daemon=True).start()
        app.start_mic_thread()
        app.start_perf_logging()
        root.mainloop()
    except Exception:
        detail = traceback.format_exc()
        log = HERE / "teleprompter_error.log"
        try:
            log.write_text(detail, encoding="utf-8")
        except OSError:
            pass
        try:
            messagebox.showerror(
                script_title(script_path) if script_path else "Teleprompter",
                f"Could not start.\n\n{detail[-600:]}\n\nFull log: {log}",
            )
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
