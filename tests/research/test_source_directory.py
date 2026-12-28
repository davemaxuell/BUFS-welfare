"""Offline checks for the BUFS directory, including what the model can see."""

import json
from urllib.parse import parse_qs, urlsplit

import pytest
from browser_use import Tools
from pydantic import HttpUrl

from app.research.agents.goals import BROWSER_INSTRUCTIONS
from app.research.search.source_directory import CATALOG, PAGE_SIZE, bufs_sources

DATA = json.loads(CATALOG.read_text(encoding='utf-8'))


def test_tool_advertises_sections_without_inlining_links():
	tools = Tools()
	tools.action()(bufs_sources)
	tool = tools.functions[0].tool_def
	schema = tool.parameters_json_schema
	assert set(schema['properties']['section']['enum']) == set(DATA['sections'])
	assert schema['required'] == ['section']
	assert 'https://' not in (json.dumps(schema) + str(tool.description) + BROWSER_INSTRUCTIONS)


def test_every_public_link_is_reachable_in_small_pages():
	links = DATA['links']
	withheld = {links[name] for name in DATA['withheld']}
	seen = set()
	for section, labels in DATA['sections'].items():
		urls = []
		page = 1
		while True:
			result = bufs_sources(section, page)
			assert 1 <= len(result['links']) <= PAGE_SIZE
			assert len(json.dumps(result, ensure_ascii=False)) <= 1100
			for row in result['links']:
				url = HttpUrl(row['url'])
				assert url.scheme == 'https' and not url.username and not url.password
				assert row['name'].strip()
				urls.append(row['url'])
			if 'next_page' not in result:
				break
			page += 1
			assert page == result['next_page'] and page <= len(labels)
		assert urls == list(dict.fromkeys(links[name] for name in labels))
		seen.update(urls)
	assert seen == set(links.values()) - withheld


def test_shared_contacts_and_cross_listed_sources():
	entries = bufs_sources('international_exchange')['links']
	contact = [row for row in entries if row['url'] == 'https://oiaglobal.bufs.ac.kr/contact_us']
	assert len(contact) == 1
	assert '국제교류처' in contact[0]['name'] and 'Office of International Affairs' in contact[0]['name']
	funding = bufs_sources('scholarships_tuition')['links']
	assert any(row['url'].endswith('bo_table=notice_sch') for row in funding)
	assert any(row['url'] == 'https://www.kosaf.go.kr/ko/notice.do' for row in funding)
	assert {row['url'] for row in entries} & {row['url'] for row in funding} == {'https://oiaglobal.bufs.ac.kr/notice'}


def test_distinct_pages_on_one_host_keep_their_query_parameters():
	entries = bufs_sources('transport_meals_map')['links']
	guides = [parse_qs(urlsplit(row['url']).query) for row in entries if 'bo_table=camp_guide' in row['url']]
	assert {'bo_table': ['camp_guide'], 'sca': ['통학버스안내']} in guides
	assert {'bo_table': ['camp_guide']} in guides
	assert not any('notice_sch' in row['url'] for row in entries)


@pytest.mark.parametrize(('section', 'page'), [('arbitrary student text', 1), ('housing', 0), ('notices', 999)])
def test_invalid_lookups_do_not_return_the_whole_directory(section, page):
	with pytest.raises(ValueError):
		bufs_sources(section, page)
