"""Format detection from bytes, and ZIP handling. Runs before any parser so that no parser sees a file it would misjudge
(kordoc reads a plain ZIP as HWPX and an encrypted DOCX as an unknown OLE2 file)."""

import io
import struct
import zipfile
import zlib
from typing import Literal

from ._model import Aside, DocumentError, Format, Member

ZIP_MEMBERS = 200
ZIP_TOTAL = 200 * 1024 * 1024  # declared uncompressed bytes, all members
ZIP_RATIO = 100  # declared uncompressed / compressed, per member
RATIO_FLOOR = 1024 * 1024  # a small member can compress 1000 to 1 without being a threat
STEP = 1024 * 1024  # bytes unpacked at once while sizes are checked
OLE2 = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
IMAGE_MAGIC = (b'\x89PNG', b'\xff\xd8\xff', b'GIF8', b'BM')
BY_EXTENSION: dict[str, Format] = {
	'pdf': 'pdf', 'hwp': 'hwp', 'hwpx': 'hwpx', 'docx': 'docx', 'xlsx': 'xlsx', 'xlsm': 'xlsx',
	'pptx': 'pptx', 'pptm': 'pptx', 'ppsx': 'pptx',
	'png': 'image', 'jpg': 'image', 'jpeg': 'image', 'gif': 'image', 'bmp': 'image', 'webp': 'image',
}  # fmt: skip
LEGACY = {'doc': 'Word 97-2003', 'xls': 'Excel 97-2003', 'ppt': 'PowerPoint 97-2003', 'odt': 'OpenDocument'}
SAVE_AS = 'ask for a PDF, or open it in Word, Excel, PowerPoint or Hancom Office and save it as DOCX, XLSX, PPTX, HWPX or PDF'
HTML_PAGE = 'this is an HTML page, not a document (often a login or error page): open the page in the browser instead'


def _utf16(name: str) -> bytes:
	return name.encode('utf-16-le')


def detect(raw: bytes) -> Format | Literal['zip']:
	"""Decide the format from magic bytes and container contents.

	- An outer file signature takes precedence over a PDF header inside the first 1 KB.
	- OLE2 stores stream names in UTF-16LE, so a byte search for a name is exact enough without olefile. 'EncryptionInfo'
	  or 'EncryptedPackage' is a password-protected DOCX, XLSX or PPTX; 'FileHeader' is HWP 5; 'WordDocument', 'Workbook' and
	  'PowerPoint Document' are legacy Office files, which are not read.
	- 'HWP Document File' at the start is HWP 3.
	- ZIP: declared sizes are checked first. A 'mimetype' of application/hwp+zip is HWPX; [Content_Types].xml with
	  word/document.xml is DOCX, with xl/workbook.xml is XLSX and with ppt/presentation.xml is PPTX; anything else is an
	  archive, one level deep.
	- PNG, JPEG, GIF, BMP and WebP are images.
	- Anything else is unsupported, saying what the bytes look like.
	"""
	if not raw:
		raise DocumentError('unsupported', 'the download is empty: the server sent no file; fetch it again')
	if raw.startswith(OLE2):
		return _ole2(raw)
	if raw.startswith(b'HWP Document File'):
		return 'hwp'
	if raw.startswith((b'PK\x03\x04', b'PK\x05\x06')):
		return _zip(raw)
	if raw.startswith(IMAGE_MAGIC) or (raw[:4] == b'RIFF' and raw[8:12] == b'WEBP'):
		return 'image'
	# A ZIP's first uncompressed entry can put its own PDF header just after the ZIP header.
	if b'%PDF-' in raw[:1024]:
		return 'pdf'
	raise DocumentError('unsupported', _look(raw))


