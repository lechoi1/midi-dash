from imslib import run, Clock, CLabelRect, KFAnim, Synth, Screen, ScreenManager
from imslib import AudioScheduler, SimpleTempoMap, PauseControl
from imslib import topleft_label, resize_topleft_label
from imslib import Audio
from imslib_ref import Mixer
from kivy import metrics
from kivy.config import Config
from kivy.core.window import Window
from kivy.graphics.instructions import InstructionGroup
from kivy.graphics import Color, Line, Rectangle, Triangle, PushMatrix, PopMatrix, Rotate
from kivy.utils import get_color_from_hex
from kivy.uix.button import Button
from kivy.uix.label import Label

from game_logic.game_logic import GameController

if __package__: # u can run it as graphics.main like graphics is a package basically
    # could be helpful if you wanna just import graphics or smth
    # and like i have on_update, on_jump, etc. similar functions in GameDisplay
    # so you can just call those in the game logic to call the corresopnding graphcis
    from .song_data import SongData, SongAnnotatedData, DEFAULT_MIDI
    from .preview import make_preview_platforms, make_preview_obstacles, PreviewController
else:
    from song_data import SongData, DEFAULT_MIDI
    from preview import make_preview_platforms, make_preview_obstacles, PreviewController


TIME_SPAN = 4.0
PLAYER_X_PCT = 0.24
MELODY_BOTTOM_PCT = 0.18
MELODY_TOP_PCT = 0.76

# i highkey just color picked these eyeballing it
# we can change any/all of them LOL
BG_COLOR = get_color_from_hex("#181818")
MELODY_COLOR = get_color_from_hex("#3b96ff")[:3]
RHYTHM_COLOR = get_color_from_hex("#c4fc62")[:3]
PLAYER_OUTLINE_COLOR = get_color_from_hex("#faacc0")[:3]
PANEL_COLOR = get_color_from_hex("#292929")
TEXT_COLOR = get_color_from_hex("#f2f2f2")
MUTED_TEXT_COLOR = get_color_from_hex("#b8b8b8")
PLAYER_SIZE = 24

def time_to_xpos(note_time, now):
    return Window.width * PLAYER_X_PCT + (note_time - now) * Window.width * 0.7 / TIME_SPAN

def pitch_to_ypos(pitch, pitch_range):
    low, high = pitch_range
    fraction = (pitch - low) / max(1, high - low)
    return Window.height * (MELODY_BOTTOM_PCT + (MELODY_TOP_PCT - MELODY_BOTTOM_PCT) * fraction)

def display_scale():
    return min(Window.width / 1100.0, Window.height / 700.0)

def height_to_ypos(height):
    return Window.height * 0.2 + height * display_scale()

def max_player_height(margin=20):
    scale = display_scale()
    return (Window.height * 0.8 - margin) / scale - PLAYER_SIZE * 2

def pitch_name(pitch):
    names = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
    return f"{names[pitch % 12]}{pitch // 12 - 1}"

### MELODY SECTION (mostly,,, it has some shared with rhythm) (but mostly melody)

# blue horizontal midi note rail
# rail is (start_time, end_time, pitch) tuple and with time unit is seconds
class RailDisplay(InstructionGroup):
    def __init__(self, rail, pitch_range):
        super().__init__()
        self.rail = rail
        self.pitch_range = pitch_range

        self.color = Color(*MELODY_COLOR, 0.4)
        self.shape = Rectangle()
        self.edge_color = Color(*MELODY_COLOR, 0.8)
        self.edge = Line(width=1)

        self.add(self.color)
        self.add(self.shape)
        self.add(self.edge_color)
        self.add(self.edge)

    def on_update(self, now):
        start, end, pitch = self.rail

        x1 = time_to_xpos(start, now)
        x2 = time_to_xpos(end, now)
        # length is note start and end time
        # heigh is pitch
        y = pitch_to_ypos(pitch, self.pitch_range)

        scale = display_scale()
        width, height = x2 - x1, 8 * scale

        # pretty sure this all resizes properly
        self.shape.pos = (x1, y - height / 2)
        self.shape.size = (width, height)
        self.edge.rectangle = (x1, y - height / 2, width, height)

        self.edge.width = max(0.75, 0.75 * scale)

        # full opacity only if the note is happening in the song
        if start <= now < end:
            self.color.a = 1.0
            self.edge_color.a = 1.0
        else:
            # future rails are translucent and past rails are even dimmer
            self.color.a = 0.4 if now < start else 0.15
            self.edge_color.a = 0.8 if now < start else 0.3

        # return true if its being drawn
        return x2 >= 0 and x1 <= Window.width


