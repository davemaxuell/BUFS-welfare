"""Small Office files made in memory."""

import io
import zipfile

from PIL import Image


def png(width: int, height: int, color=(200, 30, 30)) -> bytes:
	out = io.BytesIO()
	Image.new('RGB', (width, height), color).save(out, 'PNG')
	return out.getvalue()


def zip_of(files: dict[str, bytes], method=zipfile.ZIP_DEFLATED) -> bytes:
	out = io.BytesIO()
	with zipfile.ZipFile(out, 'w', method) as z:
		for name, data in files.items():
			z.writestr(name, data)
	return out.getvalue()


# ---------- PowerPoint ----------

DRAWING = (
	'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
	'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
	'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
)


def rels(*targets: tuple[str, str]) -> str:
	rows = ''.join(
		f'<Relationship Id="rId{i}" Type="http://x/{kind}" Target="{target}"/>' for i, (kind, target) in enumerate(targets, 1)
	)
	return f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rows}</Relationships>'


def box(words: str | list[str], x=0, y: int | None = 0, ph: str = '') -> str:
	paragraphs = ''.join(f'<a:p><a:r><a:t>{w}</a:t></a:r></a:p>' for w in ([words] if isinstance(words, str) else words))
	holder = f'<p:ph type="{ph}"/>' if ph else ''
	place = '' if y is None else f'<a:xfrm><a:off x="{x}" y="{y}"/></a:xfrm>'
	return f'<p:sp><p:nvSpPr><p:nvPr>{holder}</p:nvPr></p:nvSpPr><p:spPr>{place}</p:spPr><p:txBody>{paragraphs}</p:txBody></p:sp>'


def pic(rid: str) -> str:
	return f'<p:pic><p:blipFill><a:blip r:embed="{rid}"/></p:blipFill><p:spPr/></p:pic>'


def slide_xml(*shapes: str, show: bool = True, root='sld') -> str:
	hidden = '' if show else ' show="0"'
	return f'<p:{root} {DRAWING}{hidden}><p:cSld><p:spTree>{"".join(shapes)}</p:spTree></p:cSld></p:{root}>'


def deck(*slides: tuple[str, list[tuple[str, str]]], extra: dict[str, bytes | str] | None = None) -> bytes:
	# The files are numbered backwards, so that only the presentation's own list gives the order.
	names = [f'slide{len(slides) - i}.xml' for i in range(len(slides))]
	ids = ''.join(f'<p:sldId id="{256 + i}" r:id="rId{i + 1}"/>' for i in range(len(slides)))
	files = {
		'[Content_Types].xml': '<Types/>',
		'ppt/presentation.xml': f'<p:presentation {DRAWING}><p:sldIdLst>{ids}</p:sldIdLst></p:presentation>',
		'ppt/_rels/presentation.xml.rels': rels(*(('slide', f'slides/{name}') for name in names)),
	}
	for name, (xml, targets) in zip(names, slides):
		files[f'ppt/slides/{name}'] = xml
		files[f'ppt/slides/_rels/{name}.rels'] = rels(*targets)
	files |= extra or {}
	return zip_of({name: data.encode() if isinstance(data, str) else data for name, data in files.items()})
