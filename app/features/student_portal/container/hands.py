"""The student's hands on the private display. Everything they press goes through here, in one stream and in order.

x11vnc only shows the picture. On its own it types nothing but the 105 keys of a keyboard: a Korean syllable has no key,
and after about a dozen new ones it silently drops the rest. So the keys and the pointer are pressed here. A symbol without
a key borrows a spare one, and the browser confirms that it knows the new map before the key goes down.

Nothing that passes is kept, logged or told to anyone. It runs beside the worker, which never sees what is typed.

	python -m app.features.student_portal.container.hands
"""

import contextlib
import ctypes as c
import os
import socket
import subprocess
import threading
import time

PORT = 5900
# Key codes that Chromium has no name for, so borrowing them presses nothing else. Others go back a page or open a program.
# fmt: off
SPARE = (
	120, 147, 149, 154, 155, 156, 157, 159, 161, 162, 168, 177, 178, 183, 184, 204, 205, 206, 207, 210, 211, 217, 219, 221,
	222, 224, 226, 227, 228, 229, 230, 236, 243, 244, 245, 247, 248, 250, 251, 252, 253, 254, 255,
)
# fmt: on
SHIFT, CONTROL = 0xFFE1, 0xFFE3
SHIFTS, CONTROLS = (SHIFT, 0xFFE2), (CONTROL, 0xFFE4)
BACKSPACE, TAB, RETURN, ESCAPE, DELETE = 0xFF08, 0xFF09, 0xFF0D, 0xFF1B, 0xFFFF
HOME, LEFT, UP, RIGHT, DOWN, PAGE_UP, PAGE_DOWN, END = range(0xFF50, 0xFF58)
KEYS = (BACKSPACE, TAB, RETURN, ESCAPE, DELETE, HOME, LEFT, UP, RIGHT, DOWN, PAGE_UP, PAGE_DOWN, END)
# The keys of a number pad mean what is printed on them.
PAD = {0xFF8D: RETURN, 0xFF9F: DELETE, 0xFF80: 0x20, 0xFFBD: ord('=')}
PAD |= dict(zip(range(0xFF95, 0xFF9D), (HOME, LEFT, UP, RIGHT, DOWN, PAGE_UP, PAGE_DOWN, END)))
PAD |= {symbol: symbol - 0xFF80 for symbol in range(0xFFAA, 0xFFBA)}
# Control edits text and does nothing else here. No new window, no address bar, no clipboard.
EDITS = (*map(ord, 'azy'), BACKSPACE, DELETE, HOME, END, LEFT, RIGHT)
# How long each message of the viewer is, by its first byte. 2, 6 and 248 say it themselves.
LENGTHS = {0: 20, 2: 4, 3: 10, 4: 8, 5: 6, 6: 8, 150: 10, 248: 9}
SHOWS = (0, 2, 3, 150, 248)


class Message(c.Structure):
	_fields_ = [
		('type', c.c_int),
		('serial', c.c_ulong),
		('send_event', c.c_int),
		('display', c.c_void_p),
		('window', c.c_ulong),
		('kind', c.c_ulong),
		('format', c.c_int),
		('data', c.c_long * 5),
		('rest', c.c_long * 24),
	]


