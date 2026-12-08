from imslib import run, Clock, CLabelRect, KFAnim, Synth, Screen, ScreenManager
from imslib import AudioScheduler, SimpleTempoMap, PauseControl
from imslib import Audio
from imslib_ref import Mixer
from kivy import metrics
from kivy.config import Config
from kivy.core.window import Window
from kivy.core.text import LabelBase
from kivy.core.image import Image as CoreImage
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.scrollview import ScrollView
from kivy.uix.gridlayout import GridLayout
from kivy.graphics.instructions import InstructionGroup
from kivy.graphics import Color, Line, Rectangle, Triangle, PushMatrix, PopMatrix, Rotate, Fbo, Scale
from kivy.utils import get_color_from_hex
from kivy.uix.button import Button
from kivy.uix.label import Label
from bisect import bisect_left
from pathlib import Path
from random import choice
import os

from game_logic.game_logic import GameController

if __package__: # u can run it as graphics.main like graphics is a package basically
    # could be helpful if you wanna just import graphics or smth
    # and like i have on_update, on_jump, etc. similar functions in GameDisplay
    # so you can just call those in the game logic to call the corresopnding graphcis
    from .song_data import SongData, SongAnnotatedData, DEFAULT_MIDI
    from .preview import make_preview_platforms, make_preview_obstacles, make_preview_switch, make_preview_rails, PreviewController, SoloPreview, ModeTransitionPreview, PREVIEW_BPM, RHYTHM_PREVIEW_TIME
else:
    from song_data import SongData, DEFAULT_MIDI
    from preview import make_preview_platforms, make_preview_obstacles, make_preview_switch, make_preview_rails, PreviewController, SoloPreview, ModeTransitionPreview, PREVIEW_BPM, RHYTHM_PREVIEW_TIME


TIME_SPAN = 4.0
PLAYER_X_PCT = 0.24
MELODY_BOTTOM_PCT = 0.18
MELODY_TOP_PCT = 0.76

# i highkey just color picked these eyeballing it
# we can change any/all of them LOL
BG_COLOR = get_color_from_hex("#181818")
MELODY_COLOR = get_color_from_hex("#3b96ff")[:3]
RHYTHM_COLOR = get_color_from_hex("#c4fc62")[:3]
MELODY_FILL_COLOR = get_color_from_hex("#78b6ff")[:3]
RHYTHM_FILL_COLOR = get_color_from_hex("#d8fd9a")[:3]
PLAYER_OUTLINE_COLOR = get_color_from_hex("#faacc0")[:3]
SOLO_BAR_COLOR = get_color_from_hex("#ffcc00")[:3]
PANEL_COLOR = get_color_from_hex("#292929")
TEXT_COLOR = get_color_from_hex("#f2f2f2")
MUTED_TEXT_COLOR = get_color_from_hex("#b8b8b8")
PLAYER_SIZE = 24
MENU_SCALE = 1.1
SHADER_MAX_SIZE = 960

SECTION_BACKGROUNDS = {
    "melody": get_color_from_hex("#182b42"),
    "rhythm": get_color_from_hex("#293b1d"),
    "solo": get_color_from_hex("#42351b"),
}

# i hardcoded this
LEVELS = (
    {"title": "Wouldn't It Be Nice", "artist": "The Beach Boys", "midi": DEFAULT_MIDI.parent / "wouldnt_it_be_nice2-F183-beach_boys.mid", "ready": True, "solo": (40.0, 50.0), "rhythm": "bass", "melody": "melody", "shader": "water_caustic.glsl"},
    {"title": "Megalovania", "artist": "Toby Fox", "midi": DEFAULT_MIDI.parent / "megalovania_by_fakt13.mid", "ready": True, "solo": (20.0, 32.1), "shader": "glitch.glsl", "image": "checkerboard.jpg", "rhythm": "bass", "melody": "bass"},
    {"title": "Champagne Supernova", "artist": "Oasis", "midi": DEFAULT_MIDI.parent / "oasis-chamagne_supernova.mid", "ready": True, "solo": (100.0, 114.0), "shader": "star_nest.glsl", "rhythm": "jazz guitar", "melody": "melody"},
)
FILES = {"wouldnt_it_be_nice2-F183-beach_boys.mid", "megalovania_by_fakt13.mid", "oasis-chamagne_supernova.mid"}
DIFFICULTIES = ("Easy", "Medium", "Hard")

FONT_FOLDER = Path(__file__).resolve().parent.parent / "fonts"
HEADING_FONT = str(FONT_FOLDER / "BitcountHeading.ttf")
BODY_FONT = "BitcountBody"
LabelBase.register(
    name=BODY_FONT,
    fn_regular=str(FONT_FOLDER / "BitcountBody.ttf"),
    fn_bold=str(FONT_FOLDER / "BitcountBodyBold.ttf"),
)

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

# shaders !!!!!!!
class ShaderBackground(Fbo):
    def __init__(self, filename, image_file=None):
        super().__init__(size=(1, 1))
        self.low_detail = filename == "star_nest.glsl"
        self.last_frame = None
        source = Path(__file__).with_name(filename).read_text()
        # hardcoded but also this is never not gonna be hardcoded cus we have three songs,
        if filename == "glitch.glsl":
            source = source.replace("$NOISE$", Path(__file__).with_name("noise.glsl").read_text())
        self.shader.fs = source

        self.shape = Rectangle()
        self.add(self.shape)
        self.image = CoreImage(str(Path(__file__).resolve().parent.parent / "images" / image_file)) if image_file else None
        if self.image is not None:
            self.shape.texture = self.image.texture
            self.image.texture.wrap = "repeat"
            self["iChannel0"] = 0
            self["beat_seconds"] = 0.5
            self["beat_offset"] = 0.0

        self.output = Rectangle(texture=self.texture)
        self.on_resize(Window.size)
        self.on_update(0)

    def on_resize(self, win_size):
        w, h = win_size
        max_size = 480 if self.low_detail else SHADER_MAX_SIZE
        scale = min(1.0, max_size / max(1, w, h))
        self.size = (max(1, int(w * scale)), max(1, int(h * scale)))
        self.shape.size = self.size
        self.output.size = win_size
        self.output.texture = self.texture
        self.texture.mag_filter = "linear"
        if self.image is not None:
            ratio = w / max(1, h)
            self.shape.tex_coords = (0, 0, ratio, 0, ratio, 1, 0, 1)
        self["iResolution"] = [*map(float, self.size), 1.0]

    def on_update(self, now):
        if self.low_detail:
            frame = int(now * 30)
            if frame == self.last_frame:
                return
            self.last_frame = frame
        self["iTime"] = float(now)

### MELODY SECTION (mostly,,, it has some shared with rhythm) (but mostly melody)

# blue horizontal midi note rail
# rail is (start_time, end_time, pitch) tuple and with time unit is seconds
class RailDisplay(InstructionGroup):
    def __init__(self, rail, pitch_range):
        super().__init__()
        self.rail = rail
        self.pitch_range = pitch_range
        # song time interval for drawing (inf is just everything)
        self.time_range = (float("-inf"), float("inf"))

        self.color = Color(*MELODY_FILL_COLOR, 1)
        self.shape = Rectangle()
        self.edge_color = Color(*MELODY_COLOR, 1)
        self.edge = Line(width=1)

        self.add(self.color)
        self.add(self.shape)
        self.add(self.edge_color)
        self.add(self.edge)

    def on_update(self, now):
        start, end, pitch = self.rail
        start, end = max(start, self.time_range[0]), min(end, self.time_range[1])
        if end <= start:
            self.color.a = self.edge_color.a = 0
            return False

        x1 = time_to_xpos(start, now)
        x2 = time_to_xpos(end, now)
        # length is note start and end time
        # heigh is pitch
        y = pitch_to_ypos(pitch, self.pitch_range)

        scale = display_scale()
        width, height = x2 - x1, 13 * scale

        # pretty sure this all resizes properly
        self.shape.pos = (x1, y - height / 2)
        self.shape.size = (width, height)
        self.edge.rectangle = (x1, y - height / 2, width, height)

        self.edge.width = max(0.75, 0.75 * scale)

        self.color.a = self.edge_color.a = 1

        # return true if its being drawn
        return x2 >= 0 and x1 <= Window.width