def _ole2(raw: bytes) -> Format:
	if _utf16('EncryptionInfo') in raw or _utf16('EncryptedPackage') in raw:
		raise DocumentError(
			'encrypted', 'this DOCX, XLSX or PPTX is password-protected and the password is not known; use another source for it'
		)
	if _utf16('FileHeader') in raw:
		return 'hwp'
	for stream, what in (('WordDocument', 'Word'), ('Workbook', 'Excel'), ('PowerPoint Document', 'PowerPoint')):
		if _utf16(stream) in raw:
			raise DocumentError('unsupported', f'this is a legacy {what} 97-2003 file, which is not read: {SAVE_AS}')
	raise DocumentError('unsupported', 'this is an OLE2 container of a kind that is not read (not HWP, DOCX, XLSX or PPTX)')


def _zip(raw: bytes) -> Format | Literal['zip']:
	try:
		zf = zipfile.ZipFile(io.BytesIO(raw))
	except (zipfile.BadZipFile, OSError, ValueError) as e:
		raise DocumentError('malformed', f'the ZIP container is damaged or cut short ({e}); download the file again') from None
	with zf:
		infos = zf.infolist()
		check_limits(infos)
		names = {i.filename for i in infos}
		if '[Content_Types].xml' in names or 'mimetype' in names:
			_check_sizes(raw, infos)
		if 'mimetype' in names:
			kind = zf.read('mimetype')[:100]
			if kind.startswith(b'application/hwp+zip'):
				return 'hwpx'
			if kind.startswith(b'application/vnd.oasis.opendocument'):
				raise DocumentError('unsupported', f'this is an OpenDocument file, which is not read: {SAVE_AS}')
		if '[Content_Types].xml' in names:
			if 'word/document.xml' in names:
				return 'docx'
			if 'xl/workbook.xml' in names:
				return 'xlsx'
			if 'ppt/presentation.xml' in names:
				return 'pptx'
			what = 'PowerPoint' if any(n.startswith('ppt/') for n in names) else 'Office'
			raise DocumentError('unsupported', f'this is a {what} file of a kind that is not read: {SAVE_AS}')
	return 'zip'


def check_limits(infos: list[zipfile.ZipInfo]) -> None:
	"""Declared sizes against ZIP_TOTAL and ZIP_RATIO. A lying header is caught by _check_sizes, or where members are read."""
	if sum(i.file_size for i in infos) > ZIP_TOTAL:
		raise DocumentError('limit', f'the ZIP would expand to more than {ZIP_TOTAL // 2**20} MB; it is not opened')
	for i in infos:
		if i.file_size > RATIO_FLOOR and i.file_size > ZIP_RATIO * max(i.compress_size, 1):
			raise DocumentError('limit', 'a file inside expands by more than 100 times (a ZIP bomb); it is not opened')


def _check_sizes(raw: bytes, infos: list[zipfile.ZipInfo]) -> None:
	"""Whether each member unpacks to what it declares. The libraries that read these files unpack up to 2 GB before they look."""
	for info in infos:
		if info.compress_type == zipfile.ZIP_STORED:
			continue
		if info.compress_type != zipfile.ZIP_DEFLATED:
			raise DocumentError('unsupported', f'the ZIP container uses a compression that is not read: {SAVE_AS}')
		# The data stands behind the member's own header, which ends with its name and an extra field.
		here = info.header_offset
		if not 0 <= here <= len(raw) - 30:
			raise DocumentError('malformed', 'the ZIP container is damaged or cut short; download the file again')
		name, extra = struct.unpack_from('<HH', raw, here + 26)
		start = here + 30 + name + extra
		unpacker, rest, size = zlib.decompressobj(-zlib.MAX_WBITS), raw[start : start + info.compress_size], 0
		while rest and not unpacker.eof and size <= info.file_size:
			try:
				size += len(unpacker.decompress(rest, STEP))
			except zlib.error:
				break  # a damaged member, which its reader reports if it is needed
			rest = unpacker.unconsumed_tail
		if size > info.file_size:
			raise DocumentError('limit', 'a file inside is larger than it says (a ZIP bomb); it is not opened')


def is_html(raw: bytes | str) -> bool:
	head = raw[:512]
	if isinstance(head, str):
		head = head.encode('utf-8')
	return head.lstrip(b'\xef\xbb\xbf \t\r\n').lower().startswith((b'<!doctype html', b'<html', b'<head', b'<body', b'<script'))


