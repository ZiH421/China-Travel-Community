const S={lang:'zh',city:'',tab:'home',post:null,trip:null,msg:'',draft:{title:'',body:'',stops:[]},me:null,cities:[]};
let token=sessionStorage.getItem('t'),seq=0;
const $=id=>document.getElementById(id),t=(z,e)=>S.lang=='zh'?z:e;
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const name=p=>esc(S.lang=='en'&&p.name_en?p.name_en:p.name_zh);
const staff=()=>S.me?.roles.some(r=>r=='reviewer'||r=='super_admin');
const errors={invalid_credentials:'账号或密码错误，或账号暂时锁定',account_exists:'账号已注册',not_authenticated:'请先登录',invalid_status:'当前状态不能提交',not_found:'内容不存在或无权访问'};
async function api(path,method='GET',body){
  const r=await fetch(path,{method,headers:{'Content-Type':'application/json',...(token&&{Authorization:'Bearer '+token})},body:body&&JSON.stringify(body)});
  if(r.status==204)return null;
  const d=await r.json().catch(()=>({}));
  if(!r.ok){if(r.status==401&&path!='/auth/login'){token=null;S.me=null;sessionStorage.removeItem('t')}
    throw Error(typeof d.detail=='string'?(errors[d.detail]||d.detail):t('请检查填写内容（密码至少 10 位）','Check your input (password needs 10+ characters)'))}
  return d;
}
async function run(fn){S.msg='';try{await fn()}catch(e){S.msg=e.message}draw()}
const go=(tab,extra={})=>run(()=>Object.assign(S,{tab,post:null,trip:null},extra));
const btn=(label,code,cls='')=>`<button class="${cls}" onclick="${code}">${label}</button>`;
const needLogin=()=>`<div class="box">${t('请先登录','Please sign in')} ${btn(t('登录或注册','Sign in'),"go('me')",'p')}</div>`;
const save=(type,id)=>btn(t('加入行程','Add to trip'),`addTrip('${type}','${id}')`);
function addTrip(item_type,item_id){run(async()=>{
  if(!S.me)throw Error(t('请先登录','Please sign in'));
  let list=await api('/collections');
  let id=S.target&&list.some(c=>c.id==S.target)?S.target:list[0]?.id;
  if(!id)id=(await api('/collections','POST',{title:t('我的行程','My trip')})).id;
  await api(`/collections/${id}/items`,'POST',{item_type,item_id});
  S.msg=t('已加入行程','Added to trip');
})}
const V={};
V.home=async()=>{
  if(S.post){const p=await api('/posts/'+S.post);
    return `${btn(t('返回','Back'),"go('home')")}<h1>${esc(p.title)}</h1><div class="box"><p style="white-space:pre-wrap">${esc(p.body)}</p><ul class="route">${p.stops.map(s=>`<li>${s.stop_order}. ${name(s)} ${save('place',s.place_id)}</li>`).join('')}</ul></div>${save('post',p.id)}`}
  const list=await api('/posts?limit=50&city_id='+S.city);
  return `<h1>${t('读一篇攻略，走一趟真实的中国','Read a guide, then walk it')}</h1><div class="grid">${list.map(p=>`<div class="box"><span class="tag">${p.language}</span><h3>${esc(p.title)}</h3>${btn(t('阅读','Read'),`go('home',{post:'${p.id}'})`,'p')}</div>`).join('')||t('这个城市还没有已发布的攻略。','No published guides for this city yet.')}</div>`};
V.map=async()=>{
  const list=await api('/places?limit=100&city_id='+S.city);
  const span=k=>{const a=list.map(p=>p[k]),lo=Math.min(...a),d=Math.max(...a)-lo;return v=>d?15+70*(v-lo)/d:50},x=span('lng'),y=span('lat');
  return `<h2>${t('地点','Places')}</h2><div class="map">${list.map(p=>`<span class="pin tag" style="left:${x(p.lng)}%;top:${100-y(p.lat)}%">${name(p)}</span>`).join('')}</div><p class="mute">${t('按坐标绘制的相对位置示意，不是地图','Relative positions from coordinates, not a map')}</p>${list.map(p=>`<div class="box row"><span style="margin-right:auto">${name(p)}<br><span class="mute">${esc(p.address_zh)}</span></span>${save('place',p.id)}</div>`).join('')||t('暂无地点','No places yet')}`};
