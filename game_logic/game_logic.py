import math
from bisect import bisect_right

class GameController:
    def __init__(self, song, platforms, display):
        self.song = song
        self.platforms = platforms  # list of tuples of the form (start, end, height)
        self.platform_starts = [p[0] for p in platforms]
        self.display = display

        self.is_falling = False
        self.is_jumping = False
        self.jump_strength = 500
        self.jump_time = 0
        self.jump_target_time = 0
        self.jump_target_idx = 0

        self.current_height = self.platforms[0][2]
        self.velocity = 0
        self.base_gravity = -3000
        self.current_gravity = self.base_gravity

        self.idx = 0
        self.game_over = self.game_win = False
        self.last_update_time = None

    def get_start_time(self, mode):
        if mode == "rhythm" and self.platforms:
            return self.platforms[0][0] + 0.06
        return self.song.get_start_time(mode)

    def reset(self, now):
        self.is_jumping = False
        self.is_falling = False
        self.jump_time = 0

        self.current_height = self.platforms[0][2]
        self.display.set_player_height(self.current_height)
        self.display.on_land()
        self.velocity = 0
        self.current_gravity = self.base_gravity

        self.idx = 0
        self.game_over = self.game_win = False
        self.last_update_time = None

    def on_key_down(self, keycode, now):
        kc = keycode[1]
        if kc == "spacebar" and not self.is_jumping and not self.is_falling:
            self.is_jumping = True
            self.jump_time = now

            start, end, height = self.platforms[self.idx]
            time_to_end = end - now

            # gap jump
            if time_to_end <= 0.1 and self.idx < len(self.platforms) - 1:
                self.jump_target_idx = min(self.idx + 1, len(self.platforms) - 1)
                next = self.platforms[self.jump_target_idx]

                gap_duration = next[0] - end
                y_start = height
                y_target = next[2]
                dy = y_target - y_start

                # have to float more if the gap between is larger
                if gap_duration > 0.3:
                    self.current_gravity = self.base_gravity * max(0.3, 0.4 / gap_duration)
                else:
                    self.current_gravity = self.base_gravity

            # same platform jump
            else:
                self.jump_target_idx = self.idx
                y_target = height
                dy = 0
                gap_duration = min(0.5, max(0.2, time_to_end - 0.05))
                self.jump_target_time = now + gap_duration
                self.current_gravity = self.base_gravity

            # kinematics :(
            # dy = v_y * t + 0.5 * g * t^2 --> v_y = (dy - 0.5 * g * t^2) / t
            self.velocity = (dy - 0.5 * self.current_gravity * (gap_duration ** 2)) / gap_duration

            self.display.on_jump(self.jump_time, gap_duration)

    def apply_gravity(self, dt):
        self.current_height += self.velocity * dt
        self.velocity += self.current_gravity * dt

    def on_update(self, now):
        if self.game_over or self.game_win:
            self.reset(now)

        if self.last_update_time is None:
            dt = 1/60
        else:
            dt = now - self.last_update_time
        self.last_update_time = now

        if self.is_falling:
            self.apply_gravity(dt)
            if self.current_height <= -300:
                self.game_over = True

        else:
            if now >= self.platforms[-1][0]:
                self.game_win = True

            self.idx = max(0, bisect_right(self.platform_starts, now) - 1)
            start, end, height = self.platforms[self.idx]

            if self.is_jumping:
                self.apply_gravity(dt)
                target_s, target_e, target_h = self.platforms[self.jump_target_idx]
                threshold = self.jump_target_time if self.jump_target_idx == self.idx else target_s

                if now >= threshold and self.current_height <= target_h:
                    if self.current_height >= target_h - 30:
                        self.current_height = target_h
                        self.is_jumping = False
                        self.velocity = 0
                        self.current_gravity = self.base_gravity
                        self.display.on_land()
                    else:
                        self.apply_gravity(dt)
                        self.is_falling = True
                        self.is_jumping = False

                elif now > target_e:
                    self.apply_gravity(dt)
                    self.is_falling = True
                    self.is_jumping = False

            else:
                if start <= now <= end:
                    self.current_height = height
                else:
                    self.apply_gravity(dt)
                    self.is_falling = True

        if self.display.mode == "rhythm":
            self.display.set_player_height(self.current_height)
            self.display.set_player_dist(0)
        else:       # melody mode
            pass
