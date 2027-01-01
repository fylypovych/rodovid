"""End-to-end browser check; only ephemeral, randomly generated test records."""
import os, sys, pathlib, tempfile, subprocess, time, urllib.request, uuid
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
def main():
    with tempfile.TemporaryDirectory() as d:
        port=18765
        p=subprocess.Popen([sys.executable,str(ROOT/'app.py'),'--data',d,'--port',str(port)])
        url=f'http://127.0.0.1:{port}'
        try:
            for _ in range(50):
                try:
                    urllib.request.urlopen(url+'/api/all',timeout=.3).close()
                    break
                except Exception: time.sleep(.1)
            else: raise RuntimeError('Application did not start')
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True,channel=os.environ.get("RODOVID_BROWSER_CHANNEL"))
                page=browser.new_page(viewport={'width':1366,'height':768})
                errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
                page.goto(url)
                page.get_by_role('heading',name='Родинне дерево').wait_for()
                name=uuid.uuid4().hex; edited=uuid.uuid4().hex
                page.get_by_role('button',name='+ Особа').click()
                page.get_by_label('Ім’я й прізвище в оригіналі').fill(name)
                page.get_by_role('button',name='Зберегти',exact=True).click()
                page.get_by_role('button',name='Особи',exact=True).click()
                page.get_by_role('heading',name=name,exact=True).wait_for()
                page.get_by_role('button',name='Редагувати',exact=True).click()
                page.get_by_label('Ім’я й прізвище в оригіналі').fill(edited)
                page.get_by_role('button',name='Зберегти',exact=True).click()
                page.get_by_role('heading',name=edited,exact=True).wait_for()
                page.get_by_role('button',name='Книги та джерела',exact=True).click()
                page.get_by_role('button',name='+ Додати',exact=True).first.click()
                book=uuid.uuid4().hex
                page.get_by_label('Назва книги / справи').fill(book)
                page.get_by_label('Кількість кадрів').fill('10')
                page.get_by_role('button',name='Зберегти',exact=True).click()
                page.get_by_role('heading',name=book,exact=True).wait_for()
                page.get_by_role('button',name='+ Кадри',exact=True).click()
                page.get_by_label('Перший кадр').fill('4')
                page.get_by_label('Останній кадр').fill('5')
                page.get_by_role('button',name='Зберегти',exact=True).click()
                page.get_by_text('2 / 10 кадрів мають позначку перегляду').wait_for()
                page.get_by_role('button',name='Журнал (1)',exact=True).click()
                page.get_by_text('4–5',exact=True).wait_for()
                page.get_by_role('button',name='Усі джерела',exact=True).wait_for()
                page.get_by_role('button',name='Книги та джерела',exact=True).click()
                page.get_by_role('button',name='Знахідки (0)',exact=True).click()
                page.get_by_role('heading',name='Знахідки й докази',exact=True).wait_for()
                page.get_by_role('button',name='Усі джерела',exact=True).wait_for()

                page.get_by_role('button',name='Осіб: 1',exact=True).click()
                page.get_by_role('heading',name=edited,exact=True).wait_for()
                page.get_by_role('button',name='Джерел: 1',exact=True).click()
                page.get_by_role('heading',name=book,exact=True).wait_for()
                page.get_by_role('button',name='Знахідок: 0',exact=True).click()
                page.get_by_role('heading',name='Знахідки й докази',exact=True).wait_for()
                page.get_by_role('button',name='На перевірку: 0',exact=True).click()
                page.get_by_role('heading',name='Немає кадрів на перевірку',exact=True).wait_for()
                page.get_by_role('button',name='Усі кадри',exact=True).click()
                page.get_by_text('4–5',exact=True).wait_for()
                page.get_by_role('button',name='Редагувати',exact=True).click()
                page.locator('#fields select[name=status]').select_option('recheck')
                page.get_by_role('button',name='Зберегти',exact=True).click()
                page.get_by_role('button',name='На перевірку: 1',exact=True).click()
                page.get_by_text('4–5',exact=True).wait_for()

                page.get_by_role('button',name='Дерево',exact=True).click()
                page.get_by_role('button',name=edited,exact=False).first.click()
                panel=page.get_by_role('region',name='Картка особи')
                panel.get_by_role('heading',name=edited,exact=True).wait_for()
                assert page.locator('.tree-focus').is_visible()
                assert not page.locator('#editor').is_visible()
                assert panel.bounding_box()['x']>page.locator('.tree-focus').bounding_box()['x']
                page.keyboard.press('Escape')
                assert not panel.is_visible()
                page.locator('.tree-node').first.click()
                panel.get_by_role('button',name='Редагувати',exact=True).click()
                page.get_by_label('Ім’я й прізвище в оригіналі').wait_for()
                page.get_by_role('button',name='Скасувати',exact=True).click()
                panel.get_by_role('button',name='Закрити картку особи').click()
                assert not panel.is_visible()
                page.set_viewport_size({'width':390,'height':844})
                page.locator('.tree-node').first.click()
                panel.wait_for()
                assert page.locator('.tree-focus').is_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                assert not errors,errors
                browser.close()
        finally:
            p.terminate();p.wait(timeout=10)
if __name__=='__main__': main()
