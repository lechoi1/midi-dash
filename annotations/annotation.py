from pathlib import Path
from mido import MidiFile, MidiTrack, Message, MetaMessage, tick2second
from imslib import linear_map
from collections import defaultdict
import random

MIN_PITCH = 36
MAX_PITCH = 55

MIN_HEIGHT = 0.1
MAX_HEIGHT = 0.3


# configurable parameters
MIN_DIST_SCALE = 50
# MIN_DIST = 800
MAX_PITCH_DIFF = 7

MIN_SPIKES = 1
MAX_SPIKES = 2
NUM_COMBINE_OBSTACLE = 2
MAX_PLATFORM_BEATS = 8
THRESHOLD = 50
PITCH_DIFF_OBST = 5


PLATFORM_SUBDIV = 1 # rounds to nearest beat
OBSTACLE_SUBDIV = 1 # rounds to nearest beat

# uses different channel for each type of object
# channel 0: regular stuff
# channel 1: obstacles
# channel 2: when switch between melody and rhythm
FILES = {"wouldnt_it_be_nice2-F183-beach_boys.mid", "megalovania_by_fakt13.mid", "oasis-chamagne_supernova.mid"}
class Annotation:
    def __init__(self, filepath, mode):
        self.file = Path(filepath)
        self.old_midi = MidiFile(self.file) # converts file to MIDI
        self.ticks_per_beat = self.old_midi.ticks_per_beat
        self.min_dist = self.ticks_per_beat * 0.8
        self.platform_size = self.ticks_per_beat / PLATFORM_SUBDIV
        self.obstacle_size = self.ticks_per_beat / OBSTACLE_SUBDIV
        tempo = 500000
        self.spike_duration = 0.05
        self.spike_length = self.spike_duration * 1_000_000 * self.ticks_per_beat / tempo
        self.max_platform = self.ticks_per_beat * MAX_PLATFORM_BEATS
        self.long_enough = self.ticks_per_beat * 2
        self.last_time = 0

        self.mode = mode
        self.min_length_in_ticks = {1: 300, 2: 250, 3:200}
        self.max_length_in_ticks = {1: 450, 2: 400, 3: 350}
        self.thresholds = {1: 50, 2: 25, 3: 10}
        self.min_pitch, self.max_pitch = MIN_PITCH, MAX_PITCH

        for track in self.old_midi.tracks:
            curr_track_time = 0

            for msg in track:
                curr_track_time += msg.time
                if msg.type == "end_of_track":
                    self.last_time = max(self.last_time, curr_track_time)



    # maps to percentage of height
    def find_y_pos(self, pitch):
        # rounds because MIDI needs to take integers
        return round(linear_map(pitch, self.min_pitch, self.max_pitch, MIN_HEIGHT, MAX_HEIGHT), 1)


    # returns index of track name
    def find_index(self, track_name):
        for idx, track in enumerate(self.old_midi.tracks):
            if track_name in track.name.lower():
                return idx
        for idx, track in enumerate(self.old_midi.tracks):
            if track_name == "bass" and any(
                msg.type == "program_change" and 32 <= msg.program <= 39 for msg in track
            ):
                return idx
            if track_name == "drums" and any(
                msg.type == "note_on" and msg.channel == 9 and msg.velocity > 0 for msg in track
            ):
                return idx
        return None


    def add_switch(self, notes):
        # add switches between melody and rhythm
        # (start, end, pitch, velocity, channel), only switches if not custom
        if self.file.name in FILES:
            notes.append([0, 13542, 0, 0, 2])
            notes.append([0, 20000, 0, 0, 2])
            notes.append([0, 30000, 0, 0, 2])
            last_switch = 80000 if self.file.name == "megalovania_by_fakt13.mid" else 38000
            notes.append([0, last_switch, 0, 0, 2])
            notes.sort()


    def find_intervals(self, track_idx):
        events = []
        curr_track = self.old_midi.tracks[track_idx]
        tick = 0

        for msg in curr_track:
            tick += msg.time
            events.append((tick, msg))

        events.sort(key=lambda event: event[0]) # sorted by tick (time)

        notes = [] # keeps track of notes for this track
        pending = {}
        last_tick = 0
        now = 0.0
        for tick, msg in events:
            now += (tick - last_tick)
            last_tick = tick

            if msg.type == "note_on" and msg.velocity > 0:
                key = (msg.channel, msg.note)
                if key not in pending:
                    pending[key] = []
                pending[key].append((now, msg.velocity))

            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                key = (msg.channel, msg.note)
                if key in pending and pending[key]:
                    start, velocity = pending[key].pop(0)
                    if now > start:
                        notes.append([start, now, msg.note, velocity, msg.channel])



        # final noteoff
        for (channel, pitch), starts in pending.items():
            for start, velocity in starts:
                if now > start:
                    notes.append([start, now, pitch, velocity, channel])
        self.add_switch(notes)
        notes.sort()
        return notes # list of (start, end, pitch, velocity, channel)

    # generates random length between min_length and max_length
    def find_length(self):
        return random.randint(self.min_length_in_ticks[self.mode], self.max_length_in_ticks[self.mode])

    def quantize(self, time, size):
        return round(time / size) * size

    def add_platform(self, res, start, end, pitch, gap):
        while end - start > self.max_platform:
            chunk_end = start + self.max_platform
            res.append([start, chunk_end, pitch, 1, 0])
            start = chunk_end + gap
        if end > start:
            res.append([start, end, pitch, 1, 0])


    # velocity keeps track of how many merged
    def merge_overlapping_rhythm(self, track_idx):
        overlapping = self.find_intervals(track_idx)
        res = [] # returns (start, end, pitch, velocity, channel) for non-overlapping picking highest pitch for each
        switch = [] # has switches
        for start, end, pitch, velocity, channel in overlapping:
            if channel != 2: # not the switch section channel
                last_pitch = None if not res else res[-1][2]
                if last_pitch is not None and abs(pitch - last_pitch) >= MAX_PITCH_DIFF:
                    pitch = last_pitch + MAX_PITCH_DIFF if pitch >= last_pitch else last_pitch - MAX_PITCH_DIFF

                min_dist = max(MIN_DIST_SCALE * abs(pitch - last_pitch), self.min_dist) if last_pitch is not None else self.min_dist

                if not res or start >= res[-1][1] + min_dist:
                    new_end = min(self.last_time, max(end, start + self.find_length()))
                    new_end = self.quantize(new_end, self.platform_size)
                    self.add_platform(res, start, new_end, pitch, min_dist)
                else: # overlaps
                    new_start = min(self.last_time, res[-1][1] + min_dist) # new start is old end
                    new_end = min(self.last_time, max(end, new_start + self.find_length()))
                    new_end = self.quantize(new_end, self.platform_size)
                    self.add_platform(res, new_start, new_end, pitch, min_dist)
            else:
                switch.append([start, end, pitch, velocity, channel])


        res.extend(switch)
        res.sort()
        return res

    def merge_overlapping_melody(self, track_idx):
        overlapping = self.find_intervals(track_idx)
        res = [] # returns (start, end, pitch, velocity, channel) for non-overlapping picking newest pitch for each
        switch = [] # has switches

        for start, end, pitch, velocity, channel in overlapping:
            if channel != 2: # not the switch section channel
                if not res or start >= res[-1][1] + self.thresholds[self.mode]: # not overlapping
                    if res: # make old end at current start
                        old_end = start if res[-1][2] != pitch else res[-1][1]
                        res[-1][1] = old_end
                    res.append([start, end, pitch, 1, 0])
                else: # overlaps
                    if res and res[-1][2] == pitch:
                        res[-1][1] = end
                    elif res:
                        old_end = max(start, res[-1][1])
                        res[-1][1] = old_end
                    else:
                        res.append([start, end, pitch, 1, 0])

            else:
                switch.append([start, end, pitch, velocity, channel])


        res.extend(switch)
        res.sort()
        return res


    def combine_obstacles_rhythm(self, track_idx):
        intervals = self.merge_overlapping_rhythm(track_idx)
        res = []
        switch = []
        for start, end, pitch, num_occur, channel in intervals:
            if channel != 2:
                if not res or abs(pitch - res[-1][2]) >= PITCH_DIFF_OBST or end - res[-1][0] > self.max_platform:
                    res.append([start, end, pitch, num_occur, channel])
                else:
                    res[-1][3] += 1 # increase number of occurrences
                    res[-1][1] = max(res[-1][1], end)
            else:
                switch.append([start, end, pitch, num_occur, channel])

        res.extend(switch)
        res.sort()
        return res

    def generate_obstacles_rhythm(self, track_idx):
        intervals = self.combine_obstacles_rhythm(track_idx)
        for interval in intervals:
            # repeated notes, or a platform that is >= max length
            long_platform = interval[1] - interval[0] >= self.long_enough
            if (interval[3] >= NUM_COMBINE_OBSTACLE and long_platform) and interval[4] != 2:
                interval[4] = 1 # register as obstacle
        return intervals

    def find_number_obstacles(self):
        return random.randint(MIN_SPIKES, MAX_SPIKES)



    # given track_idx, uses note_on and note_off to find the corresponding platforms and returns new midi
    def annotate(self, track_indices):
        rhythm_index, melody_idx = track_indices
        intervals = [self.generate_obstacles_rhythm(rhythm_index), self.merge_overlapping_melody(melody_idx)]

        rhythm_pitches = [p[2] for p in intervals[0] if p[4] != 2]
        self.min_pitch = min(rhythm_pitches)
        self.max_pitch = max(rhythm_pitches)
        new_midi = MidiFile()


        # pick the highest note at any point in time
        # first, find list of all (start, end, pitch)
        # register obstacles with channel 1
        for idx, curr_track_intevals in enumerate(intervals):
            new_track = MidiTrack()
            new_midi.tracks.append(new_track)
            last_time = 0
            curr_idx = 1

            for note_idx, (start, end, pitch, velocity, channel) in enumerate(curr_track_intevals):
                need_spike = False
                if idx == 0 and channel != 2:
                    curr_pos = int(self.find_y_pos(pitch) * 10)
                    next_idx = note_idx + 1
                    while next_idx < len(curr_track_intevals) and curr_track_intevals[next_idx][4] == 2:
                        next_idx += 1
                    if next_idx < len(curr_track_intevals):
                        if curr_pos > int(self.find_y_pos(curr_track_intevals[next_idx][2]) * 10):
                            need_spike = True
                    curr_idx += 1

                new_pos = int(self.find_y_pos(pitch) * 10)
                num_spikes = 1 if need_spike else self.find_number_obstacles()
                mid = (start + end) // 2
                new_channel = 0 if channel != 2 else 2
                on_message = Message('note_on', note=pitch, velocity=new_pos, time=start - last_time, channel=new_channel)
                new_track.append(on_message)
                first_time = end - self.spike_length if need_spike else self.quantize(mid, self.obstacle_size)
                end_time = end - start if (channel != 1 and not need_spike) else end - (first_time + num_spikes * self.spike_length)
                if idx == 0 and ((channel == 1 and end_time >= (end - start) / 3) or (need_spike and end_time >= 2 * self.spike_length)): # only if rhythm
                    for ind in range(num_spikes):
                        time_on = self.quantize(mid, self.obstacle_size) if ind == 0 else start
                        if need_spike:
                            time_on = end - self.spike_length
                        obstacle_on = Message('note_on', note=pitch, velocity=new_pos, time=time_on - start, channel=1)
                        new_track.append(obstacle_on)
                        obstacle_off = Message('note_off', note=pitch, velocity=new_pos, time=self.spike_length, channel=1)
                        new_track.append(obstacle_off)


                off_message = Message('note_off', note=pitch, velocity=new_pos, time= end_time, channel=new_channel)
                new_track.append(off_message)

                last_time = end

            new_track.append(MetaMessage('end_of_track', time=self.last_time - last_time))
            


        return new_midi