V.pub=async()=>{
  if(!S.me)return needLogin();
  const places=await api('/places?limit=100&city_id='+S.city),d=S.draft;
  return `<h2>${t('发布攻略','Publish a guide')}</h2><div class="box"><label>${t('标题','Title')}<input maxlength="80" value="${esc(d.title)}" oninput="S.draft.title=this.value"></label><label>${t('正文','Body')}<textarea rows="6" oninput="S.draft.body=this.value">${esc(d.body)}</textarea></label><p>${t('按游览顺序点选地点','Tap places in visiting order')}</p><div class="row">${places.map(p=>btn((d.stops.indexOf(p.id)+1||'+')+' '+name(p),`stop('${p.id}')`,d.stops.includes(p.id)?'on':'')).join('')}</div>${btn(t('提交审核','Submit for review'),'publish()','p')}</div>`};
function stop(id){const a=S.draft.stops;S.draft.stops=a.includes(id)?a.filter(i=>i!=id):[...a,id];draw()}
function publish(){run(async()=>{const d=S.draft;
  if(!d.title.trim()||!d.body.trim())throw Error(t('请填写标题和正文','Add a title and body'));
  const {id}=await api('/posts','POST',{city_id:S.city,language:S.lang,title:d.title,body:d.body});
  S.draft={title:'',body:'',stops:[]};S.tab='me';
  await api(`/posts/${id}/places`,'PUT',d.stops.map(place_id=>({place_id})));
  await api(`/posts/${id}/submit`,'POST');
  S.msg=t('已提交，等待审核','Submitted for review');
})}
V.trips=async()=>{
  if(!S.me)return needLogin();
  if(S.trip){const c=await api('/collections/'+S.trip);S.items=c.items.map(i=>i.id);
    return `${btn(t('返回','Back'),"go('trips')")}<h2>${esc(c.title)}</h2>${c.items.map((i,n)=>`<div class="box row"><span style="margin-right:auto">${n+1}. ${esc(i.title)}</span>${n?btn('↑',`up(${n})`):''}${btn(t('移除','Remove'),`drop('${i.id}')`)}</div>`).join('')}${btn(t('查看路线','View route'),'route()','p')}<div id="rt"></div>`}
  const list=await api('/collections');
  return `<h2>${t('旅行计划','Trips')}</h2><div class="row"><input id="tn" maxlength="80" placeholder="${t('新行程名称','New trip name')}">${btn(t('新建','Create'),'newTrip()','p')}</div>${list.map(c=>`<div class="box row"><span style="margin-right:auto">${esc(c.title)}</span>${btn(t('打开','Open'),`S.target='${c.id}';go('trips',{trip:'${c.id}'})`)}</div>`).join('')}<p class="mute">${t('“加入行程”会放入最近打开的行程。','“Add to trip” uses the trip you opened last.')}</p>`};