class Hands:
	"""One keyboard and one pointer on the display."""

	def __init__(self):
		self.x, self.test = c.CDLL('libX11.so.6'), c.CDLL('libXtst.so.6')
		x = self.x
		x.XOpenDisplay.restype = c.c_void_p
		x.XInternAtom.restype = x.XDefaultRootWindow.restype = c.c_ulong
		x.XGetKeyboardMapping.restype = c.POINTER(c.c_ulong)
		if not (display := x.XOpenDisplay(None)):
			raise RuntimeError('Display unavailable')
		self.display = c.c_void_p(display)
		# A window that closes between two calls is no reason to end the whole program, which is what Xlib does by itself.
		self.go_on = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_void_p)(lambda display, error: 0)
		x.XSetErrorHandler(self.go_on)
		width_of_row = c.c_int()
		table = x.XGetKeyboardMapping(self.display, c.c_ubyte(8), 248, c.byref(width_of_row))
		# Where each symbol is on the keyboard, as (key code, with Shift).
		self.places: dict[int, tuple[int, bool]] = {}
		for code in range(8, 256):
			for level in (0, 1):
				if code not in SPARE and (symbol := table[(code - 8) * width_of_row.value + level]):
					self.places.setdefault(symbol, (code, bool(level)))
		self.lent = dict.fromkeys(SPARE)
		self.protocols = x.XInternAtom(self.display, b'WM_PROTOCOLS', 0)
		self.ping = x.XInternAtom(self.display, b'_NET_WM_PING', 0)
		# The answers to a ping go to the root window.
		x.XSelectInput(self.display, c.c_ulong(x.XDefaultRootWindow(self.display)), c.c_long(1 << 19))
		self.asked = 0
		self.held = set()
		self.shift = self.control = False

	def sync(self):
		self.x.XSync(self.display, 0)

	def settle(self):
		"""Return once the browser has dealt with everything pressed so far. Its windows answer pings in the order of events."""
		focused, how = c.c_ulong(), c.c_int()
		until = time.monotonic() + 5
		while time.monotonic() < until:
			self.x.XGetInputFocus(self.display, c.byref(focused), c.byref(how))
			if focused.value > 1:
				self.asked += 1
				told = Message(type=33, send_event=1, window=focused.value, kind=self.protocols, format=32)
				told.data[0], told.data[1], told.data[2] = self.ping, self.asked, focused.value
				self.x.XSendEvent(self.display, focused, 0, c.c_long(0), c.byref(told))
				self.sync()
				if self._answered(min(until, time.monotonic() + 1)):
					return
			time.sleep(0.01)
		# Typing on would put wrong characters in the form. Ending the connection shows the student that it stopped.
		raise TimeoutError

	def _answered(self, until):
		heard = Message()
		while time.monotonic() < until:
			while self.x.XPending(self.display):
				self.x.XNextEvent(self.display, c.byref(heard))
				if heard.type == 33 and heard.kind == self.protocols and heard.data[1] == self.asked:
					return True
			time.sleep(0.0005)
		return False

	def lend(self, symbols: list[int]):
		"""Give each of these symbols a spare key. A key that is still being read keeps its meaning until then."""
		self.settle()
		free = [code for code, symbol in self.lent.items() if symbol not in symbols]
		for symbol in symbols:
			if symbol not in self.places:
				code = free.pop(0)
				self.places.pop(self.lent.pop(code), None)
				self.lent[code], self.places[symbol] = symbol, (code, False)
				self.x.XChangeKeyboardMapping(self.display, code, 2, (c.c_ulong * 2)(symbol, symbol), 1)
		self.sync()
		# The browser hears of the new map on a second connection, which it has served by its second answer.
		self.settle()
		self.settle()

	def _press(self, code, down):
		self.test.XTestFakeKeyEvent(self.display, code, down, c.c_ulong(0))

	def tap(self, symbol, shift=False, control=False):
		code, shifted = self.places[symbol]
		around = [self.places[key][0] for key, on in ((CONTROL, control), (SHIFT, shift or shifted)) if on]
		for key in around:
			self._press(key, 1)
		self._press(code, 1)
		self._press(code, 0)
		for key in reversed(around):
			self._press(key, 0)

	def type(self, presses: list[tuple[int, bool]]):
		"""Take (key symbol, down) in order. A key counts when it goes down, so a lost release can never hold one."""
		wanted = []
		for symbol, down in presses:
			if symbol in SHIFTS:
				self.shift = down
			elif symbol in CONTROLS:
				self.control = down
			elif down:
				symbol = PAD.get(symbol, symbol)
				character = 0x20 <= symbol <= 0x7E or 0xA0 <= symbol <= 0xFF or 0x01000100 <= symbol <= 0x0110FFFF
				if symbol in KEYS or character:
					wanted.append((symbol, self.shift and not character, self.control))
		wanted = [press for press in wanted if not press[2] or press[0] in EDITS]
		for at, (symbol, shift, control) in enumerate(wanted):
			if symbol not in self.places:
				# As many of the next ones as there are spare keys, so a long text asks the browser only a few times.
				borrowed = set(self.lent.values())
				ahead = dict.fromkeys(s for s, _, _ in wanted[at:] if s not in self.places or s in borrowed)
				self.lend(list(ahead)[: len(SPARE)])
			self.tap(symbol, shift, control)
		self.sync()

	def point(self, buttons: int, x: int, y: int):
		# The picture is the whole screen (screen.py), whose edges hold the pointer back.
		self.test.XTestFakeMotionEvent(self.display, -1, x, y, c.c_ulong(0))
		# Every mouse button is the left one: no menu of the browser and no pasting. The wheel stays.
		held = {1} if buttons & 0b111 else set()
		held |= {button for button in (4, 5, 6, 7) if buttons >> (button - 1) & 1}
		for button in sorted(self.held ^ held):
			self.test.XTestFakeButtonEvent(self.display, button, int(button in held), c.c_ulong(0))
		self.held = held
		self.sync()

	def let_go(self):
		for button in self.held:
			self.test.XTestFakeButtonEvent(self.display, button, 0, c.c_ulong(0))
		self.held, self.shift, self.control = set(), False, False
		self.sync()


