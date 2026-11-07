import math
from bisect import bisect_right

class GameController:
    def __init__(self, song, platforms, display):
        self.song = song
        self.platforms = platforms  # list of tuples of the form (start, end, height)
        self.platform_starts = [p[0] for p in platforms]
        self.display = display

        self.is_jumping = False
        self.jump_strength = 500
        self.jump_time = 0
        self.jump_duration = 0.5

        self.current_height = self.platforms[0][2]
        self.velocity = 0
        self.gravity = -1500

        self.idx = 0
        self.game_over = False
        self.last_update_time = None

    def get_start_time(self, mode):
        if mode == "rhythm" and self.platforms:
            return self.platforms[0][0] + 0.06

        return self.song.get_start_time(mode)

    def reset(self, now):
        self.is_jumping = False
        self.jump_time = 0

        self.current_height = self.platforms[0][2]
        self.display.set_player_height(self.current_height)
        self.display.on_land()
        self.velocity = 0

        self.idx = 0
        self.game_over = False
        self.last_update_time = None

    def on_key_down(self, keycode, now):
        kc = keycode[1]
        if kc == "spacebar":
            self.is_jumping = True
            self.velocity = self.jump_strength
            self.jump_time = now
            self.display.on_jump(self.jump_time, self.jump_duration)

    def apply_gravity(self, dt):
        self.current_height += self.velocity * dt
        self.velocity += self.gravity * dt

    def on_update(self, now):
        if self.game_over:
            self.reset(now)
        else:
            if self.last_update_time is None:
                dt = 1/60
            else:
                dt = now - self.last_update_time
            self.last_update_time = now

            self.idx = bisect_right(self.platform_starts, now) - 1
            start, end, target_height = self.platforms[self.idx]

            if self.is_jumping:
                self.apply_gravity(dt)

                if self.velocity < 0 and self.current_height <= target_height and start <= now <= end:
                    self.current_height = target_height
                    self.is_jumping = False
                    self.velocity = 0
                    self.display.on_land()

                # lowkey fell off (boooooooo)
                elif self.current_height <= 0:
                    self.game_over = True

            else:
                if start <= now <= end:
                    self.current_height = target_height

                else:
                    self.apply_gravity(dt)
                    if self.current_height <= 0:
                        self.game_over = True

            if self.display.mode == "rhythm":
                self.display.set_player_height(self.current_height)
            else:       # melody mode, will implement later
                pass