# character display for either mode
class CharacterDisplay(InstructionGroup):

    def __init__(self):
        super().__init__()
        self.angle = 0
        self.pulse = 0  # for the count in after solo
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
        side = PLAYER_SIZE * display_scale() * (1 + 0.3 * self.pulse) # pulse for count in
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

        self.jump = None
        self.jump_pitch = None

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
        self.jump = self.jump_pitch = None
        self.draw()

    def on_note_change(self, pitch, now):
        # every time it changes note
        previous_pitch = self.pitch
        self.set_pitch(pitch, self.on_rail)
        if previous_pitch != pitch:
            self.trail_pitches = (previous_pitch, pitch)
            self.trail_time = now

    def on_melody_jump(self, pitch, now, duration):
        start_pitch = self.pitch
        self.set_pitch(pitch, self.on_rail)
        self.jump = (start_pitch, pitch, now, duration)
        self.on_jump(now, duration)

    def on_update(self, now):
        if self.jump is not None:
            start_pitch, end_pitch, start_time, duration = self.jump
            frac = (now - start_time) / duration
            if frac >= 1:
                self.jump = self.jump_pitch = None
                self.on_land()
            else:
                frac = max(0, frac)
                arc = 3 + abs(end_pitch - start_pitch) / 2
                self.jump_pitch = start_pitch + (end_pitch - start_pitch) * frac + 4*arc*frac*(1 - frac)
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
        pitch = self.pitch if self.jump_pitch is None else self.jump_pitch
        y = pitch_to_ypos(pitch, self.pitch_range)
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
        self.solo_active = False
        self.sections = [(float("-inf"), float("inf"))]
        self.grid = InstructionGroup()
        self.grid_lines = []
        self.grid_labels = []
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
        self.grid_lines.clear()
        self.grid_labels.clear()
        low, high = self.pitch_range
        for pitch in range(low, high + 1):
            y = pitch_to_ypos(pitch, self.pitch_range)
            # grid lines for midi pitches
            self.grid.add(Color(1, 1, 1, 0.07))
            for start, end in self.sections:
                line = Line(width=1)
                self.grid.add(line)
                self.grid_lines.append((start, end, y, line))
            if pitch % 2 == 0:
                # im just labeling every other line cus it was too cluttered
                color = Color(*MUTED_TEXT_COLOR)
                self.grid.add(color)
                self.grid.add(CLabelRect(cpos=(28, y), text=pitch_name(pitch), font_size=12, font_name=BODY_FONT))
                self.grid_labels.append(color)

    # new solo stuff
    def set_solo(self, active):
        self.solo_active = active

    def on_update(self, now):
        for start, end, y, line in self.grid_lines:
            left = max(55, min(Window.width, time_to_xpos(start, now)))
            right = max(55, min(Window.width, time_to_xpos(end, now)))
            line.points = (left, y, right, y) if right > left else ()
        labels_visible = any(time_to_xpos(start, now) <= 28 < time_to_xpos(end, now)
                             for start, end in self.sections)
        for color in self.grid_labels:
            color.a = 1 if labels_visible else 0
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
        # same as melody rail
        self.time_range = (float("-inf"), float("inf"))
        self.color = Color(*RHYTHM_FILL_COLOR, 1)
        self.shape = Rectangle()

        self.add(self.color)
        self.add(self.shape)
        self.edge_color = Color(*RHYTHM_COLOR, 1)
        self.add(self.edge_color)
        self.edge = Line(width=1)
        self.add(self.edge)

    # most changes should be similar to melody
    def on_update(self, now):
        start, end, height = self.platform
        start, end = max(start, self.time_range[0]), min(end, self.time_range[1])
        if end <= start:
            self.color.a = self.edge_color.a = 0
            return False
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

        self.color.a = self.edge_color.a = 1

        return x2 >= 0 and x1 <= Window.width


# rhythm version of character extends previous shared thing
class JumpPlayerDisplay(CharacterDisplay):
    def __init__(self):
        super().__init__()
        self.height = 90

    def set_height(self, height):
        self.height = height
        self.draw()

    def draw(self):
        # convert bottom of player height to square center pos
        x = Window.width * PLAYER_X_PCT
        y = height_to_ypos(self.height) + PLAYER_SIZE * display_scale() / 2
        self.set_position(x, y)

# obstacle thing
class SpikeDisplay(InstructionGroup):
    def __init__(self, note, platform):
        super().__init__()
        self.note = note
        # same as melody
        self.time_range = (float("-inf"), float("inf"))
        self.platform = platform
        self.shape = Triangle()
        self.add(Color(*PLAYER_OUTLINE_COLOR))
        self.add(self.shape)

    def on_update(self, now):
        start, end, pitch, velocity, channel = self.note
        # hidden spike offscreen
        if not self.time_range[0] <= start < self.time_range[1]:
            # there was a weird error so basically it now just makes a small triangle...
            self.shape.points = (-100, -100, -99, -100, -99.5, -99)
            return
        end = min(end, self.time_range[1])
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


# object is only getting drawn between where section begins and ends!!!
class SectionDisplay(InstructionGroup):
    # section display is helpful to manage which one is being shown
    def __init__(self, view):
        super().__init__()
        self.view = view
        self.ranges = None
        self.add(view)

    def on_update(self, sections, now):
        if sections == self.ranges:
            return
        self.ranges = list(sections)
        # melody
        if isinstance(self.view, MelodyDisplay):
            self.view.sections = list(sections)
            self.view.on_resize(Window.size)
            objects = [(rail, rail.rail[0]) for rail in self.view.rails]
        # rhythm
        else:
            objects = [(platform, platform.platform[0]) for platform in self.view.platforms]
            objects += [(spike, spike.note[0]) for spike in self.view.obstacles]
        for obj, start in objects:
            # finds the first interval containing this onset or gives an empty
            # interval if it belongs to another mode or blank gap
            obj.time_range = next(((left, right) for left, right in sections if left <= start < right), (0, 0))