# character display for either mode
class CharacterDisplay(InstructionGroup):

    def __init__(self):
        super().__init__()
        self.angle = 0
        # i added like goemetry dash spin so this has that although it doesnt really spin
        # in the melody mode idk i can move it if u want
        self.spin_anim = None
        self.spin_time = 0
        self.rotation = Rotate(angle=0, origin=(0, 0))
        self.color = Color(1, 1, 1)
        self.square = Rectangle()
        self.outline_color = Color(*PLAYER_OUTLINE_COLOR)
        self.outline = Line(width=1.5)

        self.add(PushMatrix())
        self.add(self.rotation)
        self.add(self.color)
        self.add(self.square)
        self.add(self.outline_color)
        self.add(self.outline)
        self.add(PopMatrix())

    def set_position(self, x, y, active=True):
        side = PLAYER_SIZE * display_scale()
        left, bottom = x - side / 2, y - side / 2
        self.square.pos = (left, bottom)
        self.square.size = (side, side)
        self.outline.rectangle = (left, bottom, side, side)

        self.rotation.origin = (x, y)
        self.rotation.angle = self.angle

        # if player is not active like if there's gap between midi notes etc.
        self.color.a = 1.0 if active else 0.35
        self.outline_color.a = 1.0 if active else 0.35

    def on_jump(self, now, duration=0.5):
        # okay jump movement is also common to both but idek if u are jumping
        # in the melody one so can also move this
        self.angle = 0
        self.spin_anim = KFAnim((0, 0), (duration, -360))
        self.spin_time = now

    def on_land(self):
        # on ground it should not be spinning or rotated at all
        self.spin_anim = None
        self.angle = 0
        self.draw()

    def on_update(self, now):
        if self.spin_anim:
            # it spins based on song time but like it looks super jank
            # because its not using physics or anythign it just uses the entire gap
            # lauren u can change this or do whatever with it
            # (you can look at the spin animations)
            elapsed = max(0, now - self.spin_time)
            self.angle = self.spin_anim.eval(elapsed)
            if self.spin_anim.is_done(elapsed):
                # smae as on land
                self.spin_anim = None
                self.angle = 0

        self.draw()


# melody character extends previous one but it does the rail following thing
class RailPlayerDisplay(CharacterDisplay):
    def __init__(self, pitch_range):
        super().__init__()
        self.pitch_range = pitch_range
        self.pitch = pitch_range[0]
        self.on_rail = False

        # i added a teleport streak thing like the geometry dash spider
        self.trail_pitches = None
        self.trail_time = 0
        self.trail_color = Color(*PLAYER_OUTLINE_COLOR, 0)

        self.trail = Line(width=2, cap="none")
        trail_group = InstructionGroup()
        trail_group.add(self.trail_color)
        trail_group.add(self.trail)
        self.insert(0, trail_group)

    def set_pitch(self, pitch, on_rail=True):
        # direct set pitch (y pos)
        self.pitch = pitch
        self.on_rail = on_rail
        self.trail_pitches = None
        self.trail_color.a = 0
        self.draw()

    def on_note_change(self, pitch, now):
        # every time it changes note
        previous_pitch = self.pitch
        self.set_pitch(pitch, self.on_rail)
        if previous_pitch != pitch:
            self.trail_pitches = (previous_pitch, pitch)
            self.trail_time = now

    def on_update(self, now):
        super().on_update(now)
        elapsed = now - self.trail_time

        # trail teleport effect thingie heh
        if self.trail_pitches is not None and 0 <= elapsed < 0.08:
            start, end = self.trail_pitches
            x = Window.width * PLAYER_X_PCT
            self.trail.points = (x, pitch_to_ypos(start, self.pitch_range),
                                 x, pitch_to_ypos(end, self.pitch_range))
            # start and end pitch
            self.trail.width = 2 * display_scale()
            # fade trail
            self.trail_color.a = 0.8 * (1 - elapsed / 0.08)
        else:
            # delete trail
            self.trail_color.a = 0
            self.trail_pitches = None

    def draw(self):
        x = Window.width * PLAYER_X_PCT
        y = pitch_to_ypos(self.pitch, self.pitch_range)
        self.set_position(x, y, self.on_rail)


