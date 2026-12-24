# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Chromium drives shared library/copy/version forms against disposable schema 16.

Loopback-only Flask and synthetic households verify mobile layout and no remote
assets. Browser submissions use real CSRF/revision fields, not service shortcuts.
"""
import os
import shutil
from threading import Thread

import pytest
from workout_tracker import APP_VERSION
from werkzeug.serving import make_server
from workout_tracker import create_app, catalog as c
from workout_tracker.storage import database_session
from workout_tracker.migrations import migrate_storage
from test_catalog import weight

pw=pytest.importorskip('playwright.sync_api')


@pytest.fixture
def library_browser(native_root):
    """Serve an upgraded temporary household with one shared exercise identity."""
    root=native_root
    with database_session(root,write=True) as db:
        a,b=c.create_person(db,'Alex'),c.create_person(db,'Sam')
        r=c.create_routine(db,a,'Strength');c.add_entry(db,a,r,dict(name='Bench Press',capabilities=3,weight_basis='total',target_sets='3',target_reps='12'))
        e=db.execute('SELECT exercise_id FROM routine_exercises WHERE routine_id=?',(r,)).fetchone()[0]
    server=make_server('127.0.0.1',0,create_app({'WORKOUT_DATA_ROOT':root,'TESTING':True}))
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with pw.sync_playwright() as manager:
            browser=manager.chromium.launch(headless=True,executable_path=os.environ.get('WORKOUT_CHROMIUM') or shutil.which('chromium'))
            page=browser.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
            try: yield page,f'http://127.0.0.1:{server.server_port}',root,a,b,r,e
            finally: browser.close()
    finally: server.shutdown();thread.join(5);server.server_close()


def test_global_library_named_cross_person_copy_and_versions(library_browser):
    """Real UI reuses IDs, validates name, edits independent targets and shows versions."""
    page,base,root,a,b,r,e=library_browser;expect=pw.expect;errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(f'{base}/people/{b}/exercises')
    expect(page.get_by_role('heading',name='Exercise Library',exact=True)).to_be_visible()
    expect(page.get_by_text('Library ID: '+e,exact=True)).to_have_count(0)
    page.locator('.library-exercise').filter(has=page.get_by_role('heading',name='Bench Press',exact=True)).get_by_role('button').click()
    page.locator('.library-exercise').filter(has=page.get_by_role('heading',name='Bench Press',exact=True)).get_by_role('link',name='Edit Defaults',exact=True).click()
    expect(page.get_by_text('Library ID: '+e,exact=True)).to_be_visible()
    page.goto(f'{base}/people/{b}/exercises')
    page.locator('.add-exercise summary').click()
    add=page.locator('form').filter(has=page.get_by_role('button',name='Add exercise name',exact=True))
    add.get_by_label('Exercise name',exact=True).fill('Squat')
    add.locator('[name=enable_reps]').check()
    add.get_by_role('button').click()
    page.goto(f'{base}/people/{a}/exercises')
    expect(page.get_by_role('heading',name='Squat',exact=True)).to_be_visible()
    page.goto(f'{base}/people/{b}?manage=1')
    page.get_by_label('Source routine',exact=True).select_option(f'{a}:{r}')
    page.get_by_role('button',name='Copy routine',exact=True).click()
    assert page.get_by_label('Name for the copy',exact=True).evaluate('element => !element.validity.valid')
    page.get_by_label('Name for the copy',exact=True).fill('Sam strength')
    page.get_by_role('button',name='Copy routine',exact=True).click()
    expect(page.get_by_role('heading',name='Sam strength',exact=True)).to_be_visible()
    copy=page.url.rsplit('/',1)[-1]
    page.get_by_role('link',name='Bench Press',exact=True).click()
    page.get_by_label('Target repetitions per set',exact=True).fill('8')
    page.get_by_role('button',name='Save exercise settings',exact=True).click()
    page.goto(f'{base}/people/{a}/routines/{r}')
    expect(page.get_by_text('3 sets × 12 target reps',exact=True)).to_be_visible()
    # Same-person duplicate also keeps the registered library identity.
    page.get_by_label('Copy name',exact=True).fill('Alex duplicate')
    page.get_by_role('button',name='Duplicate routine',exact=True).click()
    duplicate=page.url.rsplit('/',1)[-1]
    with database_session(root) as db:
        for routine in (r,copy,duplicate):
            assert db.execute('SELECT exercise_id FROM routine_exercises WHERE routine_id=?',(routine,)).fetchone()[0]==e
        assert db.execute('SELECT count(*) FROM exercises').fetchone()[0]==2
    # Registering/selecting is household-wide, and global rename is visible
    # in every current routine while archive refuses referenced definitions.
    page.goto(f'{base}/people/{b}?manage=1')
    page.get_by_label('Routine name',exact=True).fill('Selected from library')
    page.get_by_role('button',name='Create routine',exact=True).click()
    form=page.locator('form').filter(has=page.locator('#exercise-identity'))
    form.get_by_label('Reuse an exercise name',exact=True).select_option(e)
    form.get_by_role('button',name='Add library exercise',exact=True).click()
    expect(page.get_by_role('link',name='Bench Press',exact=True)).to_be_visible()
    page.goto(f'{base}/people/{b}/exercises')
    page.locator('.library-exercise').filter(has=page.get_by_role('heading',name='Bench Press',exact=True)).get_by_role('button').click()
    page.locator('.library-exercise').filter(has=page.get_by_role('heading',name='Bench Press',exact=True)).get_by_role('link',name='Edit Defaults',exact=True).click()
    rename=page.locator('form[data-configuration]')
    rename.get_by_label('Exercise name',exact=True).fill('Household bench')
    rename.get_by_role('button',name='Save Defaults Only',exact=True).click()
    for width in (320,390,1280):
        page.set_viewport_size({'width':width,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    used=page.locator('.library-exercise').filter(has=page.get_by_role('heading',name='Household bench',exact=True))
    used.get_by_role('button',name='Actions for Household bench',exact=True).click()
    used.get_by_role('link',name='Delete Exercise',exact=True).click()
    expect(page.get_by_text('This global exercise affects',exact=False)).to_be_visible()
    assert not page.get_by_role("button", name="Permanently Delete Exercise").evaluate("el => el.form.checkValidity()")
    page.get_by_role("link", name="Cancel",exact=True).click()
    page.goto(f'{base}/people/{a}/routines/{r}')
    expect(page.get_by_role('link',name='Household bench',exact=True)).to_be_visible()
    page.goto(f'{base}/people/{b}/exercises')
    unused=page.locator('.library-exercise').filter(has=page.get_by_role('heading',name='Squat',exact=True))
    unused.get_by_role('button',name='Actions for Squat',exact=True).click()
    unused.get_by_role('link',name='Delete Exercise',exact=True).click()
    page.get_by_label('Type DELETE or Squat',exact=True).fill("DELETE")
    page.get_by_role('checkbox').check()
    page.get_by_role('button',name='Permanently Delete Exercise',exact=True).click()
    expect(page.get_by_role('heading',name='Squat',exact=True)).to_have_count(0)
    page.goto(f'{base}/settings/administration')
    expect(page.get_by_text(f'Application version: {APP_VERSION}',exact=True)).to_be_visible()
    expect(page.get_by_text('Database schema: 16',exact=True)).to_be_visible()
    page.goto(f'{base}/settings')
    for theme in ('auto','light','dark'):
        page.select_option('#theme',theme)
        for width in (320,390,1280):
            page.set_viewport_size({'width':width,'height':844})
            expect(page.locator('footer')).to_contain_text(f'Workout Tracker v{APP_VERSION} · Database v16')
            assert page.locator('footer').evaluate('element => getComputedStyle(element).position') not in ('fixed','sticky')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.goto(f'{base}/people/{b}/routines/{copy}')
    page.get_by_role('button',name='Start workout',exact=True).click()
    expect(page.locator('footer')).to_contain_text('Database v16')
    expect(page.get_by_label('Weight (lb)',exact=True)).to_have_value('')
    assert errors==[]
