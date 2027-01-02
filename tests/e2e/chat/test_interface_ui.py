"""Focus, selection and motion on the shared student page in headless Chrome."""

import pytest

from app.features.notices import routes as notices_routes
from tests.support.chat_page import answers, idle_driver, local_chat, submit, tap, wait_for
from tests.support.chrome import another_tab
from tests.support.notices import notice

pytestmark = pytest.mark.browser

SETTLED = """document.getAnimations().every(a => a.playState !== 'running' || a.effect.getTiming().iterations === Infinity)"""


@pytest.fixture
def page(chrome, tmp_path):
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		try:
			tab.send('Emulation.setDeviceMetricsOverride', width=1280, height=850, deviceScaleFactor=1, mobile=False)
			tab.goto(base, '!!document.querySelector("#ask-text")')
			wait_for(tab, SETTLED)
			yield tab
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')
			tab.send('Emulation.setEmulatedMedia', features=[])


def composer(tab):
	wait_for(tab, SETTLED)
	return tab.js("""(() => {
		const box = document.querySelector('#ask');
		const style = getComputedStyle(box);
		const {x, y, width, height} = box.getBoundingClientRect();
		return {
			rect: [x, y, width, height], edge: style.borderColor, line: style.borderWidth,
			shadow: style.boxShadow, ring: style.outlineStyle, radius: style.borderRadius,
		};
	})()""")


@pytest.mark.parametrize('docked', [False, True])
def test_typing_changes_one_line_without_moving_the_box_or_highlighting_its_buttons(page, docked):
	tab = page
	if docked:
		tab.js("document.querySelector('#theme-switch').click()")
		wait_for(tab, "document.documentElement.dataset.theme === 'dark'")
		submit(tab, 'An example question')
		answers(tab, 1)
	tab.js('document.activeElement.blur()')
	rest = composer(tab)
	tap(tab, '#ask-text')
	typing = composer(tab)
	assert typing['line'] == '1px'
	assert typing['shadow'] == typing['ring'] == 'none'
	assert typing['rect'] == rest['rect']
	assert typing['edge'] != rest['edge']
	tab.js("document.querySelector('#thorough-switch').focus()")
	assert composer(tab)['edge'] != typing['edge']


def test_keyboard_focus_reaches_the_bar_and_the_example_questions(page):
	tab = page
	for selector in ('#menu-toggle', '.examples button'):
		tab.js(f"document.querySelector('{selector}').focus()")
		for kind in ('keyDown', 'keyUp'):
			tab.send('Input.dispatchKeyEvent', type=kind, key='Tab', code='Tab', windowsVirtualKeyCode=9)
		assert tab.js("document.activeElement.matches(':focus-visible')")
		assert tab.js('getComputedStyle(document.activeElement).outlineStyle') == 'solid'


def test_language_and_notice_choices_share_their_selected_surface_and_slide(page):
	tab = page
	tap(tab, '#settings-toggle')
	wait_for(tab, SETTLED)
	for theme in ('light', 'dark'):
		if theme == 'dark':
			tap(tab, '#theme-switch')
			wait_for(tab, "document.documentElement.dataset.theme === 'dark'")
			wait_for(tab, SETTLED)
		choices = tab.js("""['.settings .lang', '.notice-seg'].map(selector => {
			const group = document.querySelector(selector);
			const thumb = getComputedStyle(group, '::before');
			const button = getComputedStyle(group.querySelector('button'));
			return [getComputedStyle(group).backgroundColor, thumb.backgroundColor, thumb.borderRadius,
				thumb.transitionProperty, thumb.transitionDuration, thumb.transitionTimingFunction,
				button.minHeight, button.fontSize, button.fontWeight, button.lineHeight];
		})""")
		assert choices[0] == choices[1]
		assert choices[0][0] != choices[0][1]
		assert choices[0][3] == 'translate'
		assert choices[0][4] != '0s'