# draw everything for melody
class MelodyDisplay(InstructionGroup):
    def __init__(self, rails):
        super().__init__()
        # rail[2] is pitch
        # fits lowest/highest pitches into the staff area w a default
        # we might have to modify this for some songs if they have a crazy range
        # and/or delete super high notes
        pitches = [rail[2] for rail in rails]
        self.pitch_range = (min(pitches), max(pitches)) if pitches else (48, 72)
        self.grid = InstructionGroup()
        self.terrain = InstructionGroup()

        self.rails = [RailDisplay(rail, self.pitch_range) for rail in rails]

        self.visible = set()
        self.player = RailPlayerDisplay(self.pitch_range)
        self.add(self.grid)
        self.add(self.terrain)
        self.add(self.player)

        self.on_resize(Window.size)

    def on_resize(self, win_size):
        self.grid.clear()
        low, high = self.pitch_range
        for pitch in range(low, high + 1):
            y = pitch_to_ypos(pitch, self.pitch_range)
            # grid lines for midi pitches
            self.grid.add(Color(1, 1, 1, 0.07))
            self.grid.add(Line(points=(55, y, win_size[0], y), width=1))
            if pitch % 2 == 0:
                # im just labeling every other line cus it was too cluttered
                self.grid.add(Color(*MUTED_TEXT_COLOR))
                self.grid.add(CLabelRect(cpos=(28, y), text=pitch_name(pitch), font_size=12))

    def on_update(self, now):
        # update rails and check visibility
        for rail in self.rails:
            visible = rail.on_update(now)
            if visible and rail not in self.visible:
                self.terrain.add(rail)
                self.visible.add(rail)
            elif not visible and rail in self.visible:
                self.terrain.remove(rail)
                self.visible.remove(rail)

        self.player.on_update(now)

### RHYTHM SECTION (diff from melody)

# Rhythm platform: (start_time, end_time, height), with time in song seconds
class PlatformDisplay(InstructionGroup):
    def __init__(self, platform):
        super().__init__()
        self.platform = platform
        self.color = Color(*RHYTHM_COLOR, 0.4)
        self.shape = Rectangle()

        self.add(self.color)
        self.add(self.shape)
        self.edge_color = Color(*RHYTHM_COLOR, 0.8)
        self.add(self.edge_color)
        self.edge = Line(width=1)
        self.add(self.edge)

    def on_update(self, now):
        start, end, height = self.platform
        scale = display_scale()

        x1 = time_to_xpos(start, now)
        x2 = time_to_xpos(end, now)
        y = height_to_ypos(height)
        width, thickness = x2 - x1, 16 * scale
        # height_to_ypos() is the TOP of the platform (need to know this for collisions)
        # the rest is drawn below
        self.shape.pos = (x1, y - thickness)
        self.shape.size = (width, thickness)
        self.edge.rectangle = (x1, y - thickness, width, thickness)
        self.edge.width = max(0.75, 0.75 * scale)

        if start <= now <= end:
            self.color.a = 0.8
            self.edge_color.a = 1.0
        else:
            # same transparency concept as melody
            self.color.a = 0.4 if now < start else 0.18
            self.edge_color.a = 0.8 if now < start else 0.3

        return x2 >= 0 and x1 <= Window.width


# rhythm version of character extends previous shared thing
# this one is highkey easier but i didn't add the trails to this cus
# i got lazy lol
class JumpPlayerDisplay(CharacterDisplay):
    def __init__(self):
        super().__init__()
        self.height = 90
        self.dist = 0

    def set_height(self, height):
        self.height = height
        self.draw()

    def set_dist(self, dist):
        self.dist = dist
        self.draw()

    def draw(self):
        # convert bottom of player height to square center pos
        x = Window.width * PLAYER_X_PCT + self.dist
        y = height_to_ypos(self.height) + PLAYER_SIZE * display_scale() / 2
        self.set_position(x, y)

