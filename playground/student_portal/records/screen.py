"""The virtual screen of the container: its size and the zoom of the browser on it.

Lists, calendars and message boxes are windows of their own, and Chromium keeps each of them on the screen. So the screen
is made exactly as large as the picture. A picture that only cuts a part out of a larger screen would lose half of them.
Both libraries come with Chromium and x11vnc, so this needs no other program.
"""

import ctypes as c
import time

SCREEN = b':71'
# The largest picture. Xvfb can only shrink below the size it started with.
LARGEST = (1280, 1250)
CONTROL, PLUS, ZERO = 0xFFE3, 0x3D, 0x30


class Mode(c.Structure):
	_fields_ = [
		('id', c.c_ulong),
		('width', c.c_uint),
		('height', c.c_uint),
		('clock', c.c_ulong),
		('h_start', c.c_uint),
		('h_end', c.c_uint),
		('h_total', c.c_uint),
		('h_skew', c.c_uint),
		('v_start', c.c_uint),
		('v_end', c.c_uint),
		('v_total', c.c_uint),
		('name', c.c_char_p),
		('name_length', c.c_uint),
		('flags', c.c_ulong),
	]


class Resources(c.Structure):
	_fields_ = [
		('time', c.c_ulong),
		('config_time', c.c_ulong),
		('crtc_count', c.c_int),
		('crtcs', c.POINTER(c.c_ulong)),
		('output_count', c.c_int),
		('outputs', c.POINTER(c.c_ulong)),
		('mode_count', c.c_int),
		('modes', c.POINTER(Mode)),
	]


# Without this, one refused request would end the whole worker.
_refused = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_void_p)(lambda *_: 0)


class Display:
	"""One short connection to the X server."""

	def __enter__(self):
		self.x = c.CDLL('libX11.so.6')
		self.x.XOpenDisplay.restype = c.c_void_p
		self.x.XDefaultRootWindow.restype = c.c_ulong
		self.x.XSetErrorHandler(_refused)
		handle = self.x.XOpenDisplay(SCREEN)
		if not handle:
			raise RuntimeError('Display unavailable')
		self.handle = c.c_void_p(handle)
		self.root = c.c_ulong(self.x.XDefaultRootWindow(self.handle))
		return self

	def __exit__(self, *_):
		self.x.XCloseDisplay(self.handle)

	def size(self):
		return self.x.XDisplayWidth(self.handle, 0), self.x.XDisplayHeight(self.handle, 0)

	def settle(self):
		self.x.XSync(self.handle, 0)


def resize(width: int, height: int):
	"""Make the screen exactly this large. Whatever is open on it stays as it is."""
	with Display() as display:
		randr = c.CDLL('libXrandr.so.2')
		randr.XRRGetScreenResources.restype = c.POINTER(Resources)
		randr.XRRCreateMode.restype = c.c_ulong
		found = randr.XRRGetScreenResources(display.handle, display.root)
		held = found.contents
		crtc, output = c.c_ulong(held.crtcs[0]), c.c_ulong(held.outputs[0])
		known = {(held.modes[i].width, held.modes[i].height): held.modes[i].id for i in range(held.mode_count)}
		mode = known.get((width, height))
		if mode is None:
			name = f'{width}x{height}'.encode()
			wanted = Mode(0, width, height, 60 * width * height, *([width] * 3), 0, *([height] * 3), name, len(name), 0)
			mode = randr.XRRCreateMode(display.handle, display.root, c.byref(wanted))
			randr.XRRAddOutputMode(display.handle, output, c.c_ulong(mode))

		def show(mode, outputs):
			now, none = c.c_ulong(0), c.c_ulong(0)
			listed = (c.c_ulong * len(outputs))(*outputs)
			return randr.XRRSetCrtcConfig(
				display.handle, found, crtc, now, 0, 0, c.c_ulong(mode) if mode else none, 1, listed, len(outputs)
			)

		# A screen can only shrink while nothing is drawn beyond its new edge.
		show(0, [])
		randr.XRRSetScreenSize(display.handle, display.root, width, height, width * 254 // 960, height * 254 // 960)
		refused = show(mode, [output.value])
		display.settle()
		randr.XRRFreeScreenResources(found)
	with Display() as display:
		# A connection only knows the size from when it was opened.
		if refused or display.size() != (width, height):
			raise RuntimeError('Display unavailable')


def zoom(steps: int):
	"""Set Chromium's own zoom, with the keys a person would press. Its lists and calendars grow with the page."""
	with Display() as display:
		keys = c.CDLL('libXtst.so.6')

		def code(symbol):
			return display.x.XKeysymToKeycode(display.handle, c.c_ulong(symbol))

		for symbol in (ZERO, *[PLUS] * steps):
			for key, down in ((CONTROL, 1), (symbol, 1), (symbol, 0), (CONTROL, 0)):
				keys.XTestFakeKeyEvent(display.handle, code(key), down, c.c_ulong(0))
			display.settle()
			time.sleep(0.02)