class Stream:
	"""What the viewer sends, one message at a time."""

	def __init__(self, viewer):
		self.viewer, self.held = viewer, bytearray()

	def take(self, size: int) -> bytes:
		while len(self.held) < size:
			if not (more := self.viewer.recv(65536)):
				raise ConnectionError
			self.held += more
		taken = bytes(self.held[:size])
		del self.held[:size]
		return taken

	def message(self) -> bytes:
		kind = self.take(1)
		# An unknown message has an unknown end, so nothing after it could be trusted.
		if kind[0] not in LENGTHS:
			raise ConnectionError
		head = kind + self.take(LENGTHS[kind[0]] - 1)
		if kind[0] == 2:
			return head + self.take(4 * int.from_bytes(head[2:4]))
		if kind[0] == 248:
			return head + self.take(head[8])
		if kind[0] == 6:
			# Clipboards stay apart. This one is not even held in full.
			left = abs(int.from_bytes(head[4:8], signed=True))
			while left:
				left -= len(self.take(min(left, 65536)))
		return head

	def key_waits(self) -> bool:
		return len(self.held) >= 8 and self.held[0] == 4


def serve(viewer, picture, hands: Hands):
	def show():
		try:
			while seen := picture.recv(65536):
				viewer.sendall(seen)
		except OSError:
			pass
		finally:
			with contextlib.suppress(OSError):
				viewer.shutdown(socket.SHUT_RDWR)

	threading.Thread(target=show, daemon=True).start()
	stream = Stream(viewer)
	# The version, the kind of sign-in (none) and whether to share.
	for size in (12, 1, 1):
		picture.sendall(stream.take(size))
	while True:
		message = stream.message()
		if message[0] in SHOWS:
			picture.sendall(message)
		elif message[0] == 5:
			hands.point(message[1], int.from_bytes(message[2:4]), int.from_bytes(message[4:6]))
		elif message[0] == 4:
			keys = [message]
			while stream.key_waits():
				keys.append(stream.message())
			hands.type([(int.from_bytes(key[4:8]), key[1] != 0) for key in keys])


def picture_of():
	"""x11vnc for one viewer. It has no port, takes no input, and ends when its line does."""
	ours, theirs = socket.socketpair()
	# It hears of no key and no pointer, so it would take the student for idle and doze. -nonap keeps the picture quick.
	command = (
		'x11vnc -norc -inetd -viewonly -noclipboard -nosetclipboard -noprimary -nosetprimary '
		# It follows when the screen takes another size.
		'-noxdamage -nonap -wait 10 -defer 5 -quiet -xrandr newfbsize'
	)
	# Without a window manager it shows nothing but an arrow, unless told that it may ask for the real pointer. The viewer
	# opens the keyboard of a phone where the pointer is the one for text.
	allowed = {**os.environ, 'X11VNC_AVOID_WINDOWS': 'never'}
	process = subprocess.Popen(command.split(), stdin=theirs, stdout=theirs, stderr=subprocess.DEVNULL, env=allowed)
	theirs.close()
	return ours, process


def main():
	hands = Hands()
	with socket.create_server(('127.0.0.1', PORT), backlog=1) as door:
		while True:
			viewer, _ = door.accept()
			viewer.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
			picture, process = picture_of()
			with viewer, picture, contextlib.suppress(OSError):
				serve(viewer, picture, hands)
			process.kill()
			process.wait()
			hands.let_go()


if __name__ == '__main__':
	main()
