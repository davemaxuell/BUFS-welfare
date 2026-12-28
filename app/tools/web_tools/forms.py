"""A site's own search boxes, and the URL a GET search form would open for a query."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlencode, urlsplit, urlunsplit

from lxml.html import HtmlElement
from w3lib.encoding import resolve_encoding

from .errors import PageError
from .links import absolute, clean, hidden

TEXT_TYPES = frozenset({'', 'text', 'search'})
NOT_SEARCH_TYPES = frozenset({'password', 'file', 'email', 'tel'})
NOT_SUBMITTED_TYPES = frozenset({'submit', 'button', 'image', 'reset'})


@dataclass(frozen=True)
class SearchForm:
	"""A form with one text box. fields lists what it submits, in order, with the text box's value left empty."""

	label: str
	method: Literal['get', 'post', 'script']
	action: str
	field: str
	fields: tuple[tuple[str, str], ...]
	choices: Mapping[str, tuple[tuple[str, str], ...]]
	charset: str

	def url(self, query: str, **values: str) -> str:
		"""The results URL for query, as the browser would build it. values replace other fields, e.g. sfl='wr_subject'."""
		if self.method != 'get':
			how = 'sends its query by POST' if self.method == 'post' else 'is run by page script'
			raise PageError('needs_browser', self.action, f'this search {how}: type into the box in the browser and press Enter')
		pending = dict(values)
		pairs = [(n, query if n == self.field else pending.pop(n) if n in pending else v) for n, v in self.fields]
		pairs += pending.items()
		# A GET form replaces the action's query string, in the page's character set (cp949 on older Korean sites).
		encoded = urlencode(pairs, encoding=self.charset, errors='xmlcharrefreplace')
		return urlunsplit(urlsplit(self.action)._replace(query=encoded, fragment=''))

	def __repr__(self) -> str:
		options = '; '.join(
			f'{name}: ' + ', '.join(v if v == label else f'{v}={label}' for v, label in pairs[:8])
			for name, pairs in self.choices.items()
		)
		where = urlsplit(self.action).path or self.action
		return f'{self.label} ({self.method.upper()} {where}, text field {self.field})' + (f'; {options}' if options else '')


def find_forms(doc: HtmlElement, base: str, page_url: str, charset: str) -> list[SearchForm]:
	forms = [form for el in doc.iter('form') if (form := _search_form(el, doc, base, page_url, charset))]
	for box in doc.xpath('//input[(@type="search" or @role="searchbox") and not(ancestor::form)]'):
		if not hidden(box):
			forms.append(
				SearchForm(_label(box, doc), 'script', page_url, box.get('name') or box.get('id') or '', (), {}, charset)
			)
	return forms


def _search_form(form: HtmlElement, doc: HtmlElement, base: str, page_url: str, charset: str) -> SearchForm | None:
	method = (form.get('method') or 'get').strip().lower()
	controls = [el for el in form.iter('input', 'select', 'textarea') if el.get('disabled') is None]
	types = [(el.get('type') or '').strip().lower() for el in controls]
	if method not in ('get', 'post') or any(el.tag == 'textarea' for el in controls) or NOT_SEARCH_TYPES & set(types):
		return None
	boxes = [el for el, t in zip(controls, types) if el.tag == 'input' and t in TEXT_TYPES and not hidden(el)]
	if len(boxes) != 1 or not (field := boxes[0].get('name')):
		return None
	fields: list[tuple[str, str]] = []
	choices: dict[str, tuple[tuple[str, str], ...]] = {}
	for el, kind in zip(controls, types):
		if not (name := el.get('name')) or kind in NOT_SUBMITTED_TYPES:
			continue
		if el is boxes[0]:
			fields.append((name, ''))
		elif el.tag == 'select':
			options = [(o.get('value', clean(o.text_content())), clean(o.text_content())) for o in el.iter('option')]
			chosen = [o.get('value', clean(o.text_content())) for o in el.iter('option') if o.get('selected') is not None]
			choices[name] = tuple(options)
			fields += [(name, v) for v in (chosen or [v for v, _ in options[:1]])]
		elif kind not in ('checkbox', 'radio') or el.get('checked') is not None:
			fields.append((name, el.get('value', 'on' if kind in ('checkbox', 'radio') else '')))
	action = (form.get('action') or '').strip()
	if action[:11].lower() == 'javascript:':  # the page's own script runs the search
		method = 'script'
	own = (form.get('accept-charset') or '').split()
	return SearchForm(
		label=_label(boxes[0], doc) or clean(form.get('aria-label') or form.get('title')) or field,
		method=method,  # type: ignore[arg-type]
		action=action if method == 'script' else absolute(base, action, charset) if action else page_url,
		field=field,
		fields=tuple(fields),
		choices=choices,
		charset=(resolve_encoding(own[0]) if own else None) or charset,
	)


def _label(box: HtmlElement, doc: HtmlElement) -> str:
	for attr in ('placeholder', 'aria-label', 'title'):
		if value := clean(box.get(attr)):
			return value
	if box_id := box.get('id'):
		for label in doc.iter('label'):
			if label.get('for') == box_id and (text := clean(label.text_content())):
				return text
	legend = next(iter(box.xpath('ancestor::fieldset/legend')), None)
	return clean(legend.text_content()) if legend is not None else ''
