from pathlib import Path
from mido import MidiFile, MidiTrack, Message
from imslib import linear_map
from kivy.core.window import Window

MIN_PITCH = 36
MAX_PITCH = 96

MIN_HEIGHT = 0.1
MAX_HEIGHT = 0.9
# uses different channel for each type of object
# currently, only uses channel 1 because only platform
# uses new pitch for percent of height to make platform height
class Annotation:
    def __init__(self, filepath):
        self.file = Path(filepath)
        self.old_midi = MidiFile(self.file) # converts file to MIDI
        print(self.old_midi)


    # maps to percentage of height
    def find_y_pos(self, pitch):
        # rounds because MIDI needs to take integers
        return round(linear_map(pitch, MIN_PITCH, MAX_PITCH, MIN_HEIGHT, MAX_HEIGHT), 1)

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


    # given track_idx, uses note_on and note_off to find the corresponding platforms and returns new midi
    def annotate(self, track_idx):
        curr_track = self.old_midi.tracks[track_idx]

        new_midi = MidiFile()
        new_track = MidiTrack()
        new_midi.tracks.append(new_track)


        for msg in curr_track:
            if msg.type == "note_on" and msg.velocity > 0: # is a note on
                curr_pitch = msg.note
                new_pos = int(self.find_y_pos(curr_pitch) * 10)
                new_message = Message('note_on', note=curr_pitch, velocity=new_pos, time=msg.time, channel=0)
                new_track.append(new_message)

            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                curr_pitch = msg.note
                new_pos = int(self.find_y_pos(curr_pitch) * 10)
                new_message = Message('note_off', note=curr_pitch, velocity=new_pos, time=msg.time, channel=0)
                new_track.append(new_message)

            else:
                new_track.append(msg)
        return new_midi







        
        