def _look(raw: bytes) -> str:
	head = raw[:512].lstrip(b'\xef\xbb\xbf \t\r\n').lower()
	if is_html(raw):
		return HTML_PAGE
	if head.startswith(b'<?xml') or head.startswith(b'{') or head.startswith(b'['):
		return 'this is XML or JSON text, not a document format that is read here'
	try:
		raw[:4096].decode('utf-8')
		return 'this is plain text, not a document format that is read here: its content is in the bytes themselves'
	except UnicodeDecodeError:
		return (
			f'unrecognized file type (starts with {raw[:8].hex()}); supported: PDF, HWP, HWPX, DOCX, XLSX, PPTX and ZIPs of them'
		)


def macro_note(raw: bytes, fmt: Format) -> str | None:
	"""HWP's Scripts/DefaultJScript is written by Hancom on every save, so it is not reported. No library used here runs scripts."""
	if fmt not in ('docx', 'xlsx', 'pptx'):
		return None
	with zipfile.ZipFile(io.BytesIO(raw)) as zf:
		if any(n.lower().endswith('vbaproject.bin') for n in zf.namelist()):
			return Aside('The file contains macros (VBA). They were not run and are not shown.')
	return None


def _name(info: zipfile.ZipInfo) -> str:
	"""Python decodes a name without the UTF-8 flag as cp437; BUFS archives store cp949 there."""
	if info.flag_bits & 0x800:
		return info.filename
	try:
		return info.filename.encode('cp437').decode('cp949')
	except (UnicodeEncodeError, UnicodeDecodeError):
		return info.filename


def _files(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
	return [
		i
		for i in zf.infolist()
		if not i.is_dir() and not i.filename.startswith('__MACOSX/') and not i.filename.endswith('.DS_Store')
	]


def list_members(raw: bytes) -> tuple[tuple[Member, ...], tuple[str, ...]]:
	"""List a ZIP's files without extracting. The format shown comes from the file name; opening checks the bytes."""
	with zipfile.ZipFile(io.BytesIO(raw)) as zf:
		infos = _files(zf)
	notes = []
	if len(infos) > ZIP_MEMBERS:
		notes.append(f'the ZIP holds {len(infos)} files; the first {ZIP_MEMBERS} are listed')
		infos = infos[:ZIP_MEMBERS]
	members = []
	for n, info in enumerate(infos):
		name = _name(info)
		ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
		fmt = BY_EXTENSION.get(ext)
		note = ''
		if ext == 'zip':
			note = 'a ZIP inside a ZIP is not opened (one level only)'
		elif ext in LEGACY:
			note = f'{LEGACY[ext]} files are not read: {SAVE_AS}'
		elif fmt is None:
			note = 'not a document type that is read here'
		if fmt and info.flag_bits & 0x1:
			fmt, note = None, 'the file is password-protected inside the ZIP'
		if fmt and info.file_size > RATIO_FLOOR and info.file_size > ZIP_RATIO * max(info.compress_size, 1):
			fmt, note = None, 'it expands by more than 100 times (a ZIP bomb) and is not opened'
		members.append(Member(n, name, info.file_size, fmt, note))
	return tuple(members), tuple(notes)


def member_bytes(raw: bytes, n: int, limit: int) -> bytes:
	"""The n-th listed file. Reads at most limit + 1 bytes, because a header can understate the size."""
	with zipfile.ZipFile(io.BytesIO(raw)) as zf:
		infos = _files(zf)[:ZIP_MEMBERS]
		try:
			with zf.open(infos[n]) as f:
				data = f.read(limit + 1)
		except (RuntimeError, zipfile.BadZipFile, NotImplementedError, OSError) as e:
			raise DocumentError('malformed', f'the file inside the ZIP cannot be read ({type(e).__name__})') from None
	if len(data) > limit:
		raise DocumentError('limit', f'the file inside the ZIP is over {limit // 2**20} MB')
	return data
