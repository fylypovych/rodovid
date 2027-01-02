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
                browser=pw.chromium.launch(headless=True,channel=os.environ.get("RODOVID_BROWSER_CHANNEL"),executable_path=os.environ.get("RODOVID_BROWSER_EXECUTABLE"))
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

                # Create a task from a specific source, inspect it from the task list,
                # verify the reverse link, filter and complete it.
                page.get_by_role('button',name='Книги та джерела',exact=True).click()
                page.get_by_role('button',name='+ Завдання',exact=True).click()
                task=uuid.uuid4().hex
                page.get_by_label('Що перевірити',exact=True).fill(task)
                page.get_by_label('Перший кадр',exact=True).fill('4')
                page.get_by_label('Останній кадр',exact=True).fill('5')
                page.get_by_role('button',name='Зберегти',exact=True).click()
                page.get_by_role('button',name='Завдання (1)',exact=True).click()
                page.get_by_role('heading',name=task,exact=True).wait_for()
                page.get_by_role('button',name='Книги та джерела: '+book,exact=True).click()
                page.get_by_label('Назва книги / справи').wait_for()
                page.get_by_role('button',name='Скасувати',exact=True).click()
                page.get_by_role('button',name='Позначити виконаним',exact=True).click()
                page.locator('.card .tag.completed').get_by_text('Виконано',exact=True).wait_for()
                page.get_by_label('Фільтр завдань').select_option('active')
                page.get_by_role('heading',name='Немає завдань').wait_for()
                page.get_by_label('Фільтр завдань').select_option('completed')
                page.get_by_role('heading',name=task,exact=True).wait_for()

                # The default tree is now the main, non-modal stylized chart.
                page.get_by_role('button',name='Дерево',exact=True).click()
                chart=page.get_by_role('region',name='Стилізований родовід')
                chart.wait_for()
                panel=page.get_by_role('region',name='Картка особи')
                assert page.locator('main #pedigree').count()==1 and page.locator('dialog[open]').count()==0
                root=page.request.get(url+'/api/all').json()['persons'][0]
                root_card=chart.locator('#pedigree-root')
                assert root_card.get_attribute('data-person-id')==str(root['id'])
                assert not chart.locator('#pedigree-close').is_visible()
                root_badge=root_card.locator('..').get_by_role('button',name='Потребує перевірки')
                root_badge.click()
                verification=page.locator('#verification')
                verification.wait_for()
                verification.get_by_role('heading',name='Конкретні причини не зафіксовано').wait_for()
                verification.get_by_role('button',name='Закрити перелік перевірки').click()
                assert chart.is_visible() and not panel.is_visible()
                root_card.click()
                panel.get_by_role('heading',name=edited,exact=True).wait_for()
                assert chart.is_visible() and not page.locator('#editor').is_visible()
                panel.get_by_role('button',name='Редагувати',exact=True).click()
                page.get_by_label('Ім’я й прізвище в оригіналі').wait_for()
                page.get_by_role('button',name='Скасувати',exact=True).click()
                page.keyboard.press('Escape')
                assert chart.is_visible() and not panel.is_visible()

                # Generated multi-generation genealogy and concrete evidence verification.
                def post(kind,value):
                    res=page.request.post(url+'/api/'+kind,data=value)
                    assert res.ok,res.text()
                    return res.json()
                grand,parent,partner,child,grandchild=[post('persons',{'name':uuid.uuid4().hex,'status':'confirmed'}) for _ in range(5)]
                for f in [
                    {'partner1':grand['id'],'children':[parent['id']]},
                    {'partner1':parent['id'],'children':[root['id']]},
                    {'partner1':root['id'],'partner2':partner['id'],'children':[child['id']]},
                    {'partner1':child['id'],'children':[grandchild['id']]},
                ]: post('families',{**f,'status':'confirmed'})
                source_id=page.request.get(url+'/api/all').json()['sources'][0]['id']
                pending=uuid.uuid4().hex; field=uuid.uuid4().hex; note=uuid.uuid4().hex
                post('evidence',{'title':pending,'person_id':root['id'],'source_id':source_id,'frame':7,'field':field,'status':'hypothesis','notes':note})
                page.reload()
                chart.wait_for()
                for record in [root,grand,parent,partner,child,grandchild]:
                    assert chart.locator('.pedigree-tile[data-person-id="%s"]'%record['id']).count()==1
                root_badge=chart.locator('#pedigree-root').locator('..').get_by_role('button',name='Потребує перевірки')
                root_badge.click()
                verification.wait_for()
                verification.get_by_role('heading',name=field,exact=True).wait_for()
                assert verification.get_by_text(note,exact=True).is_visible()
                assert verification.get_by_text('кадр 7',exact=False).is_visible()
                page.keyboard.press('Escape')
                assert not verification.is_visible() and chart.is_visible()
                chart.locator('#pedigree-depth').select_option('1')
                assert chart.locator('.pedigree-tile[data-person-id="%s"]'%grand['id']).count()==0
                chart.locator('#pedigree-depth').select_option('3')
                grand_icon=chart.locator('.pedigree-icon[data-pedigree-for="%s"]'%grand['id'])
                assert grand_icon.locator('svg').count()==1 and grand_icon.inner_text()==''
                grand_icon.click()
                assert chart.locator('#pedigree-root').get_attribute('data-person-id')==str(grand['id'])
                assert chart.is_visible() and not panel.is_visible()
                chart.locator('#pedigree-person').select_option(str(root['id']))
                assert chart.locator('#pedigree-root').get_attribute('data-person-id')==str(root['id'])
                chart.locator('.pedigree-tile[data-person-id="%s"]'%grand['id']).click()
                panel.get_by_role('heading',name=grand['name'],exact=True).wait_for()
                assert chart.is_visible()
                page.get_by_role('button',name='Особи',exact=True).click()
                ordinary_card=page.locator('.card').filter(has=page.get_by_role('heading',name=root['name'],exact=True))
                ordinary_card.get_by_role('button',name='Стилізований родовід').click()
                chart.wait_for()
                chart.get_by_role('button',name='Повернутися до картки').click()
                assert not chart.is_visible() and ordinary_card.is_visible()
                page.set_viewport_size({'width':390,'height':844})
                ordinary_card.get_by_role('button',name='Стилізований родовід').click()
                chart.wait_for()
                assert chart.bounding_box()['width']<=390
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                chart.get_by_role('button',name='Закрити родовід').click()
                assert not errors,errors
                browser.close()
        finally:
            p.terminate();p.wait(timeout=10)
if __name__=='__main__': main()
