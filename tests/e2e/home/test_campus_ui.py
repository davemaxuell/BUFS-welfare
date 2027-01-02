"""The drawing of the campus on the home screen."""

import pytest

from tests.support.chat_page import idle_driver, local_chat

pytestmark = pytest.mark.browser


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
