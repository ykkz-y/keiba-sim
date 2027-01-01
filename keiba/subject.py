"""app.py から呼ばれる題材側の窓口(題材ファイル)"""
import os

from . import api, browse, fanvote, favorite, hof, market, program, season, stats, world
from .core import Progress, UserError
from .model import World

UNTIL = ('week', 'month', 'year', 'years')
load = World.load


def options(body):
    return {}


def create(path, seed, options):
    return world.create(path, seed)


def label(w):
    return api.current_date(w)


def status(w):
    return dict(api.status(w), save=os.path.basename(w.path), favorites=favorite.ids(w))


def weeks_of(w, until, years):
    """進める週の数。"""
    if until == 'week':
        return 1
    if until == 'month':
        return 4
    per_year = program.weeks_in_year(w.year)
    to_year_end = per_year - max(w.week, 1) + 1      # 開幕前(0週)は、1週目からと同じ
    return to_year_end if until == 'year' else to_year_end + (years - 1) * per_year


def advance(w, until, years):
    total = weeks_of(w, until, years)
    for done in range(1, total + 1):
        season.finish_week(w, season.prepare_week(w))
        yield Progress(done, total, f'{api.current_date(w)} ({done}/{total}週)')


# ---- 画面の読み出し ----
def home(w, q):
    return dict(status=api.status(w), graded=api.recent_graded(w), news=api.news(w, 30))


def leading(w, q):
    y = q.get('year')
    return stats.leading(w, q.get('kind', 'sire'), int(y) if y and y != 'all' else None)


GET = {
    'home': home,
    'sales': lambda w, q: market.sales_list(w),
    'catalog': lambda w, q: market.catalog(w, int(q['year']), q['key'], q),
    'hof': lambda w, q: hof.page(w),
    'favorites': lambda w, q: favorite.page(w),
    'fanvote': lambda w, q: fanvote.page(w, q.get('year')),
    'calendar': lambda w, q: api.calendar(w, int(q.get('year', w.year))),
    'day': lambda w, q: api.day(w, q['date']),
    'race': lambda w, q: api.race(w, int(q['id'])),
    'race_card': lambda w, q: api.race_card(w, int(q['id'])),
    'horse': lambda w, q: api.horse(w, int(q['id'])),
    'search': lambda w, q: api.search(w, q.get('q', '')),
    'search_options': lambda w, q: browse.search_options(w),
    'find': browse.search,
    'person': lambda w, q: browse.person(w, int(q['id'])),
    'graded': lambda w, q: api.graded_history(w, q['name']),
    'graded_list': lambda w, q: api.graded_list(w),
    'leading': leading,
    'awards': lambda w, q: stats.awards_of(w, int(q['year']) if q.get('year') else None),
    'records': lambda w, q: stats.records(w),
    'sirelines': lambda w, q: api.sire_lines(w),
    'sireline': lambda w, q: api.sire_line(w, int(q['id'])),
    'families': lambda w, q: api.families(w),
    'family': lambda w, q: api.family(w, int(q['id']), q.get('mode', 'graded')),
}


# ---- 世界を変える操作 ----
def act(w, b):
    """顕彰馬とお気に入りの追加・取り消し。"""
    if b['action'] == 'hof_add':
        hof.add(w, b['horse_id'], program.week_saturday(w.year, max(1, w.week)).isoformat())
    elif b['action'] == 'hof_remove':
        hof.remove(w, b['horse_id'])
    elif b['action'] == 'fav_add':
        favorite.add(w, b['horse_id'])
    elif b['action'] == 'fav_remove':
        favorite.remove(w, b['horse_id'])
    else:
        raise UserError('できない操作です')


def settings(w, b):
    for key in ('show_all', 'alpha_names'):
        if key in b:
            setattr(w, key, bool(b[key]))


POST = {'act': act, 'settings': settings}