# lauren this thing is probably most helpful to you
# i have like on jump/on land/on note change/on up on down
# can also set things like position etc, set player height is useful for jump
# as well as changing the duration of the spin in on_jump
class GameDisplay(InstructionGroup):
    def __init__(self, rails, platforms, switch_times, filepath, obstacle_notes=(), solo_times=None, shader_file=None, image_file=None, mode = "rhythm"):
        super().__init__()
        self.filepath = filepath
        self.zoom = Scale(1, 1, 1)
        self.add(PushMatrix())
        self.add(self.zoom)
        # it will zoom on key input
        self.zoom_anim = KFAnim((0, 1), (0.06, 1.02), (0.22, 1))
        self.zoom_time = -1
        self.background_color = Color(*BG_COLOR)
        self.add(self.background_color)
        self.background = Rectangle()
        self.add(self.background)
        self.shader_background = ShaderBackground(shader_file, image_file) if shader_file else None
        self.zoom_enabled = shader_file is not None
        if self.shader_background is not None:
            self.add(self.shader_background)
            self.add(Color(1, 1, 1))
            self.add(self.shader_background.output)
        self.background_state = None
        self.background_anim = None
        self.background_time = 0

        self.mode = "melody"
        self.landing_zoom = False

        self.environment_enabled = True
        self.environment_start_mode = self.mode

        # solo preview new class

        if Path(self.filepath).resolve() == LEVELS[0]["midi"].resolve(): # wouldn't it be nice
            bpm = 122
            chords = ((20.0, (0, 5, 9)), (21.80, (2, 5, 10)),
                       (23.27, (2, 5, 9)), (23.77, (2, 7, 10)),
                       (24.75, (0, 4, 7, 10)), (25.74, (2, 5, 9)),
                       (27.70, (3, 7, 10)))
            voice = (0,0)
            scale = (0, 2, 4, 5, 7, 9, 10)

        elif Path(self.filepath).resolve() == LEVELS[2]["midi"].resolve():  # champagne supernova
            bpm = 75
            # solo times: (100.0, 114.0)
            # e, c#, g
            # e, c#, f#
            # e, c#, e
            # a, c#, e
            # e, c#, g
            chords = ((100.0, (-11, -8, 7)), (101.0, (-11, -8, 6)), (104.0, (-11, -8, 1)), (108.0, (-11, -8, 9)), (111.0, (-11, -8, 7)))
            voice = (0,49)
            scale = (-3, -1, 1, 2, 4, 6, 7, 9)

        else:   # megalovania
            bpm = 240
            solo_times = LEVELS[1]["solo"]
            # solo times: (20.0, 32.1)
            chords = ((20.0, (2, 5, 9)), (22.0, (0, 4, 7)), (24.0, (2, 6, 11)), (26.0, (2, 5, 10)), (28.0, (0, 4, 7, 12)))
            voice = (0,56)
            scale = (2, 4, 5, 7, 9, 10, 12, 14)

        self.solo = SoloPreview(bpm=bpm, chords=chords, voice=voice, scale=scale)
        self.file_enabled = Path(filepath).name in FILES
        self.solo.enabled = True

        # later need to add this to akshaya annotations for when solo starts and ends
        # eventually need like real annotations instead of my hardcode
        self.solo_transition = None
        self.solo.timed_preview = False

        did_solo = False
        curr_mode = "rhythm"
        self.mode_transitions = []
        if self.file_enabled:
            for start, end in switch_times:
                curr_items = platforms if curr_mode == "melody" else rails
                next_mode = "rhythm" if curr_mode == "melody" else "melody"
                self.mode_transitions.append(ModeTransitionPreview(curr_items, self.solo.bpm, curr_mode, next_mode, end))
                if curr_mode == "melody" and not did_solo and solo_times is not None: # append a solo part
                    start_solo, end_solo = solo_times
                    self.solo_transition = ModeTransitionPreview(rails, self.solo.bpm, "melody", "solo", target_time=end_solo, start_time=start_solo)
                    self.solo.set_notes(self.solo_transition.start_item, self.solo_transition.target_item)
                    self.solo.timed_preview = True
                    did_solo = True
                curr_mode = next_mode
            self.mode_transition = self.mode_transitions[0]
        else:
            other_mode = "rhythm" if mode == "melody" else "melody"
            self.mode_transitions.append(ModeTransitionPreview(platforms, self.solo.bpm, other_mode, mode, 0))
            self.mode_transition = self.mode_transitions[0]

        self.scene = InstructionGroup()
        self.add(self.scene)
        self.solo_trail = InstructionGroup()
        self.solo_rails = {}

        # solo bars to indicate stop and start of solo
        self.solo_bars = []
        self.solo_note_markers = []
        for text in ("", ""):
            color = Color(*SOLO_BAR_COLOR, 0)
            bar = Rectangle()
            note_shape = Rectangle()
            # can change labels
            label = CLabelRect((0, 0), text=text, font_size=12, font_name=BODY_FONT)
            self.add(color)
            self.add(bar)
            self.add(note_shape)
            self.add(label)
            self.solo_bars.append((color, bar))
            self.solo_note_markers.append((note_shape, label))
        # copy to tranisiton views
        self.mode_player = CharacterDisplay()
        self.add(self.mode_player)
        self.mode_player.color.a = self.mode_player.outline_color.a = 0
        self.add(Color(1, 1, 1, 0.13))

        self.nowbar = Line(width=1)
        self.add(self.nowbar)
        self.add(PopMatrix())
        self.set_level(rails, platforms, obstacle_notes)

    def set_level(self, rails, platforms, obstacle_notes=()):
        self.scene.clear()
        # having two diff biews makes it so u can live switch between melody or rhythm
        self.views = {"melody": MelodyDisplay(rails), "rhythm": RhythmDisplay(platforms, obstacle_notes)}
        # character drawn sepearatley from the scene display
        self.sections = {}
        for mode, view in self.views.items():
            view.remove(view.player)
            self.sections[mode] = SectionDisplay(view)
        self.update_scene()
        self.on_resize(Window.size)

    def update_scene(self):
        self.scene.clear()
        for mode, section in self.sections.items():
            if self.environment_enabled or mode == self.mode:
                self.scene.add(section)
        self.scene.add(self.solo_trail)
        self.scene.add(self.views[self.mode].player)

    def set_mode(self, mode):
        self.mode = mode
        self.landing_zoom = False
        self.solo.enabled = mode == "melody"
        self.solo.set_input()
        self.solo.noteoff()
        self.update_scene()

    def update_environment(self, now):
        # start end time song intervals
        ranges = {"melody": [], "rhythm": []}
        if self.environment_enabled:
            mode, start = self.environment_start_mode, float("-inf")
            for transition in self.mode_transitions:
                if transition.enabled and transition.source_mode == mode:
                    ranges[mode].append((start, transition.start_time))
                    mode, start = transition.target_mode, transition.end_time
            ranges[mode].append((start, float("inf")))
        else:
            ranges[self.mode].append((float("-inf"), float("inf")))
        if self.solo.manual_active is True:
            ranges["melody"] = []
        elif self.solo.timed_preview and self.solo.manual_active is None:
            melody_sections = []
            for start, end in ranges["melody"]:
                before = min(end, self.solo.start_time)
                after = max(start, self.solo.end_time)
                if start < before:
                    melody_sections.append((start, before))
                if after < end:
                    melody_sections.append((after, end))
            ranges["melody"] = melody_sections
        for mode, section in self.sections.items():
            sections = [(start, end) for start, end in ranges[mode] if mode == self.mode or end > now]
            section.on_update(sections, now)
            if mode != self.mode:
                self.views[mode].on_update(now)

    def on_resize(self, win_size):
        self.background.size = win_size
        self.zoom.origin = (win_size[0] / 2, win_size[1] / 2)
        # background resizing is diff
        if self.shader_background is not None:
            self.shader_background.on_resize(win_size)
        for view in self.views.values():
            view.on_resize(win_size)
        x = win_size[0] * PLAYER_X_PCT
        self.nowbar.points = (x, win_size[1] * MELODY_BOTTOM_PCT, x, win_size[1] * (MELODY_TOP_PCT + 0.03))

    def on_jump(self, now, duration=0.5):
        self.landing_zoom = True
        self.views[self.mode].player.on_jump(now, duration)

    def on_press(self, now):
        self.zoom_time = now

    def on_land(self):
        if self.landing_zoom and self.mode == "rhythm" and self.zoom_enabled:
            self.on_press(self.shader_background["iTime"])
        self.landing_zoom = False
        self.views[self.mode].player.on_land()

    def on_note_change(self, pitch, now):
        self.views["melody"].player.on_note_change(pitch, now)

    def on_melody_jump(self, pitch, now, duration):
        self.views["melody"].player.on_melody_jump(pitch, now, duration)

    def on_up(self, target_pitch, now):
        self.on_note_change(target_pitch, now)

    def on_down(self, target_pitch, now):
        self.on_note_change(target_pitch, now)

    def set_player_pitch(self, pitch, on_rail=True):
        self.views["melody"].player.set_pitch(pitch, on_rail)

    def set_on_rail(self, on_rail):
        self.views["melody"].player.on_rail = on_rail

    def set_solo(self, active):
        self.solo.set_active(active)
        self.show_solo(bool(active) and self.mode == "melody")
        if active and self.mode == "melody":
            self.set_solo_height(self.solo.height)

    def set_solo_notes(self, start_note, end_note):
        self.solo.set_notes(start_note, end_note)

    def set_solo_bpm(self, bpm):
        self.solo.set_bpm(bpm)
        if self.solo_transition is not None:
            self.solo_transition.set_bpm(bpm)
        for transition in self.mode_transitions:
            transition.set_bpm(bpm)

    def toggle_solo(self):
        self.set_solo(not self.views["melody"].solo_active)

    def set_solo_input(self, up=False, down=False):
        self.solo.set_input(up, down)

    def show_solo(self, active):
        view = self.views["melody"]
        if not view.solo_active:
            low, high = view.pitch_range
            self.solo.height = max(0, min(1, (view.player.pitch - low) / max(1, high - low)))
        view.set_solo(active)

    # diff than normal heigh cus continuous
    def set_solo_height(self, height):
        height = max(0, min(1, height))
        self.solo.height = height
        view = self.views["melody"]
        low, high = view.pitch_range
        view.player.set_pitch(low + (high - low) * height)

    def set_player_height(self, height):
        self.views["rhythm"].player.set_height(height)

    def set_player_dist(self, dist):
        self.views["rhythm"].player.set_dist(dist)

    def begin_mode_transition(self):
        transition = self.mode_transition
        player = self.views[self.mode].player
        transition.entry_height = (player.square.pos[1] + player.square.size[1] / 2) / Window.height
        transition.entry_angle = player.angle
        transition.active = True
        self.mode_background_anim = KFAnim(
            (transition.start_time, *SECTION_BACKGROUNDS[transition.source_mode]),
            (transition.end_time, *SECTION_BACKGROUNDS[transition.target_mode])
            )

    def update_background(self, now):
        if self.mode_transition.active:
            # transition color change
            self.background_color.rgba = self.mode_background_anim.eval(now)
            self.background_state = "mode transition"
            self.background_anim = None
            return
        state = "rhythm" if self.mode == "rhythm" else ("solo" if self.solo.is_active(now) else "melody")
        target = SECTION_BACKGROUNDS[state]
        if self.background_state is None:
            self.background_color.rgba = target
            self.background_state = state
        elif state != self.background_state or now < self.background_time:
            # fade between colors for graphics transition
            # might make this longer/brighter
            self.background_anim = KFAnim((0, *self.background_color.rgba), (self.solo.note_seconds, *target))
            self.background_time = now
            self.background_state = state
        if self.background_anim is not None:
            self.background_color.rgba = self.background_anim.eval(max(0, now - self.background_time))

    def update_mode_transition(self, now):
        transition = self.mode_transition
        self.mode_player.color.a = self.mode_player.outline_color.a = 0
        if not transition.active:
            return
        self.views[self.mode].on_update(now)
        player = self.views[self.mode].player
        player.color.a = player.outline_color.a = 0

        if self.mode == "melody":
            player.trail_color.a = 0
        progress = max(0, min(1, (now - transition.start_time) / (transition.end_time - transition.start_time)))
        progress = progress * progress * (3 - 2 * progress)
        start_y = transition.entry_height * Window.height


        if transition.target_mode == "rhythm":
            target_y = height_to_ypos(transition.target_item[2]) + PLAYER_SIZE * display_scale() / 2
        else:
            target_y = pitch_to_ypos(transition.target_item[2], self.views["melody"].pitch_range)

        self.mode_player.pulse = 0
        self.mode_player.angle = transition.entry_angle * (1 - progress)
        self.mode_player.set_position(Window.width * PLAYER_X_PCT, start_y + (target_y - start_y) * progress)

    # bars that show solo start and end
    # its possible the off by one error is still here ugh
    def update_solo_bars(self, now):
        visible = (self.mode == "melody" and self.solo.timed_preview and self.solo.manual_active is None)
        width = metrics.dp(6)
        bottom = Window.height * MELODY_BOTTOM_PCT
        top = Window.height * (MELODY_TOP_PCT + 0.03)
        for (color, bar), (note_shape, label), note, time in zip(
                self.solo_bars, self.solo_note_markers,
                (None, None),
                (self.solo.start_time, self.solo.end_time)):
            x = time_to_xpos(time, now)
            bar.pos = (x - width / 2, bottom)
            bar.size = (width, top - bottom)
            if note is not None:
                y = pitch_to_ypos(note[2], self.views["melody"].pitch_range)
                height = 8 * display_scale()
                note_shape.pos = (x, y - height/2)
                note_shape.size = (time_to_xpos(note[1], now) - x, height)
                label.cpos = (x + label.rect.size[0]/2 + metrics.dp(8), y + metrics.dp(18))
            else:
                note_shape.size = (0, 0)
                label.cpos = (-Window.width, 0)
            color.a = 1 if visible and -width / 2 < x < Window.width + width / 2 else 0

    def update_solo_notes(self, now):
        self.solo.played_notes[:] = [note for note in self.solo.played_notes
                                     if time_to_xpos(note[1], now) >= 0]
        visible = [note for note in self.solo.played_notes if note[0] < now]
        for note in list(self.solo_rails):
            if note not in visible:
                self.solo_trail.remove(self.solo_rails.pop(note))
        for note in visible:
            if note not in self.solo_rails:
                rail = RailDisplay(note, (48, 84))
                rail.color.rgb = SOLO_BAR_COLOR
                rail.edge_color.rgb = SOLO_BAR_COLOR
                self.solo_rails[note] = rail
                self.solo_trail.add(rail)
            start, end, pitch = note
            rail = self.solo_rails[note]
            rail.rail = (start, min(end, now), pitch)
            rail.on_update(now)

    def on_update(self, now):
        if now < self.zoom_time:
            self.zoom_time = -1
        self.zoom.x = self.zoom.y = float(self.zoom_anim.eval(now - self.zoom_time))
        self.update_environment(now)
        self.update_background(now)
        if self.shader_background is not None:
            self.shader_background.on_update(now)
        self.update_mode_transition(now)
        self.update_solo_bars(now)
        self.update_solo_notes(now)
        if self.mode_transition.active:
            return
        player = self.views["melody"].player
        player.pulse = 0
        if self.mode == "melody" and self.solo.count_time is not None:
            self.show_solo(False)
            if self.solo.end_note is not None:
                player.set_pitch(self.solo.end_note[2])
            else:
                self.set_solo_height(self.solo.height)
            phase = (self.solo.count_time / self.solo.count_interval) % 1
            # pulse for starting after solo idk can change
            player.pulse = max(0, 1 - phase / 0.4)
            self.views["melody"].on_update(now)
            return
        if self.mode == "melody":
            self.show_solo(self.solo.is_active(now))
            self.solo.on_update(now)
            if self.solo.is_active(now):
                self.set_solo_height(self.solo.height)
                if self.solo.end_note is not None and self.solo.manual_active is None:
                    progress = max(0, min(1, 1 - (self.solo.get_transition_start() - now) / self.solo.note_seconds))
                    # forces solo to end on last note
                    progress = progress * progress * (3 - 2 * progress)
                    player.set_pitch(player.pitch + (self.solo.end_note[2] - player.pitch) * progress)
        self.views[self.mode].on_update(now)