# obstacle thing
class SpikeDisplay(InstructionGroup):
    def __init__(self, note, platform):
        super().__init__()
        self.note = note
        self.platform = platform
        self.shape = Triangle()
        self.add(Color(*PLAYER_OUTLINE_COLOR))
        self.add(self.shape)

    def on_update(self, now):
        start, end, pitch, velocity, channel = self.note
        x1, x2 = time_to_xpos(start, now), time_to_xpos(end, now)
        y = height_to_ypos(self.platform.platform[2])
        # triangle
        self.shape.points = (x1, y, x2, y, (x1 + x2) / 2, y + 28 * display_scale())


# rhythm level display
class RhythmDisplay(InstructionGroup):
    def __init__(self, platforms, obstacle_notes=()):
        super().__init__()
        self.terrain = InstructionGroup()
        # now storing platforms instead of melody rails
        self.platforms = [PlatformDisplay(platform) for platform in platforms]
        self.visible = set()
        self.add(self.terrain)

        # obstacle stuff (only for rhythm for now)
        self.obstacles = []
        for note in obstacle_notes:
            if note[4] == 1:
                center = (note[0] + note[1]) / 2
                for platform in self.platforms:
                    if platform.platform[0] <= center <= platform.platform[1]:
                        spike = SpikeDisplay(note, platform)
                        self.obstacles.append(spike)
                        self.add(spike)
                        break
        self.player = JumpPlayerDisplay()
        self.add(self.player)

    def on_resize(self, win_size):
        self.player.draw()

    def on_update(self, now):
        # same as melody rails
        for platform in self.platforms:
            visible = platform.on_update(now)
            if visible and platform not in self.visible:
                self.terrain.add(platform)
                self.visible.add(platform)
            elif not visible and platform in self.visible:
                self.terrain.remove(platform)
                self.visible.remove(platform)

        for spike in self.obstacles:
            spike.on_update(now)
        self.player.on_update(now)


# lauren this thing is probably most helpful to you
# i have like on jump/on land/on note change/on up on down
# can also set things like position etc, set player height is useful for jump
# as well as changing the duration of the spin in on_jump
class GameDisplay(InstructionGroup):
    def __init__(self, rails, platforms, obstacle_notes=()):
        super().__init__()
        self.add(Color(*BG_COLOR))
        self.background = Rectangle()
        self.add(self.background)
        self.mode = "melody"

        self.scene = InstructionGroup()
        self.add(self.scene)
        self.add(Color(1, 1, 1, 0.13))

        self.nowbar = Line(width=1)
        self.add(self.nowbar)
        self.set_level(rails, platforms, obstacle_notes)

    def set_level(self, rails, platforms, obstacle_notes=()):
        self.scene.clear()
        # having two diff biews makes it so u can live switch between melody or rhythm
        self.views = {"melody": MelodyDisplay(rails), "rhythm": RhythmDisplay(platforms, obstacle_notes)}
        self.scene.add(self.views[self.mode])
        self.on_resize(Window.size)

    def set_mode(self, mode):
        self.scene.clear()
        self.mode = mode
        self.scene.add(self.views[mode])

    def on_resize(self, win_size):
        self.background.size = win_size
        for view in self.views.values():
            view.on_resize(win_size)
        x = win_size[0] * PLAYER_X_PCT
        self.nowbar.points = (x, win_size[1] * MELODY_BOTTOM_PCT,
                              x, win_size[1] * (MELODY_TOP_PCT + 0.03))

    def on_jump(self, now, duration=0.5):
        self.views[self.mode].player.on_jump(now, duration)

    def on_land(self):
        self.views[self.mode].player.on_land()

    def on_note_change(self, pitch, now):
        self.views["melody"].player.on_note_change(pitch, now)

    def on_up(self, target_pitch, now):
        self.on_note_change(target_pitch, now)

    def on_down(self, target_pitch, now):
        self.on_note_change(target_pitch, now)

    def set_player_pitch(self, pitch, on_rail=True):
        self.views["melody"].player.set_pitch(pitch, on_rail)

    def set_on_rail(self, on_rail):
        self.views["melody"].player.on_rail = on_rail

    def set_player_height(self, height):
        self.views["rhythm"].player.set_height(height)

    def set_player_dist(self, dist):
        self.views["rhythm"].player.set_dist(dist)

    def on_update(self, now):
        self.views[self.mode].on_update(now)