def test_the_theme_control_accepts_a_second_tap_while_colours_change(page):
	tab = page
	tap(tab, '#settings-toggle')
	wait_for(tab, SETTLED)
	# Hold the first animation so even a slow test runner can hit the switch mid-transition.
	x, y = tab.js("""(() => {
		const button = document.querySelector('#theme-switch');
		const {x, y, width, height} = button.getBoundingClientRect();
		window.addEventListener('click', async () => {
			await document.activeViewTransition?.ready;
			document.getAnimations().forEach(animation => animation.pause());
			window.held = true;
		}, {once: true});
		return [x + width / 2, y + height / 2];
	})()""")
	tap(tab, '#theme-switch')
	wait_for(tab, "window.held && document.documentElement.dataset.theme === 'dark'")
	for kind in ('mousePressed', 'mouseReleased'):
		tab.send('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left', clickCount=1)
	tab.js('document.getAnimations().forEach(animation => animation.play())')
	wait_for(tab, SETTLED)
	assert tab.js("document.querySelector('#settings').matches(':popover-open')")
	assert tab.js("document.documentElement.dataset.theme === 'light'")


@pytest.mark.parametrize('docked', [False, True])
def test_a_letter_changes_nothing_outside_the_chat_box(page, docked):
	"""When each letter draws the whole page again, a slow phone lags behind the typing."""
	tab = page
	if docked:
		submit(tab, 'An example question')
		answers(tab, 1)
	touched = """((text) => {
		const box = document.querySelector('#ask-text');
		const seen = new MutationObserver(() => {});
		seen.observe(document, { subtree: true, childList: true, characterData: true, attributes: true });
		box.value = text;
		box.dispatchEvent(new Event('input', { bubbles: true }));
		const nodes = seen.takeRecords().map(({ target }) => target.nodeType === Node.ELEMENT_NODE ? target : target.parentElement);
		seen.disconnect();
		return [...new Set(nodes.filter((node) => !node.closest('#dock')).map((node) => node.id || node.localName))];
	})"""
	for text in ('W', 'Wh', ''):
		assert tab.js(f"{touched}('{text}')") == [], f'after "{text}"'


def test_a_closing_settings_menu_no_longer_receives_taps(page):
	tab = page
	tap(tab, '#settings-toggle')
	wait_for(tab, SETTLED)
	assert tab.js("""(() => {
		const menu = document.querySelector('#settings');
		const {x, y, width, height} = menu.querySelector('#theme-switch').getBoundingClientRect();
		menu.hidePopover();
		return !menu.contains(document.elementFromPoint(x + width / 2, y + height / 2));
	})()""")


def test_hover_keeps_the_selected_notice_tab_readable_in_system_colours(page):
	tab = page
	tab.send('Emulation.setEmulatedMedia', features=[{'name': 'forced-colors', 'value': 'active'}])
	selector = '.notice-tab[aria-pressed=true]'
	tab.js(f"document.querySelector('{selector}').scrollIntoView({{block:'center'}})")
	tab.send('Input.dispatchMouseEvent', type='mouseMoved', x=0, y=0)
	colours = f"""(() => {{
		const style = getComputedStyle(document.querySelector('{selector}'));
		return [style.backgroundColor, style.color];
	}})()"""
	selected = tab.js(colours)
	tap(tab, selector)
	assert tab.js(f"document.querySelector('{selector}').matches(':hover')")
	assert tab.js(colours) == selected


def test_dialog_content_keeps_its_layout_until_the_dialog_fades_out(page):
	tab = page
	for trigger, dialog in (('#profile-toggle', '#profile'), ('#open-dashboard', '#task-dashboard')):
		tab.js(f"document.querySelector('{trigger}').click()")
		wait_for(tab, SETTLED)
		layouts = tab.js(f"""(() => {{
			const dialog = document.querySelector('{dialog}');
			const measure = () => [...dialog.children].map(child => [child.offsetWidth, child.offsetHeight]);
			const before = measure();
			dialog.close();
			return [before, measure()];
		}})()""")
		assert layouts[0] == layouts[1]
		wait_for(tab, SETTLED)


