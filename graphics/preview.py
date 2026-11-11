from bisect import bisect_right

# worst rhythm mapping of all time skull
# sorry i highkey had no idea how it was gonna work and i couldnt do all drums
# current scuffed mapping: heigh corresponds to whether its kick, snare, etc.
# and it just generates platforms for each beat if there wasnt a repeat drum beat in the last 0.75 seconds
# i think will get fixed after akshaya sends the modified/procedurally generated midi LOL
# and then it can just be one to one 
def make_preview_platforms(drums, max_height):
    platforms = []
    last_start = None
    for start, end, pitch, velocity, channel in drums:
        height = velocity / 10 * max_height
        if last_start is None or start - last_start >= 0.75:
            platforms.append((max(0, start - 0.2), start + 0.2, height))
            last_start = start
    return platforms

# obstacles eventually replace with something real
def make_preview_obstacles(platforms):
    if len(platforms) < 2:
        return []
    start, end, height = platforms[1]
    center = (start + end) / 2
    return [(center - 0.06, center + 0.06, 60, 100, 1)]


class PreviewController:
    # calls on jump stuff based on the song like auto plays it for you basically
    # this is also kinda harcoded icl
    # lauren this might be helpful as a reference for how u might call these functions
    # but obv my code doesnt have real game logic or gravity or anything
    def __init__(self, song, platforms, display):
        self.song = song
        self.platforms = platforms
        self.display = display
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
        self.last_note = bisect_right(self.note_starts, now) - 1
        
        start, end, pitch, velocity, channel = self.song.bass[max(0, self.last_note)]
        self.display.set_player_pitch(pitch, self.last_note >= 0 and now < end)
        if self.display.mode == "melody":
            self.display.on_land()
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
            idx = bisect_right(self.note_starts, now) - 1
            start, end, pitch, velocity, channel = self.song.bass[max(0, idx)]
            if idx != self.last_note:
                self.display.on_note_change(pitch, start)
                self.last_note = idx
            self.display.set_on_rail(idx >= 0 and now < end)
        else:
            while self.next_jump < len(self.jump_times) and self.jump_times[self.next_jump] <= now:
                self.jump_to_next(self.next_jump)
                self.next_jump += 1

            self.update_height(now)
