from bisect import bisect_left, bisect_right
from random import choice
from imslib import quantize_tick_up, TICKS_PER_QUARTER

PREVIEW_BPM = 122  # ideally akshaya annotation will have bpm so no need to hardcode later
RHYTHM_PREVIEW_TIME = 12.0 # hardcode that will get replaced by akshaya annotation
MODE_PREVIEW_TIME = 18.0

# worst rhythm mapping of all time skull
# sorry i highkey had no idea how it was gonna work and i couldnt do all drums
# current scuffed mapping: heigh corresponds to whether its kick, snare, etc.
# and it just generates platforms for each beat if there wasnt a repeat drum beat in the last 0.75 seconds
# i think will get fixed after akshaya sends the modified/procedurally generated midi LOL
# and then it can just be one to one
def make_preview_platforms(notes, max_height):
    platforms = []
    for note_idx, (start, end, pitch, velocity, channel) in enumerate(notes):
        if channel == 0:
            height = velocity / 10 * max_height
            platforms.append((start, end, height))
    return platforms

def make_preview_rails(notes):
    rails = []
    for note_idx, (start, end, pitch, velocity, channel) in enumerate(notes):
        if channel == 0:
            rails.append((start, end, pitch))

    return rails

# obstacles eventually replace with something real
def make_preview_obstacles(drums):
    res = []
    for start, end, pitch, velocity, channel in drums:
        if channel == 1: # need to place obstacle
            res.append((start, end, 60, 100, 1))
    return res

def make_preview_switch(drums):
    res = []
    for start, end, pitch, velocity, channel in drums:
        if channel == 2:
            res.append((start, end))
    return res


# this is adapted from pset4 arpeggiator.. ngl maybe this was part of game logic but idk
# i started working on it and was too late when i realized also u can change this completely
class Arpeggiator:
    def __init__(self, sched, synth, channel=0, program=(0, 0), prepare_note=None):
        self.playing = False
        self.sched = sched
        self.synth = synth
        self.channel = channel
        self.program = program

        self.prepare_note = prepare_note
        self.on_note = None
        self.pitches = [60, 64, 67, 72]

        self.length = 240
        self.articulation = 0.75
        self.current_pitch = None
        self.last_pitch = None

        self.cmd = self.off_cmd = None
        self.next_tick = None
        self.end_tick = None
        self.synth.program(self.channel, self.program[0], self.program[1])

    def set_pitches(self, pitches):
        if not pitches:
            return
        self.pitches = list(pitches)

    def set_rhythm(self, length, articulation):
        self.length = length
        self.articulation = articulation

    def get_next_pitch(self):
        if not self.pitches:
            return None
        if self.last_pitch is None:
            pitch = choice(self.pitches)
        else:
            nearby = [p for p in self.pitches if 0 < abs(p - self.last_pitch) <= 4]
            if nearby:
                pitch = choice(nearby)
            else:
                pitch = min(self.pitches, key=lambda p: abs(p - self.last_pitch))
        self.last_pitch = pitch
        return pitch

    def noteon(self, tick):
        if not self.playing:
            return
        if self.prepare_note is None or self.prepare_note(self.next_tick):
            pitch = self.get_next_pitch()
            if pitch is not None:
                self.synth.noteon(self.channel, pitch, 120)
                self.current_pitch = pitch

                off_len = max(1, int(self.length * self.articulation))
                off_tick = tick + off_len

                if self.end_tick is not None:
                    off_tick = min(off_tick, self.end_tick)
                if self.on_note is not None:
                    self.on_note(tick, off_tick, pitch)
                self.off_cmd = self.sched.post_at_tick(self.noteoff, off_tick, pitch)

        self.next_tick += self.length
        self.cmd = self.sched.post_at_tick(self.noteon, round(self.next_tick))

    def noteoff(self, tick, pitch):
        self.synth.noteoff(self.channel, pitch)
        if self.current_pitch == pitch:
            self.current_pitch = None
        self.off_cmd = None

    def start(self, start_tick=None):
        if self.playing:
            return
        self.playing = True
        if start_tick is None:
            start_tick = quantize_tick_up(self.sched.get_tick(), TICKS_PER_QUARTER)
        self.next_tick = start_tick
        self.cmd = self.sched.post_at_tick(self.noteon, round(start_tick))

    def stop_note(self):
        if self.off_cmd is not None:
            self.sched.cancel(self.off_cmd)
            self.off_cmd = None
        if self.current_pitch is not None:
            self.synth.noteoff(self.channel, self.current_pitch)
            self.current_pitch = None

    def stop(self):
        self.playing = False
        if self.cmd is not None:
            self.sched.cancel(self.cmd)
            self.cmd = None
        self.stop_note()


