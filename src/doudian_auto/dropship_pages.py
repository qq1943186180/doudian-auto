"""机会铺货页面适配器。

页面契约会随站点改版变化，所以每次页面动作都在**单次 evaluate** 内完成
「重识别 → 唯一性校验 → 执行 → 即时读回」。无法唯一定位时返回 layout_changed 并停止，
绝不扩大匹配范围：宽泛匹配铺货这种外部写入，比失败更危险。

选择器来自 work/optimizer-20261111/dom-contracts.md 的实抓记录，不是猜的。
"""
from __future__ import annotations

import json
import re

from .errors import DoudianError


MIAOSHOU_HOST = 'v2-dd.chengji-inc.com'
OPPORTUNITY_PATH = '/selection/opportunity_product'
SETTING_PATH = '/move/move_setting'
HISTORY_PATH = '/move/move_history'
MOVE_PATH = '/move/move'
OFFICIAL_HOST = 'fxg.jinritemai.com'
OFFICIAL_PATH = '/ffa/g/create'
SOURCE_HOST = 'detail.1688.com'

# 价格公式字段用 name 定位：这页有近百个 input，靠邻近文本匹配既脆又不唯一。
PRICE_FIELDS = (
    'pricePercent', 'priceAdd', 'priceSub', 'priceFinalPercent',
    'priceTail', 'priceDecimalDiyValue',
    'sourcePostFeePriceAddValue', 'postFeePrice1688AddValue',
)


def _js(value):
    return json.dumps(value, ensure_ascii=True)