class PreviewSynth(Synth):
    def __init__(self, volume=1.0):
        super().__init__()
        self.volume = volume

    def generate(self, num_frames, num_channels):
        return super().generate(num_frames, num_channels) * self.volume

    # sorry its jank i just needed this for it to be compatible
    def is_done(self):
        return False


# idk ik this is audio but seemed not related to game logic so i just did it
class AudioController:

    def __init__(self, song, solo=None):
        self.song = song
        self.solo = solo

        self.synth = PreviewSynth()
        self.mixer = Mixer()
        self.mixer.add(self.synth)

        self.solo_synth = None
        if self.solo is not None:
            self.solo_synth = PreviewSynth(volume=2.0)
            self.mixer.add(self.solo_synth)

        self.tempo_map = SimpleTempoMap(self.solo.bpm if self.solo is not None else PREVIEW_BPM)
        self.scheduler = AudioScheduler(self.tempo_map)
        self.scheduler.set_generator(self.mixer)
        # Audio chain
        # PauseControl -> AudioScheduler -> Mixer -> backing Synth + solo Synth

        self.pauser = PauseControl(self.scheduler)
        self.audio = Audio(2)
        self.audio.set_generator(self.pauser)
        self.output_latency = self.audio.stream.get_output_latency()
        self.set_time(0)

    def set_song(self, song, solo):
        self.stop()
        if self.solo is not None and self.solo.arpeg is not None:
            self.solo.arpeg.stop()
        self.song, self.solo = song, solo
        self.tempo_map = SimpleTempoMap(solo.bpm)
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
        if self.solo is not None:
            self.solo.set_audio(self.scheduler, self.solo_synth, now)
        self.synth.volume = 0.75 if self.solo and self.solo.is_active(now) else 1.0

    def get_time(self):
        # added this latency thing idk if it helps
        return self.offset + max(0, self.scheduler.get_time() - self.output_latency)

    def on_update(self, paused):
        active = self.solo is not None and self.solo.is_active(self.get_time())
        self.synth.volume = 0.75 if active else 1.0 # softer background for solo
        if paused:
            self.pauser.pause()
            if self.solo is not None:
                self.solo.noteoff()
        else:
            self.pauser.unpause()
        self.audio.on_update()

    def stop(self):
        self.pauser.pause()
        if self.solo is not None:
            self.solo.noteoff()

class Globals:

    def __init__(self, filepath, mode, audio, start):
        self.score = 0
        self.selected_level = None
        self.uploaded = False
        self.mode = None
        self.track_name = None
        self.filepath = filepath
        self.difficulty = 1
        self.song = SongData(filepath)

        self.annotated_song = SongAnnotatedData(filepath, self.difficulty, "bass", "bass")

        self.preview_mode = mode
        self.audio_enabled = audio
        self.start = start

        # holy hardcode
        level = next((level for level in LEVELS
                      if level["midi"].resolve() == self.song.filepath.resolve()), None)
        if not self.uploaded:
            self.selected_level = LEVELS.index(level)
            self.level_title = level["title"]
            self.artist = level["artist"]
        else:
            # idk for other level
            self.level_title = self.song.filepath.stem.replace("_", " ")
            self.artist = "MIDI level"

        rhythm_track = level["rhythm"] if not self.uploaded else "bass"
        melody_track = level["melody"] if not self.uploaded else "bass"
        self.annotated_song = SongAnnotatedData(filepath, self.difficulty, rhythm_track, melody_track)

    def load_level(self):
        if not self.uploaded:
            level = LEVELS[self.selected_level]
            if not level["ready"]:
                return False
            self.song = SongData(level["midi"])
            self.annotated_song = SongAnnotatedData(level["midi"], difficulty=self.difficulty, rhythm_track = level["rhythm"], melody_track = level["melody"])
            self.level_title, self.artist = level["title"], level["artist"]

        else:
            self.song = SongData(self.filepath)
            self.annotated_song = SongAnnotatedData(self.filepath, difficulty=self.difficulty, rhythm_track = Screen.globals.track_name, melody_track = Screen.globals.track_name)
            self.level_title, self.artist = "", ""

        self.score = 0
        # hardcoded to start with rhythm but will change later to use annotation
        self.preview_mode = "rhythm"
        return True