class PreviewSynth(Synth):
    # sorry its jank i just needed this for it to be compatible
    def is_done(self):
        return False


# idk ik this is audio but seemed not related to game logic so i just did it
class AudioController:

    def __init__(self, song):
        self.song = song

        self.synth = PreviewSynth()
        self.mixer = Mixer()
        self.mixer.add(self.synth)

        self.tempo_map = SimpleTempoMap(120)
        self.scheduler = AudioScheduler(self.tempo_map)
        self.scheduler.set_generator(self.mixer)
        # Audio chain
        # PauseControl -> AudioScheduler -> Mixer -> Synth

        self.pauser = PauseControl(self.scheduler)
        self.audio = Audio(2)
        self.audio.set_generator(self.pauser)
        self.output_latency = self.audio.stream.get_output_latency()
        self.set_time(0)

    def send_message(self, msg):
        if msg.type == "note_on" and msg.velocity > 0:
            self.synth.noteon(msg.channel, msg.note, msg.velocity)
        elif msg.type in ("note_on", "note_off"):
            self.synth.noteoff(msg.channel, msg.note)
        elif msg.type == "program_change":
            self.synth.program(msg.channel, 128 if msg.channel == 9 else 0, msg.program)
        elif msg.type == "control_change":
            self.synth.cc(msg.channel, msg.control, msg.value)
        elif msg.type == "pitchwheel":
            self.synth.pitch_bend(msg.channel, msg.pitch)

    def schedule_next(self):
        # event_idx goes to next unplayed (song_time, message) tuple
        if self.event_idx < len(self.song.midi_events):
            time, msg = self.song.midi_events[self.event_idx]
            tick = self.tempo_map.time_to_tick(time - self.offset)
            self.scheduler.post_at_tick(self.play_event, tick)

    def play_event(self, tick):
        time, msg = self.song.midi_events[self.event_idx]
        self.send_message(msg)
        self.event_idx += 1
        self.schedule_next()

    def set_time(self, now):
        # reset
        self.stop()
        for channel in range(16):
            self.synth.cc(channel, 120, 0)
            self.synth.cc(channel, 121, 0)
            self.synth.program(channel, 128 if channel == 9 else 0, 0)
            self.synth.pitch_bend(channel, 0)

        self.offset = now
        self.event_idx = 0

        self.scheduler = AudioScheduler(self.tempo_map)
        self.scheduler.set_generator(self.mixer)
        self.pauser.source = self.scheduler

        active = {}
        # handle what if starting in the middle
        while self.event_idx < len(self.song.midi_events):
            time, msg = self.song.midi_events[self.event_idx]
            if time >= now:
                break
            if msg.type == "note_on" and msg.velocity > 0:
                active[(msg.channel, msg.note)] = msg.velocity
            elif msg.type in ("note_on", "note_off"):
                active.pop((msg.channel, msg.note), None)
            else:
                self.send_message(msg)
            self.event_idx += 1

        for (channel, pitch), velocity in active.items():
            self.synth.noteon(channel, pitch, velocity)
        self.schedule_next()

    def get_time(self):
        # added this latency thing idk if it helps
        return self.offset + max(0, self.scheduler.get_time() - self.output_latency)

    def on_update(self, paused):
        if paused:
            self.pauser.pause()
        else:
            self.pauser.unpause()
        self.audio.on_update()

    def stop(self):
        self.pauser.pause()

