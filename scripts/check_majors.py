"""Compares the majors a student can choose with the ones on BUFS's college pages.

By hand, from playground/: `uv run --project ../browser-use python check_majors.py`. It reads five public pages, asks no
model and changes nothing. A name it reports is for a person to look at: the pages keep some old names, and the admission
guides, where the list comes from, have majors the pages leave out.
"""

import json
import re
from html import unescape
from pathlib import Path

import httpx

PAGE = 'https://www.bufs.ac.kr/bbs/board.php'
COLLEGES = ('유럽미주대학', '아시아대학', '사회과학대학', '상경대학', '디지털미디어·IT대학')
CHOICES = Path(__file__).parent / 'static' / 'profile-choices.js'


def offered() -> dict[str, set[str]]:
	"""The majors in profile-choices.js by college, each with the former name it can be found by."""
	(choices,) = re.findall(r'PROFILE_CHOICES = (\{.*\});', CHOICES.read_text('utf-8'), re.S)
	return {
		group['college'][0]: {name for major in group['majors'] for name in (major['ko'], major.get('was')) if name}
		for group in json.loads(choices)['majors']
	}


def listed(page: str) -> set[str]:
	"""The majors a college page links to. Each has a site of its own, and everything else there is a post on a board."""
	links = re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.sub(r'<!--.*?-->', '', page, flags=re.S), re.S)
	names = {
		' '.join(unescape(re.sub(r'<[^>]+>', ' ', text)).split())
		for url, text in links
		if 'board.php' not in url and 'link.php' not in url
	}
	return {re.sub(r'\(구\..*\)$', '', name) for name in names if re.search(r'(전공|학부|학과|\(구\..*\))$', name)} - {
		'글로벌자유전공학부'
	}


def main() -> None:
	ours = offered()
	with httpx.Client(headers={'User-Agent': 'Mozilla/5.0'}, timeout=30, follow_redirects=True) as client:
		for college in COLLEGES:
			response = client.get(PAGE, params={'bo_table': 'university_2025', 'sca': college})
			theirs = listed(response.raise_for_status().text)
			print(f'{college}: {len(theirs)} on the page, {len(ours[college])} names here')
			print('  only on the page:', ', '.join(sorted(theirs - ours[college])) or '-')
			print('  only here:', ', '.join(sorted(ours[college] - theirs)) or '-')


if __name__ == '__main__':
	main()