# class7 ui stuff
# home screen and level r like basically same layout #reducereuserecycle
class MenuScreen(Screen):
    def __init__(self, title, options, on_select, **kwargs):
        super().__init__(always_update=False, **kwargs)

        self.canvas.add(Color(*BG_COLOR))
        self.background = Rectangle()
        self.canvas.add(self.background)

        # title can be anything i love modularity
        self.title = Label(text=title, font_name=HEADING_FONT, color=TEXT_COLOR)
        self.add_widget(self.title)

        self.level_buttons = []
        for idx, (text, enabled) in enumerate(options):
            button = Button(
                text=text, font_name=BODY_FONT, markup=True,
                background_normal="", background_down="", background_disabled_normal="",
                background_color=(1, 1, 1, 1), color=(0, 0, 0, 1),
                disabled_color=(0, 0, 0, 1), disabled=not enabled,
                halign="center", valign="middle", size_hint=(None, None),
            )
            button.bind(on_release=lambda button, index=idx: on_select(index))
            self.level_buttons.append(button)
            self.add_widget(button)

        self.on_resize(Window.size)

    def on_resize(self, win_size):
        w, h = win_size
        self.background.size = win_size

        width = min(w * 0.8, metrics.dp(700)) * MENU_SCALE
        self.menu_width = width
        left = (w - width) / 2
        button_height = min(metrics.dp(120), h * 0.16) * MENU_SCALE
        gap = min(metrics.dp(12), h * 0.02) * MENU_SCALE

        self.menu_gap = gap
        self.options_height = 3 * button_height + 2 * gap
        self.footer_height = button_height * 0.85
        content_height = self.options_height + gap / 2 + button_height
        self.options_bottom = max((h - content_height) / 2, self.footer_height + 2 * gap)

        # trial and error ui skull
        # i feel like the spacing is okay
        # but this is like so subject to change or suggestions or whatever
        # i just realized this is probably fully my responsibility cus its all graphics lOL
        self.title.size = (width, button_height)
        self.title.center = (w / 2, self.options_bottom + self.options_height + gap / 2 + button_height / 2)
        self.title.font_size = min(metrics.sp(46), w * 46 / 600) * MENU_SCALE
        self.title.text_size = self.title.size
        self.title.halign = "center"
        self.title.valign = "middle"

        for idx, button in enumerate(self.level_buttons):
            button.pos = (left, self.options_bottom + (2 - idx) * (button_height + gap))
            button.size = (width, button_height)
            button.text_size = button.size
            button.font_size = min(metrics.sp(22) * MENU_SCALE, width / 24, button_height / 4)

# basically only thing diff from menu screen is help button
class HomeScreen(MenuScreen):
    def __init__(self, **kwargs):
        options = [(f"[b]{level['title']}[/b]\n{level['artist']}", True) for level in LEVELS]
        super().__init__("MIDI DASH", options, self.select_song, **kwargs)
        self.help_button = Button(
            text="Help", font_name=BODY_FONT, bold=True, background_normal="", background_down="",
            background_color=(1, 1, 1, 1), color=(0, 0, 0, 1), size_hint=(None, None),
        )
        upload_text = "Upload your own MIDI file!"
        self.upload_button = Button(
            text=upload_text, font_name=BODY_FONT, bold=True, background_normal="", background_down="",
            background_color=(1, 1, 1, 1), color=(0, 0, 0, 1), size_hint=(None, None),
        )
        self.help_button.bind(on_release=lambda button: self.switch_to("help"))
        self.upload_button.bind(on_release=lambda button: self.switch_to("upload"))
        self.add_widget(self.help_button)
        self.add_widget(self.upload_button)
        self.on_resize(Window.size)

    def on_resize(self, win_size):
        super().on_resize(win_size)
        if hasattr(self, "help_button"):
            w, h = win_size
            self.help_button.size = (min(metrics.dp(90), w * 0.18) * MENU_SCALE, min(metrics.dp(36), h * 0.07) * MENU_SCALE)
            margin = min(metrics.dp(20), h * 0.035) * MENU_SCALE
            self.help_button.pos = (w - self.help_button.width - margin, margin)
            self.help_button.font_size = min(metrics.sp(16) * MENU_SCALE, self.help_button.height * 0.45)


        if hasattr(self, "upload_button"):
            width = min(w * 0.5, metrics.dp(700)) * MENU_SCALE
            self.menu_width = width
            left = (w - width) / 2
            button_height = min(metrics.dp(120), h * 0.1) * MENU_SCALE
            gap = min(metrics.dp(12), h * 0.02) * MENU_SCALE
            self.upload_button.size = (width, button_height)

            self.menu_gap = gap
            self.options_height = 3 * button_height + 2 * gap
            self.footer_height = button_height * 0.85
            content_height = self.options_height + gap / 2 + button_height
            self.options_bottom = h * 0.125
            self.upload_button.pos = (left, self.options_bottom)
            self.title.center_y = h * 0.92
            for idx, button in enumerate(self.level_buttons):
                button.center_y = h * (0.75 - idx * 0.2)

    def select_song(self, index):
        Screen.globals.selected_level = index
        self.switch_to("level_select")

    def on_key_down(self, keycode, modifiers):
        if self.manager is None or self.manager.cur_screen is not self:
            return
        kc = keycode[1]
        if kc in ("enter", "numpadenter"):
            self.select_song(Screen.globals.selected_level)
        elif kc in ("1", "2", "3"):
            self.select_song(int(kc) - 1)

class HelpScreen(MenuScreen):
    def __init__(self, **kwargs):
        super().__init__("HOW TO PLAY", (), None, **kwargs)
        self.instructions = Label(
            # u can do inline bold !!!
            text=(
                "[b]RHYTHM: SPACE[/b]\n"
                "Press [b]Space[/b] to jump between platforms and over spikes\n\n"
                "[b]MELODY: ARROW KEYS[/b]\n"
                "Press [b]Up[/b] for higher rails and [b]Down[/b] for lower rails\n\n"
                "[b]SOLO: HOLD UP / DOWN[/b]\n"
                "Hold [b]Up[/b] / [b]Down[/b] to move freely up and down to improvise\n\n"
                "[b]P[/b]: pause / resume    [b]R[/b]: restart    [b]Esc[/b]: home"
            ),
            font_name=BODY_FONT, color=TEXT_COLOR, markup=True,
            halign="left", valign="middle", size_hint=(None, None),
        )
        self.add_widget(self.instructions)
        self.back_button = Button(
            text="Back", font_name=BODY_FONT, background_normal="", background_down="",
            background_color=(1, 1, 1, 1), color=(0, 0, 0, 1), size_hint=(None, None),
        )
        self.back_button.bind(on_release=lambda button: self.switch_to("home"))
        self.add_widget(self.back_button)
        self.on_resize(Window.size)

    def on_resize(self, win_size):
        super().on_resize(win_size)
        if hasattr(self, "instructions"):
            w, h = win_size
            width = self.menu_width
            self.instructions.size = (width, self.options_height)
            self.instructions.center = (w / 2, self.options_bottom + self.options_height / 2)
            self.instructions.text_size = self.instructions.size
            self.instructions.font_size = min(metrics.sp(18) * MENU_SCALE, width / 33, h / 36 * MENU_SCALE)
            self.back_button.size = (min(metrics.dp(90), w * 0.18) * MENU_SCALE, min(metrics.dp(36), h * 0.07) * MENU_SCALE)
            self.back_button.center = (w / 2, self.options_bottom - self.menu_gap - self.back_button.height / 2)
            self.back_button.font_size = min(metrics.sp(16) * MENU_SCALE, self.back_button.height * 0.45)

    def on_key_down(self, keycode, modifiers):
        if keycode[1] == "escape":
            self.switch_to("home")

class MIDIUploadScreen(MenuScreen):
    def __init__(self, **kwargs):
        super().__init__("Play to any song!", (), None, **kwargs)
        self.instructions = Label(
            # u can do inline bold !!!
            text=(
                "Upload a MIDI file below"
            ),
            font_name=BODY_FONT, color=TEXT_COLOR, markup=True,
            halign="center", valign="middle", size_hint=(None, None),
        )
        self.add_widget(self.instructions)
        self.upload_button = Button(
            text="Upload", font_name=BODY_FONT, background_normal="", background_down="",
            background_color=(1, 1, 1, 1), color=(0, 0, 0, 1), size_hint=(None, None),
        )
        self.back_button = Button(
            text="Back", font_name=BODY_FONT, background_normal="", background_down="",
            background_color=(1, 1, 1, 1), color=(0, 0, 0, 1), size_hint=(None, None),
        )
        self.back_button.bind(on_release=lambda button: self.switch_to("home"))
        self.upload_button.bind(on_release=lambda button: self.upload_file())

        self.add_widget(self.back_button)
        self.add_widget(self.upload_button)

        downloads_path = os.path.join(os.path.expanduser("~"), "Downloads")
        if not os.path.exists(downloads_path):
            downloads_path = os.path.expanduser("~")

        def files_first(files, filesys):
            return sorted(files,key=lambda f: (filesys.is_dir(f), os.path.basename(f).lower()))

        self.file_chooser = FileChooserListView(
            path=downloads_path,
            filters=["*.mid", "*.midi", "*.MID", "*.MIDI"],
            multiselect=False,
            size_hint=(None, None),
            size=(500, 300),
            sort_func=files_first
        )

        self.add_widget(self.file_chooser)
        self.on_resize(Window.size)

    def upload_file(self):
        selection = self.file_chooser.selection
        if not selection:
            self.instructions.text = "Please select a MIDI file"
            return
        file_path = selection[0]

        if Path(file_path).suffix.lower() not in (".mid", ".midi"):
            self.instructions.text = "Invalid MIDI file"
            return
        Screen.globals.filepath = file_path
        Screen.globals.uploaded = True
        Screen.globals.song = SongData(file_path)
        self.switch_to("mode_select")
        

    def on_resize(self, win_size):
        super().on_resize(win_size)
        if hasattr(self, "instructions"):
            w, h = win_size
            width = self.menu_width
            self.instructions.size = (width, self.options_height)
            self.instructions.center = (w / 2, h / 2 + h * 0.1 * MENU_SCALE)
            self.instructions.text_size = self.instructions.size
            self.instructions.font_size = min(metrics.sp(18) * MENU_SCALE, width / 33, h / 36 * MENU_SCALE)

            self.back_button.size = (min(metrics.dp(90), w * 0.4) * MENU_SCALE, min(metrics.dp(36), h * 0.07) * MENU_SCALE)
            self.back_button.center = (w / 8, 7 * h / 8)
            self.back_button.font_size = min(metrics.sp(16) * MENU_SCALE, self.back_button.height * 0.45)

            self.upload_button.size = (w * 0.8 * MENU_SCALE, h * 0.1 * MENU_SCALE)
            self.upload_button.center = (w / 2, h / 2)
            self.upload_button.font_size = min(metrics.sp(16) * MENU_SCALE, self.back_button.height * 0.45)

            self.file_chooser.size = (w * 0.8, h * 0.4)
            self.file_chooser.center = (w / 2, h / 4)

    def on_key_down(self, keycode, modifiers):
        if keycode[1] == "escape":
            self.switch_to("home")

