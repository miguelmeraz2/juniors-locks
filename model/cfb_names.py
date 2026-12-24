"""College football team names from different sources, matched to one spelling.

Standard library only: recommend.py reads this through data_checks.py when a code change is published,
and that step has no model packages (.github/workflows/site.yml).
"""
import re
import unicodedata

ALIASES = {
    'miamifl': 'miami', 'appalachianstate': 'appstate', 'ulmonroe': 'louisianamonroe', 'ulm': 'louisianamonroe',
    'massachusetts': 'umass', 'southernmississippi': 'southernmiss', 'floridainternational': 'fiu',
    'northcarolinastate': 'ncstate', 'connecticut': 'uconn', 'mississippi': 'olemiss', 'louisianalafayette': 'louisiana',
    'ullafayette': 'louisiana', 'texaselpaso': 'utep', 'texassanantonio': 'utsa', 'centralflorida': 'ucf',
    'brighamyoung': 'byu', 'southerncalifornia': 'usc', 'southernmethodist': 'smu', 'texaschristian': 'tcu',
    'louisianastateuniversity': 'lsu', 'nevadalasvegas': 'unlv', 'sanjosest': 'sanjosestate', 'hawaii': 'hawaii',
    'pittsburgh': 'pitt', 'sambhouston': 'samhouston', 'samhoustonstate': 'samhouston', 'gardnerwebb': 'gardnerwebb',
    'middletennesseestate': 'middletennessee', 'olddominion': 'olddominion', 'jacksonvillest': 'jacksonvillestate',
}


def norm(name: str) -> str:
    s = unicodedata.normalize('NFD', str(name or '')).encode('ascii', 'ignore').decode()
    s = re.sub(r'\bSt\.?$', 'State', s.strip())
    s = re.sub(r'\bSt\.\s', 'State ', s)
    s = re.sub(r'[^a-z0-9]', '', s.lower())
    return ALIASES.get(s, s)