def test_reduced_motion_keeps_controls_instant_and_keyboard_focus_visible(page):
	tab = page
	tab.send('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
	tab.js("document.querySelector('#menu-toggle').click(); document.querySelector('#menu-toggle').click()")
	tap(tab, '#settings-toggle')
	tap(tab, '#theme-switch')
	tap(tab, '[data-lang=en]')
	assert tab.js("document.documentElement.lang === 'en' && document.documentElement.dataset.theme === 'dark'")
	assert tab.js('document.getAnimations().length') == 0
	tab.js("document.querySelector('#settings').hidePopover(); document.querySelector('#ask-text').focus()")
	for kind in ('keyDown', 'keyUp'):
		tab.send('Input.dispatchKeyEvent', type=kind, key='Tab', code='Tab', windowsVirtualKeyCode=9)
	tab.js("document.querySelector('#ask-text').focus()")
	assert composer(tab)['ring'] == 'solid'
	assert tab.js("getComputedStyle(document.querySelector('#ask-text')).outlineStyle") == 'none'
	tab.send('Emulation.setEmulatedMedia', features=[{'name': 'forced-colors', 'value': 'active'}])
	assert composer(tab)['ring'] == 'solid'


def test_messages_cannot_show_through_the_bars_in_system_colours(page):
	tab = page
	tab.send('Emulation.setDeviceMetricsOverride', width=390, height=700, deviceScaleFactor=1, mobile=False)
	submit(tab, 'An example question')
	answers(tab, 1)
	for theme in ('dark', 'light'):
		tab.send(
			'Emulation.setEmulatedMedia',
			features=[{'name': 'forced-colors', 'value': 'active'}, {'name': 'prefers-color-scheme', 'value': theme}],
		)
		canvas, header, dock = tab.js("""['html', '.bar', '#dock'].map(selector =>
			getComputedStyle(document.querySelector(selector)).backgroundColor)""")
		assert canvas == header == dock
		assert canvas.startswith('rgb(')


@pytest.mark.parametrize('auto_height', [True, False])
def test_switching_phone_sections_never_paints_two_panels_or_dips_between_their_heights(page, auto_height, monkeypatch):
	tab = page
	listed = [notice(i, f'Scholarship {i}') for i in range(3)]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': listed, 'checking': False})
	tab.js('loadNotices(); true')
	wait_for(tab, "document.querySelectorAll('#notice-list > li').length === 3")
	tab.send('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=False)
	if not auto_height:
		# Exercise browsers in which only two explicit heights can animate.
		tab.js("document.querySelector('#notice-panel').style.setProperty('interpolate-size', 'numeric-only')")
	wait_for(tab, SETTLED)
	tap(tab, '#notice-disclosure > summary')
	wait_for(tab, SETTLED)
	switches = tab.js("""(async () => {
		const panel = document.querySelector('#notice-panel');
		const sample = () => [
			panel.offsetHeight,
			[...panel.querySelectorAll('.notice-body')].filter(el => el.checkVisibility()).length,
		];
		const switches = [];
		for (const target of [
			'[data-notice-tab=saved]', '[data-notice-tab=top]', '#tasks-disclosure > summary',
			'#recent-disclosure > summary', '#tasks-disclosure > summary',
		]) {
			const frames = [sample()];
			panel.querySelector(target).click();
			// ResizeObserver runs after animation-frame callbacks, before the browser paints.
			await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
			frames.push(sample());
			// Seek to the same points even when Chrome is busy running the rest of the tests.
			const slide = panel.getAnimations().find(a => a.effect.getKeyframes().some(f => f.height));
			if (slide) {
				slide.pause();
				for (const progress of [0, .15, .4, .7, 1]) {
					slide.currentTime = progress * slide.effect.getTiming().duration;
					frames.push(sample());
				}
				slide.finish();
			}
			frames.push(sample());
			switches.push(frames);
		}
		return switches;
	})()""")
	for frames in switches:
		low, high = sorted([frames[0][0], frames[-1][0]])
		assert all(count == 1 for _, count in frames), frames
		assert all(low - 1 <= height <= high + 1 for height, _ in frames), frames
		assert any(low < height < high for height, _ in frames), frames


def test_recent_chats_can_arrive_after_the_phone_panel_opens_without_a_height_jump(page):
	tab = page
	tab.send('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=False)
	tab.js("""(() => {
		const real = window.fetch;
		window.fetch = async (url, options) => {
			if (url !== '/api/conversations') return real(url, options);
			window.fetch = real;
			return {ok: true, json: () => new Promise(resolve => { window.deliverChats = resolve; })};
		};
	})()""")
	tap(tab, '#recent-disclosure > summary')
	wait_for(tab, f'!!window.deliverChats && {SETTLED}')
	before, middle, after = tab.js("""(async () => {
		const panel = document.querySelector('#notice-panel');
		const before = panel.offsetHeight;
		window.deliverChats(Array.from({length: 5}, (_, i) => ({
			conversation_id: 'chat' + i, message_id: 'question' + i, status: 'completed',
			title: 'Example ' + i, pinned: false, renamed: false, updated_at: Date.now() / 1000,
		})));
		await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
		const slide = panel.getAnimations().find(a => a.effect.getKeyframes().some(f => f.height));
		if (slide) slide.currentTime = slide.effect.getTiming().duration * .3;
		const middle = panel.offsetHeight;
		slide?.finish();
		return [before, middle, panel.offsetHeight];
	})()""")
	assert tab.js("document.querySelectorAll('#recent-list li').length") == 5
	assert before < middle < after


def test_an_open_privacy_tab_follows_the_theme_in_settings(page):
	tab = page
	with another_tab(tab, tab.js("new URL('/privacy', location.href).href")) as privacy:
		for theme in ('dark', 'light'):
			tab.js("document.querySelector('#theme-switch').click()")
			for view in (tab, privacy):
				wait_for(view, f"document.documentElement.dataset.theme === '{theme}'")
			colours = 'getComputedStyle(document.documentElement).backgroundColor'
			assert privacy.js(colours) == tab.js(colours)
			bar = """document.querySelector('meta[name="theme-color"]').content"""
			assert privacy.js(bar) == tab.js(bar)


def test_privacy_language_follows_links_into_each_article(page):
	tab = page
	tab.goto(tab.js("new URL('/privacy#en-delete', location.href).href"))
	for language in ('en', 'ko', 'en'):
		tab.js(f"location.hash = '{language}-delete'")
		wait_for(tab, f"document.documentElement.lang === '{language}'")
		assert tab.js("document.querySelector('.paper-languages [aria-current]').lang") == language
		assert tab.js(f"document.querySelector('#{language}').checkVisibility()")


def test_hosted_page_hides_developer_mode_and_uses_student_assistant_title(chrome, tmp_path):
	from app import main
	from tests.support.chat_page import serve_app

	app = main.build_app(database=tmp_path / 'chat.sqlite', driver=idle_driver, scope_check=False, own_chrome=True)
	app.state.keepers = ()
	app.state.public_origin = 'https://assistant.example.edu'
	tab, _ = chrome
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		tab.js(
			"window.old = true; localStorage.setItem('playground.mode', 'developer'); localStorage.removeItem('playground.lang'); true"
		)
		tab.goto(base, '!window.old && !!document.querySelector("#ask-text")')
		assert tab.js("document.documentElement.hasAttribute('data-hosted')")
		assert tab.js("document.documentElement.dataset.mode === 'student'")
		assert tab.js("document.querySelector('#hint-unread') === null")
		tap(tab, '#settings-toggle')
		wait_for(tab, "document.querySelector('#settings').matches(':popover-open')")
		assert not tab.js("document.querySelector('#developer-switch').checkVisibility()")
		tab.js("setMode('developer'); true")
		assert tab.js("state.mode === 'student' && document.documentElement.dataset.mode === 'student'")
		for lang, title in (('ko', 'BUFS 학생 도우미'), ('en', 'BUFS Student Assistant')):
			tab.js(f'document.querySelector("[data-lang={lang}]").click()')
			wait_for(tab, f'document.documentElement.lang === "{lang}"')
			assert tab.js('document.title') == title
		# Without the extension on an own-chrome server, private examples stay out of random home picks.
		picks = tab.js('Array.from({length: 25}, () => pickExamples()).flat()')
		assert 'eclass' not in picks and 'myLibrary' not in picks