class MIDITrackSelect(MenuScreen):
    def __init__(self, track_names = [], **kwargs):
        super().__init__("Play to any song!", (), None, **kwargs)
        self.instructions = Label(
            # u can do inline bold !!!
            text=(
                "Choose which track below"
            ),
            font_name=BODY_FONT, color=TEXT_COLOR, markup=True,
            halign="center", valign="middle", size_hint=(None, None),
        )
        self.add_widget(self.instructions)
        self.back_button = Button(
            text="Back", font_name=BODY_FONT, background_normal="", background_down="",
            background_color=(1, 1, 1, 1), color=(0, 0, 0, 1), size_hint=(None, None),
        )
        self.back_button.bind(on_release=lambda button: self.switch_to("mode_select"))

        self.scroll_view = ScrollView(size_hint=(None, None))
        self.list_layout = GridLayout(cols=1, spacing=5, size_hint_y=None)
        self.list_layout.bind(minimum_height=self.list_layout.setter('height'))
        self.scroll_view.add_widget(self.list_layout)
        self.buttons = []

            

        self.add_widget(self.back_button)
        self.add_widget(self.scroll_view)
        self.on_resize(Window.size)

    def on_enter(self):
        w, h = Window.size
        self.scroll_view.size = (w, h)
        self.scroll_view.center = (3 * w / 4, h/8)
        self.list_layout.clear_widgets()
        self.scroll_view.scroll_y = 1
        num_names = len(Screen.globals.song.track_names)
        for track_name in Screen.globals.song.track_names:
            curr_button = Button(
            text= track_name, font_name=BODY_FONT, background_normal="", background_down="",
            background_color=(1, 1, 1, 1), color=(0, 0, 0, 1), size_hint=(None, None), height=50
        )
            curr_button.height = h / (2 * num_names)
            curr_button.width = w / 2
            self.buttons.append(curr_button)
            curr_button.bind(on_release=lambda button, t=track_name: self.go_to_level(t))
            self.list_layout.add_widget(curr_button)

    def go_to_level(self, track_name):
        Screen.globals.track_name = track_name
        self.switch_to("level_select")
        

    def on_resize(self, win_size):
        super().on_resize(win_size)
        if hasattr(self, "instructions"):
            w, h = win_size
            width = self.menu_width
            self.instructions.size = (width, self.options_height)
            self.instructions.center = (w / 2, 3 * h / 4)
            self.instructions.text_size = self.instructions.size
            self.instructions.font_size = min(metrics.sp(18) * MENU_SCALE, width / 33, h / 36 * MENU_SCALE)

            self.back_button.size = (min(metrics.dp(90), w * 0.4) * MENU_SCALE, min(metrics.dp(36), h * 0.07) * MENU_SCALE)
            self.back_button.center = (w / 8, 7 * h / 8)
            self.back_button.font_size = min(metrics.sp(16) * MENU_SCALE, self.back_button.height * 0.45)
            self.scroll_view.size = (w, h)
            self.scroll_view.center = (3 * w / 4, h / 8)
            for button in self.buttons:
                button.height = h / (2 * len(self.buttons))
                button.width = w / 2


    def on_key_down(self, keycode, modifiers):
        if keycode[1] == "escape":
            self.switch_to("home")

class MIDIModeSelect(MenuScreen):
    def __init__(self, **kwargs):
        super().__init__("Play to any song!", (), None, **kwargs)
        self.instructions = Label(
            # u can do inline bold !!!
            text=(
                "Choose which mode below"
            ),
            font_name=BODY_FONT, color=TEXT_COLOR, markup=True,
            halign="center", valign="middle", size_hint=(None, None),
        )
        self.add_widget(self.instructions)
        self.rhythm_button = Button(
            text="Rhythm", font_name=BODY_FONT, background_normal="", background_down="",
            background_color=(1, 1, 1, 1), color=(0, 0, 0, 1), size_hint=(None, None),
        )
        self.melody_button = Button(
            text="Melody", font_name=BODY_FONT, background_normal="", background_down="",
            background_color=(1, 1, 1, 1), color=(0, 0, 0, 1), size_hint=(None, None),
        )
        self.back_button = Button(
            text="Back", font_name=BODY_FONT, background_normal="", background_down="",
            background_color=(1, 1, 1, 1), color=(0, 0, 0, 1), size_hint=(None, None),
        )
        self.back_button.bind(on_release=lambda button: self.switch_to("home"))
        self.rhythm_button.bind(on_release=lambda button: self.go_to_level("rhythm"))
        self.melody_button.bind(on_release=lambda button: self.go_to_level("melody"))

        self.add_widget(self.back_button)
        self.add_widget(self.rhythm_button)
        self.add_widget(self.melody_button)
        self.on_resize(Window.size)

    def go_to_level(self, mode):
        Screen.globals.mode = mode
        self.switch_to("track_select")
        

    def on_resize(self, win_size):
        super().on_resize(win_size)
        if hasattr(self, "instructions"):
            w, h = win_size
            width = self.menu_width
            self.instructions.size = (width, self.options_height)
            self.instructions.center = (w / 2, h / 2 + h * 0.1 * MENU_SCALE)
            self.instructions.text_size = self.instructions.size
            self.instructions.font_size = min(metrics.sp(18) * MENU_SCALE, width / 33, h / 36 * MENU_SCALE)

            self.back_button.size = (min(metrics.dp(90), w * 0.4) * MENU_SCALE, min(metrics.dp(36), h * 0.07) * MENU_SCALE)
            self.back_button.center = (w / 8, 7 * h / 8)
            self.back_button.font_size = min(metrics.sp(16) * MENU_SCALE, self.back_button.height * 0.45)

            self.rhythm_button.size = (w * 0.8 * MENU_SCALE, h * 0.1 * MENU_SCALE)
            self.rhythm_button.center = (w / 2, h / 2)
            self.rhythm_button.font_size = min(metrics.sp(16) * MENU_SCALE, self.back_button.height * 0.45)


            self.melody_button.size = (w * 0.8 * MENU_SCALE, h * 0.1 * MENU_SCALE)
            self.melody_button.center = (w / 2, 3 * h / 8)
            self.melody_button.font_size = min(metrics.sp(16) * MENU_SCALE, self.back_button.height * 0.45)


    def on_key_down(self, keycode, modifiers):
        if keycode[1] == "escape":
            self.switch_to("home")


class LevelSelectScreen(MenuScreen):
    def __init__(self, **kwargs):
        options = [(f"[b]{name}[/b]", True) for name in DIFFICULTIES]
        super().__init__("SELECT DIFFICULTY", options, self.select_difficulty, **kwargs)
        self.footer = Label(font_name=BODY_FONT, color=TEXT_COLOR, markup=True, halign="center", valign="middle")
        self.add_widget(self.footer)
        self.on_resize(Window.size)

    def on_enter(self):
        self.manager.starting_level = False
        self.select_difficulty(Screen.globals.difficulty - 1)

    def select_difficulty(self, index):
        Screen.globals.difficulty = index + 1
        for idx, button in enumerate(self.level_buttons):
            button.text = f"[b]{DIFFICULTIES[idx]}[/b]" + (" &bl;selected&br;" if idx == index else "")
        if not Screen.globals.uploaded:
            level = LEVELS[Screen.globals.selected_level]
            self.footer.text = f"[b]{level['title']}[/b]\nPress [b]Enter[/b] to start\n&bl;[b]Esc[/b]&br; Back to songs"
        else:
            self.footer.text = f"[b]Custom level![/b]\nPress [b]Enter[/b] to start\n&bl;[b]Esc[/b]&br; Back to songs"

    def on_key_down(self, keycode, modifiers):
        if self.manager is None or self.manager.cur_screen is not self:
            return
        kc = keycode[1]
        if kc == "escape":
            self.switch_to("home")
            Screen.globals.uploaded = False
        elif kc in ("enter", "numpadenter"):
            self.manager.start_level()
        elif kc in ("1", "2", "3"):
            self.select_difficulty(int(kc) - 1)

    def on_resize(self, win_size):
        super().on_resize(win_size)
        if hasattr(self, "footer"):
            w, h = win_size
            self.footer.size = (self.menu_width, self.footer_height)
            self.footer.center = (w / 2, self.options_bottom - self.menu_gap - self.footer.height / 2)
            self.footer.text_size = self.footer.size
            self.footer.font_size = min(metrics.sp(16) * MENU_SCALE, self.footer.width / 36)


