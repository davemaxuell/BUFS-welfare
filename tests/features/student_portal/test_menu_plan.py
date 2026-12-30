"""Prepared menus can only replace a choice of a known heading, never expand a portal grant."""

import json

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from app.features.student_portal.reasoning import MenuChoice, choose_menu
from scripts.prepare_portal_menus import prepare, standard_menus


@pytest.mark.asyncio
async def test_preparation_uses_only_the_catalog_and_exact_live_menus_are_decided_locally(tmp_path, monkeypatch):
	key = 'credit_audit'
	menus = list(standard_menus(key))
	assert len(menus) == 2
	sent = []

	async def respond(messages, info):
		data, target = menus[len(sent)]
		assert messages[0].parts[0].content == json.dumps(data, ensure_ascii=False)
		sent.append(target)
		index = list(data['menus'].values()).index(target) + 1
		return ModelResponse(parts=[TextPart(json.dumps({'index': index}))])

	plan = await prepare(FunctionModel(respond), [key, key])
	assert len(plan) == len(sent) == 2
	file = tmp_path / 'menus.json'
	file.write_text(json.dumps(plan), encoding='utf-8')
	monkeypatch.setenv('BUFS_MENU_PLAN', str(file))
	monkeypatch.setenv('DEEPSEEK_API_KEY', 'offline')
	private = []

	class Local:
		async def structured(self, messages, schema, **kwargs):
			private.append(messages)
			return MenuChoice(index=0)

	for data, target in menus:
		options = list(data['menus'].values())
		opened = data.get('opened', [])
		assert await choose_menu(Local(), key, options, opened) == options.index(target) + 1
	assert not private
	assert await choose_menu(Local(), key, options[::-1], opened) == 0
	assert await choose_menu(Local(), key, options, ['Unknown']) == 0
	monkeypatch.setenv('DEEPSEEK_API_KEY', '')
	assert await choose_menu(Local(), key, options, opened) == 0
	assert len(private) == 3


@pytest.mark.asyncio
async def test_an_unsure_preparation_cannot_create_a_navigation_rule():
	async def respond(messages, info):
		return ModelResponse(parts=[TextPart('{"index":0}')])

	assert await prepare(FunctionModel(respond), ['credit_audit']) == {}
