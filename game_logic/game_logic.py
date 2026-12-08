import math
from bisect import bisect_right
from collision import Poly, Vector, collide

class GameController:
    def __init__(self, song, platforms, display, get_ceiling, pitches):
        self.song = song
        self.platforms = platforms  # list of tuples of the form (start, end, height)
        self.platform_starts = [p[0] for p in platforms]
        self.display = display
        self.mode = display.mode
        self.points = 0
        self.feedback = None

        # rhythm stuff
        self.obstacles = self.display.views["rhythm"].obstacles
        self.o_starts = [o.note[0] for o in self.obstacles]
        self.base_gravity = -3000
        self.get_ceiling = get_ceiling
        self.max_hop_dur = 1
        self.max_hop_height = 200
        self.gap_window = 0.4
        self.landing_window = 0.2
        self.slop_window = 0.3
        self.death_height = -300

        # melody
        self.pitches = pitches      # (start, end, pitch, velocity, channel)
        self.pitch_changes = []
        for now, next in zip(self.pitches, self.pitches[1:]):
            if now[2] != next[2]:
                self.pitch_changes.append((next[0], 1 if next[2] > now[2] else -1, next[2]))
            else:
                self.pitch_changes.append((next[0], 0, next[2]))

        self.change_times = [c[0] for c in self.pitch_changes]
        self.fly_duration = 0.8

        self.reset_state()

    def reset_points(self):
        self.points = 0

    def reset_state(self):
        self.idx_rhy = 0
        self.current_height = self.platforms[0][2]
        self.is_jumping = False
        self.is_falling = False
        self.fall_time = 0
        self.fall_height = 0
        self.jump_time = 0
        self.jump_target_time = 0
        self.jump_target_idx = 0
        self.jump_start_height = 0
        self.jump_v0 = 0
        self.jump_gravity = self.base_gravity

        self.idx_mel = None
        self.pitch = self.pitches[0][2]
        self.in_flight = False
        self.fly_time = 0
        self.fly_dir = 1
        self.hit_obstacles = set()

        self.game_over = self.game_win = False

    def get_start_time(self, mode):
        if mode == "rhythm" and self.platforms:
            return self.platforms[0][0] + 0.06
        return self.song.get_start_time(mode)

    def reset(self):
        self.mode = self.display.mode
        self.reset_state()
        if self.mode == "rhythm":
            self.display.set_player_height(self.current_height)
        else:   # melody
            self.display.set_player_pitch(self.pitch)
        self.display.on_land()

    def on_key_down(self, keycode, now):
        kc = keycode[1]
        if self.mode == "rhythm":
            if kc == "spacebar" and not self.is_jumping:
                self.try_jump(now)
        else:   # melody
            if kc in ["up", "down"]:
                act_dir = 1 if kc == "up" else -1
                self.try_fly(act_dir, now)

    def find_gravity(self, dy, duration):
        h = min(self.max_hop_height, self.get_ceiling() - self.current_height)
        h = max(h, dy, 0)
        root = 2 * math.sqrt(max(0, h * (h - dy)))
        a_low = 2 * ((2 * h - dy) - root) / duration ** 2
        a_high = 2 * ((2 * h - dy) + root) / duration ** 2
        return -min(max(-self.base_gravity, a_low), a_high)

    def give_feedback(self, earned):
        if earned < 25:
            self.feedback = "terrible.."
        elif earned < 50:
            self.feedback = "eh"
        elif earned < 75:
            self.feedback = "good!"
        else:
            self.feedback = "fantastic!"

    def try_fly(self, act_dir, now):
        if self.in_flight or self.idx_mel is None or self.idx_mel >= len(self.change_times):
            return

        time, exp_dir, new_pitch = self.pitch_changes[self.idx_mel]
        if exp_dir == 0:
            return

        off = abs(now-time)
        if off <= self.slop_window and act_dir == exp_dir:
            self.idx_mel += 1
            earned = (1 - off/self.slop_window) * 100
            self.points += earned
            self.give_feedback(earned)
            self.pitch = new_pitch
            self.display.on_note_change(self.pitch, now)
            return

        self.eject(act_dir, now)

    def eject(self, dir, now):
        self.in_flight = True
        self.fly_time = now
        self.fly_dir = dir
        self.display.on_jump(now)

    def check_section_end(self, now):
        if (self.mode == "melody" and not self.in_flight and self.idx_mel is not None and self.idx_mel < len(self.pitch_changes)):
            time, exp_dir, _ = self.pitch_changes[self.idx_mel]
            if time + self.slop_window <= now and exp_dir != 0:
                self.eject(exp_dir, now)

    def try_jump(self, now):
        if self.is_falling:
            if now - self.fall_time > self.slop_window:
                return
            # forgiveness is a virtue: let's player recover from a just missed edge
            self.is_falling = False

        end = self.platforms[self.idx_rhy][1]
        if self.idx_rhy >= len(self.platform_starts) - 1 and abs(now - end) <= self.gap_window:
            return

        time_to_end = end - now
        is_gap_jump = (self.idx_rhy < len(self.platforms) - 1) and (time_to_end <= self.gap_window)

        if is_gap_jump:
            earned = (1 - abs(now - end)/self.gap_window) * 100
            self.points += earned
            self.give_feedback(earned)
            self.jump_target_idx = self.idx_rhy + 1
            duration = self.platforms[self.jump_target_idx][0] - now
        else:
            i = min(bisect_right(self.o_starts, now), len(self.o_starts) - 1)
            if abs(self.o_starts[i] - now) <= self.slop_window:
                earned = (1 - abs(now - self.o_starts[i])/self.slop_window) * 100
                self.points += earned
                self.give_feedback(earned)
            self.jump_target_idx = self.idx_rhy
            duration = min(time_to_end - self.landing_window, self.max_hop_dur)

        duration = max(duration, 0.1)
        dy = self.platforms[self.jump_target_idx][2] - self.current_height
        self.jump_gravity = self.find_gravity(dy, duration)

        self.is_jumping = True
        self.jump_time = now
        self.jump_target_time = now + duration
        self.jump_start_height = self.current_height

        # kinematics :(
        # dy = v_y * t + 0.5 * g * t^2 --> v_y = (dy - 0.5 * g * t^2) / t
        self.jump_v0 = (dy - 0.5 * self.jump_gravity * duration ** 2) / duration
        self.display.on_jump(now, duration)

    def check_death(self, now):
        if self.points - 1000 >= 0:
            self.points -= 1000
            self.respawn(now)
        else:
            self.points = 0
            self.game_over = True

    def respawn(self, now):
        if self.mode == "rhythm":
            self.is_falling = False
            idx = max(0, bisect_right(self.platform_starts, now) - 1)

            # for when a player's in a gap
            if now > self.platforms[idx][1] and idx+1 < len(self.platforms):
                idx += 1
            self.is_jumping = True
            self.jump_target_idx = idx
            self.jump_time = now
            self.jump_target_time = max(now, self.platforms[idx][0])
            self.jump_start_height = self.current_height = self.platforms[idx][2]
            self.jump_v0 = self.jump_gravity = 0    # we're gonna float yay
            self.display.on_land()

        else:   # melody
            self.in_flight = False
            self.idx_mel = None     # on_update should rehandle syncing

    def update_jump(self, now):
        if now < self.jump_target_time:
            t = now - self.jump_time
            self.current_height = self.jump_start_height + self.jump_v0 * t + 0.5 * self.jump_gravity * t ** 2
            return

        # landing, snap back to platform
        self.idx_rhy = self.jump_target_idx
        self.current_height = self.platforms[self.idx_rhy][2]
        self.is_jumping = False
        self.display.on_land()

    def update_grounded(self, now):
        start, end, height = self.platforms[self.idx_rhy]
        if start <= now <= end:
            self.current_height = height
        else:
            self.is_falling = True
            self.fall_time = now
            self.fall_height = self.current_height

    def update_collision(self, now):
        player = self.display.views[self.mode].player.square
        bottom_left = player.pos
        side = player.size[0]
        center = Vector(bottom_left[0] + side/2, bottom_left[1] + side/2)
        self.player_collide_bounds = Poly.from_box(center, side, side)

        for o in self.obstacles:
            points = o.shape.points
            vect_points = []
            for i in range(0, len(points)//2, 2):
                vect_points.append(Vector(points[i], points[i+1]))
            o_poly = Poly(Vector(0, 0), vect_points)
            if o not in self.hit_obstacles and collide(self.player_collide_bounds, o_poly):
                self.hit_obstacles.add(o)
                self.check_death(now)

    def on_update(self, now):
        self.mode = self.display.mode

        if self.game_over or self.game_win:
            self.reset()

        if self.mode == "rhythm":
            self.update_collision(now)

            if self.is_falling:
                t = now - self.fall_time
                self.current_height = self.fall_height + 0.5 * self.base_gravity * t**2
                if self.current_height <= self.death_height:
                    self.check_death(now)

            else:
                if now >= (self.platforms[-1][1] - 0.05):
                    self.game_win = True

                self.idx_rhy = max(0, bisect_right(self.platform_starts, now) - 1)

                if self.is_jumping:
                    self.update_jump(now)
                else:
                    self.update_grounded(now)

            self.display.set_player_height(self.current_height)

        else:       # melody mode
            if self.in_flight:
                frac = min(1, (now - self.fly_time) / self.fly_duration)
                low, high = self.display.views["melody"].pitch_range
                self.display.set_player_pitch(self.pitch + self.fly_dir * 2 * (high - low) * frac ** 2)
                if frac >= 1:
                    self.check_death(now)
                return

            if self.idx_mel is None:
                self.idx_mel = bisect_right(self.change_times, now)
                self.pitch = self.pitch_changes[self.idx_mel - 1][2] if self.idx_mel else self.pitches[0][2]
                self.display.set_player_pitch(self.pitch)

            if self.idx_mel < len(self.pitch_changes):
                time, exp_dir, _ = self.pitch_changes[self.idx_mel]
                if exp_dir == 0 and now >= time:
                    self.idx_mel += 1
                    self.points += 123
                if now > time + self.slop_window and not self.in_flight:
                    self.eject(exp_dir, now)
            elif now >= self.pitches[-1][1]:
                self.game_win = True
