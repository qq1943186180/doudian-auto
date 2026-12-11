((op, p) => {
  const visible = e => !!e && !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length) && getComputedStyle(e).visibility !== 'hidden';
  const all = (selector, root = document) => [...root.querySelectorAll(selector)];
  const text = e => (e?.innerText || '').replace(/\s+/g, ' ').trim();
  // Read a dropdown's selected label rather than the control's whole text. The
  // control wraps a hidden option id, so text(sel) yields "466329 免打孔式" and
  // every readback then looks different from the plain value.
  const selectLabel = (sel) => {
    const item = sel.querySelector('.ecom-g-select-selection-item');
    if (item) return text(item);
    const holders = [sel.querySelector('.ecom-g-select-selection-overflow'),
                     sel.querySelector('.ecom-g-select-selector')];
    for (const h of holders) {
      if (!h) continue;
      const t = text(h).replace(/^\s*\d{4,}\s+/, '').trim();
      if (t) return t;
    }
    return text(sel).replace(/^\s*\d{4,}\s+/, '');
  };
  // A measure attribute pairs one number input with one unit dropdown inside the
  // platform's own measure wrapper (measured on 保质期). The unit dropdown always
  // carries a default label, so the unit alone never means the attribute is
  // filled -- only the number does. Any other shape stays out of this branch.
  const measureParts = (box) => {
    const inputs = [...box.querySelectorAll('input,textarea')].filter(visible);
    const selects = [...box.querySelectorAll('.ecom-g-select')].filter(visible);
    const numbers = inputs.filter(x => !['hidden','search','checkbox','radio'].includes(x.type)
      && !x.readOnly && x.getAttribute('role') !== 'combobox');
    if (numbers.length !== 1 || selects.length !== 1) return null;
    if (selects.some(s => /multiple/.test((s.className||'').toString()))) return null;
    const wrapped = [...box.querySelectorAll('div')].some(d =>
      /measure/i.test((d.className||'').toString()));
    if (!wrapped) return null;
    return {number: numbers[0], select: selects[0]};
  };
  const body = document.body?.innerText || '';
  const url = new URL(location.href);
  const success = body.includes('商品提交成功');
  // Business state is read before the strict field parsing. A page that is not a plain
  // editable form (success page, rejected draft) must report *why* instead of being
  // collapsed into a generic layout error, and a draft-loaded editor must never be
  // mistaken for the live version during readback.
  const draftLoaded = /当前商品已存草稿|已自动载入最新草稿/.test(body);
  const rejectionMatch = body.match(/(\d+)\s*个驳回问题待处理/);
  const rejected = !!rejectionMatch || /驳回原因/.test(body);
  // Reasons live in unclassed spans, so class-based lookup only ever returned the
  // headline. Anchoring on the descriptive sentence and walking up to its rejection
  // container is the shape that actually holds the text.
  const rejectionReasons = rejected
    ? [...new Set(all('*')
        .filter(e => visible(e) && !e.children.length && e.textContent.trim().length > 20
          && /不符|驳回|违规|不一致/.test(e.textContent))
        .map(e => e.textContent.replace(/\s+/g, ' ').trim())
        .filter(t => t.length < 600))].slice(0, 6)
    : [];
  const feedback = all('[class*="form-item-explain-error"],[role="alert"]').filter(visible);
  // The platform's blue info alert announces future required attributes even when
  // today's form is complete. ARIA alert denotes an announcement, not an error.
  // Only this observed info shape is nonblocking; field errors and unknown alerts stay errors.
  const information = e => e.matches('[role="alert"].ecom-g-alert-info')
    && !e.matches('[class*="form-item-explain-error"],.ecom-g-alert-error');
  const notices = feedback.filter(information).map(text).filter(Boolean).slice(0, 20);
  const errorsSeen = feedback.filter(e => !information(e)).map(text).filter(Boolean).slice(0, 20);
  const business = {draft_loaded: draftLoaded, rejected,
    rejection_count: rejectionMatch ? Number(rejectionMatch[1]) : null,
    rejection_reasons: rejectionReasons, notices};
  const identity = {url: location.href, product_id: url.searchParams.get('product_id'), success, ...business};
  if (url.hostname !== 'fxg.jinritemai.com') return {...identity, error: 'wrong_host'};
  // A dedicated, non-throwing read for the window right after "发布商品" is clicked. The
  // page passes through frames where the editor is gone but the result is not inked yet,
  // so this must classify instead of raising; only this poll is allowed to tolerate them.
  if (op === 'publish_state') {
    if (success) return {...identity, state: 'accepted'};
    if (rejected) return {...identity, state: 'rejected'};
    if (errorsSeen.length) return {...identity, state: 'validation_failed', errors: errorsSeen};
    if (!document.querySelector('#pg-title-input')) return {...identity, state: 'pending'};
    return {...identity, state: 'pending'};
  }
  if (url.hostname !== 'fxg.jinritemai.com') return {...identity, error: 'wrong_host'};
  if (all('[role="dialog"],iframe').some(e => visible(e) && /验证码|安全验证|captcha/i.test(text(e) + (e.title || '') + (e.src || '')))) return {...identity, error: 'verification_required'};
  if (op === 'list') {
    const links = all('a[href*="product_id="]').filter(visible).map(e => ({url: e.href, text: text(e).slice(0,160)}));
    const rows = all('tr,[role="row"]').filter(visible).map(e=>({product_id:text(e).match(/\b\d{16,22}\b/)?.[0], text:text(e).slice(0,1000)})).filter(e=>e.product_id);
    return {...identity, items: links.slice(0, p.limit), rows:rows.slice(0,p.limit), coverage: '当前页面已渲染链接及表格行；不自动翻页、不猜编辑链接'};
  }
  const shopFound = p.shop && all('header,nav,aside,span,div').some(e => visible(e) && e.getBoundingClientRect().top < 300 && e.children.length === 0 && text(e) === p.shop);
  if (op === 'inspect') return {...identity, elements: all(p.selector).filter(visible).slice(0,50).map(e => ({tag:e.tagName, text:text(e).slice(0,1000), value:e.type === 'password' ? '[redacted]' : (e.value ?? null)}))};
  if (success) {
    if (op === 'snapshot') return {...identity, shop_confirmed: !!shopFound};
    return {...identity, error:'success_page'};
  }
  if (!document.querySelector('#pg-title-input')) return {...identity, error:'editor_not_ready'};
  if (p.product_id && identity.product_id !== p.product_id) return {...identity, error:'wrong_product'};
  if (p.shop && !shopFound) return {...identity, error:'shop_not_confirmed'};
  const field = name => {
    const found = all('[attr-field-id]').filter(e => e.getAttribute('attr-field-id') === name && visible(e));
    return found.length === 1 ? found[0] : null;
  };
  const main = field('主图');
  const detail = field('商品详情');
  if (!main || !detail) return {...identity, error:'editor_layout_changed'};
  const attributeTargets=[];
  for(const name of (p.attribute_names||[])) {
    const found=all('[attr-field-id]').filter(e=>e.getAttribute('attr-field-id')===name && visible(e) &&
      e.closest('[class*="categoryPropertiesItem"]') && !e.querySelector('[attr-field-id]'));
    if(found.length!==1)return {...identity,error:'attribute_not_unique'};
    attributeTargets.push(found[0]);
  }
  const target = e => e.id === 'pg-title-input' || main.contains(e) || detail.contains(e) ||
    attributeTargets.some(root=>root===e||root.contains(e));
  const canonical = value => {try {const u = new URL(value); return u.origin + u.pathname;} catch {return value;}};
  const images = root => [...new Set(all('img', root).filter(visible).map(e => e.currentSrc || e.src).filter(s => /^https:\/\//.test(s) && s.includes('ecom-shop-material/') && !/\.svg(?:\?|$)/.test(s)).map(canonical))];
  const material = e => {const s = e.currentSrc || e.src; return /^https:\/\//.test(s) && s.includes('ecom-shop-material/') && !/\.svg(?:\?|$)/.test(s);};
  // `complete` is also true for failed loads. Real listings may intentionally
  // contain a decoded 1x1 tail image (the stored material itself is named
  // `_www1-1`). Keep that exact slot; ordinary 1x1 placeholders still fail.
  const decoded = e => e.complete && ((e.naturalWidth > 1 && e.naturalHeight > 1) ||
    (e.naturalWidth === 1 && e.naturalHeight === 1 &&
      /_www1-1(?:$|[~?])/.test(e.currentSrc || e.src)));
  // The hidden decorate canvas is a page-load snapshot: measured live, it never syncs
  // with edits (neither delete nor upload re-renders it). It therefore stays a
  // diagnostic counter only and never feeds the authoritative detail read.
  const canvasCount = () => {
    const anchor = document.querySelector('#goods-decorate-wrapper');
    const previews = anchor ? all('[class*="previewContainer"]', anchor) : [];
    if (previews.length !== 1) return null;
    return all('img', previews[0]).filter(e => !e.closest('[class*="style_right__"]') && material(e) && decoded(e)).length;
  };
  // The right-hand phone preview is the only live-synced mirror of the detail field
  // (uploads and deletions appear/disappear immediately, in slot order). Lookup is
  // layered and uniqueness-checked: silently taking the first match could read an
  // unrelated panel after a class rename or layout change.
  const livePanel = () => {
    const panels = all('aside[class*="ecom-g-layout-sider"] [class*="_previewPanel__"]').filter(visible);
    if (panels.length !== 1) return {error: panels.length ? 'live_panel_not_unique' : 'live_panel_missing', panel:null, body:null, list:null};
    const bodies = all('[class*="_previewBodyWrap__"]', panels[0]).filter(visible);
    if (bodies.length !== 1) return {error: bodies.length ? 'live_panel_body_not_unique' : 'live_panel_body_missing', panel:panels[0], body:null, list:null};
    const lists = all('[class*="_detailImgList__"]', bodies[0]).filter(visible);
    if (lists.length > 1) return {error: 'live_list_not_unique', panel:panels[0], body:bodies[0], list:null};
    // A missing list is a genuine empty state, not an error: the panel drops the
    // whole list element once the last detail image is deleted.
    return {error:null, panel:panels[0], body:bodies[0], list:lists[0] || null};
  };
  // On current pages the visible detail strip keeps permanent 1x1 placeholders and the
  // card images render at zero size, so the standard branch stays empty and the live
  // panel is the read source. A future layout with real visible standard images is
  // still supported as long as it forms a complete, count-consistent source.
  const detailImages = () => {
    const declaredMatch = text(detail).match(/商详图片[（(](\d+)\s*\/\s*(\d+)[）)]/);
    const declared = declaredMatch ? Number(declaredMatch[1]) : null;
    const cards = all('[class*="previewInstanceImgSortableItem"]', detail).filter(visible).length;
    const standardSlots = all('img', detail).filter(e => visible(e) && material(e));
    let source = 'standard';
    let slots = standardSlots.length;
    let urls = standardSlots.filter(decoded).map(e => canonical(e.currentSrc || e.src));
    let panelError = null;
    if (!standardSlots.length) {
      const deleteIcons = all('i.styles_iconDelete__y_88a', detail).filter(e => visible(e.parentElement)).length;
      const panel = livePanel();
      if (panel.error === 'live_panel_missing' && declared === 0 && cards === 0 && deleteIcons === 0) {
        // Douyin's current editor can drop _previewPanel__ on standard listings; a
        // three-zero standard area (0/50 declared, 0 cards, 0 delete icons) is genuinely empty.
        source = 'standard';
        slots = 0;
        urls = [];
        panelError = null;
      } else {
        panelError = panel.error;
        if (panelError) {
          // No trusted live source: report nothing rather than fall back to the stale canvas.
          source = 'unavailable';
          slots = 0;
          urls = [];
        } else {
          source = 'live_panel';
          const listSlots = panel.list ? all('img', panel.list).filter(material) : [];
          slots = listSlots.length;
          urls = listSlots.filter(decoded).map(e => canonical(e.currentSrc || e.src));
        }
      }
    }
    const count = urls.length;
    let status = 'pending';
    let reason = '未识别详情图数据源。';
    if (panelError === 'live_panel_not_unique' || panelError === 'live_panel_body_not_unique' || panelError === 'live_list_not_unique') {
      status = 'ambiguous'; reason = `实时预览面板结构不唯一（${panelError}），已停止。`;
    } else if (panelError) {
      status = 'pending'; reason = '实时预览面板尚未加载。';
    } else if (declared === null) {
      status = 'pending'; reason = '未识别商详图片声明。';
    } else if (declared !== slots || cards !== declared) {
      // Zero values participate in the check: cards=0 with slots>0 is a real conflict.
      status = 'ambiguous'; reason = `商详计数为${declared}张，槽位${slots}个，缩略卡片${cards}个，三者不一致。`;
    } else if (count < slots) {
      status = 'pending'; reason = `已识别${slots}个详情图槽位，仅${count}张完成解码。`;
    } else if (slots === 0) {
      status = 'empty'; reason = '标准区与实时预览均为 0 张详情图。';
    } else if (count > 0) {
      status = 'ready'; reason = '';
    }
    // Order is kept per slot on purpose: a product may legitimately reuse one image.
    return {details: urls, detail_status: status, detail_source: source, detail_declared: declared,
            detail_cards: cards, detail_slots: slots, canvas_count: canvasCount(), detail_reason: reason};
  };
  const deletes = kind => kind === 'mains'
    ? all('.styles-module_hoverBottomWrapper__YPnf1', main).filter(e=>visible(e.parentElement)).map(e => e.children[1]).filter(Boolean)
    : all('i.styles_iconDelete__y_88a', detail).filter(e => visible(e.parentElement));
  if (op === 'section_counts') {
    // Cheap readiness probe. The edit page mounts form controls progressively, so a
    // snapshot taken soon after load records a fraction of the fields -- measured on one
    // listing: 88 of 98 price/stock inputs, 3 of 7 service inputs, 0 of 11 in 其他信息.
    // Comparing that partial baseline against a later complete read looks exactly like a
    // commercial change. Counting controls per section is the only signal that tells the
    // two apart, and it is cheap enough to poll.
    const counts = {};
    for (const sec of all('[id^="goodsEditScrollContainer-"]')) {
      const name = sec.id.replace('goodsEditScrollContainer-', '');
      counts[name] = {
        inputs: all('input,textarea,select,[role="switch"]', sec).filter(e => !target(e)).length,
        text: (sec.textContent || '').replace(/\s+/g, '').length,
        visible: visible(sec)
      };
    }
    return {...identity, counts, ready_state: document.readyState};
  }
  if (op === 'snapshot') {
    // Sections are enumerated from the DOM regardless of visibility. The platform hides
    // whole blocks lazily (`style_hidden__*` => visibility:hidden + height 0) and that
    // hidden state tracks *how far the page has been expanded*, not what the fields hold.
    // Filtering them out silently dropped sections between snapshots, so a baseline with
    // 8 blocks compared against a live read with 5 and every index misaligned. Observation
    // state is therefore recorded per section instead of inferred from absence.
    const sectionNodes = all('[id^="goodsEditScrollContainer-"]');
    // Clothing pages render a second, empty hideModule placeholder with the same
    // 尺码表 ID as the populated size table. Ignore only that positively empty
    // placeholder when exactly one substantive peer covers the same section.
    // A duplicate with text, fields, controls or images is retained and rejected
    // by the protected-field comparison instead of silently losing data.
    const emptyPlaceholder = e => String(e.className).includes('style_hideModule') &&
      !e.querySelector('[attr-field-id],input,textarea,select,[role="switch"],[role="combobox"],img') &&
      !(e.textContent || '').trim();
    const sections = sectionNodes.filter(e => !emptyPlaceholder(e) ||
      sectionNodes.filter(peer => peer.id === e.id && !emptyPlaceholder(peer)).length !== 1);
    const names = ['基础信息','价格库存','服务与履约'];
    if (!names.every(name=>sections.some(e=>e.id.endsWith('-'+name)))) return {...identity,error:'protected_sections_missing'};
    const protectedFields = sections.map(section => {
      // The SKU grid is a virtual list: it mounts only the rows that fit on screen, so its
      // per-row inputs describe the *render window*, not the data. Measured on one
      // 32-SKU listing: a baseline captured at inner width 901 held 7 rows (167 inputs),
      // a readback captured after the window was maximised held 8 (173), and comparing
      // the two said `commercial_changed` while sku_evidence was byte-identical.
      // `inputs` therefore keeps its old meaning (everything rendered, for comparability
      // with baselines taken before this contract), and a second list without the grid
      // rows is recorded alongside it. The grid's real proof is `sku_evidence`, which
      // covers every SKU no matter how many rows are mounted.
      const skuGrid = section.id.endsWith('-价格库存');
      const gridRows = skuGrid ? all('tr[data-row-key]', section).filter(visible) : [];
      const sectionInputs = all('input,textarea,select,[role="switch"]', section).filter(e => !target(e) && visible(e) && !['file','button','submit','password'].includes(e.type));
      const describeInput = e => ({
        type:e.type || e.getAttribute('role') || e.tagName, name:e.name || e.getAttribute('aria-label') || '',
        value:e.value ?? null, checked: ['checkbox','radio'].includes(e.type) ? e.checked : e.getAttribute('aria-checked'), disabled:!!e.disabled
      });
      const fields = {
        inputs: sectionInputs.map(describeInput),
        selections: all('[role="combobox"],[class*="select-selection-item"],[class*="Select_value"]', section).filter(e=>!target(e) && visible(e)).map(text),
        static_fields: all('[attr-field-id]',section).filter(e=>!target(e) && !e.contains(document.querySelector('#pg-title-input')) && !e.contains(main) && !e.contains(detail) && visible(e) && !e.querySelector('input,textarea,select,[role="switch"],[role="combobox"]')).map(e=>({field:e.getAttribute('attr-field-id'),text:text(e).slice(0,3000)})),
        images: (() => {
          const urls = [...new Set(all('img',section).filter(e=>!target(e) && visible(e)).map(e=>e.currentSrc||e.src).filter(s=>s.includes('ecom-shop-material/')).map(canonical))];
          if (!section.id.endsWith('-价格库存')) return urls;
          // The spec picker and SKU table repeat the same material. CDN host or
          // rendition changes must not turn that display mirror into an extra
          // SKU image. Full per-spec identities remain in sku_evidence.
          const seen = new Set();
          return urls.filter(url => {
            const key = url.split('ecom-shop-material/')[1].split(/[~?]/)[0];
            if (seen.has(key)) return false;
            seen.add(key); return true;
          });
        })()
      };
      if (skuGrid) {
        // Same shape as `inputs`, minus the SKU grid's own row cells. Only the grid's row
        // inputs are dropped; the section's other controls (batch setters, shipping
        // promise, purchase limits) stay in both lists and stay compared exactly.
        fields.inputs_without_sku_grid = sectionInputs
          .filter(e => !e.closest('tr[data-row-key]')).map(describeInput);
      }
      if (section.id.endsWith('-图文信息')) {
        const main34 = field('主图3:4');
        const whiteBg = field('白底图');
        if (main34 && section.contains(main34)) fields.main_34_images = images(main34);
        if (whiteBg && section.contains(whiteBg)) fields.white_background_images = images(whiteBg);
      }
      // A hidden section reports zero of everything, which is indistinguishable from
      // genuinely empty fields, so the observation state is recorded separately and never
      // inferred from absence. `innerText` of a hidden block is '' because layout never
      // happened, so emptiness is judged from textContent instead. A block qualifies as
      // `empty_block` only on positive evidence that it holds nothing this tool could
      // overwrite: no `[attr-field-id]`, no form control, no material image, and
      // textContent that is either empty or exactly its own heading. Measured after
      // forcing these blocks visible they stay at heading height with zero fields, so
      // they are empty rather than unloaded -- an unloaded block still carries its
      // controls in the DOM.
      const hasFields = !!section.querySelector('[attr-field-id]');
      const hasControl = !!section.querySelector('input,textarea,select,[role="switch"]');
      const hasImage = all('img', section).some(e => material(e));
      const bare = (section.textContent || '').replace(/\s+/g, '');
      const heading = section.querySelector('[class*="style_title"]');
      const headingBare = heading ? (heading.textContent || '').replace(/\s+/g, '') : null;
      const contentless = bare === '' || (headingBare !== null && bare === headingBare);
      const observation = visible(section) ? 'ready'
        : (!hasFields && !hasControl && !hasImage && contentless ? 'empty_block' : 'unobserved');
      // `sku_grid_rows` is coverage metadata, not a fact about the listing: it records how
      // many grid rows this read happened to mount, so a later reader can tell a genuine
      // difference from a smaller render window. It is never compared (see _METADATA_KEYS).
      return skuGrid ? {section: section.id, observation, sku_grid_rows: gridRows.length, ...fields}
        : {section: section.id, observation, ...fields};
    });
    const categoryFields = all('[attr-field-id]').filter(e => visible(e) &&
      e.closest('[class*="categoryPropertiesItem"]') && !e.querySelector('[attr-field-id]'));
    const categoryAttributes = categoryFields.map(e => {
      const required = all('[class*="required"]', e).some(x => text(x) === '*');
      // A measure attribute (number + unit) always shows a unit label, because the
      // platform pre-selects one. Counting that label as the field's value made an
      // empty shelf life look filled, while the platform's own 必填项进度 said the
      // opposite. The number is what decides whether the field is filled.
      const measure = measureParts(e);
      if (measure) {
        const number = String(measure.number.value ?? '').trim();
        const unit = selectLabel(measure.select);
        return {name:e.getAttribute('attr-field-id'), required,
          values: number ? [number + unit] : []};
      }
      const values = all('[class*="select-selection-item"],[class*="Select_value"]', e)
        .filter(visible).map(text).filter(value => value && !/^(请选择|请输入)/.test(value));
      for (const input of all('input,textarea,select', e).filter(visible)) {
        if (['file','search','hidden','password','button','submit'].includes(input.type)) continue;
        if (input.tagName === 'INPUT' && !input.readOnly &&
            (input.getAttribute('role') === 'combobox' || ['list','both'].includes(input.getAttribute('aria-autocomplete')))) continue;
        if (['checkbox','radio'].includes(input.type) && !input.checked) continue;
        const value = String(input.value ?? '').trim();
        if (value && !/^(请选择|请输入)/.test(value)) values.push(value);
      }
      return {name:e.getAttribute('attr-field-id'), required, values:[...new Set(values)]};
    });
    const attributeProgress = body.match(/必填项进度\s*(\d+)\s*%/);
    const requiredAttributes = {observed:categoryFields.length > 0,
      completion_percent:attributeProgress ? Number(attributeProgress[1]) : null, fields:categoryAttributes,
      missing:categoryAttributes.filter(x => x.required && !x.values.length).map(x => x.name)};
    return {...identity, shop_confirmed:!!shopFound, title:document.querySelector('#pg-title-input').value,
      mains:images(main), ...detailImages(), main_delete_count:deletes('mains').length, detail_delete_count:deletes('details').length,
      protected:protectedFields, required_attributes:requiredAttributes,
      coverage:'仅DOM实际加载字段；价格库存的SKU表格只渲染可视行，故另存一份不含网格行的字段副本用于比对（两侧都有时才用），其全量证明由 sku_evidence 承担。程序只写标题、方主图及标准详情。',
      errors:errorsSeen};
  }
  if (op === 'scroll') {
    if (p.kind === 'details') {
      // Detail slots are lazy images: a slide below the fold keeps its 1x1 placeholder
      // until it intersects the viewport, so scrolling the whole block into view only
      // loads the first screenful. Walk the unloaded slides instead, one per call.
      const slide = all('[class*="previewInstanceImgSortableItem"]', detail).filter(visible)
        .find(e => !all('img', e).some(i => visible(i) && material(i)));
      if (slide) { slide.scrollIntoView({block:'center'}); return {ok:true, unloaded:true}; }
    }
    (p.kind === 'mains' ? main : detail).scrollIntoView({block:'center'});
    return {ok:true, unloaded:false};
  }
  if (op === 'delete') {
    const elements = deletes(p.kind);
    if (!elements.length) return {ok:true,empty:true};
    elements[0].click(); return {ok:true};
  }
  if (op === 'upload_selector') {
    const root = p.kind === 'mains' ? main : detail;
    const candidates = all('label',root).filter(e => visible(e) && (p.kind === 'mains' || text(e).includes('上传图片'))).flatMap(e=>all('input[type="file"][multiple]',e));
    const input = candidates.at(-1);
    if (!input) return {error:'upload_input_missing'};
    all('input[data-doudian-auto-input]',root).forEach(e=>e.removeAttribute('data-doudian-auto-input'));
    input.setAttribute('data-doudian-auto-input',p.kind);
    return {selector:`input[data-doudian-auto-input="${p.kind}"]`};
  }
  if (op === 'button') {
    const buttons = all('button,[role="button"],.ecom-g-btn').filter(e=>visible(e) && text(e) === p.name && !e.disabled && e.getAttribute('aria-disabled') !== 'true');
    if (buttons.length !== 1) return {error:'button_not_unique',count:buttons.length};
    buttons[0].click(); return {ok:true};
  }
  if (op === 'attribute_control') {
    // Identify exactly one category attribute and describe how to drive it. This op only
    // observes; every click and keystroke stays in the caller so a write cannot hide here.
    const xs = all('[attr-field-id]').filter(el =>
      el.getAttribute('attr-field-id') === p.name &&
      el.closest('[class*="categoryPropertiesItem"]') &&
      !el.querySelector('[attr-field-id]') && visible(el));
    if (xs.length !== 1) return {error:'attribute_not_unique', count:xs.length, name:p.name};
    const box = xs[0];
    const label = text(box).slice(0,80);
    const inputs = [...box.querySelectorAll('input,textarea')].filter(visible);
    const selects = [...box.querySelectorAll('.ecom-g-select')].filter(visible);
    const textInputs = inputs.filter(x => !['hidden','search','checkbox','radio'].includes(x.type)
      && !x.readOnly && x.getAttribute('role') !== 'combobox');
    const multi = selects.some(s => /multiple/.test((s.className||'').toString()));
    // A measure attribute is a number input plus a unit dropdown. It is written as
    // two separate steps (fill the number, then pick the unit), so it must not be
    // described as a plain text box or a plain dropdown.
    const measure = measureParts(box);
    const kind = measure ? 'measure'
      : textInputs.length === 1 && selects.length === 0 ? 'text'
      : selects.length === 1 && textInputs.length === 0 ? (multi ? 'multi' : 'single')
      : 'unknown';
    const current = measure
      ? ((measure.number.value || '').trim() ? (measure.number.value || '').trim() + selectLabel(measure.select) : '')
      : textInputs.length ? (textInputs[0].value || '')
      : (selects.length ? selectLabel(selects[0]) : '');
    const mark = (node, attr) => {
      if (!node) return null;
      box.querySelectorAll('[' + attr + ']').forEach(e=>e.removeAttribute(attr));
      node.setAttribute(attr, p.name);
      return '[' + attr + '="' + p.name + '"]';
    };
    return {name:p.name, kind, required:/^\s*[*＊]/.test(label), current:current.slice(0,60),
      disabled: inputs.some(i=>i.disabled),
      target: measure ? 'measure' : (textInputs.length ? 'input' : (selects.length ? '.ecom-g-select' : null)),
      // For a measure attribute the two halves are marked separately: the caller
      // fills the number and then picks the unit, and each step needs its own node.
      number_value: measure ? (measure.number.value || '').trim() : undefined,
      unit_value: measure ? selectLabel(measure.select) : undefined,
      marked: measure ? mark(measure.number, 'data-doudian-attr-number')
        : mark(textInputs.length ? textInputs[0] : (selects.length ? selects[0] : null), 'data-doudian-attr'),
      unit_marked: measure ? mark(measure.select, 'data-doudian-attr-unit') : undefined};
  }
  if (op === 'attribute_options') {
    // Read the open dropdown for one attribute and mark the option matching p.value.
    const box = all('[attr-field-id]').filter(el =>
      el.getAttribute('attr-field-id') === p.name &&
      el.closest('[class*="categoryPropertiesItem"]') &&
      !el.querySelector('[attr-field-id]') && visible(el))[0];
    if (!box) return {error:'attribute_not_found', name:p.name};
    const dds = [...document.querySelectorAll('.ecom-g-select-dropdown')]
      .filter(e => e.getBoundingClientRect().width > 0);
    if (!dds.length) return {error:'dropdown_not_open'};
    const items = [...dds[dds.length-1].querySelectorAll('.ecom-g-select-item-option-content')]
      .filter(e => e.getBoundingClientRect().width > 0);
    const labels = items.map(e => (e.innerText||'').trim()).filter(Boolean);
    const hit = items.filter(e => (e.innerText||'').trim() === p.value);
    if (hit.length !== 1) return {error:'option_not_unique', value:p.value, candidates:labels.slice(0,40)};
    hit[0].setAttribute('data-doudian-option', p.value);
    return {ok:true, selector:`[data-doudian-option="${p.value}"]`, candidates:labels.slice(0,40)};
  }
  if (op === 'attribute_unit_options') {
    // Read the unit dropdown of a measure attribute (number + unit in one box).
    // The dropdown is rendered outside the attribute box, so it is located through
    // the select's own `aria-controls` listbox id. Taking "the last visible
    // dropdown" instead would read another attribute's options whenever a second
    // dropdown happens to be open on the page.
    const box = all('[attr-field-id]').filter(el =>
      el.getAttribute('attr-field-id') === p.name &&
      el.closest('[class*="categoryPropertiesItem"]') &&
      !el.querySelector('[attr-field-id]') && visible(el))[0];
    if (!box) return {error:'attribute_not_found', name:p.name};
    const measure = measureParts(box);
    if (!measure) return {error:'attribute_not_measure', name:p.name};
    const search = measure.select.querySelector('input[role="combobox"]');
    const listId = search ? search.getAttribute('aria-controls') : null;
    if (!listId) return {error:'unit_dropdown_unbound', name:p.name};
    const dds = [...document.querySelectorAll('.ecom-g-select-dropdown')]
      .filter(e => e.getBoundingClientRect().width > 0);
    const owned = dds.filter(d => d.querySelector('[id="' + listId + '"]'));
    if (owned.length !== 1) return {error:'unit_dropdown_not_open', name:p.name, count:owned.length};
    const items = [...owned[0].querySelectorAll('.ecom-g-select-item-option-content')]
      .filter(e => e.getBoundingClientRect().width > 0);
    const labels = items.map(e => (e.innerText||'').trim()).filter(Boolean);
    if (!p.value) return {ok:true, candidates:labels.slice(0,40)};
    const hit = items.filter(e => (e.innerText||'').trim() === p.value);
    if (hit.length !== 1) return {error:'option_not_unique', value:p.value, candidates:labels.slice(0,40)};
    hit[0].setAttribute('data-doudian-unit-option', p.value);
    return {ok:true, selector:`[data-doudian-unit-option="${p.value}"]`, candidates:labels.slice(0,40)};
  }
  return {error:'unknown_operation'};
})
