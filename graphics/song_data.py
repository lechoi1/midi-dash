from pathlib import Path

from mido import MidiFile, tick2second

from annotations.annotation import Annotation

# DEFAULT_MIDI = Path("midi/wouldnt_it_be_nice2-F183-beach_boys.mid")
DEFAULT_MIDI = Path("midi/oasis-chamagne_supernova.mid")
# DEFAULT_MIDI = Path("midi/wouldnt_it_be_nice2-F183-beach_boys.mid")

# depends on if u run as graphics.main or main.py
if not DEFAULT_MIDI.is_file():
    DEFAULT_MIDI = Path("..") / DEFAULT_MIDI

class SongData:
    def __init__(self, filepath=DEFAULT_MIDI):
        self.filepath = Path(filepath)
        midi = MidiFile(self.filepath)

        self.bass_track = self.find_track(midi, "bass")
        self.drum_track = self.find_track(midi, "drums")
        self.bass_name = midi.tracks[self.bass_track].name.strip()
        self.drum_name = midi.tracks[self.drum_track].name.strip()

        # midi events
        events = []
        for track_idx, track in enumerate(midi.tracks):
            tick = 0
            for msg in track:
                tick += msg.time
                events.append((tick, track_idx, msg))
        events.sort(key=lambda event: event[0]) # sorted by tick (time)

        notes = {self.bass_track: [], self.drum_track: []}
        pending = {}
        self.midi_events = []
        tempo = 500000
        self.beat_seconds = tempo / 1000000
        last_tick = 0
        now = 0.0
        for tick, track_idx, msg in events:
            now += tick2second(tick - last_tick, midi.ticks_per_beat, tempo)
            last_tick = tick

            if msg.type in ("note_on", "note_off", "program_change", "control_change", "pitchwheel"):
                self.midi_events.append((now, msg))
            if msg.type == "set_tempo":
                tempo = msg.tempo
                if tick == 0:
                    self.beat_seconds = tempo / 1000000
            elif track_idx in (self.bass_track, self.drum_track):
                if msg.type == "note_on" and msg.velocity > 0:
                    key = (track_idx, msg.channel, msg.note)
                    if key not in pending:
                        pending[key] = []
                    pending[key].append((now, msg.velocity))
                elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                    key = (track_idx, msg.channel, msg.note)
                    if key in pending and pending[key]:
                        start, velocity = pending[key].pop(0)
                        if now > start:
                            notes[track_idx].append((start, now, msg.note, velocity, msg.channel))

        # final noteoff
        for (track_idx, channel, pitch), starts in pending.items():
            for start, velocity in starts:
                if now > start:
                    notes[track_idx].append((start, now, pitch, velocity, channel))

        self.duration = now
        self.bass = sorted(notes[self.bass_track])
        self.drums = sorted(notes[self.drum_track])

    def find_track(self, midi, part):
        name = "bass" if part == "bass" else "drum"
        for idx, track in enumerate(midi.tracks):
            if name in track.name.lower():
                return idx
        for idx, track in enumerate(midi.tracks):
            if part == "bass" and any(
                msg.type == "program_change" and 32 <= msg.program <= 39 for msg in track
            ):
                return idx
            if part == "drums" and any(
                msg.type == "note_on" and msg.channel == 9 and msg.velocity > 0 for msg in track
            ):
                return idx

    def get_start_time(self, mode):
        notes = self.bass if mode == "melody" else self.drums
        start, end, pitch, velocity, channel = notes[0]
        return max(0.0, start - 1.0)

# can combine later, second is for annotated

class SongAnnotatedData:
    def __init__(self, filepath=DEFAULT_MIDI, difficulty=1):
        self.filepath = filepath
        self.annotation = Annotation(filepath, mode=difficulty) # 1 = easy, 2 = med, 3 = hard

        old_drum_track = self.annotation.find_index("bass")
        self.midi = self.annotation.annotate(old_drum_track) # rn, only has drums

        self.midi.ticks_per_beat = self.annotation.old_midi.ticks_per_beat

        self.drum_track = 0
        self.bass_track = 1

        self.drum_name = "drums"
        self.bass_name = "bass"
        events = []
        # i think this makes it more aligned but feel free to delete
        for track in self.annotation.old_midi.tracks:
            tick = 0
            for msg in track:
                tick += msg.time
                if msg.type == "set_tempo":
                    events.append((tick, -1, msg))
        for track_idx, track in enumerate(self.midi.tracks):
            tick = 0
            for msg in track:
                tick += msg.time
                events.append((tick, track_idx, msg))
        events.sort(key=lambda event: event[0]) # sorted by tick (time)

        notes = {self.drum_track: [], self.bass_track: []} # currently only has drums, which is index 0 in annotated
        pending = {}
        self.midi_events = []
        tempo = 500000
        last_tick = 0
        now = 0.0
        for tick, track_idx, msg in events:
            now += tick2second(tick - last_tick, self.midi.ticks_per_beat, tempo)
            last_tick = tick

            if msg.type in ("note_on", "note_off", "program_change", "control_change", "pitchwheel"):
                self.midi_events.append((now, msg))
            if msg.type == "set_tempo":
                tempo = msg.tempo
            elif track_idx in (self.bass_track, self.drum_track):
                if msg.type == "note_on" and msg.velocity > 0:
                    key = (track_idx, msg.channel, msg.note)
                    if key not in pending:
                        pending[key] = []
                    pending[key].append((now, msg.velocity))
                elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                    key = (track_idx, msg.channel, msg.note)
                    if key in pending and pending[key]:
                        start, velocity = pending[key].pop(0)
                        if now > start:
                            notes[track_idx].append((start, now, msg.note, velocity, msg.channel))

        # final noteoff
        for (track_idx, channel, pitch), starts in pending.items():
            for start, velocity in starts:
                if now > start:
                    notes[track_idx].append((start, now, pitch, velocity, channel))

        self.duration = now
        self.bass = sorted(notes[self.bass_track])
        self.drums = sorted(notes[self.drum_track])

    def get_start_time(self, mode):
        notes = self.bass if mode == "melody" else self.drums
        start, end, pitch, velocity, channel = notes[0]
        return max(0.0, start - 1.0)


if __name__ == "__main__":
    song = SongAnnotatedData()
    print(f"{song.filepath.name}: {song.duration:.2f}s")
    print(f"Bass: track {song.bass_track}, {len(song.bass)} notes")
    print(f"Drums: track {song.drum_track}, {len(song.drums)} notes")
    print(f"Full MIDI events: {len(song.midi_events)}")