class Globals:

    def __init__(self, filepath, mode, audio, start):
        self.song = SongData(filepath)

        self.annotated_song = SongAnnotatedData(filepath)

        self.preview_mode = mode
        self.audio_enabled = audio
        self.start = start

        # holy hardcode
        if self.song.filepath.resolve() == DEFAULT_MIDI.resolve():
            self.level_title = "Wouldn't It Be Nice"
            self.artist = "The Beach Boys"
        else:
            # idk for other level
            self.level_title = self.song.filepath.stem.replace("_", " ")
            self.artist = "MIDI level"


# class7 ui stuff
class HomeScreen(Screen):
    def __init__(self, **kwargs):

        super().__init__(always_update=False, **kwargs)

        self.canvas.add(Color(*BG_COLOR))
        self.background = Rectangle()
        self.canvas.add(self.background)

        self.title = Label(text="MIDI DASH", font_name="Inconsolata", color=TEXT_COLOR)
        self.add_widget(self.title)

        minutes, seconds = divmod(round(Screen.globals.song.duration), 60)
        # we have one level rn idk will make it more modular later
        self.level_button = Button(
            text=f"{Screen.globals.level_title}\n{Screen.globals.artist}\n{minutes}:{seconds:02d} | click to play level",
            font_name="Inconsolata", background_normal="", background_down="",
            background_color=PANEL_COLOR, color=TEXT_COLOR,
            halign="center", valign="middle", size_hint=(None, None),
        )

        self.level_button.bind(on_release=lambda button: self.switch_to("game"))
        self.add_widget(self.level_button)

        self.melody_button = Button(
            text="1: Melody", font_name="Inconsolata",
            background_normal="", background_down="", size_hint=(None, None),
        )
        self.rhythm_button = Button(
            text="2: Rhythm", font_name="Inconsolata",
            background_normal="", background_down="", size_hint=(None, None),
        )
        self.melody_button.bind(on_release=lambda button: self.set_mode("melody"))
        self.rhythm_button.bind(on_release=lambda button: self.set_mode("rhythm"))
        self.add_widget(self.melody_button)
        self.add_widget(self.rhythm_button)

        self.set_mode(Screen.globals.preview_mode)
        self.on_resize(Window.size)

    def set_mode(self, mode):
        Screen.globals.preview_mode = mode
        for name, button, color in (
            ("melody", self.melody_button, MELODY_COLOR),
            ("rhythm", self.rhythm_button, RHYTHM_COLOR),
        ):
            selected = mode == name
            button.background_color = (*color, 1) if selected else PANEL_COLOR
            button.color = BG_COLOR if selected else TEXT_COLOR

    def on_enter(self):
        self.set_mode(Screen.globals.preview_mode)

    def on_key_down(self, keycode, modifiers):
        kc = keycode[1]
        if kc in ("enter", "numpadenter"):
            self.switch_to("game")
        elif kc in ("1", "2"):
            self.set_mode("melody" if kc == "1" else "rhythm")

    def on_resize(self, win_size):
        w, h = win_size
        self.background.size = win_size

        width = min(w * 0.8, metrics.dp(700))
        left = (w - width) / 2
        vertical_offset = h * 0.06

        # trial and error ui skull
        # i feel like the spacing is okay
        # but this is like so subject to change or suggestions or whatever
        # i just realized this is probably fully my responsibility cus its all graphics lOL
        self.title.size = (width, h * 0.1)
        self.title.center = (w / 2, h * 0.84 - vertical_offset)
        self.title.font_size = min(metrics.sp(46), w * 46 / 600)
        self.title.text_size = self.title.size
        self.title.halign = "center"
        self.title.valign = "middle"

        self.level_button.pos = (left, h * 0.47 - vertical_offset)
        self.level_button.size = (width, h * 0.22)
        self.level_button.text_size = self.level_button.size
        self.level_button.font_size = min(metrics.sp(22), width / 24)
        gap = metrics.dp(12)

        for idx, button in enumerate((self.melody_button, self.rhythm_button)):
            button.size = ((width - gap) / 2, min(metrics.dp(48), h * 0.08))
            button.pos = (left + idx * (button.width + gap), h * 0.3 - vertical_offset)
            button.font_size = min(metrics.sp(17), button.width / 12)