# running preview thing
class GameScreen(Screen):
    def __init__(self, **kwargs):

        super().__init__(always_update=True, **kwargs)
        self.clock = Clock()
        self.clock.stop()
        self.last_points = 0
        self.penalty_time = None
        self.feedback_time = None
        self.flash_color = Color(1, 0.1, 0.1, 0)
        self.flash = Rectangle()
        self.canvas.add(self.flash_color)
        self.canvas.add(self.flash)
        # new layout cus the old one was ugly
        self.score_label = Label(
            text="0", font_name=BODY_FONT, bold=True, color=(1, 1, 1, 1),
            halign="center", valign="top", size_hint=(None, None),
        )
        self.add_widget(self.score_label)
        self.penalty_label = Label(
            text="-1000", font_name=BODY_FONT, bold=True, color=(1, 0.3, 0.3, 0),
            halign="center", valign="top", size_hint=(None, None),
        )
        self.add_widget(self.penalty_label)
        self.info = Label(
            font_name=BODY_FONT, color=TEXT_COLOR, markup=True,
            halign="right", valign="top", size_hint=(None, None),
        )
        self.add_widget(self.info)
        self.status_label = Label(
            font_name=BODY_FONT, color=TEXT_COLOR,
            halign="center", valign="middle", size_hint=(None, None),
        )
        self.add_widget(self.status_label)
        self.audio_ctrl = None
        self.home_button = Button(
            text="Home", font_name=BODY_FONT, bold=True, font_size=metrics.sp(16),
            background_normal="", background_down="", background_color=PANEL_COLOR,
            size_hint=(None, None),
        )

        # Home button
        self.home_button.bind(on_release=lambda button: self.switch_to("home"))

        self.add_widget(self.home_button)

        self.load_level()
        self.on_resize(Window.size)

    def load_level(self):
        self.clock.stop()
        if self.audio_ctrl:
            self.audio_ctrl.stop()
        if hasattr(self, "display"):
            self.canvas.remove(self.display)
        self.song = Screen.globals.song
        self.annotated_song = Screen.globals.annotated_song
        self.mode = Screen.globals.mode
        self.pitches = [n for n in self.annotated_song.melody if n[4] == 0]

        # converts stuff to these

        self.rails = make_preview_rails(self.annotated_song.melody)
        self.platforms = make_preview_platforms(self.annotated_song.rhythm, 700)
        self.obstacle_notes = make_preview_obstacles(self.annotated_song.rhythm)
        self.switch_notes = make_preview_switch(self.annotated_song.rhythm)

        level = LEVELS[Screen.globals.selected_level]
        curr_shader_file = LEVELS[Screen.globals.selected_level].get("shader") if not Screen.globals.uploaded else None
        curr_image_file = LEVELS[Screen.globals.selected_level].get("image") if not Screen.globals.uploaded else None

        self.display = GameDisplay(self.rails, self.platforms, self.switch_notes, self.annotated_song.filepath, self.obstacle_notes,
                                   solo_times=level["solo"], shader_file=curr_shader_file, image_file=curr_image_file, mode = self.mode)
        if self.display.shader_background is not None and self.display.shader_background.image is not None:
            self.display.shader_background["beat_seconds"] = self.song.beat_seconds
            self.display.shader_background["beat_offset"] = self.song.drums[0][0]
        self.mode_transition = self.display.mode_transition

        # preview so it can show the movement without actually requiring input
        self.preview = PreviewController(self.song, self.platforms, self.display)
        self.game_logic = GameController(self.song, self.platforms, self.display, max_player_height, self.pitches)

        # now u can choose which controller u cant to use
        self.controllers = {"melody": self.game_logic, "rhythm": self.game_logic}
        self.controller = self.controllers[self.display.mode] # u can make either mode use either controller for testing
        self.initial_mode = self.display.mode
        self.canvas.insert(0, self.display)
        if self.audio_ctrl:
            self.audio_ctrl.set_song(self.song, self.display.solo)
        self.last_points = self.game_logic.points
        self.penalty_time = None
        self.feedback_time = None
        self.update_hud(0)

    def on_enter(self):
        self.game_logic.reset_points()
        # press enter on home screen to play the selected level
        if Screen.globals.audio_enabled and self.audio_ctrl is None:
            self.audio_ctrl = AudioController(self.song, self.display.solo)
        self.set_mode(Screen.globals.preview_mode)
        self.seek(self.controller.get_start_time(self.display.mode))
        if Screen.globals.start is not None:
            self.seek(Screen.globals.start)
            Screen.globals.start = None
        self.clock.start()
        self.on_update()

    def on_exit(self):
        self.cancel_mode_transition()
        self.cancel_count_in()
        self.display.solo.enabled = False
        self.display.solo.set_input()
        self.clock.stop()
        if self.audio_ctrl:
            self.audio_ctrl.stop()

    def set_mode(self, mode, automatic=False):
        now = self.get_time()
        if not automatic:
            self.cancel_mode_transition()
            self.display.environment_enabled = False
            for transition in self.display.mode_transitions:
                transition.done = now >= transition.start_time
            self.initial_mode = mode
            Screen.globals.preview_mode = mode
        self.cancel_count_in()
        self.display.set_mode(mode)

        self.controller = self.controllers[mode]

        self.display.set_solo(None)
        self.reset_controller(now)
        self.display.on_update(now)

    def cancel_mode_transition(self):
        for transition in self.display.mode_transitions:
            transition.active = False
            transition.done = True

    def update_mode_transition(self, now):
        # return True while a gap is active so the
        # caller skips normal gameplay updates!!!
        for transition in self.display.mode_transitions:
            if not transition.enabled or transition.done:
                continue
            if not transition.active and self.display.mode != transition.source_mode:
                transition.done = True
                continue

            self.mode_transition = self.display.mode_transition = transition
            if not transition.active:
                if now < transition.start_time:
                    return False
                if now >= transition.end_time:
                    transition.done = True
                    self.set_mode(transition.target_mode, automatic=True)
                    continue
                if hasattr(self.controller, "check_section_end"):
                    self.controller.check_section_end(now)
                # let eject animation happen before transition to rhythm mode
                if getattr(self.controller, "in_flight", False):
                    return False
                self.display.begin_mode_transition()

            if now >= transition.end_time:
                transition.active = False
                transition.done = True
                # switch controllers when the first new platform/rail arrives
                self.set_mode(transition.target_mode, automatic=True)
                if transition.target_mode == "rhythm":
                    self.display.set_player_height(transition.target_item[2])
                return False
            self.display.on_update(now)
            self.update_hud(now)
            return True
        return False

    def reset_controller(self, now):
        self.display.landing_zoom = False
        self.display.zoom_time = -1
        if self.controller is self.preview:
            self.controller.reset(now)
        else:
            self.controller.reset()
            solo = self.display.solo
            if self.display.mode == "melody" and solo.is_active(now):
                idx = max(0, bisect_left([note[0] for note in self.pitches], solo.start_time) - 1)
                self.display.set_player_pitch(self.pitches[idx][2])

    # count in
    def start_count_in(self):
        solo = self.display.solo
        solo.set_input()
        solo.noteoff()
        solo.count_time = max(0, self.get_time() - solo.get_transition_start())

    def cancel_count_in(self):
        if self.display.solo.count_time is None:
            return False
        self.display.solo.count_time = None
        return True

    def get_time(self):
        now = self.audio_ctrl.get_time() if self.audio_ctrl else self.clock.get_time()
        return min(now, self.song.duration)

    def seek(self, now):
        self.last_points = self.game_logic.points
        self.penalty_time = None
        self.feedback_time = None
        self.game_logic.feedback = None
        self.flash_color.a = self.penalty_label.color[3] = 0
        self.cancel_count_in()
        self.display.environment_enabled = True
        self.display.environment_start_mode = self.display.mode
        self.display.update_scene()
        for transition in self.display.mode_transitions:
            transition.reset()
        self.mode_transition = self.display.mode_transition = self.display.mode_transitions[0]
        now = max(0, min(now, self.song.duration))
        self.display.solo.reset(now)
        self.clock.set_time(now)
        self.display.set_solo(None)
        self.reset_controller(now)
        self.display.on_update(now)
        if self.audio_ctrl:
            self.audio_ctrl.set_time(now)

    def on_key_down(self, keycode, modifiers):
        # keyboard (non ui) inputs
        # we can remove these cus ig its more jank than ui
        # i j started with these before ui and didn't wanna remove just in case
        kc = keycode[1]

        if kc == "escape":
            self.switch_to("home")
            Screen.globals.uploaded = False
        elif kc == "p":
            self.clock.toggle()
        elif kc == "r":
            # restart
            self.game_logic.reset_points()
            self.set_mode(self.initial_mode)
            self.seek(self.controller.get_start_time(self.display.mode))
            self.clock.start()

        # animation only during transition
        elif (not self.mode_transition.active and self.display.solo.count_time is None and not self.clock.is_paused()
              and hasattr(self.controller, "on_key_down")):
            if kc in ("up", "down", "spacebar") and self.display.zoom_enabled:
                self.display.on_press(self.get_time())
            solo = self.display.solo
            if self.display.mode == "melody" and solo.is_active(self.get_time()):
                if kc == "up":
                    self.display.set_solo_input(up=True, down=solo.down)
                elif kc == "down":
                    self.display.set_solo_input(up=solo.up, down=True)
            else:
                self.controller.on_key_down(keycode, self.get_time())

    def on_key_up(self, keycode):
        solo = self.display.solo
        if keycode[1] == "up":
            self.display.set_solo_input(up=False, down=solo.down)
            self.game_logic.points += 123
        elif keycode[1] == "down":
            self.display.set_solo_input(up=solo.up, down=False)
            self.game_logic.points += 123
        if hasattr(self.controller, "on_key_up"):
            self.controller.on_key_up(keycode)

    def on_resize(self, win_size):
        self.display.on_resize(win_size)
        w, h = win_size
        self.flash.size = win_size
        margin = min(metrics.dp(20), h * 0.025)
        header_height = min(metrics.dp(104), h * 0.14)
        self.score_label.size = (w * 0.34, header_height)
        self.score_label.pos = (w * 0.33, h - margin - header_height)
        self.score_label.font_size = min(metrics.sp(72), header_height * 0.82)
        self.penalty_label.font_size = self.score_label.font_size * (0.55 if self.feedback_time is not None else 0.7)
        self.penalty_label.size = (self.score_label.width, self.score_label.font_size * 0.85)
        self.penalty_label.center_x = w / 2
        self.penalty_label.top = self.score_label.y
        self.status_label.size = (w * 0.4, min(metrics.dp(28), h * 0.045))
        self.status_label.center_x = w / 2
        self.status_label.top = self.penalty_label.y
        self.status_label.font_size = min(metrics.sp(14), self.status_label.height * 0.6)
        self.info.size = (w * 0.3, header_height + self.status_label.height)
        self.info.pos = (w - margin - self.info.width, h - margin - self.info.height)
        self.info.font_size = min(metrics.sp(16), w * 0.018)
        for label in (self.score_label, self.penalty_label, self.status_label, self.info):
            label.text_size = label.size
        self.home_button.size = (min(metrics.dp(90), w * 0.18), min(metrics.dp(36), h * 0.07))
        self.home_button.pos = (margin, h - margin - self.home_button.height)
        self.home_button.font_size = min(metrics.sp(16), self.home_button.height * 0.45)

    def update_hud(self, now, status=None):
        if self.game_logic.feedback is not None:
            self.penalty_label.text = self.game_logic.feedback
            self.feedback_time = now
            # random color options to make it a lil more colorful LOL idk if the colors r gonna confuse ppl tho
            self.penalty_label.color = (*choice(((1, 0.75, 0.82), (0.75, 0.85, 1), (0.8, 1, 0.8), (0.88, 0.8, 1), (1, 0.9, 0.7))), 1)
            self.game_logic.feedback = None
        if self.game_logic.points < self.last_points:
            self.penalty_time = now
            self.feedback_time = None
            self.penalty_label.text = "-1000"
        self.last_points = self.game_logic.points
        fade = max(0, 1 - (now - self.penalty_time) / 0.65) if self.penalty_time is not None else 0
        self.flash_color.a = 0.22 * fade
        if self.feedback_time is not None:
            word_fade = max(0, 1 - (now - self.feedback_time) / 0.8)
            self.penalty_label.color[3] = word_fade
            self.penalty_label.font_size = self.score_label.font_size * 0.55
        else:
            self.penalty_label.color = (1, 0.3, 0.3, fade)
            self.penalty_label.font_size = self.score_label.font_size * 0.7
        self.score_label.text = str(int(self.game_logic.points))
        self.info.text = f"[b]{Screen.globals.level_title}[/b]\n{DIFFICULTIES[Screen.globals.difficulty - 1]}"
        if self.clock.is_paused():
            status = "PAUSED"
        self.status_label.text = status or ""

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
        # no controller action allowed during transition
        if self.update_mode_transition(now):
            return
        # transition between solo and not solo
        solo = self.display.solo
        if self.display.mode == "melody" and solo.is_transition(now):
            if solo.count_time is None:
                self.start_count_in()
            solo.count_time = max(0, now - solo.get_transition_start())
            self.display.on_update(now)
            self.update_hud(now)
            return
        elif solo.count_time is not None or (self.display.views["melody"].solo_active
                                             and not solo.is_active(now)):
            self.cancel_count_in()
            self.display.set_solo(None)
            self.reset_controller(now)
        if now >= self.song.duration:
            self.clock.stop()
            self.clock.set_time(self.song.duration)
            if self.audio_ctrl:
                self.audio_ctrl.stop()
        # okay so this is just doing the preview/demo calls
        # probably relevant to lauren because u woudl replace the preview logic with game logic
        # yes ma'am
        solo_active = self.display.mode == "melody" and solo.is_active(now)
        if not self.clock.is_paused() and not solo_active:
            self.controller.on_update(now)

        if getattr(self.controller, "game_over", False):
            Screen.globals.score = self.game_logic.points
            self.clock.stop()
            if self.audio_ctrl:
                self.audio_ctrl.stop()
            self.manager.switch_to("game_over")
            return

        elif self.game_logic.game_win:
            Screen.globals.score = self.game_logic.points
            self.clock.stop()
            if self.audio_ctrl:
                self.audio_ctrl.stop()
            self.manager.switch_to("win")
            return

        self.display.on_update(now)

        self.update_hud(now)

    def on_close(self):
        if self.audio_ctrl:
            self.audio_ctrl.stop()








