"""Real mouse/touch contact ordering against an isolated finance API."""
import base64
import json
import time
from pathlib import Path


def check_contact_order(dev, run, click, wait_for):
    card_ids = "[...document.querySelectorAll('#debts-section [data-debt-list]')].map(el=>Number(el.dataset.debtList))"
    original = run("api('/api/debts')")
    personal_order = [row['id'] for row in original]
    for space in ('personal', 'work'):
        dev.evaluate(f"workspace='{space}'; applyWorkspace()")
        run("setView('debts')")
        if space == 'work':
            for title in ('First work contact', 'Second work contact', 'Third work contact'):
                run(f"api('/api/debts',{{method:'POST',body:JSON.stringify({{title:{json.dumps(title)}}})}})")
            run('TasklineDebts.load()')
        assert not dev.evaluate("document.querySelector('.debt-order-controls') !== null")
        assert dev.evaluate("document.querySelectorAll('.debt-management-actions').length") == 0
        click('[data-debt-action=order]')
        assert dev.evaluate("document.querySelector('[data-debt-action=order]').getAttribute('aria-pressed')") == 'true'
        assert dev.evaluate("document.querySelectorAll('.debt-management-actions').length") == 3
        assert dev.evaluate("document.querySelector('.debt-card:first-child [data-debt-action=move-up]').disabled")
        assert dev.evaluate("document.querySelector('.debt-card:last-child [data-debt-action=move-down]').disabled")

        def idle():
            wait_for(lambda: dev.evaluate("!document.querySelector('[data-debt-action=drag]').disabled"))

        before = dev.evaluate(card_ids)
        expected = [before[1], before[0], *before[2:]]
        click('.debt-card:first-child [data-debt-action=move-down]')
        idle()
        assert dev.evaluate(card_ids) == expected
        run('TasklineDebts.load()')
        assert dev.evaluate(card_ids) == expected
        click('.debt-card:nth-child(2) [data-debt-action=move-up]')
        idle()
        assert dev.evaluate(card_ids) == before
        # Arrow keys on the drag handle provide another keyboard route.
        dev.evaluate("document.querySelector('[data-debt-action=drag]').focus()")
        dev.call('Input.dispatchKeyEvent', {'type':'keyDown','key':'ArrowDown','code':'ArrowDown'})
        idle()
        assert dev.evaluate(card_ids) == expected
        # Editing a contact must keep its custom position in the client too.
        click('.debt-card:first-child [data-debt-action=rename]')
        dev.evaluate("document.querySelector('#debt-edit-form').requestSubmit()")
        wait_for(lambda: dev.evaluate("!document.querySelector('#debt-editor').open"))
        assert dev.evaluate(card_ids) == expected
        # A failed save restores the prior order and leaves an actionable error.
        dev.evaluate("window.orderFetch=window.fetch; window.fetch=(url,opts)=>String(url).includes('/debts/reorder') ? Promise.reject(new Error('Offline fixture')) : orderFetch(url,opts)")
        click('.debt-card:first-child [data-debt-action=move-down]')
        idle()
        assert dev.evaluate(card_ids) == expected
        assert dev.evaluate("document.querySelector('#debts-section [role=alert]').textContent.includes('Offline fixture')")
        dev.evaluate('window.fetch=window.orderFetch')
        for touch, width, lang in ((False,1440,'en'), (True,390,'ar')):
            dev.call('Emulation.setDeviceMetricsOverride', {'width':width,'height':900,'deviceScaleFactor':1,'mobile':touch})
            dev.evaluate(f"language='{lang}'; applyLanguage()")
            before = dev.evaluate(card_ids)
            expected = [before[1],before[0],*before[2:]]

            def drag(cancel=False):
                points = run("""(async()=>{
                  const cards=document.querySelectorAll('#debts-section .debt-card');
                  cards[0].scrollIntoView({block:'start'}); window.scrollBy(0,-120);
                  await new Promise(resolve=>requestAnimationFrame(resolve));
                  const h=cards[0].querySelector('[data-debt-action=drag]').getBoundingClientRect();
                  const t=cards[1].getBoundingClientRect();
                  return {x:h.x+h.width/2,y:h.y+h.height/2,end:t.bottom-8};
                })()""")
                x,y=points['x'],points['y']
                if touch:
                    dev.call('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x,'y':y,'id':1}]})
                else:
                    dev.call('Input.dispatchMouseEvent',{'type':'mousePressed','x':x,'y':y,'button':'left','clickCount':1})
                for step in range(1,7):
                    current=y+(points['end']-y)*step/6
                    if touch:
                        dev.call('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x,'y':current,'id':1}]})
                    else:
                        dev.call('Input.dispatchMouseEvent',{'type':'mouseMoved','x':x,'y':current,'button':'left','buttons':1})
                    time.sleep(.02)
                if cancel and not touch:
                    dev.call('Input.dispatchKeyEvent',{'type':'keyDown','key':'Escape','code':'Escape'})
                if touch:
                    dev.call('Input.dispatchTouchEvent',{'type':'touchCancel' if cancel else 'touchEnd','touchPoints':[]})
                else:
                    dev.call('Input.dispatchMouseEvent',{'type':'mouseReleased','x':x,'y':points['end'],'button':'left','clickCount':1})
            drag(cancel=True)
            assert dev.evaluate(card_ids) == before
            drag()
            idle()
            assert dev.evaluate(card_ids) == expected
            assert [row['id'] for row in run("api('/api/debts')")] == expected
            run('TasklineDebts.load()')
            assert dev.evaluate(card_ids) == expected
            assert dev.evaluate('document.documentElement.scrollWidth <= innerWidth')
            if touch:
                for check_width in (320,390):
                    dev.call('Emulation.setDeviceMetricsOverride',{'width':check_width,'height':844,'deviceScaleFactor':1,'mobile':True})
                    assert dev.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    assert dev.evaluate("[...document.querySelectorAll('.debt-order-controls button')].every(el=>el.getBoundingClientRect().height>=44)")
                shot=dev.call('Page.captureScreenshot',{'format':'png'})
                Path('/tmp/taskline-contact-order-mobile.png').write_bytes(base64.b64decode(shot['data']))
            print(f'PASS contact order {space}/{lang}: buttons, keyboard, drag, cancellation, failure recovery and reload',flush=True)
        click('[data-debt-action=order]')
        assert not dev.evaluate("document.querySelector('.debt-order-controls') !== null")
        assert dev.evaluate("document.querySelectorAll('.debt-management-actions').length") == 0
        dev.call('Page.reload')
        wait_for(lambda: dev.evaluate('window.tasklineReady === true'))
        dev.evaluate(f"workspace='{space}'; applyWorkspace()")
        run("setView('debts')")
        assert dev.evaluate(card_ids) == expected
    dev.evaluate("workspace='personal'; applyWorkspace(); language='en'; applyLanguage()")
    run("setView('debts')")
    run(f"api('/api/debts/reorder',{{method:'PUT',body:JSON.stringify({{ids:{json.dumps(personal_order)}}})}})")
    run('TasklineDebts.load()')
    assert dev.evaluate('uiErrors') == []
