const t = await b.tab('host')
await t.click({ label: 'Synthetic plain photo placeholder 크게 보기' }); await sleep(800)
const r = await t.fn(()=>{const d=document.querySelector('[role=dialog]'); const i=d.querySelector('img'); const cs=getComputedStyle(d); const ir=i&&i.getBoundingClientRect(); return {bg:cs.backgroundColor, pos:cs.position, z:cs.zIndex, inset:[d.getBoundingClientRect().x,d.getBoundingClientRect().y,d.getBoundingClientRect().width,d.getBoundingClientRect().height], img: i&&{src:i.src.slice(0,40), nat:[i.naturalWidth,i.naturalHeight], rect:[ir.x,ir.y,ir.width,ir.height], op:getComputedStyle(i).opacity}, html:d.outerHTML.slice(0,600)}})
await t.key('Escape')
return r