function newTrip(){const title=$('tn').value.trim();if(title)run(async()=>{S.target=(await api('/collections','POST',{title,city_id:S.city})).id})}
function up(n){const a=[...S.items];[a[n-1],a[n]]=[a[n],a[n-1]];run(()=>api(`/collections/${S.trip}/order`,'PUT',a))}
function drop(id){run(()=>api(`/collections/${S.trip}/items/${id}`,'DELETE'))}
async function route(){try{const s=await api(`/collections/${S.trip}/route`);$('rt').innerHTML=s.length?`<ul class="route">${s.map(p=>`<li>${esc(p.title)}</li>`).join('')}</ul>`:t('行程里还没有地点，请在攻略或地点页添加。','No places in this trip yet.')}catch(e){$('rt').textContent=e.message}}
V.tours=async()=>`<h2>${t('导游服务','Tours')}</h2><div class="box">${t('需求与报价接口尚未开发，暂未开放。','Requests and quotes are not available yet.')}</div>`;
V.me=async()=>{
  if(!S.me)return `<h2>${t('登录或注册','Sign in')}</h2><div class="box"><label>${t('邮箱或 +国家码手机号','Email or +phone')}<input id="ac"></label><label>${t('密码（至少 10 位）','Password (10+)')}<input id="pw" type="password"></label><label><input type="checkbox" id="ok" style="width:auto"> ${t('注册时同意服务条款与隐私政策（草案，尚未发布正文）','I accept the draft terms and privacy policy')}</label><div class="row">${btn(t('登录','Sign in'),'auth(false)','p')}${btn(t('注册','Register'),'auth(true)')}</div></div>`;
  const mine=await api('/me/posts');
  let admin='';
  if(staff()){const q=await api('/admin/posts');
    admin=`<h2>${t('待审核攻略','Pending')}</h2>${q.map(p=>`<div class="box"><h3>${esc(p.title)}</h3><p style="white-space:pre-wrap">${esc(p.body)}</p>${btn(t('通过','Approve'),`review('${p.id}',true)`,'p')} ${btn(t('驳回','Reject'),`review('${p.id}',false)`)}</div>`).join('')||'-'}<h2>${t('录入地点（当前城市）','Add a place')}</h2><div class="box">${[['name_zh','中文名'],['address_zh','地址'],['lat','纬度 WGS84'],['lng','经度 WGS84'],['source','信息来源']].map(f=>`<label>${f[1]}<input id="f_${f[0]}"></label>`).join('')}<label>类别<select id="f_category"><option value="food">美食</option><option value="sight">景点</option><option value="hotel">住宿</option><option value="experience">体验</option></select></label><div class="row">${btn('录入并发布','addPlace()','p')}</div></div>`}
  return `<h2>${esc(S.me.display_name)}</h2>${btn(t('退出','Sign out'),'logout()')}<h2>${t('我的攻略','My guides')}</h2>${mine.map(p=>`<div class="box row"><span style="margin-right:auto">${esc(p.title)}</span><span class="tag">${p.status}</span>${p.status=='draft'?btn(t('提交审核','Submit'),`submit('${p.id}')`):''}</div>`).join('')||'-'}${admin}`};
function auth(isNew){const body={account:$('ac').value,password:$('pw').value},ok=$('ok').checked;run(async()=>{
  if(isNew){if(!ok)throw Error(t('请先勾选同意','Please accept the terms'));Object.assign(body,{display_name:body.account.split('@')[0].slice(0,40),accept_terms:true,language:S.lang})}
  token=(await api(isNew?'/auth/register':'/auth/login','POST',body)).access_token;sessionStorage.setItem('t',token);S.me=await api('/me')})}
function logout(){run(async()=>{await api('/auth/logout','POST');token=null;S.me=null;S.target=null;S.draft={title:'',body:'',stops:[]};sessionStorage.removeItem('t')})}
function submit(id){run(()=>api(`/posts/${id}/submit`,'POST'))}
function review(id,approve){const reason=approve?'ok':prompt('驳回原因');if(reason)run(()=>api(`/admin/posts/${id}/review`,'POST',{approve,reason}))}
function addPlace(){const b={city_id:S.city};for(const k of ['name_zh','address_zh','lat','lng','source','category'])b[k]=$('f_'+k).value;run(async()=>{
  const {id}=await api('/admin/places','POST',b);await api(`/admin/places/${id}/status`,'POST',{status:'published',reason:'entered by staff'});S.msg='已发布'})}
async function draw(){
  const n=++seq;
  $('hd').innerHTML=`<b>China Travel</b><select aria-label="city" onchange="go(S.tab,{city:this.value,draft:{...S.draft,stops:[]}})">${S.cities.map(c=>`<option value="${c.id}" ${c.id==S.city?'selected':''}>${esc(t(c.name_zh,c.name_en))}</option>`).join('')}</select>${btn(t('English','中文'),"S.lang=t('en','zh');draw()")}`;
  $('nv').innerHTML=[['home','首页','Home'],['map','地点','Explore'],['pub','发布','Publish'],['trips','行程','Trips'],['tours','导游','Tours'],['me','我的','Me']].map(a=>btn(t(a[1],a[2]),`go('${a[0]}')`,S.tab==a[0]?'on':'')).join('');
  let html;try{html=await V[S.tab]()}catch(e){html=`<div class="box">${esc(e.message)}</div>`}
  if(n==seq)$('app').innerHTML=`<p role="status">${esc(S.msg)}</p>`+html;
}
(async()=>{S.cities=await api('/cities');S.city=(S.cities.find(c=>c.name_en=='Chengdu')||S.cities[0]).id;if(token)S.me=await api('/me').catch(()=>null);draw()})();