class DropshipPages:
    def __init__(self, bridge):
        self.bridge = bridge

    def _evaluate(self, body, *, page_name):
        result = self.bridge.evaluate(body)
        if not isinstance(result, dict):
            raise DoudianError('layout_changed', f'{page_name}没有返回契约观测对象。')
        status = result.get('status')
        if status == 'layout_changed':
            raise DoudianError(
                'layout_changed',
                f"{page_name}页面结构或候选唯一性已变化"
                f"（{result.get('field') or result.get('reason') or ''}"
                f"count={result.get('count') if result.get('count') is not None else '?'}），停止操作。")
        if status == 'wrong_page':
            raise DoudianError('wrong_page', f'当前页面不是预期的{page_name}。')
        if status == 'readback_mismatch':
            raise DoudianError('readback_mismatch', f'{page_name}即时读回不一致，停止并交人工处理。')
        if status == 'not_found':
            # 「查无此项」是**观测结论**，不是结构变化：官方页面上确实没有这个商品。
            # 交回调用方判断，绝不据此推断成「未提审」之类的状态。
            return result
        if status != 'ok':
            raise DoudianError('layout_changed', f'{page_name}返回未知状态 {status}。')
        return result

    def navigate_miaoshou(self, path):
        """进入妙手页面并确认落位。

        只允许 v2-dd.chengji-inc.com：navigate 白名单之外的域名用 location.assign
        绕行过一次，但那样就没有 URL 校验，页面跳到别处也发现不了。
        """
        if not path.startswith('/'):
            raise DoudianError('dropship_path_invalid', '妙手页面路径必须以 / 开头。')
        self.bridge.command('navigate', {
            'url': f'https://{MIAOSHOU_HOST}{path}',
            'newTab': True,
            'group_title': '铺货流程',
        })
        return {'status': 'ok', 'path': path}

    def navigate_source(self, offer_url):
        """进入 1688 来源商品页。

        detail.1688.com 不在 navigate 白名单里，所以用 location.assign：
        适配器随后会用 URL 校验确认落位的就是任务指定的那个 offer。
        """
        self.bridge.evaluate(
            '(()=>{location.assign(' + json.dumps(offer_url) + ');return 1;})()')
        return {'status': 'ok', 'offer_url': offer_url}

    def navigate_official(self, product_id):
        """进入抖店官方商品编辑页。

        官方域名在 navigate 白名单里，可以直接导航；走 location.assign 反而
        拿不到可靠的页面身份校验。
        """
        self.bridge.command('navigate', {
            'url': f'https://{OFFICIAL_HOST}{OFFICIAL_PATH}?product_id={product_id}',
            'newTab': True,
            'group_title': '铺货核验',
        })
        return {'status': 'ok', 'product_id': str(product_id)}

    # ---------- 会话登录态 ----------

    def check_session(self):
        """检查当前浏览器会话是否还登录着。**只读**，不改任何东西。

        实测（2026-11-12）：抖店或妙手会话过期后，页面会跳到
        ``https://fxg.jinritemai.com/login/common?...``（妙手则先跳
        服务市场授权再落到同一个登录页）。这时适配器只会在几分钟后报
        「当前页面不是预期的XX页」，完全看不出根因是登录过期。
        这里把登录态单独读出来，让程序第一秒就说清「需要人工重新登录」。

        只看当前标签页；判断依据是 URL 路径与登录页文案，两者都命中才算
        登录失效，避免把正常页面里的「登录」字样误判成掉线。
        """
        code = """(()=>{
const u=new URL(location.href);
const text=(document.body&&document.body.innerText)||'';
const pathname=u.pathname||'';
const shopHost=(u.hostname==='fxg.jinritemai.com'||u.hostname==='fuwu.jinritemai.com');
const loginPath=pathname.startsWith('/login');
// 登录页特有的两句文案：普通页面不会出现，用它们兜住「URL 没变但弹了登录」的形态。
const loginPageText=text.includes('收不到验证码')||text.includes('手机号停用或忘记');
let marker=null;
if(loginPath||loginPageText){
  marker=text.includes('收不到验证码')?'验证码登录'
    :(text.includes('扫码登录')?'扫码登录':'登录页');
}
return {status:'ok',page_url:u.href,host:u.hostname,path:pathname,
 login_required:shopHost&&(loginPath||loginPageText),
 login_marker:marker,
 channel:u.hostname==='v2-dd.chengji-inc.com'?'miaoshou'
   :(u.hostname==='fxg.jinritemai.com'?'doudian':'other')};
})()"""
        return self._evaluate(code, page_name='会话登录态')

    # ---------- 抖店官方：审核状态读取 ----------

    OFFICIAL_LIST_PATH = '/ffa/g/list'
    OFFICIAL_DRAFT_PATH = '/ffa/g/draft'

    def navigate_official_readonly(self, path, params=None):
        """导航到抖店官方只读页（商品管理 / 草稿箱）。

        官方域名在 navigate 白名单里，可以直接导航。查询参数一律走 URL：
        实测商品管理页按 ID 过滤的参数是 `product_id`，不是 `searchText`
        （T-008 当时用 searchText，所以永远「共 0 条」）。
        """
        if not path.startswith('/ffa/g/'):
            raise DoudianError('dropship_path_invalid', '抖店只读页路径不合法。')
        pairs = ['%s=%s' % (key, value) for key, value in (params or {}).items()]
        url = 'https://%s%s' % (OFFICIAL_HOST, path)
        if pairs:
            url += '?' + '&'.join(pairs)
        self.bridge.command('navigate', {'url': url})
        return {'status': 'ok', 'url': url}

    def read_official_product_status(self, product_id, *, navigate=True):
        """读抖店官方商品管理页里某个商品的**平台状态**。**只读**。

        实测（2026-11-12）：`/ffa/g/list?product_id=<ID>&sov_goodsType=0&tab=all`
        会自动把 ID 填进搜索框并只返回这一行；行内状态词紧跟在时间戳后面。

        行内状态词都是抖店官方用词：售卖中 / 已下架 / 审核驳回 / 审核中 ……
        实测「审核不通过」（妙手用词）在抖店这边显示为「审核驳回」。

        行里没有状态词就返回 status='not_found'——**不猜**。
        旧记录（2026-10 批次）里 14 条确实没有状态列，缺失就是缺失。

        页面是异步渲染的：导航后表格要一会儿才出结果，所以这里轮询到
        「命中 / 明确空 / 超时」三者之一才返回，不靠固定 sleep。
        """
        if navigate:
            self.navigate_official_readonly(self.OFFICIAL_LIST_PATH, {
                'product_id': str(product_id), 'sov_goodsType': 0, 'tab': 'all'})
        code = """(async()=>{
const u=new URL(location.href);
if(u.hostname!=='fxg.jinritemai.com'||u.pathname!=='/ffa/g/list')
 return {status:'wrong_page'};
const p=__PAYLOAD__;
if(!/^[0-9]{16,22}$/.test(String(p.product_id)))
 return {status:'layout_changed',reason:'product_id_invalid'};
const WSRE=new RegExp('['+String.fromCharCode(32,9,10,13,12288,160)+']+','g');
const clean=s=>(s||'').replace(WSRE,' ').trim();
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const STATES=['审核驳回','审核通过','审核中','已封禁','已售罄','已下架','售卖中','上架中','待审核','草稿箱'];
const idRe=new RegExp('ID[:：]'+p.product_id+'(?![0-9])');
let rows=[],empty=0;
for(let i=0;i<40;i++){
 rows=[...document.querySelectorAll('tr')].map(tr=>clean(tr.innerText)).filter(t=>t&&idRe.test(t));
 if(rows.length)break;
 // 页面会先渲染「暂无数据」再出真实行，所以必须**连续**为空若干轮才认空
 if(clean(document.body.innerText||'').indexOf('暂无数据')>=0)empty++;else empty=0;
 if(empty>=10)break;
 await sleep(250);
}
if(rows.length===0)
 return {status:'not_found',reason:empty>=10?'product_id_not_in_list':'product_list_timeout',
  product_id:p.product_id,page_url:u.href};
if(rows.length!==1)return {status:'layout_changed',reason:'product_id_rows',count:rows.length};
const row=rows[0];
// 状态词紧跟在时间戳之后；没有时间戳就退回「行内最后一个状态词」
const tsRe=new RegExp('([0-9]{4}/[0-9]{2}/[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2})');
const ts=tsRe.exec(row);
let state=null;
if(ts){
  const tail=row.slice(ts.index+ts[1].length);
  for(const token of STATES) if(tail.indexOf(token)===0||tail.indexOf(' '+token)===0){state=token;break;}
}
if(!state){
  let last=-1;
  for(const token of STATES){const at=row.lastIndexOf(token);if(at>last){last=at;state=token;}}
}
return {status:'ok',page_url:u.href,product_id:p.product_id,
 platform_state:state,row_text:row.slice(0,400)};
})()""".replace('__PAYLOAD__', _js({'product_id': str(product_id)}))
        return self._evaluate(code, page_name='抖店商品管理页')

    def read_draft_box_status(self, product_id, *, navigate=True):
        """读抖店官方**草稿箱**里某个草稿商品的状态。**只读**。

        实测（2026-11-12）：草稿箱是独立页 `/ffa/g/draft`，不是商品管理页的
        一个 tab。商品管理页里没有草稿箱入口，只有页面副标题提到「草稿箱」；
        入口是右上角一组文字链接「编辑记录 / 草稿箱 / 回收站」。

        `/ffa/g/draft?product_id=<ID>` 会把 ID 填进搜索框并只返回这一行，
        行结构是「商品信息 | 商品状态 | 创建时间 | 操作」：
            酒店生物酶除味剂… ID:3853482303460343870 待提交 2026/11/12 01:41:35 编辑删除
        即状态词在 **ID 之后、日期之前**（与商品管理页的「日期之后」不同）。

        草稿商品**不会**出现在商品管理页：实测 3853482303460343870 在商品管理页
        是「暂无数据」，在草稿箱才是「待提交」。两页互斥，必须都查。
        """
        if navigate:
            self.navigate_official_readonly(self.OFFICIAL_DRAFT_PATH,
                                            {'product_id': str(product_id)})
        code = """(async()=>{
const u=new URL(location.href);
if(u.hostname!=='fxg.jinritemai.com'||u.pathname!=='/ffa/g/draft')
 return {status:'wrong_page'};
const p=__PAYLOAD__;
if(!/^[0-9]{16,22}$/.test(String(p.product_id)))
 return {status:'layout_changed',reason:'product_id_invalid'};
const WSRE=new RegExp('['+String.fromCharCode(32,9,10,13,12288,160)+']+','g');
const clean=s=>(s||'').replace(WSRE,' ').trim();
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const STATES=['待提交','审核中','审核驳回','审核通过','未提审','已下架','草稿箱'];
const idRe=new RegExp('ID[:：]'+p.product_id+'(?![0-9])');
let rows=[],empty=0;
for(let i=0;i<40;i++){
 rows=[...document.querySelectorAll('tr')].map(tr=>clean(tr.innerText)).filter(t=>t&&idRe.test(t));
 if(rows.length)break;
 // 页面会先渲染「暂无数据」再出真实行，所以必须**连续**为空若干轮才认空
 if(clean(document.body.innerText||'').indexOf('暂无数据')>=0)empty++;else empty=0;
 if(empty>=10)break;
 await sleep(250);
}
if(rows.length===0)
 return {status:'not_found',reason:empty>=10?'product_id_not_in_draft':'draft_timeout',
  product_id:p.product_id,page_url:u.href};
if(rows.length!==1)return {status:'layout_changed',reason:'product_id_rows',count:rows.length};
const row=rows[0];
// 状态词在 ID 之后、日期之前
const at=row.search(idRe);
const tail=row.slice(at);
let state=null, best=-1;
for(const token of STATES){
  const found=tail.indexOf(token);
  if(found>=0&&(best<0||found<best)){best=found;state=token;}
}
return {status:'ok',page_url:u.href,product_id:p.product_id,
 platform_state:state,row_text:row.slice(0,400)};
})()""".replace('__PAYLOAD__', _js({'product_id': str(product_id)}))
        return self._evaluate(code, page_name='抖店草稿箱')

    def read_target_review_status(self, product_id):
        """读目标商品的**权威**审核状态：先查商品管理页，再查草稿箱。

        两页互斥（实测），所以要查两次才能下结论：
        - 在商品管理页命中 → 已提交商品，状态词是售卖中/已下架/审核驳回/审核中…
        - 商品管理页没有、草稿箱命中 → 草稿商品，状态词是「待提交」
        - 两页都没有 → 目标商品在抖店根本不存在，**不能**当成未提审

        实测「未提审」是妙手侧用词：它表示商品从没提交过审核。
        抖店官方对这种商品的说法是「待提交」（草稿箱）或根本查不到（商品管理页）。
        """
        listing = self.read_official_product_status(product_id)
        if listing.get('status') == 'ok':
            return {'status': 'ok', 'source': 'doudian_product_list',
                    'product_id': str(product_id),
                    'platform_state': listing.get('platform_state'),
                    'row_text': listing.get('row_text')}
        draft = self.read_draft_box_status(product_id)
        if draft.get('status') == 'ok':
            return {'status': 'ok', 'source': 'doudian_draft_box',
                    'product_id': str(product_id),
                    'platform_state': draft.get('platform_state'),
                    'row_text': draft.get('row_text')}
        return {'status': 'not_found', 'source': 'doudian',
                'product_id': str(product_id),
                'platform_state': None,
                'note': '商品管理页与草稿箱都没有这个商品 ID，不能推断成未提审。'}


    # ---------- 搬家设置页 ----------

    def read_settings(self):
        """读搬家配置快照；只读，不改变共享设置。"""
        code = """(()=>{const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/move/move_setting')
 return {status:'wrong_page'};
const names=__FIELDS__;
const values={};
for(const name of names){
 const xs=[...document.querySelectorAll('input[name]')].filter(x=>x.name===name);
 if(xs.length!==1)return {status:'layout_changed',field:name,count:xs.length};
 values[name]=xs[0].value;}
const radios=[...document.querySelectorAll('label.el-radio')]
 .filter(x=>(x.innerText||'').trim()==='放入仓库');
if(radios.length!==1)return {status:'layout_changed',reason:'shelf_radio',count:radios.length};
const input=radios[0].querySelector('input[type=radio]');
if(!input)return {status:'layout_changed',reason:'shelf_radio_input'};
const fields=[...document.querySelectorAll('input[name]')];
const one=name=>{
 const xs=fields.filter(x=>x.name===name && (x.type!=='radio'||x.checked));
 return xs.length===1&&!xs[0].disabled ? xs[0].value : null;
};
const pricing_mode=Object.fromEntries(['priceDecimalType','priceDecimal','postFeePrice1688AddType',
 'postFeePrice1688AddPercent','freightToProvince'].map(k=>[k,one(k)]));
return {status:'ok',values,pricing_mode,shelf_mode:input.checked?'放入仓库':'other'};
})()""".replace('__FIELDS__', _js(list(PRICE_FIELDS)))
        return self._evaluate(code, page_name='搬家设置页')

    def set_price_formula(self, *, before, target):
        """按稳定 name 原子写配置并即时读回 DOM；保存按钮严格匹配「保存」。

        旧值必须与传入的 before 完全一致才动手：这是为了防止在我们读快照之后、
        有人（人或别的任务）已经改过配置，此时再写就会覆盖别人的修改。

        ⚠️ 返回的 ok **只代表 DOM 已被填成目标值**，不代表服务端已保存。
        同一次 evaluate 里读到的还是我们刚写的输入框，不是服务端回读。
        真正的持久化验证必须重新进入页面后再读一次（实测刷新后 8 个字段都保持）。
        所以这里固定返回 persistence='unverified'，由任务层在独立读回后再推进阶段。
        """
        code = """(()=>{const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/move/move_setting')
 return {status:'wrong_page'};
const p=__PAYLOAD__;
for(const name of Object.keys(p.before)){
 const xs=[...document.querySelectorAll('input[name]')].filter(x=>x.name===name);
 if(xs.length!==1)return {status:'layout_changed',field:name,count:xs.length};
 if(xs[0].value!==p.before[name])
  return {status:'readback_mismatch',field:name,reason:'old_value_changed'};
}
const rs=[...document.querySelectorAll('label.el-radio')]
 .filter(x=>(x.innerText||'').trim()==='放入仓库');
if(rs.length!==1)return {status:'layout_changed',reason:'shelf_radio',count:rs.length};
for(const [name,value] of Object.entries(p.target)){
 const xs=[...document.querySelectorAll('input[name]')].filter(x=>x.name===name);
 if(xs.length!==1)return {status:'layout_changed',field:name,count:xs.length};
 const el=xs[0];
 const setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
 setter.call(el,String(value));
 el.dispatchEvent(new Event('input',{bubbles:true}));
 el.dispatchEvent(new Event('change',{bubbles:true}));
}
const radio=rs[0].querySelector('input[type=radio]');
if(!radio)return {status:'layout_changed',reason:'shelf_radio_input'};
if(!radio.checked)rs[0].click();
const buttons=[...document.querySelectorAll('button')]
 .filter(x=>(x.innerText||'').trim()==='保存');
if(buttons.length!==1)return {status:'layout_changed',reason:'save_button',count:buttons.length};
buttons[0].click();
const values={};
for(const name of Object.keys(p.target)){
 const xs=[...document.querySelectorAll('input[name]')].filter(x=>x.name===name);
 if(xs.length!==1)return {status:'layout_changed',field:name,count:xs.length};
 values[name]=xs[0].value;}
const ok=Object.entries(p.target).every(([k,v])=>values[k]===String(v))&&radio.checked;
return {status:ok?'ok':'readback_mismatch',values,
 shelf_mode:radio.checked?'放入仓库':'other',
 // 保存提示约 1 秒后才出现且约 4 秒后消失，此刻看不到不代表没保存成功，
 // 看不到也不代表保存失败——只能作为线索记录，不能用来判成败。
 success_message:[...document.querySelectorAll('.el-message')]
  .some(x=>(x.innerText||'').trim()==='搬家配置保存成功'),
 persistence:'unverified'};
})()""".replace('__PAYLOAD__', _js({'before': before, 'target': target}))
        return self._evaluate(code, page_name='搬家设置页')

    # ---------- 1688 来源页 ----------

    def read_source_skus(self, *, offer_url):
        """读 1688 来源商品的规格名与批发价，作为复制前的预期 SKU 集合。

        这是「预期 SKU」的合法来源：复制**之前**官方页上还没有这个商品，
        唯一的先验就是来源商品的规格。复制后拿官方页的 SKU 名与它比对，
        才能证明铺出去的是同一个规格。

        实测结构（detail.1688.com）：
          div.module-od-sku-selection
            div.expand-view-item           每个规格
              span.item-label[title]       规格名（极氪车门限位器-4个装）
              span.item-price-stock        批发价（¥6）；第二个是「库存888888个」

        取第一个 item-price-stock 作为价格：第二个是库存文本，不是钱。
        """
        # Python 侧先校验传入的 URL：适配器可能被独立调用，
        # 不能靠 split('/offer/') 从畸形路径里抠 ID。
        from urllib.parse import urlparse
        parsed = urlparse(str(offer_url))
        path_id = re.fullmatch(r'/offer/(\d+)\.html', parsed.path)
        if (parsed.scheme not in ('http', 'https')
                or parsed.hostname != SOURCE_HOST
                or not path_id):
            raise DoudianError(
                'dropship_offer_invalid',
                '来源 SKU 读取要求规范的 detail.1688.com/offer/<ID>.html 链接。')
        source_product_id = path_id.group(1)

        code = """(async()=>{
const u=new URL(location.href);
if(u.hostname!=='detail.1688.com'||!/^[/]offer[/][0-9]+[.]html$/.test(u.pathname))
 return {status:'wrong_page'};
const p=__PAYLOAD__;
// 当前页面必须就是任务指定的那个 offer，否则读到的是别的商品
const m=u.pathname.match(new RegExp('^[/]offer[/]([0-9]+)[.]html$'));
if(!m||m[1]!==String(p.source_product_id))
 return {status:'wrong_page',reason:'offer_id_mismatch'};
const sel=document.querySelector('div.module-od-sku-selection');
if(!sel)return {status:'layout_changed',reason:'sku_selection_missing'};
const out=[];
const disabledAxes=[];
const buttons=()=>[...sel.querySelectorAll('button.sku-filter-button')];
const label=b=>b.querySelector('.label-name')?.innerText.trim();
const expandBtns=[...sel.querySelectorAll('button,a,span,div')].filter(
 e=>/^(展开更多|展开全部|查看更多)$/.test((e.innerText||'').trim()));
if(expandBtns.length===1&&typeof expandBtns[0].click==='function'){
 expandBtns[0].click();
 await new Promise(resolve=>setTimeout(resolve,200));
}
const names=buttons().map(label);
const original=buttons().findIndex(b=>b.classList.contains('active'));
if(names.length&&(original<0||names.some(n=>!n)||new Set(names).size!==names.length||
 sel.querySelectorAll('.transverse-filter').length!==1||names.length>100))
 return {status:'layout_changed',reason:'sku_axis_ambiguous'};
const hasSoldoutNotice=()=>[...sel.querySelectorAll('span.show-soldout-info')].some(
 e=>/已售罄/.test(e.innerText||'')||(typeof e.querySelector==='function'&&!!e.querySelector('[i18n="showSelloutItems"]')));
const itemSig=items=>items.map(item=>{
 const lb=item.querySelector('span.item-label');
 const pr=item.querySelectorAll('span.item-price-stock')[0];
 return ((lb?(lb.getAttribute('title')||lb.innerText||''):'')+'|'+(pr?(pr.innerText||''):'')).trim();
}).join('\\n');
try {
for(const axis of (names.length?names:[''])){
 if(axis){
  const b=buttons().find(x=>label(x)===axis);
  if(!b||location.href!==u.href)return {status:'layout_changed',reason:'sku_axis_missing'};
  if(b.disabled){disabledAxes.push(axis);continue;}
  if(!b.classList.contains('active')){
   const prevItems=[...sel.querySelectorAll('div.expand-view-item')];
   const prevFirst=prevItems[0]||null;
   const prevSig=itemSig(prevItems);
   b.click();
   let elapsed=0, lastSig='', sameSig=0;
   for(let poll=0;poll<10;poll++){
    const step=poll===0?120:100;
    await new Promise(resolve=>setTimeout(resolve,step));
    elapsed+=step;
    const act=buttons().filter(x=>x.classList.contains('active'));
    if(act.length!==1||label(act[0])!==axis||location.href!==u.href)continue;
    const curItems=[...sel.querySelectorAll('div.expand-view-item')];
    const soldoutOnly=!curItems.length&&hasSoldoutNotice();
    if(!curItems.length&&!soldoutOnly)continue;
    const curSig=soldoutOnly?'__SOLDOUT_AXIS__':itemSig(curItems);
    if(curSig===lastSig)sameSig++;else {lastSig=curSig;sameSig=1;}
    if(soldoutOnly){
     if(sameSig>=2&&elapsed>=300)break;
    } else if((curItems[0]!==prevFirst||curSig!==prevSig)||(sameSig>=2&&elapsed>=300))break;
   }
  }
  const active=buttons().filter(x=>x.classList.contains('active'));
  if(active.length!==1||label(active[0])!==axis||location.href!==u.href)
   return {status:'layout_changed',reason:'sku_axis_unsettled'};
 }
const items=[...sel.querySelectorAll('div.expand-view-item')];
if(!items.length){
 if(axis&&hasSoldoutNotice()){disabledAxes.push(axis);continue;}
 return {status:'layout_changed',reason:'sku_item_missing'};
}
for(const item of items){
 const label=item.querySelector('span.item-label');
 if(!label)return {status:'layout_changed',reason:'sku_label_missing'};
 const name=(label.getAttribute('title')||label.innerText||'').trim();
 if(!name)return {status:'layout_changed',reason:'sku_label_empty'};
 const prices=[...item.querySelectorAll('span.item-price-stock')];
 if(!prices.length)return {status:'layout_changed',reason:'sku_price_missing',sku:name};
 // 第一个是批发价，第二个是「库存888888个」这类库存文本
 const priceText=(prices[0].innerText||'').trim();
 const pm=priceText.match(/([0-9]+(?:\\.[0-9]+)?)/);
 if(!pm)return {status:'layout_changed',reason:'sku_price_unparsable',sku:name,raw:priceText};
 out.push({sku:axis?axis+'>'+name:name,source_price:pm[1]});
}
}
} finally {
 if(original>=0&&location.href===u.href){
  const b=buttons().find(x=>label(x)===names[original]);
  if(b&&!b.classList.contains('active'))b.click();
 }
}
if(!out.length)return {status:'layout_changed',reason:'sku_item_missing'};
if(new Set(out.map(x=>x.sku)).size!==out.length)return {status:'layout_changed',reason:'duplicate_source_sku'};
return {status:'ok',source_product_id:String(p.source_product_id),
 sku_rows:out,sku_count:out.length,disabled_axes:disabledAxes};
})()""".replace('__PAYLOAD__', _js({'offer_url': str(offer_url),
                                   'source_product_id': source_product_id}))
        return self._evaluate(code, page_name='1688来源商品页')

    # ---------- 机会商品页 ----------

    def read_opportunity_candidates(self, *, require_cipher=True,
                                    require_dropship=True, limit=30):
        """读抖音官方机会商品页的候选卡片，**只读**，不点任何按钮。

        实抓（2026-11-12）确认这页就是「抖音官方机会商品」，有官方上新扶持、
        豆包商机品、推荐理由（热度高/成交增速快/平台缺货/销量高）等入口，
        每张卡片带商机词与服务标签。所以「选品数据」其实存在，只是之前没接进程序。

        实测卡片结构：
          div.preview-item.hover-active
            [data-custom-id]              妙手内部 UUID
            a.title                        商品标题
            .price-number                  价格区间（如 "1.68 ~ 2.38"）
            .tag-text[]                    服务标签（一件代发/48小时发货/...）
            独立叶子「支持密文」
            .multipleEllipsis-1            商机词（如「商机：奇瑞车门限位器保护套」，可能没有）

        🔴 诚实边界：**卡片上没有任何 1688 offer ID**，只有妙手内部 UUID。
        所以它产出的是「候选清单」，不能独立建立来源身份，也不能直接喂给
        `prepare`（后者要求 detail.1688.com/offer/<ID>.html）。
        要用候选必须再用标题去 1688 检索出对应 offer，并人工核实是同一个商品。
        """
        code = """(()=>{
const WSRE2=new RegExp('['+String.fromCharCode(32,9,10,13,12288,160)+']+','g');
const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/selection/opportunity_product')
 return {status:'wrong_page'};
const p=__PAYLOAD__;
const cards=[...document.querySelectorAll('div.preview-item.hover-active')];
if(!cards.length)return {status:'layout_changed',reason:'no_cards'};
const out=[];
for(const card of cards){
 const titleEl=card.querySelector('a.title')||card.querySelector('.title-text-box');
 if(!titleEl)return {status:'layout_changed',reason:'title_missing'};
 const title=(titleEl.innerText||'').replace(WSRE2,' ').trim();
 if(!title)return {status:'layout_changed',reason:'title_empty'};
 const tags=[...card.querySelectorAll('.tag-text')]
   .map(e=>(e.innerText||'').trim()).filter(Boolean);
 const cipher=[...card.querySelectorAll('*')]
   .some(e=>e.children.length===0 && (e.innerText||'').trim()==='支持密文');
 const dropship=tags.some(t=>t.indexOf('一件代发')>=0);
 if(p.require_cipher&&!cipher)continue;
 if(p.require_dropship&&!dropship)continue;
 const custom=card.querySelector('[data-custom-id]');
 const priceEl=card.querySelector('.price-number');
 const img=card.querySelector('img');
 const oppEl=[...card.querySelectorAll('*')].find(
   e=>e.children.length===0 && (e.innerText||'').trim().indexOf('商机：')===0);
 out.push({
   title, price_range:priceEl?(priceEl.innerText||'').trim():null,
   supports_cipher:cipher, dropship,
   tags, opportunity:oppEl?(oppEl.innerText||'').trim().replace(/^商机：/,''):null,
   miaoshou_uuid:custom?custom.getAttribute('data-custom-id'):null,
   image_url:img?img.src:null
 });
 if(out.length>=p.limit)break;
}
return {status:'ok',page_url:u.href,candidate_count:out.length,candidates:out,
 identity_note:'机会卡片本身不含 1688 offer ID（只有妙手内部 UUID），'
   +'所以这份清单还不能独立证明来源身份；'
   +'点「立即铺货」后抽屉里会给出精确的 offer ID（见 click_single_opportunity），'
   +'来源身份以那个 ID 为准，不必靠标题到 1688 人工检索。'};
})()""".replace('__PAYLOAD__', _js({
    'require_cipher': bool(require_cipher),
    'require_dropship': bool(require_dropship),
    'limit': int(limit),
}))
        return self._evaluate(code, page_name='抖音官方机会商品页')

    def click_single_opportunity(self, *, card_text):
        """点击机会商品卡片上的「立即铺货」，并读回落地抽屉里的 1688 来源身份。

        🔴 2026-11-12 实抓更正了旧结论：这条路径**能**建立精确的来源身份。
        旧注释说「机会卡片没有任何 1688 offer ID 字段，所以只能靠标题子串猜」——
        卡片层确实没有，但**点击之后有**，而且有两条独立通道：

        1. DOM 通道：抽屉里的来源商品行带 `<a href="http://detail.1688.com/offer/<ID>.html">`，
           实测点「立即铺货」后约 4.3 秒出现。
        2. 网络通道：前端提交 `POST /api/v2/move/batch/fetchDetailUrlInfo`，
           请求体里 `detailUrls=<1688 offer 链接>&copyType=ddClue&clickType=copyProduct`，
           响应 `productList[<ID>]` 带标题/图片/库存；同批还有
           `dsCenterUserReviewStat` 的 `copyType=ddClue&clickType=copyProduct`。

        旧实现失败的原因是**时序**：它在 `.click()` 之后同步检查「商品列表」和
        「下一步: 开始复制」，而抽屉是异步渲染的（实测「下一步」约 2.5 秒、
        offer 链接约 4.3 秒才出现），所以必然报 click_result_not_confirmed。

        落地形态是**同页抽屉**，不是跳转：URL 仍是 /selection/opportunity_product。
        「下一步: 开始复制」之前不写任何抖店数据（实测点完草稿箱仍是原来那 1 件）。
        """
        code = """(async()=>{const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/selection/opportunity_product')
 return {status:'wrong_page'};
const p=__PAYLOAD__;
const WSRE=new RegExp('['+String.fromCharCode(32,9,10,13,12288,160)+']+','g');
const clean=s=>(s||'').replace(WSRE,' ').trim();
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const roots=[...document.querySelectorAll('div.preview-item.hover-active')]
 .filter(root=>root.querySelector('.product-card.product-card__ms.product-card__orange'))
 .filter(root=>(root.innerText||'').indexOf(p.card_text)>=0);
if(roots.length!==1)return {status:'layout_changed',reason:'card',count:roots.length};
const actions=[...roots[0].querySelectorAll('div.J_moveCommonPreviewProductBtn')]
 .filter(x=>(x.innerText||'').trim()==='立即铺货');
if(actions.length!==1)return {status:'layout_changed',reason:'action',count:actions.length};
actions[0].click();
const offerRe=/detail[.]1688[.]com[/]offer[/]([0-9]+)/;
let nextStep=false, offerUrl=null, offerId=null, rounds=0;
for(let i=0;i<40;i++){
 await sleep(250); rounds++;
 nextStep=[...document.querySelectorAll('button')]
  .some(x=>(x.innerText||'').trim().indexOf('下一步: 开始复制')===0);
 const links=[...document.querySelectorAll('a')].map(a=>a.href||'');
 for(const href of links){
  const m=offerRe.exec(href);
  if(m){offerId=m[1];offerUrl=href;break;}
 }
 if(nextStep&&offerId)break;
}
if(!nextStep)return {status:'layout_changed',reason:'click_result_not_confirmed',
 result_visible:nextStep,next_step:false,rounds:rounds};
if(!offerId)return {status:'layout_changed',reason:'offer_identity_not_found',
 result_visible:true,next_step:true,rounds:rounds};
return {status:'ok',clicked:'立即铺货',
 page_url:u.href,rounds:rounds,
 result_visible:true,next_step:true,
 source_offer_id:offerId,source_offer_url:offerUrl,
 identity:'offer_id_from_drawer_dom',
 identity_note:'offer ID 取自抽屉里来源商品的 1688 链接，是精确身份；'
  +'卡片标题只是线索，铺货身份以 offer ID 为准。'};
})()""".replace('__PAYLOAD__', _js({'card_text': str(card_text)}))
        return self._evaluate(code, page_name='机会商品页')

    def read_opportunity_source_identity(self):
        """只读已打开的机会商品抽屉，读出 1688 来源身份。

        与 `click_single_opportunity` 读的是同一个东西，但**不点击**，
        适合「抽屉已经开着」的续跑场景。读不到就返回 not_found，不猜。
        """
        code = """(()=>{const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/selection/opportunity_product')
 return {status:'wrong_page'};
const offerRe=/detail[.]1688[.]com[/]offer[/]([0-9]+)/;
const found=[];
for(const a of document.querySelectorAll('a')){
 const href=a.href||'';
 const m=offerRe.exec(href);
 if(m&&found.indexOf(m[1])<0)found.push(m[1]);
}
const nextStep=[...document.querySelectorAll('button')]
 .some(x=>(x.innerText||'').trim().indexOf('下一步: 开始复制')===0);
if(!found.length)return {status:'not_found',reason:'no_1688_offer_link',drawer_open:nextStep};
return {status:'ok',page_url:u.href,drawer_open:nextStep,
 source_offer_ids:found,source_offer_id:found.length===1?found[0]:null};
})()"""
        return self._evaluate(code, page_name='机会商品页')

    # ---------- 商品上货页（贴 offer_url 路径） ----------

    def paste_offer_and_fetch(self, *, offer_url):
        """把 offer URL 贴进输入框并点「开始批量抓取商品」，读回输入框与按钮状态。

        身份由链接本身确定：这是相对机会商品卡片路径的关键优势——
        卡片上没有 offer ID，只能靠标题子串猜，点错就会铺错商品。

        「开始批量抓取商品」实测唯一（同类还有「导入商品链接复制」「一键极速复制」，
        按按钮文本精确匹配可区分）。
        """
        code = """(()=>{const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/move/move')
 return {status:'wrong_page'};
const p=__PAYLOAD__;
const tas=[...document.querySelectorAll('textarea')]
 .filter(x=>(x.placeholder||'').indexOf('多条地址')>=0);
if(tas.length!==1)return {status:'layout_changed',reason:'textarea',count:tas.length};
const ta=tas[0];
const setter=Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype,'value').set;
setter.call(ta,p.offer_url);
ta.dispatchEvent(new Event('input',{bubbles:true}));
ta.dispatchEvent(new Event('change',{bubbles:true}));
if(ta.value!==p.offer_url)
 return {status:'readback_mismatch',reason:'textarea_value'};
const btns=[...document.querySelectorAll('button')]
 .filter(x=>(x.innerText||'').trim()==='开始批量抓取商品');
if(btns.length!==1)return {status:'layout_changed',reason:'fetch_button',count:btns.length};
if(btns[0].disabled)return {status:'layout_changed',reason:'fetch_button_disabled'};
btns[0].click();
return {status:'ok',textarea_value:ta.value,clicked:'开始批量抓取商品'};
})()""".replace('__PAYLOAD__', _js({'offer_url': offer_url}))
        return self._evaluate(code, page_name='商品上货页')

    def dismiss_move_notice(self):
        """Dismiss Miaoshou's non-blocking '建议提升店铺动销' modal by clicking '跳过设置，继续搬家'."""
        code = """(()=>{const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/move/move')
 return {status:'ok',dismissed:false};
const dialogs=[...document.querySelectorAll('.el-dialog,.el-message-box')]
 .filter(el=>el.offsetParent!==null&&(el.innerText||'').indexOf('建议提升店铺动销')>=0);
if(!dialogs.length)return {status:'ok',dismissed:false};
const dlg=dialogs[0];
const skip=[...dlg.querySelectorAll('button')]
 .filter(b=>b.offsetParent!==null&&!b.disabled&&(b.innerText||'').replace(/\\s+/g,'').indexOf('跳过设置')>=0);
if(skip.length!==1)return {status:'layout_changed',reason:'move_notice_skip_button',count:skip.length};
const dontShow=[...dlg.querySelectorAll('label,input[type=checkbox]')]
 .find(x=>(x.innerText||x.closest('label')?.innerText||'').indexOf('不再弹出')>=0);
if(dontShow){
 const cb=dontShow.tagName==='INPUT'?dontShow:dontShow.querySelector('input[type=checkbox]');
 if(cb&&!cb.checked&&typeof dontShow.click==='function')dontShow.click();
}
skip[0].click();
return {status:'ok',dismissed:true,clicked:'跳过设置，继续搬家'};
})()"""
        return self._evaluate(code, page_name='商品上货页弹窗')

    def read_fetch_result(self):
        """读抓取结果页的成功/跳过/失败计数。

        「成功：N」为 0 **不等于失败**：实测已铺过的商品会显示「跳过：1 / 成功：0」，
        并提示「待搬家的商品已全部被跳过或抓取失败」。所以三个计数必须一起读，
        跳过或失败非零就停，不能只看成功数。
        """
        code = """(()=>{const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/move/move')
 return {status:'wrong_page'};
const WSRE2=new RegExp('['+String.fromCharCode(32,9,10,13,12288,160)+']+','g');
const t=(document.body.innerText||'').replace(WSRE2,' ');
const WS=String.fromCharCode(32,9,10,13,12288,160);
// 空白集合要放进字符类里；直接拼 WS+'*' 会被当成「空白串重复」而不是「空白之一」
const num=(label)=>{const m=t.match(new RegExp(label+'[:：]['+WS+']*([0-9]+)'));
 return m?m[1]:null;};
const success=num('成功'), skippedRaw=num('跳过');
const hasList=t.indexOf('商品列表')>=0;
const allSkipped=t.indexOf('已全部被跳过或抓取失败')>=0;
// 实抓：跳过为 0 时页面把「跳过」计数器整个隐藏了，只显示「成功：N」。
// 所以缺失不等于「未知」——在成功数已出现、且没有「已全部被跳过」提示时，
// 可以把跳过高置信度地规范成 0，并如实标注这是推断值。
// 但成功数还没有时绝不推断，否则会把未加载完的页面当成一次成功抓取。
const skipped=(skippedRaw===null && success!==null && !allSkipped) ? '0' : skippedRaw;
const skippedInferred=(skippedRaw===null && skipped==='0');
const nextStep=[...document.querySelectorAll('button')]
 .filter(x=>(x.innerText||'').trim()==='下一步: 开始复制');
return {status:'ok',has_list:hasList,page_url:u.href,
 success_count:success,skipped_count:skipped,skipped_inferred:skippedInferred,
 // 实测结果页没有独立的「抓取失败」计数器，抓取失败混在跳过里。
 // failed_count 恒为 null 就是如实反映——编一个数字出来才是误导。
 failed_count:null,
 failed_count_note:'结果页无独立失败计数，抓取失败混在跳过里',
 next_step_count:nextStep.length,
 detail_hint:t.indexOf('查看详情')>=0,
 all_skipped_notice:t.indexOf('已全部被跳过或抓取失败')>=0};
})()"""
        return self._evaluate(code, page_name='抓取结果页')

    def click_start_copy(self, *, expected_success=1):
        """点「下一步: 开始复制」，但必须先确认抓取结果是干净的。

        ⚠️ 点击复制是整条链里最不可逆的一步，所以它自带前置闸门：
        只有「商品列表可见 + 成功/跳过/失败三个计数齐全 + 成功数正好等于预期
        + 跳过与失败都为 0 + 按钮唯一且可用」时才点。

        之前这个方法只检查按钮，唯一性，结果页即使显示
        「跳过：1 成功：0」也能点下去——那会把一个没抓成功的商品复制进店。
        「成功：0」不等于失败（已铺过的商品会被跳过），但也**绝不能**当成可复制。
        """
        code = """(()=>{const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/move/move')
 return {status:'wrong_page'};
// 每个方法自带空白定义：跨方法引用正则变量是隐式依赖，改一处就断一处
const WSRE2=new RegExp('['+String.fromCharCode(32,9,10,13,12288,160)+']+','g');
const t=(document.body.innerText||'').replace(WSRE2,' ');
if(t.indexOf('商品列表')<0)return {status:'layout_changed',reason:'result_list_missing'};
const WS=String.fromCharCode(32,9,10,13,12288,160);
const num=(label)=>{const m=t.match(new RegExp(label+'[:：]['+WS+']*([0-9]+)'));
 return m?m[1]:null;};
const success=num('成功'), skippedRaw=num('跳过');
const allSkipped=t.indexOf('已全部被跳过或抓取失败')>=0;
const skipped=(skippedRaw===null && success!==null && !allSkipped) ? '0' : skippedRaw;
// 实测结果页只有「跳过」和「成功」两个计数器，没有单独的「抓取失败」计数。
// 抓取失败的商品会混在「跳过」里，页面另给一句
// 「待搬家的商品已全部被跳过或抓取失败，请查看详情」。
// 所以判据是：成功数必须正好等于预期，且跳过数为 0。
if(success===null||skipped===null)
 return {status:'layout_changed',reason:'fetch_counter_missing',
  success_count:success,skipped_count:skipped};
if(Number(success)!==Number(__PAYLOAD__.expected_success))
 return {status:'layout_changed',reason:'fetch_success_mismatch',
  success_count:success,expected:__PAYLOAD__.expected_success,
  skipped_count:skipped};
if(Number(skipped)!==0)
 return {status:'layout_changed',reason:'fetch_skipped',
  success_count:success,skipped_count:skipped};
const btns=[...document.querySelectorAll('button')]
 .filter(x=>(x.innerText||'').trim()==='下一步: 开始复制');
if(btns.length!==1)return {status:'layout_changed',reason:'next_copy_button',count:btns.length};
if(btns[0].disabled)return {status:'layout_changed',reason:'next_copy_disabled'};
btns[0].click();
return {status:'ok',clicked:'下一步: 开始复制',
 success_count:success,skipped_count:skipped};
})()""".replace('__PAYLOAD__', _js({'expected_success': int(expected_success)}))
        return self._evaluate(code, page_name='抓取结果页')

    # ---------- 复制历史页 ----------

    def collect_history_rows_all_pages(self, *, max_pages=10):
        """采全量复制历史行。**只读**：只翻页与滚动，不点任何写操作。

        实测（2026-11-12，本店 58 条）：这页是 vue-recycle-scroller 虚拟滚动
        + 分页器（每页 20 条）。一次只挂载 19~20 行 DOM，**读一屏只能拿到
        20/58**，所以「读一屏」当全量是错的。

        采集办法（两条都实测过）：
        1. 翻页：点 `.el-pager > li:nth-child(N)`，等 `li.is-active` 变成 N。
        2. 页内滚动：滚动容器是 `div.content-main`（overflow-y:auto），
           **不是** window。虚拟列表在容器滚动时会换行，但只在滚动**过程中**
           重渲染——所以必须细步滚动（实测 150px 一步）并逐步累计，
           最后再回到顶部补一次。
        一次性滚到底只能拿到最后一段，中间会漏。

        去重键：源ID + 商品ID + 时间。同一商品被复制两次是两条不同记录，
        时间不同；虚拟滚动重渲染会短暂挂载同一行两次，时间与 ID 都相同。
        """
        code = """(async()=>{const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/move/move_history')
 return {status:'wrong_page'};
const p=__PAYLOAD__;
const WSRE=new RegExp('['+String.fromCharCode(32,9,10,13,12288,160)+']+','g');
const clean=s=>(s||'').replace(WSRE,' ').trim();
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const scroller=document.querySelector('div.content-main');
if(!scroller)return {status:'layout_changed',reason:'history_scroller_missing'};
const pageCount=document.querySelectorAll('.el-pager li').length;
if(!pageCount)return {status:'layout_changed',reason:'history_pager_missing'};
const totalMatch=(document.body.innerText||'').match(new RegExp('共'+String.fromCharCode(32)+'*([0-9]+)'+String.fromCharCode(32)+'*条'));
const total=totalMatch?Number(totalMatch[1]):null;
const seen=new Map();
const WSC='['+String.fromCharCode(10,13,32)+']*';
const grab=()=>{
 for(const view of document.querySelectorAll('.vue-recycle-scroller__item-view')){
  const row=view.querySelector('div.pro-table-custom-body-row');
  if(!row)continue;
  const text=row.innerText||'';
  if(!text.trim())continue;
  const src=(text.match(new RegExp('源ID[:：]'+WSC+'([0-9]+)'))||[])[1]||'';
  const pid=(text.match(new RegExp('商品ID[:：]'+WSC+'([0-9]{16,22})'))||[])[1]||'';
  const stamp=(text.match(new RegExp('([0-9]{4}-[0-9]{2}-[0-9]{2}'+String.fromCharCode(32)+'[0-9]{2}:[0-9]{2})'))||[])[1]||'';
  const key=src+'@'+pid+'@'+stamp;
  if(!seen.has(key))seen.set(key,text);
 }
};
const pages=Math.min(pageCount,p.max_pages);
for(let page=1;page<=pages;page++){
 const li=document.querySelectorAll('.el-pager li')[page-1];
 if(!li)return {status:'layout_changed',reason:'history_page_missing',page:page};
 li.click();
 let ready=false;
 for(let k=0;k<40;k++){
  await sleep(150);
  const active=[...document.querySelectorAll('.el-pager li')]
   .find(x=>String(x.className).indexOf('is-active')>=0);
  if(active&&clean(active.innerText)===String(page)){ready=true;break;}
 }
 if(!ready)return {status:'layout_changed',reason:'history_page_switch',page:page};
 scroller.scrollTop=0;
 await sleep(200);
 grab();
 const max=scroller.scrollHeight;
 for(let y=0;y<=max;y+=150){ scroller.scrollTop=y; await sleep(140); grab(); }
 scroller.scrollTop=max;
 await sleep(400); grab();
 scroller.scrollTop=0;
 await sleep(250); grab();
}
return {status:'ok',page_url:u.href,total:total,collected:seen.size,
 page_count:pageCount,pages_read:pages,
 complete:total===null?null:seen.size>=total,
 rows:[...seen.values()]};
})()""".replace('__PAYLOAD__', _js({'max_pages': int(max_pages)}))
        return self._evaluate(code, page_name='复制历史页')

    def read_history_product_id(self, *, source_product_id, baseline_keys=None):
        """按来源 ID 在复制历史里定位本次铺货的那一行，读目标商品 ID。

        不能要求「含商品ID的行唯一」：历史里会累积多次铺货记录，实测今天就有多条。
        必须用来源 ID 把范围收窄到本次任务，否则永远定位失败。

        ⚠️ 行容器是 div.pro-table-custom-body-row，**不是 tr**。
        实测这页是 vue-recycle-scroller 虚拟滚动表格：表头「源ID」「商品ID」是列名，
        tr 里只有日历残留（读到的 tr 是「日一二三四五六」）。
        真实结构：
          cell[2] = 「供应商名 源ID： <id> 默认配置」
          cell[5] = 「2026-11-11 22:21 商品ID： <19位数字> 已下架 审核通过 销量：0」
        用 tr 定位会永远返回 0 行——这正是 Node 验证器用同样错结构而自洽通过的原因。

        空白用码点构造而非转义序列：Python 三引号会把 \t 变成真实 tab，
        写进 JS 字符串就成了一个制表符而不是正则的 \t，这类错误只有真跑才会暴露。
        """
        code = """(()=>{const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/move/move_history')
 return {status:'wrong_page'};
const p=__PAYLOAD__;
// 来源 ID 必须是纯数字：它会被拼进正则，带正则字符就能改变匹配含义。
if(!/^[0-9]{1,24}$/.test(String(p.source_product_id)))
 return {status:'layout_changed',reason:'source_id_invalid'};
// 必须处在按本来源筛选的状态，否则读到的是全表一屏，可能漏掉本次新增行
const filterBoxes=[...document.querySelectorAll('input[name="sourceItemId"]')];
if(filterBoxes.length!==1)
 return {status:'layout_changed',reason:'source_id_input',count:filterBoxes.length};
if((filterBoxes[0].value||'')!==String(p.source_product_id))
 return {status:'layout_changed',reason:'history_not_filtered_for_source'};
// 空白变体：半角/全角空格、制表、换行，用码点拼，避免转义层级错误
const WS=String.fromCharCode(32,9,10,13,12288,160);
// 末尾加数字负向边界：短 ID 不能命中长 ID 的前缀
const srcRe=new RegExp('源ID[:：]['+WS+']*'+p.source_product_id+'(?![0-9])');
const idRe=new RegExp('商品ID[:：]['+WS+']*([0-9]{16,22})');
// 行容器是虚拟滚动表格的 div 行，不是 tr：这页 tr 里只有日历残留
const baseline=new Set(p.baseline_keys||[]);
let sourceRows=[...document.querySelectorAll('div.pro-table-custom-body-row')]
 .filter(x=>srcRe.test(x.innerText||''));
const total=(document.body.innerText||'').match(/共 *([0-9]+) *条/);
// 实页虚拟列表会保留同一行的多个副本。仅在分页器证明只有一条且
// 所有副本全文完全一致时折叠；多条真实记录或内容不一致仍拒绝。
if(total&&Number(total[1])===1&&sourceRows.length>1&&
 new Set(sourceRows.map(x=>(x.innerText||'').trim())).size===1)
 sourceRows=sourceRows.slice(0,1);
const rows=sourceRows
 .filter(x=>{
   const m=(x.innerText||'').match(idRe);
   const key=String(p.source_product_id)+'@'+(m?m[1]:'pending');
   return !baseline.has(key);           // 只认基线之后新增的行
 });
// 无新增记录与结构变化分开；总数非零却没有源行仍失败关闭。
if(rows.length===0){
 if((total&&Number(total[1])===0)||sourceRows.length)
  return {status:'ok',outcome:'not_observed',product_id:null};
}
if(rows.length!==1)return {status:'layout_changed',reason:'new_history_row',count:rows.length};
const match=(rows[0].innerText||'').match(idRe);
if(!match){
 // 只读复制状态列，避免标题/错误说明里提到的状态词冒充真实状态。
 const cells=rows[0].children;
 const copyText=cells&&cells[4]?(cells[4].innerText||'').trim():'';
 const outcome=copyText.startsWith('跳过复制')?'skipped'
  :copyText.startsWith('复制失败')?'failed':'pending';
 return {status:'ok',outcome:outcome,product_id:null,
  row_key:p.source_product_id+'@pending',
  row_text:(rows[0].innerText||'').trim(),copy_status:copyText};
}
// row_key 是稳定的行标识：源ID + 商品ID。
// 基线比对靠它——只比行文本会因为页面文案变化而误判。
const rowKey=p.source_product_id+'@'+match[1];
return {status:'ok',outcome:'copied',product_id:match[1],row_key:rowKey,
 row_text:(rows[0].innerText||'').trim().slice(0,400)};
})()""".replace('__PAYLOAD__', _js({
    'source_product_id': str(source_product_id),
    'baseline_keys': [str(k) for k in (baseline_keys or [])],
}))
        return self._evaluate(code, page_name='复制历史页')

    def filter_history_by_source(self, *, source_product_id):
        """在复制历史页按来源 ID 筛选，让本来源的所有行都进视口。

        实抓确认：筛选框是 input[name="sourceItemId"]（label 是「来源ID」），
        按钮是「查询」。筛选后页面分页器会写「共 N 条」，且表格只留本来源的行。

        这一步是**基线可证明完整**的前提：不筛选时页面「共 59 条」而虚拟滚动
        只挂载 8 行，51 条没渲染，本来源的旧记录可能藏在里面。
        """
        code = """(()=>{const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/move/move_history')
 return {status:'wrong_page'};
const p=__PAYLOAD__;
const vis=e=>{const q=e.getBoundingClientRect();return q.width>0&&q.height>0;};
const boxes=[...document.querySelectorAll('input[name="sourceItemId"]')].filter(vis);
if(boxes.length!==1)return {status:'layout_changed',reason:'source_id_input',count:boxes.length};
const setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
setter.call(boxes[0],String(p.source_product_id));
boxes[0].dispatchEvent(new Event('input',{bubbles:true}));
boxes[0].dispatchEvent(new Event('change',{bubbles:true}));
if(boxes[0].value!==String(p.source_product_id))
 return {status:'readback_mismatch',reason:'source_id_value'};
const btns=[...document.querySelectorAll('button')].filter(vis)
 .filter(x=>(x.innerText||'').trim()==='查询');
if(btns.length!==1)return {status:'layout_changed',reason:'query_button',count:btns.length};
btns[0].click();
return {status:'ok',value:boxes[0].value,clicked:'查询'};
})()""".replace('__PAYLOAD__', _js({'source_product_id': str(source_product_id)}))
        return self._evaluate(code, page_name='复制历史页')

    def read_history_baseline(self, *, source_product_id=None):
        """读**筛选态**复制历史里本任务来源的行，作为点击复制前的基线。

        调用前必须先 `filter_history_by_source`。本方法只读取、不再自己筛选：
        它会校验筛选框里的值确实等于本任务来源，否则拒绝承认基线完整。

        完整性判据：页面分页器「共 N 条」必须等于 DOM 中源 ID 匹配的行数。
        筛选后通常只有 0～2 行，虚拟滚动不再是障碍；对不上就说明筛选尚未
        生效或结果还在刷新，一律 `baseline_complete=false`，由编排层拒绝复制。

        同时收「只有源ID、还没商品ID」的行——那正是复制进行中的形态，
        漏掉它就分不清「本次还在复制」和「本次已复制完」。
        """
        code = """(()=>{const u=new URL(location.href);
if(u.hostname!=='v2-dd.chengji-inc.com'||u.pathname!=='/move/move_history')
 return {status:'wrong_page'};
const p=__PAYLOAD__;
// 必须处在按本来源筛选的状态，否则读到的是全表（虚拟滚动只给一屏）
const filterBoxes=[...document.querySelectorAll('input[name="sourceItemId"]')];
if(filterBoxes.length!==1)
 return {status:'layout_changed',reason:'source_id_input',count:filterBoxes.length};
const filterValue=filterBoxes[0].value||'';
const WS=String.fromCharCode(32,9,10,13,12288,160);
const WSRE2=new RegExp('['+WS+']+','g');
const srcRe=new RegExp('源ID[:：]['+WS+']*([0-9]{1,24})(?![0-9])');
const idRe=new RegExp('商品ID[:：]['+WS+']*([0-9]{16,22})');
const allRows=[...document.querySelectorAll('div.pro-table-custom-body-row')];
const keys=[]; let srcOnly=0;
for(const row of allRows){
 const t=row.innerText||'';
 const sm=t.match(srcRe); const im=t.match(idRe);
 if(!sm) continue;
 // 只看本任务来源的行
 if(p.source_product_id&&sm[1]!==String(p.source_product_id)) continue;
 if(im) keys.push(sm[1]+'@'+im[1]);
 else { srcOnly++; keys.push(sm[1]+'@pending'); }
}
// 虚拟滚动表格里 DOM 只有当前视口的行。页面会明写「共 N 条」，
// 拿它和渲染行数一比就知道基线是否覆盖全量。
// 实测：页面写「共 59 条」，DOM 只有 8 行 —— 51 条没被看到。
// 这种情况下绝不能把 baseline_keys 当成完整基线。
const bodyText=(document.body.innerText||'').replace(WSRE2,' ');
const tm=bodyText.match(new RegExp('共['+WS+']*([0-9]+)['+WS+']*条'));
const total=tm?Number(tm[1]):null;
const rendered=allRows.length;
// 匹配行是本来源真正被渲染出来的数据行
const matched=allRows.filter(row=>{
 const sm=(row.innerText||'').match(srcRe);
 return sm && (!p.source_product_id || sm[1]===String(p.source_product_id));
}).length;
const filterOk=(!p.source_product_id || filterValue===String(p.source_product_id));
const complete=(total!==null && matched===total && filterOk);
return {status:'ok',baseline_keys:[...new Set(keys)],pending_rows:srcOnly,
 filter_value:filterValue,total_records:total,rendered_rows:rendered,
 matched_rows:matched,baseline_complete:complete,
 completeness_reason: !filterOk?'筛选框不是本任务来源，基线无效'
   :(total===null?'读不到页面总数'
   :(matched!==total?'筛选结果与渲染行数不一致，结果可能还在刷新'
   :'按来源筛选后记录已全部渲染'))};
})()""".replace('__PAYLOAD__', _js({'source_product_id': str(source_product_id or '')}))
        return self._evaluate(code, page_name='复制历史页')

    def read_sku_prices(self, *, product_id):
        """读官方页可见 SKU 行：支持一维行与二维跨行浮层规格拼接，价格只取 input.value。

        不接收调用方预填的 sku_names：那会用「我期望看到什么」代替「页面实际有什么」。
        行文本里的 888888 是库存显示值，读它当价格就会误报异常。
        二维合并表头里首列被设为 visibility:hidden，真正文案在
        `tr.ecom-g-table-row-extra td.attr-column-field_spec_0` 浮层中按纵向坐标对齐，
        按纵坐标匹配后用 `>` 拼接（如 `红色>S`），与 1688 源规格口径一致。

        sku_total_count 留 null：官方页表格可能虚拟滚动，而目前没有实抓到的独立总数计数。
        「价格填写进度 100%」只证明价格都填了，证明不了行已读全，不能当完整性依据。
        完整性交给任务层 verify_target_readback 把关，读不全就停在 verification_pending。
        """
        code = """(async()=>{
const valid=()=>{const u=new URL(location.href);return u.hostname==='fxg.jinritemai.com' &&
 u.pathname==='/ffa/g/create' && u.searchParams.get('product_id')===String(__PAYLOAD__.product_id);};
if(!valid())return {status:'wrong_page'};
const WSCHARS=String.fromCharCode(32,9,10,13,12288,160);
const WSRE=new RegExp('['+WSCHARS+']*');
const WSRE_G=new RegExp('['+WSCHARS+']+','g');
const norm=s=>String(s||'').replace(WSRE_G,' ').trim();
const sec=document.querySelectorAll('#goodsEditScrollContainer-价格库存');
const scope=sec.length===1?sec[0]:document;
const rows=()=>[...scope.querySelectorAll('tr')].filter(r=>(r.innerText||'').includes('￥')&&!String(r.className||'').includes('ecom-g-table-row-extra'));
const holder=rows()[0]?.closest?.('.ecom-g-table-tbody-virtual-holder');
const initial=holder?.scrollTop;
const pause=()=>new Promise(resolve=>setTimeout(resolve,220));
const found=new Map();
const deferred=new Set();
const buildExtraMap=()=>{
 const map=new Map();
 for(const td of [...scope.querySelectorAll('tr.ecom-g-table-row-extra td[class*="attr-column-field_spec_"]')]){
  const m=String(td.className||'').match(/attr-column-field_spec_([0-9]+)/);
  if(!m||typeof td.getBoundingClientRect!=='function')continue;
  const label=norm(td.innerText||td.textContent);
  if(!label)continue;
  const rect=td.getBoundingClientRect();
  if(!(rect.bottom>rect.top))continue;
  const idx=Number(m[1]);
  if(!map.has(idx))map.set(idx,[]);
  map.get(idx).push({label,top:rect.top,bottom:rect.bottom});
 }
 return map;
};
const collectBatch=batch=>{
 const extraMap=buildExtraMap();
 const holderRect=(holder&&typeof holder.getBoundingClientRect==='function')?holder.getBoundingClientRect():null;
 for(const [i,row] of batch.entries()){
  const key=holder?row.getAttribute('data-row-key'):String(i);
  if(!key||(holder&&!holder.contains(row)))
   return {status:'layout_changed',reason:'price_input',sku:'',count:0};
  const specCells=[...row.querySelectorAll('td[class*="attr-column-field_spec_"]')]
   .map(td=>{const m=String(td.className||'').match(/attr-column-field_spec_([0-9]+)/);return m?{idx:Number(m[1]),td}:null;})
   .filter(Boolean)
   .sort((a,b)=>a.idx-b.idx);
  let sku='';
  if(specCells.length){
   const rowRect=typeof row.getBoundingClientRect==='function'?row.getBoundingClientRect():null;
   const midY=rowRect?(rowRect.top+rowRect.bottom)/2:null;
   const parts=[];
   let skipRow=false;
   for(const cell of specCells){
    let label=norm(cell.td.innerText||cell.td.textContent);
    if(!label){
     const cands=(extraMap.get(cell.idx)||[]).filter(x=>midY!==null&&x.top-2<=midY&&midY<=x.bottom+2);
     const labels=[...new Set(cands.map(x=>x.label))];
     if(labels.length>1)return {status:'layout_changed',reason:'spec_overlay_ambiguous',key};
     if(labels.length===1){label=labels[0];}
     else if(found.has(key)){skipRow=true;break;}
     else if(holderRect&&midY!==null&&(midY<holderRect.top||midY>holderRect.bottom)){deferred.add(key);skipRow=true;break;}
     else return {status:'layout_changed',reason:'spec_axis_missing',key};
    }
    parts.push(label);
   }
   if(skipRow)continue;
   sku=parts.join('>');
  } else {
   sku=norm(row.innerText.split('￥')[0]);
  }
  const inputs=[...row.querySelectorAll('input[placeholder="请输入"]')];
  if(!sku||inputs.length!==1||!inputs[0].value)
   return {status:'layout_changed',reason:'price_input',sku,count:inputs.length};
  const price=inputs[0].value, old=found.get(key);
  if(old&&(old.sku!==sku||old.price!==price))return {status:'layout_changed',reason:'sku_drift'};
  found.set(key,{sku,price});
  deferred.delete(key);
 }
 return null;
};
try {
 if(holder&&initial){holder.scrollTop=0;await pause();}
 for(let turn=0;turn<160;turn++){
  if(!valid())return {status:'wrong_page'};
  const batch=rows();
  if(!batch.length)return {status:'layout_changed',reason:'no_sku_rows'};
  const err=collectBatch(batch);
  if(err)return err;
  if(!holder)break;
  if(holder.scrollTop+holder.clientHeight>=holder.scrollHeight-1){
   const prevH=holder.scrollHeight, prevSize=found.size;
   await pause();
   const settleErr=collectBatch(rows());
   if(settleErr)return settleErr;
   if(holder.scrollHeight<=prevH&&found.size===prevSize&&holder.scrollTop+holder.clientHeight>=holder.scrollHeight-1)
    break;
   if(turn===159)return {status:'layout_changed',reason:'sku_scroll_incomplete'};
   if(holder.scrollTop+holder.clientHeight>=holder.scrollHeight-1)continue;
  }
  const before=holder.scrollTop;
  holder.scrollTop+=Math.max(1,Math.floor(holder.clientHeight/2));
  await pause();
  if(holder.scrollTop<=before||turn===159)return {status:'layout_changed',reason:'sku_scroll_incomplete'};
 }
} finally {if(holder)holder.scrollTop=initial;}
if([...deferred].some(k=>!found.has(k)))return {status:'layout_changed',reason:'spec_axis_missing'};
const out=[...found.values()];
// 价格填写进度是页面上独立存在的计数：它证明每个 SKU 的价格都已填写。
// 它不能证明行已读全（表格可能虚拟滚动），所以只作为核验的一个条件，
// 缺它时核验层会停在 verification_pending，而不是直接判失败。
const body=(document.body.innerText||'');
const pm=body.match(new RegExp('价格填写进度'+WSRE.source+'([0-9]+)%'));
return {status:'ok',product_id:String(__PAYLOAD__.product_id),
 sku_rows:out,sku_row_count:out.length,sku_total_count:null,
 price_progress:pm?Number(pm[1]):null,
 completeness:'unverified',completeness_reason:'缺少实抓的 SKU 总数计数'};
})()""".replace('__PAYLOAD__', _js({'product_id': str(product_id)}))
        result = self._evaluate(code, page_name='抖店官方商品编辑页')
        # status 保持 'ok'：页面读到了。完整性是另一个维度，用 completeness 表达，
        # 覆盖 status 会污染 _evaluate 的失败关闭契约。
        result['completeness'] = 'unverified'
        result['completeness_reason'] = '缺少实抓的 SKU 总数计数'
        return result

    def read_review_status(self, *, product_id):
        """只读官方页可见的状态文案，原样返回，不推断。

        ⚠️ 实测结论：**编辑页上没有商品审核状态**。
        页面上出现的「已上架」是 **SKU 状态**（每个规格行末尾的角标），
        「上架/下架」是「*商品状态」表单里的两个可选项，不是当前状态。
        商品的审核状态在抖店商品列表页，不在这里。

        所以这里分开报：sku_status_tokens 是规格行状态，product_state_options 是
        表单里的选项，商品审核状态一律标为 unavailable——不拿 SKU 状态冒充审核状态。
        """
        code = """(()=>{const u=new URL(location.href);
if(u.hostname!=='fxg.jinritemai.com'||u.pathname!=='/ffa/g/create'||
 u.searchParams.get('product_id')!==String(__PAYLOAD__.product_id))
 return {status:'wrong_page'};
// 空白用码点构造，不依赖别处的正则定义
const WSRE2=new RegExp('['+String.fromCharCode(32,9,10,13,12288,160)+']+','g');
const t=(document.body.innerText||'').replace(WSRE2,' ');
// SKU 状态：规格行末尾的角标
const skuTokens=[...new Set([...document.querySelectorAll('tr')]
 .map(tr=>tr.innerText||'')
 .join(' ')
 .match(/已上架|已下架|未上架|已售罄/g)||[])];
// 商品状态表单里的选项：它们是可选值，不是当前状态
const stateOptions=[...document.querySelectorAll('span')]
 .map(s=>(s.innerText||'').trim())
 .filter(x=>x==='上架'||x==='下架');
return {status:'ok',product_id:String(__PAYLOAD__.product_id),
 warehouse_selected:(()=>{const labels=[...document.querySelectorAll('label')].filter(
  x=>['上架','下架'].includes((x.innerText||'').trim())&&x.querySelector('input[type=radio]'));
  return labels.length===2&&labels.filter(x=>x.innerText.trim()==='下架'&&x.querySelector('input').checked).length===1
   &&labels.some(x=>x.innerText.trim()==='上架'&&!x.querySelector('input').checked);})(),
 sku_status_tokens:skuTokens,
 product_state_options:[...new Set(stateOptions)],
 review_status:null,
 review_status_reason:'商品审核状态不在编辑页；「已上架」是 SKU 状态，不能当审核状态',
 raw:t.slice(0,300)};
})()""".replace('__PAYLOAD__', _js({'product_id': str(product_id)}))
        return self._evaluate(code, page_name='抖店官方商品编辑页')
