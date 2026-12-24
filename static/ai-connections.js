/* OAuth credentials stay with the client. This UI uses the existing HttpOnly session. */
let accountId;
const content=document.querySelector('#ai-content'), status=document.querySelector('#ai-status');
const node=(tag,text,cls)=>{const el=document.createElement(tag);if(text!=null)el.textContent=text;if(cls)el.className=cls;return el;};
const actions=()=>node('div',null,'actions');
const card=title=>{const el=node('section',null,'card');el.append(node('h2',title));return el;};
const date=value=>value?new Date(value*1000).toLocaleString('ar-SA-u-ca-gregory'):'لم يُستخدم بعد';
async function call(path,method='GET',data){
  const response=await fetch(path,{method,headers:{'Content-Type':'application/json',...(accountId?{'X-Taskline-Account':String(accountId)}:{})},body:data?JSON.stringify(data):undefined,cache:'no-store'});
  if(response.status===401){location.replace('/account.html?next='+encodeURIComponent(location.pathname+location.search));throw new Error('يلزم تسجيل الدخول');}
  const value=await response.json();if(!response.ok)throw new Error(value.error_description||value.error||'تعذر تنفيذ الطلب');return value;
}
function button(text,fn,cls){const el=node('button',text,cls);el.type='button';el.addEventListener('click',async()=>{el.disabled=true;status.textContent='';try{await fn();}catch(error){status.textContent=error.message;}finally{el.disabled=false;}});return el;}
function scopesBox(scopes,selected){const box=node('div');for(const [key,label] of Object.entries(scopes)){const row=node('label'),input=node('input');input.type='checkbox';input.value=key;input.checked=selected.includes(key);row.append(input,node('span',label+' ('+key+')'));box.append(row);}return box;}
const selected=box=>[...box.querySelectorAll('input:checked')].map(el=>el.value).join(' ');
async function authorize(){
  const request=new URLSearchParams(location.search).get('request');
  const data=await call('/api/ai/authorize?request='+encodeURIComponent(request||''));
  accountId=data.account_id;
  const panel=card(data.client_name);panel.append(node('p','يطلب هذا التطبيق الوصول إلى حسابك: '+data.account),node('p','العميل: '+data.client_id,'muted'),node('p','سيعود التفويض إلى: '+data.redirect_uri,'muted'));
  panel.append(node('p','يستمر هذا التفويض مع التجديد التلقائي لمدة تصل إلى '+Math.round(data.refresh_token_seconds/86400)+' يومًا. يمكنك إلغاؤه في أي وقت.'));
  panel.append(node('p','اختر الصلاحيات التي توافق عليها. يمكنك إلغاء الاتصال لاحقًا من إعدادات Taskline.'));
  const box=scopesBox(data.scopes,Object.keys(data.scopes));panel.append(box);
  const buttons=actions();
  for(const [label,approve] of [['السماح بالاتصال',true],['رفض',false]])buttons.append(button(label,async()=>{
    const result=await call('/api/ai/authorize','POST',{request,scope:selected(box),approve});location.assign(result.redirect_uri);
  },approve?'primary':''));panel.append(buttons);content.replaceChildren(panel);
}
async function load(){
  const [data,audit,approvals]=await Promise.all([call('/api/ai/connections'),call('/api/ai/audit'),call('/api/ai/approvals')]);
  accountId=data.account_id;
  content.replaceChildren();const info=card('رابط الاتصال');const url=node('input',null,'url');url.value=data.mcp_url;url.readOnly=true;url.setAttribute('aria-label','MCP URL');info.append(url,button('نسخ الرابط',async()=>{await navigator.clipboard.writeText(data.mcp_url);status.textContent='تم نسخ رابط MCP';}),node('p','مدة الوصول: '+Math.round(data.access_token_seconds/60)+' دقيقة. صلاحية التفويض والتجديد: '+Math.round(data.refresh_token_seconds/86400)+' يومًا. يتولى العميل التجديد تلقائيًا.'));
  const docs=node('a','توثيق REST API (OpenAPI)');docs.href=data.api_documentation;info.append(docs);const skill=node('a','تنزيل سكيل Taskline');skill.href='/taskline-skill.zip';skill.download='taskline-skill.zip';const links=actions();links.append(skill);info.append(links);content.append(info);
  if(approvals.pending.length){const panel=card('عمليات تنتظر موافقتك');panel.append(node('p','راجع العملية والقيم قبل الموافقة. لن تُنفّذ تلقائيًا؛ يعود العميل لتنفيذ نفس الطلب بعد الموافقة.'));
    for(const item of approvals.pending){const entry=node('div');entry.append(node('pre',JSON.stringify(JSON.parse(item.summary),null,2)),node('small','تنتهي: '+date(item.expires_at)));const buttons=actions();
      buttons.append(button(item.approved?'تمت الموافقة':'أوافق على تنفيذ هذه العملية',async()=>{await call('/api/ai/approvals','POST',{id:item.id,approve:true});await load();},'primary'),button('رفض',async()=>{await call('/api/ai/approvals','POST',{id:item.id,approve:false});await load();}));if(item.approved)buttons.firstChild.disabled=true;entry.append(buttons);panel.append(entry);}content.append(panel);}
  const connections=card('التطبيقات والوكلاء المرتبطون');if(!data.connections.length)connections.append(node('p','لا توجد اتصالات مفوّضة حتى الآن.'));
  for(const item of data.connections){const panel=card(item.client_name);const names={active:'نشط',revoked:'ملغى',expired:'منتهي'};panel.append(node('p','الحالة: '+names[item.status]),node('p','الإنشاء: '+date(item.created_at)+' — آخر استخدام: '+date(item.last_used)),node('p','انتهاء التفويض: '+date(item.expires_at)));
    const granted=item.scopes.split(' ');const details=node('details');details.append(node('summary','عرض الصلاحيات وتعديلها'));const box=scopesBox(Object.fromEntries(granted.map(scope=>[scope,data.scopes[scope]])),granted);details.append(box,node('p','يمكنك تقليل الصلاحيات هنا. لإضافة صلاحيات جديدة، أعد التفويض من التطبيق المتصل.','muted'));
    if(item.status==='active'){details.append(button('حفظ الصلاحيات',async()=>{await call('/api/ai/connections/'+item.id,'PUT',{scope:selected(box)});await load();}));panel.append(button('إلغاء هذا الاتصال',async()=>{if(confirm('إلغاء الاتصال وإبطال توكناته؟')){await call('/api/ai/connections/'+item.id,'DELETE',{});await load();}},'danger'));}else box.querySelectorAll('input').forEach(el=>el.disabled=true);
    panel.append(details);connections.append(panel);
  }
  if(data.connections.some(c=>c.status==='active'))connections.append(button('إلغاء جميع الاتصالات',async()=>{if(confirm('إلغاء جميع الاتصالات الخارجية وإبطال توكناتها؟')){await call('/api/ai/connections','DELETE',{confirm:true});await load();}},'danger'));
  content.append(connections);
  const guide=card('طريقة الربط');guide.append(node('p','ChatGPT وClaude: أضف خادم MCP بعيدًا من إعدادات التطبيقات أو الموصلات المخصصة، ثم أدخل الرابط أعلاه واختر OAuth. سجّل الدخول ووافق على الصلاحيات. توفر هذه الخيارات يختلف حسب المنصة والحساب.'));
  guide.append(node('p','Codex والوكلاء المحليون: استخدم عميل MCP يدعم Streamable HTTP وOAuth مع PKCE وتجديد التوكنات. توجد إعدادات وأمثلة في AI-INTEGRATION.md داخل المشروع.'));
  guide.append(node('p','n8n والتكاملات الأخرى: استخدم OAuth Authorization Code مع PKCE وواجهة REST الموثقة، أو عقدة MCP المتوافقة مع OAuth. يحتاج العميل إلى تخزين Refresh Token وتجديد Access Token عند انتهاء صلاحيته.'));content.append(guide);
  const history=card('سجل عمليات الذكاء الاصطناعي');for(const event of audit.events){const row=node('div',null,'audit');row.append(node('strong',event.client_name+' — '+event.tool),node('p',event.status+' · '+event.workspace+' · '+event.created_at),node('small','Request ID: '+event.request_id));history.append(row);}if(!audit.events.length)history.append(node('p','لم تُنفّذ عمليات بعد.'));content.append(history);
}
(document.body.hasAttribute('data-authorize')?authorize():load()).catch(error=>status.textContent=error.message);
