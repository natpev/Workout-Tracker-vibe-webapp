# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Chromium history workflow uses loopback Flask and disposable schema 16 only.

Browser forms exercise server validation, independent historical completion,
append-only corrections, local SVG charts, filters, themes and phone layout.
"""

import os
import shutil
from threading import Thread

import pytest
from werkzeug.serving import make_server

from workout_tracker import create_app, workouts as w
from native_workflows import mixed
from workout_tracker.storage import database_session

pw=pytest.importorskip('playwright.sync_api')


@pytest.fixture
def history_page(native_root):
    """Serve one person's routine alongside an active draft to verify independence."""
    with database_session(native_root,write=True) as db:
        person, _, routine, _ = mixed(db)
        draft,_=w.start(db,person,routine,'UTC')
    server=make_server('127.0.0.1',0,create_app({'WORKOUT_DATA_ROOT':native_root,'WORKOUT_TIMEZONE':'UTC'}))
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with pw.sync_playwright() as manager:
            browser=manager.chromium.launch(headless=True,executable_path=os.environ.get('WORKOUT_CHROMIUM') or shutil.which('chromium'))
            try:
                context=browser.new_context(viewport={'width':320,'height':800})
                page=context.new_page()
                address=f'http://127.0.0.1:{server.server_port}'
                page.goto(address+f'/people/{person}/history')
                yield page,address,person,draft,native_root
            finally: browser.close()
    finally:
        server.shutdown();thread.join(timeout=5);server.server_close()


def test_historical_entry_correction_charts_filters_themes_and_snapshot(history_page):
    """Use the actual phone UI to enter, correct, filter and graph a past workout."""
    page,address,person,draft,root=history_page;expect=pw.expect
    errors=[];requests=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.on('request',lambda request:requests.append(request.url))
    page.get_by_role('link',name='Enter historical workout',exact=True).click()
    page.get_by_label('Workout date',exact=True).fill('2020-01-02')
    page.get_by_role('button',name='Prepare historical workout',exact=True).click()
    expect(page.get_by_role('heading',name='Review historical workout',exact=True)).to_be_visible()
    for i in range(2):
        for j in range(3):
            page.locator(f"#status_{i}_{j}").select_option("completed" if j==0 else "skipped")
    page.locator("#reps_0_0").fill("10")
    page.get_by_label('Weight (lb)',exact=True).fill('40.99')
    page.locator('#minutes_1_0').fill('1')
    page.locator('#seconds_1_0').fill('5')
    page.get_by_role('button',name='Save historical workout',exact=True).click()
    expect(page.get_by_role('heading',name='Mixed — saved workout',exact=True)).to_be_visible()
    expect(page.locator('ol .measurement')).to_have_text(['40.9 lb; Set 1: 10 reps; Set 2: Skipped; Set 3: Skipped', 'Set 1: 1:05; Set 2: Skipped; Set 3: Skipped'])
    detail=page.url
    page.get_by_role('link',name='Correct saved workout',exact=True).click()
    correction=page.url
    other=page.context.new_page();other.goto(correction)
    page.get_by_label('Weight (lb)',exact=True).fill('0')
    page.get_by_label('Workout date',exact=True).fill('2021-02-03')
    page.get_by_label('I confirm these corrections and understand original records are retained').check()
    page.get_by_role('button',name='Apply correction',exact=True).click()
    expect(page.locator('ol .measurement')).to_have_text(['0.0 lb; Set 1: 10 reps; Set 2: Skipped; Set 3: Skipped', 'Set 1: 1:05; Set 2: Skipped; Set 3: Skipped'])
    expect(page.get_by_text('Correction 1',exact=False)).to_be_visible()
    other.get_by_label('Weight (lb)',exact=True).fill('99')
    other.get_by_label('I confirm these corrections and understand original records are retained').check()
    other.get_by_role('button',name='Apply correction',exact=True).click()
    expect(other.get_by_role('alert')).to_contain_text('corrected in another page')
    page.get_by_role('link',name='Progress',exact=True).click()
    page.get_by_role('button',name='All Time',exact=True).click()
    expect(page.locator('.progress-series')).to_have_count(2)
    expect(page.locator('circle.chart-point')).to_have_count(2)
    expect(page.get_by_text('0.0 lb',exact=True).first).to_be_visible()
    expect(page.get_by_text('Longest logged duration',exact=False)).to_contain_text('1:05')
    chart_url=page.url
    page.goto(address+'/settings')
    for theme in ('light','dark','auto'):
        page.select_option('#theme',theme);page.reload();expect(page.locator('#theme')).to_have_value(theme)
    page.goto(chart_url)
    for width in (320,768,1280):
        page.set_viewport_size({'width':width,'height':800})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.get_by_role('button',name='Custom Range',exact=True).click()
    page.get_by_label('From date',exact=True).fill('2022-01-01')
    page.get_by_role('button',name='Update progress',exact=True).click()
    expect(page.locator('.progress-series')).to_have_count(2)
    expect(page.locator('circle.chart-point')).to_have_count(0)
    page.get_by_role('link',name='History',exact=True).click()
    page.get_by_label('From date',exact=True).fill('2021-01-01')
    page.get_by_label('To date',exact=True).fill('2021-12-31')
    page.get_by_role('button',name='Filter history',exact=True).click()
    expect(page.locator('.history-record')).to_have_count(1)
    with database_session(root) as db:
        assert w.active(db,person)['id']==draft
        assert db.execute("SELECT count(*) FROM workout_sessions WHERE status='completed'").fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM workout_corrections').fetchone()[0]==1
    assert errors==[]
    assert all(url.startswith(address) for url in requests)


def test_skipped_historical_confirmation_and_chart_exclusion(history_page):
    """Skipped rows stay visible in history but produce no numerical chart points."""
    page,_,_,_,_=history_page;expect=pw.expect
    page.get_by_role('link',name='Enter historical workout',exact=True).click()
    page.get_by_label('Workout date',exact=True).fill('2020-01-01')
    page.get_by_role('button',name='Prepare historical workout',exact=True).click()
    for status in page.locator('[data-set-status]').all():
        status.select_option('skipped')
    page.get_by_label('Confirm saving an entirely skipped workout').check()
    page.get_by_role('button',name='Save historical workout',exact=True).click()
    expect(page.locator('ol .measurement')).to_have_text(['Set 1: Skipped; Set 2: Skipped; Set 3: Skipped']*2)
    page.get_by_role('link',name='Progress',exact=True).click()
    page.get_by_role('button',name='All Time',exact=True).click()
    expect(page.locator('.progress-series')).to_have_count(2)
    expect(page.locator('circle.chart-point')).to_have_count(0)
    page.get_by_text('Chart data (including skipped entries)',exact=True).first.click()
    # Check the actual expanded chart record, rather than unrelated explanatory
    # text (the collapsed CSV chooser also explains skipped measurements).
    expect(page.locator('.progress-series').first.locator('details li').filter(has_text='Skipped').first).to_be_visible()