# lose screen
class EndScreen(Screen):
    def __init__(self, text, **kwargs):
        super().__init__(**kwargs)
        self.title = text
        self.canvas.add(Color(*BG_COLOR))
        self.background = Rectangle()
        self.canvas.add(self.background)
        self.message = Label(
            text=self.title, font_name=HEADING_FONT, font_size=metrics.sp(46),
            color=TEXT_COLOR, halign="center", valign="middle",
        )
        self.add_widget(self.message)
        self.on_resize(Window.size)
        Screen.globals.uploaded = False

    def on_enter(self):
        self.message.text = f"{self.title}\nScore: {int(Screen.globals.score)}"

    def on_resize(self, win_size):
        self.background.size = win_size
        self.message.pos = (0, 0)
        self.message.size = win_size
        self.message.text_size = win_size

    def on_key_down(self, keycode, modifiers):
        if keycode[1] == "escape":
            self.switch_to("home")

class MainWidget(ScreenManager):
    def __init__(self, filepath=DEFAULT_MIDI, mode="rhythm", audio=True, start=None):
        # esc button is used to go to home and not fully exit
        Config.set("kivy", "exit_on_escape", "0")

        super().__init__(globals=Globals(filepath, mode, audio, start))
        self.starting_level = False
        self.home = HomeScreen(name="home")
        self.level_select = LevelSelectScreen(name="level_select")
        self.game = GameScreen(name="game")

        self.add_screen(self.home)
        self.add_screen(HelpScreen(name="help"))
        self.add_screen(MIDIUploadScreen(name = "upload"))
        self.add_screen(MIDIModeSelect(name = "mode_select"))
        self.add_screen(MIDITrackSelect(name = "track_select"))
        self.add_screen(self.level_select)
        self.add_screen(self.game)
        self.add_screen(EndScreen(f"You Win!", name="win"))
        self.add_screen(EndScreen("Game Over :(", name="game_over"))

    def start_level(self):
        if self.cur_screen is not self.level_select or self.starting_level:
            return
        self.starting_level = True
        if not Screen.globals.load_level():
            self.starting_level = False
            return
        self.game.load_level()
        self.switch_to("game")

    def on_key_down(self, keycode, modifiers):
        # six seven
        # eventually will remove this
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
