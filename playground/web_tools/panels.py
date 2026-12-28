"""Discover named, same-document panels. Only the selected panel is extracted."""

import json
from collections import defaultdict
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import lxml.html
from lxml.html import HtmlElement

from .errors import PageError
from .links import CURRENT_NAMES, Area, area_of, clean, hidden, label_of

_OPEN_PANEL = Path(__file__).with_name('open_panel.js').read_text(encoding='utf-8')


@dataclass(frozen=True)
class Panel:
	label: str
	kind: str
	active: bool | None
	_target: HtmlElement = field(repr=False)

	@property
	def loaded(self) -> bool:
		return _has_body(self._target)

	@property
	def area(self) -> Area:
		"""Where the panel sits: a nav or footer panel is page structure, not content."""
		return area_of(self._target)

	def __repr__(self) -> str:
		state = ('open' if self.active else 'closed') if self.active is not None else 'available'
		return f'{self.label} ({self.kind}, {state}{"" if self.loaded else ", needs browser"})'


def _has_body(target: HtmlElement) -> bool:
	if target.get('aria-busy') == 'true':
		return False
	if clean(target.text):
		return True
	for el in target.iterdescendants():
		if clean(el.tail) or el.tag in ('img', 'iframe', 'table', 'a'):
			return True
		if isinstance(el.tag, str) and el.tag not in ('script', 'style', 'summary', 'template') and clean(el.text):
			return True
	return False


def _selected(control: HtmlElement) -> bool:
	return any(
		CURRENT_NAMES.intersection(el.get('class', '').lower().split()) for el in (control, control.getparent()) if el is not None
	)


def find_panels(doc: HtmlElement) -> list[Panel]:
	"""Require an explicit disclosure or a family of fragment controls pointing to sibling panels."""
	ids: dict[str, HtmlElement | None] = {}
	for el in doc.iterfind('.//*[@id]'):
		key = el.get('id')
		ids[key] = el if key not in ids else None
	candidates = []
	groups = defaultdict(set)
	switched = set()
	for control in doc.iter('summary', 'a', 'button', 'div', 'span', 'li'):
		if control.tag == 'summary':
			target = control.getparent()
			if target is not None and target.tag == 'details' and (label := label_of(control)):
				candidates.append((Panel(label[:70], 'details', 'open' in target.attrib, target), None))
			continue
		fragment = control.get('href', '')
		key = control.get('aria-controls') or (unquote(fragment[1:]) if fragment.startswith('#') else '')
		if not key or (target := ids.get(key)) is None or target.tag in ('input', 'form', 'script', 'style', 'template'):
			continue
		if target is control or target in control.iterancestors() or not (label := label_of(control)):
			continue
		tab = control.get('role') == 'tab' or target.get('role') == 'tabpanel'
		flag = control.get('aria-selected' if tab else 'aria-expanded')
		group = None
		active = None
		if flag in ('true', 'false'):
			active = flag == 'true'
		elif hidden(target) or target.get('aria-hidden') == 'true':
			active = False
		elif _selected(control):
			active = True
		if not tab and flag is None:
			if control.tag != 'a' or not fragment.startswith('#'):
				continue
			# A table of contents alone does not establish that a group switches views.
			container = control.getparent()
			if container is not None and container.tag == 'li':
				container = container.getparent()
			group = (container, target.getparent())
			groups[group].add(key)
			if active is not None:
				switched.add(group)
		candidates.append((Panel(label[:70], 'tab' if tab or group else 'disclosure', active, target), group))
	found = {}
	for item, group in candidates:
		if group is not None and (group not in switched or len(groups[group]) < 2):
			continue
		found.setdefault(item._target, item)
	return list(found.values())


def without_closed_panels(doc: HtmlElement) -> HtmlElement:
	"""Leave the original document intact for later targeted reads."""
	work = deepcopy(doc)
	for item in find_panels(work):
		if item.active is False:
			item._target.drop_tree()
	return work


def panel_html(panel: Panel, url: str, base: str, js: Callable[..., Any] | None) -> str:
	"""Prefer the snapshot even when js is available. Never execute a script copied from a page."""
	target = panel._target
	if not panel.loaded:
		if js is None or panel.kind == 'details':
			raise PageError(
				'needs_browser', url, 'No panel body yet. Inspect the control on the open page with wt.current_page(js).'
			)
		args = json.dumps([url, target.get('id'), panel.label])
		try:
			html = js(f'({_OPEN_PANEL})(...{args})')
		except Exception:
			raise PageError('browser', url, 'Could not open this panel. Read the current page again.') from None
		if not isinstance(html, str) or not html:
			raise PageError('needs_browser', url, 'Panel could not be verified or is still loading. Recheck the page.')
		target = lxml.html.fromstring(html)
		if target.get('id') != panel._target.get('id') or not _has_body(target):
			raise PageError('empty', url, 'No verified panel content was returned.')
	# Keep relative links, pictures and tables. Only the outer panel is revealed.
	doc = lxml.html.document_fromstring('<html><head><base></head><body></body></html>')
	doc.find('.//base').set('href', base)
	body = deepcopy(target)
	body.tag = 'article'
	body.tail = None
	body.attrib.clear()
	for summary in body.findall('summary'):
		summary.drop_tree()
	doc.find('body').append(body)
	return lxml.html.tostring(doc, encoding='unicode')