# running preview thing
class GameScreen(Screen):
    def __init__(self, **kwargs):

        super().__init__(always_update=True, **kwargs)
        self.song = Screen.globals.song
        self.annotated_song = Screen.globals.annotated_song
        self.clock = Clock()
        self.clock.stop()

        # converts stuff to these
        self.rails = [note[:3] for note in self.song.bass]
        self.platforms = make_preview_platforms(self.annotated_song.drums, Window.height)
        self.obstacle_notes = make_preview_obstacles(self.annotated_song.drums)
        self.display = GameDisplay(self.rails, self.platforms, self.obstacle_notes)

        # preview so itcan show the movement without actually requiring input
        self.preview = PreviewController(self.song, self.platforms, self.display)
        self.game_logic = GameController(self.song, self.platforms, self.display, max_player_height)

        # now u can choose which controller u cant to use
        self.controllers = {"melody": self.preview, "rhythm": self.game_logic}
        self.controller = self.controllers[self.display.mode] # u can make either mode use either controller for testing

        self.canvas.add(self.display)
        self.info = topleft_label(font_size="16sp", color=TEXT_COLOR)
        self.add_widget(self.info)
        self.audio_ctrl = None
        self.home_button = Button(
            text="Home", font_name="Inconsolata", font_size=metrics.sp(16),
            background_normal="", background_down="", background_color=PANEL_COLOR,
            size_hint=(None, None),
        )

        # home and mode switch buttons
        self.home_button.bind(on_release=lambda button: self.switch_to("home"))

        self.add_widget(self.home_button)
        self.mode_button = Button(
            text="Switch to rhythm [Tab]", font_name="Inconsolata", font_size=metrics.sp(16),
            background_normal="", background_down="", background_color=PANEL_COLOR,
            size_hint=(None, None),
        )
        self.mode_button.bind(on_release=lambda button: self.toggle_mode())
        self.add_widget(self.mode_button)

        self.on_resize(Window.size)

    def on_enter(self):
        # press enter on home screen to play the selected level
        if Screen.globals.audio_enabled and self.audio_ctrl is None:
            self.audio_ctrl = AudioController(self.song)
        self.set_mode(Screen.globals.preview_mode)
        self.seek(self.controller.get_start_time(self.display.mode))
        if Screen.globals.start is not None:
            self.seek(Screen.globals.start)
            Screen.globals.start = None
        self.clock.start()
        self.on_update()

    def on_exit(self):
        self.clock.stop()
        if self.audio_ctrl:
            self.audio_ctrl.stop()

    def set_mode(self, mode):
        now = self.get_time()
        Screen.globals.preview_mode = mode
        self.display.set_mode(mode)

        self.controller = self.controllers[mode]
        self.controller.reset()
        self.display.on_update(now)

        # kinda confusing but it says rhythm if ur currently on melody so u can switch to it
        target = "rhythm" if mode == "melody" else "melody"
        self.mode_button.text = f"Switch to {target} [Tab]"

    def toggle_mode(self):
        self.set_mode("rhythm" if self.display.mode == "melody" else "melody")

    def get_time(self):
        now = self.audio_ctrl.get_time() if self.audio_ctrl else self.clock.get_time()
        return min(now, self.song.duration)

    def seek(self, now):
        now = max(0, min(now, self.song.duration))
        self.clock.set_time(now)
        self.controller.reset()
        if self.audio_ctrl:
            self.audio_ctrl.set_time(now)

    def on_key_down(self, keycode, modifiers):
        # keyboard (non ui) inputs
        # we can remove these cus ig its more jank than ui
        # i j started with these before ui and didn't wanna remove just in case
        kc = keycode[1]

        if kc == "escape":
            self.switch_to("home")
        elif kc in ("1", "2"):
            self.set_mode("melody" if kc == "1" else "rhythm")
        elif kc == "tab":
            self.toggle_mode()
        elif kc == "p":
            self.clock.toggle()
        elif kc == "r":
            self.seek(self.controller.get_start_time(self.display.mode))
            self.clock.start()
        elif not self.clock.is_paused() and hasattr(self.controller, "on_key_down"):
            self.controller.on_key_down(keycode, self.get_time())

    def on_resize(self, win_size):
        resize_topleft_label(self.info)
        self.display.on_resize(win_size)
        self.home_button.size = (metrics.dp(90), metrics.dp(36))
        self.home_button.pos = (win_size[0] - metrics.dp(110), win_size[1] - metrics.dp(50))
        self.mode_button.size = (metrics.dp(230), metrics.dp(36))
        self.mode_button.pos = (win_size[0] - metrics.dp(250), metrics.dp(24))

    def on_update(self):
        if self.manager is None or self.manager.cur_screen is not self:
            if self.audio_ctrl:
                # output silence
                self.audio_ctrl.on_update(True)
            return
        if self.audio_ctrl:
            self.audio_ctrl.on_update(self.clock.is_paused())
            now = self.get_time()
            self.clock.set_time(now)
        else:
            now = self.get_time()
        if now >= self.song.duration:
            self.clock.stop()
            self.clock.set_time(self.song.duration)
            if self.audio_ctrl:
                self.audio_ctrl.stop()
        # okay so this is just doing the preview/demo calls
        # probably relevant to lauren because u woudl replace the preview logic with game logic
        # yes ma'am
        if not self.clock.is_paused():
            self.controller.on_update(now)

        if getattr(self.controller, "game_over", False):
            self.clock.stop()
            if self.audio_ctrl:
                self.audio_ctrl.stop()
            self.manager.switch_to("game_over")
            return

        elif self.game_logic.game_win:
            self.clock.stop()
            if self.audio_ctrl:
                self.audio_ctrl.stop()
            self.manager.switch_to("win")
            return

        self.display.on_update(now)

        mode = self.display.mode
        title = "MELODY" if mode == "melody" else "RHYTHM"
        source = self.song.bass_name if mode == "melody" else self.song.drum_name
        status = "PAUSED" if self.clock.is_paused() else ("PREVIEW" if self.controller is self.preview else "PLAYING")
        self.info.text = (
            f"MIDI DASH | {title}\n"
            f"{Screen.globals.level_title} - {Screen.globals.artist} | {source}\n"
            f"[Tab] Switch mode   [1] Melody   [2] Rhythm   [P] Pause   [R] Restart\n"
            f"{status} {now:.1f} / {self.song.duration:.1f}s | "
            f"{'Full song' if self.audio_ctrl else 'Silent'}"
        )

    def on_close(self):
        if self.audio_ctrl:
            self.audio_ctrl.stop()

