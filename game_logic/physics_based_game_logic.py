# this game logic operates under more "realistic" gravity physics aka having a
# constant gravity constant for the entire world, as a result, it doesn't snap nicely
# to the next platform --> might be able to repurpose this later for other levels (?)

import math
from bisect import bisect_right

class PhysicsGameController:
    def __init__(self, song, platforms, display):
        self.song = song
        self.platforms = platforms  # list of tuples of the form (start, end, height)
        self.platform_starts = [p[0] for p in platforms]
        self.display = display

        self.is_jumping = False
        self.jump_strength = 500
        self.jump_time = 0

        # the start of the next platform - the end of the current platform
        self.jump_duration = self.platforms[1][0] - self.platforms[0][1]

        self.current_dist = 0
        self.current_height = self.platforms[0][2]
        self.velocity_x = self.velocity_y = 0
        self.gravity = -1500
        self.burst = 100

        self.idx = 0
        self.game_over = self.game_win = False
        self.last_update_time = None

    def get_start_time(self, mode):
        if mode == "rhythm" and self.platforms:
            return self.platforms[0][0] + 0.06

        return self.song.get_start_time(mode)

    def reset(self, now):
        self.is_jumping = False
        self.jump_time = 0

        self.current_height = self.platforms[0][2]
        self.current_dist = now
        self.display.set_player_height(self.current_height)
        self.display.set_player_dist(self.current_dist)
        self.display.on_land()
        self.velocity_x = self.velocity_y = 0

        self.idx = 0
        self.game_over = self.game_win = False
        self.last_update_time = None

    def on_key_down(self, keycode, now):
        kc = keycode[1]
        if kc == "spacebar" and not self.is_jumping:
            self.is_jumping = True
            self.jump_time = now

            current = self.platforms[self.idx]
            next = self.platforms[self.idx+1]

            gap_duration = next[0] - current[1]

            self.velocity_y = self.jump_strength
            self.jump_duration = gap_duration
            self.display.on_jump(self.jump_time, self.jump_duration)

    def apply_gravity(self, dt):
        self.current_height += self.velocity_y * dt
        self.velocity_y += self.gravity * dt

    # unused right now, might be fun for a "power up" later
    def apply_speedburst(self, dt, now):
        self.current_dist += self.velocity_x * dt
        self.velocity_x += 100 * self.burst * dt
        self.burst = self.platforms[self.idx+1][0] - now

    def on_update(self, now):
        if self.game_over or self.game_win:
            self.reset(now)
        else:
            if now >= self.platforms[-1][1]:
                self.game_win = True

            if self.last_update_time is None:
                dt = 1/60
            else:
                dt = now - self.last_update_time
            self.last_update_time = now

            self.idx = bisect_right(self.platform_starts, now) - 1
            start, end, target_height = self.platforms[self.idx]

            if self.is_jumping:
                self.apply_gravity(dt)

                self.current_dist = min(now, end)

                if self.velocity_y < 0 and self.current_height <= target_height and start <= now <= end:
                    self.current_height = target_height
                    self.current_dist = (start+end) / 2     # this isn't ideal, will adjust later
                    self.is_jumping = False
                    self.velocity_x = self.velocity_y = 0
                    self.display.on_land()

                # lowkey fell off (boooooooo). also the lower bound is -300 apparently
                elif self.current_height <= -300:
                    self.game_over = True

            else:
                if start <= now <= end:
                    self.current_height = target_height

                else:
                    self.apply_gravity(dt)
                    if self.current_height <= -300:
                        self.game_over = True

            if self.display.mode == "rhythm":
                self.display.set_player_height(self.current_height)
                self.display.set_player_dist(self.current_dist)
            else:       # melody mode, will implement later
                pass
