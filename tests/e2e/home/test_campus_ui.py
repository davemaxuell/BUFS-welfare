"""The campus illustration and its sky on the student page."""

import pytest

from tests.support.chat_page import answers, click, idle_driver, local_chat, press_escape, submit, wait_for

pytestmark = pytest.mark.browser


def test_the_tour_sky_reappears_behind_the_campus_task_heading_and_student_question(chrome, tmp_path):
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		tab.goto(base)
		sky = tab.js("getComputedStyle(document.querySelector('.welcome-stage')).backgroundImage")
		assert sky != 'none'
		assert sky in tab.js("getComputedStyle(document.querySelector('.hero'), '::before').backgroundImage")
		if not tab.js("document.querySelector('#tasks-disclosure').open"):
			click(tab, '#tasks-disclosure > summary')
		click(tab, '#open-dashboard')
		wait_for(tab, "document.querySelector('#task-dashboard').open")
		assert sky in tab.js("getComputedStyle(document.querySelector('#task-dashboard header')).backgroundImage")
		press_escape(tab)
		wait_for(tab, "!document.querySelector('#task-dashboard').open")
		submit(tab, 'How can I find the next shuttle?')
		answers(tab, 1)
		assert sky in tab.js("getComputedStyle(document.querySelector('.turn .student')).backgroundImage")
		assert sky not in tab.js("getComputedStyle(document.querySelector('.answer')).backgroundImage")


def test_the_campus_moves_without_being_drawn_again(chrome, tmp_path):
	"""Chrome leaves only `transform` and `opacity` to the graphics card. Anything else keeps a phone busy for as long as the page is open."""
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		scenes = tab.js("""(() => {
			const scenes = [...document.querySelectorAll('svg[data-scene]')];
			const about = new Set(['offset', 'computedOffset', 'easing', 'composite']);
			return scenes.map((scene) => {
				for (const other of scenes) other.toggleAttribute('hidden', other !== scene);
				const moving = document.getAnimations().filter(({ effect }) => scene.contains(effect.target));
				const changed = moving.flatMap(({ effect }) => effect.getKeyframes().flatMap(Object.keys));
				return [scene.dataset.scene, moving.length, [...new Set(changed)].filter((name) => !about.has(name)).sort()];
			});
		})()""")
		assert len(scenes) == 11
		for scene, moving, changed in scenes:
			assert moving and set(changed) <= {'opacity', 'transform'}, (scene, moving, changed)