# Four beats of empty between two modes is the transition basically
class ModeTransitionPreview:
    def __init__(self, items, bpm=PREVIEW_BPM, source_mode="rhythm", target_mode="melody", target_time=MODE_PREVIEW_TIME, start_time=None):
        self.source_mode = source_mode
        self.target_mode = target_mode
        self.start_item = (min(items, key=lambda item: abs(item[0] - start_time)) if items and start_time is not None else None)
        self.target_item = min(items, key=lambda item: abs(item[0] - target_time)) if items else (target_time, target_time + 1, 48)
        # finish crossing when the landing note reaches the now bar
        self.end_time = self.target_item[0]
        self.transition_beats = 4
        self.enabled = True
        self.set_bpm(bpm)
        self.reset()

    def set_bpm(self, bpm):
        if bpm <= 0:
            raise ValueError("positive bpm needed")
        self.beat_seconds = 60.0 / bpm
        # length of transition relative to bpm
        self.start_time = (self.start_item[0] if self.start_item is not None else self.end_time - self.transition_beats * self.beat_seconds)

    def reset(self):
        # active = currently animating across the gap
        self.active = False
        self.done = False
        self.entry_height = 0.5
        self.entry_angle = 0


# solo preview stuff
class SoloPreview:
    def __init__(self, bpm=PREVIEW_BPM, chords=None, voice=None, scale=None):
        self.start_time = 40
        self.end_time = 45
        self.start_note = self.end_note = None
        self.set_bpm(bpm)

        self.rhythms = (0.5, 0.5, 1.0, 1.0, 1.5)

        self.scale = scale if scale is not None else (0, 2, 4, 5, 7, 9, 10)
        self.channel = 3
        self.voice = voice

        self.enabled = False
        self.timed_preview = False
        self.manual_active = None

        self.height = 0.5

        self.up = self.down = False
        self.last_time = None
        self.sched = self.arpeg = None
        self.played_notes = []

        self.count_time = None
        self.count_beats = 4
        # insane hardcode ngl :sob:
        self.default_chords = ((20.0, (0, 5, 9)), (21.80, (2, 5, 10)),
                       (23.27, (2, 5, 9)), (23.77, (2, 7, 10)),
                       (24.75, (0, 4, 7, 10)), (25.74, (2, 5, 9)),
                       (27.70, (3, 7, 10)))
        self.chords = chords if chords is not None else self.default_chords

    def set_bpm(self, bpm):
        if bpm <= 0:
            raise ValueError("Song BPM must be positive")
        self.bpm = bpm
        self.note_seconds = 60.0 / self.bpm
        self.count_interval = 60.0 / self.bpm

    def set_notes(self, start_note, end_note):
        if end_note[0] <= start_note[0]:
            raise ValueError("The end solo note must follow the start solo note")
        self.start_note, self.end_note = start_note, end_note
        self.start_time, self.end_time = start_note[0], end_note[0]

    def get_transition_start(self):
        return self.end_time - self.count_beats * self.count_interval

    def is_transition(self, now):
        return (self.enabled and self.timed_preview and self.manual_active is None
                and round(self.get_transition_start(), 6) <= round(now, 6)
                < round(self.end_time, 6))

    def is_active(self, now):
        if self.count_time is not None:
            return False
        active = self.manual_active
        if active is None:
            active = (self.timed_preview and round(self.start_time, 6) <= round(now, 6)
                      < round(self.get_transition_start(), 6))
        return self.enabled and active

    def set_active(self, active):
        if active == self.manual_active:
            return
        self.manual_active = active
        self.last_time = None
        self.set_input()
        self.noteoff()

    def set_input(self, up=False, down=False):
        self.up, self.down = bool(up), bool(down)

    def reset(self, now):
        self.set_input()
        self.last_time = now
        self.played_notes.clear()

    def on_update(self, now):
        dt = 0 if self.last_time is None else max(0, min(0.05, now - self.last_time))
        self.last_time = now
        direction = int(self.up) - int(self.down)
        # W = +1, S = -1, both/neither = 0 (but 0.7 speed can change)
        if self.is_active(now):
            self.height = max(0, min(1, self.height + direction * dt * 0.7))

    def get_pitches(self, now):
        # find latest preset chord at/before the current song time
        pitch_classes = self.chords[0][1]
        for start, pitches in self.chords:
            if start > now:
                break
            pitch_classes = pitches
        # some scale note between chord tones
        scale = (0, 2, 3, 5, 7, 9, 10) if 3 in pitch_classes else self.scale
        pitch_classes = set(scale) | set(pitch_classes)

        active_scale = [p for p in range(48, 85) if p % 12 in pitch_classes]

        window_size = 4
        max_start = len(active_scale) - window_size
        start_idx = min(int(self.height * max_start), max_start)
        return active_scale[start_idx:start_idx + window_size]

    def set_audio(self, sched, synth, offset):
        if self.arpeg is not None:
            self.arpeg.stop()
        self.sched, self.offset = sched, offset
        self.played_notes.clear()
        self.arpeg = Arpeggiator(sched, synth, self.channel, program=self.voice, prepare_note=self.update_arpeg_params)
        self.arpeg.on_note = self.record_note
        synth.cc(self.channel, 7, 127)
        self.ticks_per_second = sched.tempo_map.time_to_tick(1)
        self.arpeg.set_rhythm(self.note_seconds * self.ticks_per_second, 0.75)
        note_idx = int((offset - self.start_time) / self.note_seconds)
        next_time = self.start_time + note_idx * self.note_seconds
        if next_time < offset:
            next_time += self.note_seconds
        self.arpeg.start((next_time - offset) * self.ticks_per_second)

    def record_note(self, start_tick, end_tick, pitch):
        start = self.offset + self.sched.tempo_map.tick_to_time(start_tick)
        end = self.offset + self.sched.tempo_map.tick_to_time(end_tick)
        self.played_notes.append((start, end, pitch))

    def update_arpeg_params(self, tick):
        now = round(self.offset + self.sched.tempo_map.tick_to_time(tick), 6)
        self.arpeg.set_pitches(self.get_pitches(now))

        active = self.is_active(now)
        beats = choice(self.rhythms) if active else 1.0
        self.arpeg.set_rhythm(self.note_seconds * self.ticks_per_second * beats, 0.85)
        # 0.85 makes each note sound for 85% of its space

        self.arpeg.end_tick = ((self.get_transition_start() - self.offset) * self.ticks_per_second
                              if self.manual_active is None else None)
        return active

    def noteoff(self, tick=None):
        if self.arpeg is not None:
            self.arpeg.stop_note()