# lose screen
class EndScreen(Screen):
    def __init__(self, text, **kwargs):
        super().__init__(**kwargs)
        self.canvas.add(Color(*BG_COLOR))
        self.background = Rectangle()
        self.canvas.add(self.background)
        self.message = Label(
            text=text, font_name="Inconsolata", font_size=metrics.sp(46),
            color=TEXT_COLOR, halign="center", valign="middle",
        )
        self.add_widget(self.message)
        self.on_resize(Window.size)

    def on_resize(self, win_size):
        self.background.size = win_size
        self.message.pos = (0, 0)
        self.message.size = win_size
        self.message.text_size = win_size

    def on_key_down(self, keycode, modifiers):
        if keycode[1] == "escape":
            self.switch_to("home")

class MainWidget(ScreenManager):
    def __init__(self, filepath=DEFAULT_MIDI, mode="melody", audio=True, start=None):
        # esc button is used to go to home and not fully exit
        Config.set("kivy", "exit_on_escape", "0")

        super().__init__(globals=Globals(filepath, mode, audio, start))
        self.home = HomeScreen(name="home")
        self.game = GameScreen(name="game")

        self.add_screen(self.home)
        self.add_screen(self.game)
        self.add_screen(EndScreen("You Win!", name="win"))
        self.add_screen(EndScreen("Game Over :(", name="game_over"))

    def on_key_down(self, keycode, modifiers):
        # six seven
        # (testing win/lose screen LOL cus i dont have game logic on when it happens)
        if keycode[1] == "6":
            self.switch_to("win")
        elif keycode[1] == "7":
            self.switch_to("game_over")
        else:
            super().on_key_down(keycode, modifiers)

    def on_close(self):
        self.game.on_close()


if __name__ == "__main__":
    Window.size = (1100, 700)
    run(MainWidget())