class PreviewController:
    # calls on jump stuff based on the song like auto plays it for you basically
    # this is also kinda harcoded icl
    # lauren this might be helpful as a reference for how u might call these functions
    # but obv my code doesnt have real game logic or gravity or anything
    def __init__(self, song, platforms, display):
        self.song = song
        self.platforms = platforms
        self.display = display

        self.solo = display.solo
        self.was_solo = False

        # note[0] is the start time in (start, end, pitch, velocity, channel).
        self.note_starts = [note[0] for note in song.bass]
        # "Jumps" 0.06 seconds before its right edge reaches the player.
        self.jump_times = [end - 0.06 for start, end, height in platforms[:-1]]

        self.last_time = None
        self.last_note = -1
        self.next_jump = 0
        # index of platform u are jumping from
        self.jump_idx = None

    def get_start_time(self, mode):
        if mode == "rhythm" and self.platforms:
            return self.platforms[0][0] + 0.06

        return self.song.get_start_time(mode)

    def jump_to_next(self, idx):
        # idx is what ur on and idx + 1 is next platform
        start, end, height = self.platforms[idx + 1]
        takeoff = self.jump_times[idx]

        landing = start + 0.06
        self.jump_idx = idx

        # spin on jump (by calling on jump animation for as long as it takes
        # to get to the next platform)
        self.display.on_jump(takeoff, duration=landing - takeoff)

    # height that does not update according to gravity its just for my own sake to see for demo
    def update_height(self, now):
        if not self.platforms:
            return

        height = self.platforms[0][2]
        if self.jump_idx is not None:
            idx = self.jump_idx
            start_height = self.platforms[idx][2]
            start, end, target_height = self.platforms[idx + 1]
            takeoff = self.jump_times[idx]
            landing = start + 0.06

            progress = max(0, min(1, (now - takeoff) / (landing - takeoff)))

            height = start_height + (target_height - start_height) * progress

            height += 4 * 90 * progress * (1 - progress) # max height is 90 at halfway
            # 0.5 * 0.5 * 4 = 1 so changing 90 changes height of jump (above the actual platform heights)

        self.display.set_player_height(height)

    def reset(self, now):
        # reset display
        self.last_time = now

        self.solo.reset(now)
        self.was_solo = self.display.mode == "melody" and self.solo.is_active(now)

        self.display.show_solo(False)

        self.last_note = bisect_right(self.note_starts, now) - 1

        start, end, pitch, velocity, channel = self.song.bass[max(0, self.last_note)]
        if self.was_solo:

            entry_idx = max(0, bisect_left(self.note_starts, self.solo.start_time) - 1)
            pitch = self.song.bass[entry_idx][2]
        self.display.set_player_pitch(pitch, self.last_note >= 0 and now < end)
        self.display.show_solo(self.was_solo)
        if self.display.mode == "melody":
            self.display.on_land()
            if self.solo.is_active(now):
                self.display.set_solo_height(self.solo.height)
            return

        self.next_jump = bisect_right(self.jump_times, now)
        self.jump_idx = None

        self.display.on_land()
        if self.next_jump > 0:
            self.jump_idx = self.next_jump - 1
            if self.display.mode == "rhythm":
                self.jump_to_next(self.jump_idx)
        self.update_height(now)

    def on_update(self, now):
        if self.last_time is None or now < self.last_time:
            self.reset(now)
        self.last_time = now
        if self.display.mode == "melody":
            active = self.solo.is_active(now)
            if active:
                self.was_solo = True
                return
            idx = bisect_right(self.note_starts, now) - 1
            start, end, pitch, velocity, channel = self.song.bass[max(0, idx)]
            if idx != self.last_note or self.was_solo:
                self.display.on_note_change(pitch, start)
                self.last_note = idx
            self.was_solo = False  # normal rail display
            self.display.set_on_rail(idx >= 0 and now < end)
        else:
            while self.next_jump < len(self.jump_times) and self.jump_times[self.next_jump] <= now:
                self.jump_to_next(self.next_jump)
                self.next_jump += 1

            self.update_height(now)

    # solo key handler just used w and s.. once again not really graphics related
    # but this was easier than hardcoding a solo path
    def on_key_down(self, keycode, now):
        if keycode[1] == "w":
            self.display.set_solo_input(up=True, down=self.solo.down)
        elif keycode[1] == "s":
            self.display.set_solo_input(up=self.solo.up, down=True)

    def on_key_up(self, keycode):
        if keycode[1] == "w":
            self.display.set_solo_input(up=False, down=self.solo.down)
        elif keycode[1] == "s":
            self.display.set_solo_input(up=self.solo.up, down=False)
