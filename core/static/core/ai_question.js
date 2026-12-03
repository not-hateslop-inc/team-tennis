(() => {
  const form=document.querySelector('#ai-question');
  if (!form) return;
  const status=document.querySelector('#ai-status'), result=document.querySelector('#ai-result');
  const button=form.querySelector('button[type="submit"]');
  const make=(tag,text)=>{const el=document.createElement(tag);el.textContent=text ?? '미기록';return el;};
  const link=(href,label,internal=false)=>{
    if (typeof href!=='string' || /[\x00-\x20\\]/.test(href)) return make('span',label+' · 링크 미확인');
    try {
      const url=new URL(href,location.origin);
      if (url.username || url.password || (internal ?
        (!href.startsWith('/') || href.startsWith('//') || url.origin!==location.origin || !/^\/(documents|finance|events)\//.test(url.pathname)) :
        !['http:','https:'].includes(url.protocol))) throw new Error();
      const a=make('a',label);a.href=url.href;a.rel='noopener noreferrer';return a;
    } catch {return make('span',label+' · 링크 미확인');}
  };
  let busy=false, context=null;
  form.elements.document_id.addEventListener('change',()=>{context=null;});
  form.addEventListener('submit',async event=>{
    event.preventDefault();if (busy || !form.reportValidity()) return;
    const question=form.elements.question.value.trim();if (!question) {status.textContent='질문을 입력해 주세요.';return;}
    busy=true;button.disabled=true;result.hidden=true;result.setAttribute('aria-busy','true');
    status.dataset.state='loading';status.textContent='자료를 확인하고 있습니다…';
    const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),30000);
    try {
      const payload={question};if (form.elements.document_id.value) payload.document_id=form.elements.document_id.value;
      const followup=/^(그럼|그\s*(내용|자료|행사|정산)|방금|이어서|앞서)/.test(question);
      if (followup && context && !payload.document_id && !/(?:EVT|EDU|OPS|CLM|PAY|TXN|BUD)-[A-Za-z0-9-]+|[a-f0-9]{32}/i.test(question)) payload.context=context;
      if (!followup) context=null;
      const response=await fetch(form.dataset.endpoint,{method:'POST',credentials:'same-origin',cache:'no-store',
        headers:{'Content-Type':'application/json','X-CSRFToken':form.elements.csrfmiddlewaretoken.value},
        body:JSON.stringify(payload),signal:controller.signal});
      if (!response.ok) {
        const messages={400:'질문과 문서 선택을 확인해 주세요.',401:'다시 로그인해 주세요.',403:'로그인 승인 또는 보안 토큰을 확인하고 새로고침해 주세요.',429:'분당 질문 한도입니다. 잠시 후 다시 질문해 주세요.'};
        if (response.status===400) {const body=await response.json().catch(()=>({}));if(body.error?.code==='invalid_context'){context=null;throw new Error('이전 자료가 만료되거나 변경됐습니다. 자료를 선택해 새로 질문해 주세요.');}}
        throw new Error(messages[response.status] || '응답을 받지 못했습니다. 잠시 후 다시 시도해 주세요.');
      }
      const {data}=await response.json();
      if (!data || !['answered','no_evidence','unavailable'].includes(data.status) || typeof data.answer!=='string' || !Array.isArray(data.sources)) throw new Error('응답 형식을 확인하지 못했습니다.');
      context=data.context || null;
      status.dataset.state=data.status;
      status.textContent={answered:'답변을 확인했습니다.',no_evidence:'확보된 자료에서 근거를 찾지 못했습니다.',unavailable:'AI 응답을 사용할 수 없습니다. 아래 원문 근거를 확인해 주세요.'}[data.status];
      if(data.clarification_required) status.textContent=data.sources.length?'관련 자료를 찾았습니다. 확인할 대상을 골라 주세요.':'질문 범위를 조금 더 알려주세요.';
      if(data.parts){const labels={answered:'조회 완료',no_evidence:'근거 없음',unavailable:'사용 불가'};status.textContent+=' 문서: '+(labels[data.parts.documents] || '확인 필요')+' · 재무: '+(labels[data.parts.finance] || '확인 필요');}
      document.querySelector('#ai-answer').textContent=data.answer;
      const quotes=document.querySelector('#ai-quotes');quotes.replaceChildren();
      for (const item of data.preparation?.considerations || []) {
        const src=data.sources.find(s=>s.id===item.source_id);
        if(!src) continue;
        const detail=make('details',''), quote=make('blockquote',item.quote);
        quote.append(make('br',''),link(src.href,'출처: '+src.title,true));
        detail.append(make('summary','근거 '+item.evidence_id+' · '+item.title+' · '+src.title),quote);
        quotes.append(detail);
      }
      for (const [key,label] of Object.entries({main:'주요 내용',questions:'명시된 질문',actions:'명시된 후속 행동'})) {
        if(data.preparation?.considerations?.length) continue;
        const items=data.sections?.[key];if (!Array.isArray(items) || !items.length) continue;
        quotes.append(make('h3',label));
        for (const item of items) {const quote=make('blockquote',item.quote);const src=data.sources.find(s=>s.id===item.source_id);if(src)quote.append(make('br',''),link(src.href,'출처: '+src.title,true));if(item.summary){const detail=make('details','');detail.append(make('summary','근거 '+item.claim_id+' · '+(src?.title || '원문')),quote);quotes.append(detail);}else quotes.append(quote);}
      }
      const warnings=document.querySelector('#ai-warnings');warnings.replaceChildren();
      for (const warning of data.warnings || []) warnings.append(make('li',warning));
      const sources=document.querySelector('#ai-sources');sources.replaceChildren();
      const additional=make('details','');
      const catalogCount=data.sources.filter(s=>s.text_scope==='catalog_only').length;
      if(catalogCount) additional.append(make('summary','추가 관련 자료 '+catalogCount+'개'));
      const foldCatalog=data.status==='answered' && data.preparation?.considerations?.length;
      if (!data.sources.length) sources.append(make('p','표시할 출처가 없습니다.'));
      for (const source of data.sources) {
        const article=make('article','');article.append(make('h3',source.title),
          make('p',`원본 상태 ${source.status ?? '미기록'} · 작성일 ${source.document_date ?? '미기록'} · 기준일 ${source.as_of ?? '미기록'}`),
          link(source.href,'자료 상세',true),make('span',' · '),link(source.source_url,'원본 출처'));
        if (source.source_reference) {const trace=make('details','');trace.append(make('summary','출처 추적 정보'),make('p',source.source_reference));article.append(trace);}
        if(source.text_scope==='catalog_only') article.append(make('p','자료 상세에서 원문과 기록을 확인할 수 있습니다.'));
        else {const details=make('details','');details.append(make('summary',source.text_scope==='selected_evidence'?'인용한 원문 보기':'근거 원문 보기'),make('pre',source.text));article.append(details);}
        if(foldCatalog && source.text_scope==='catalog_only') additional.append(article);
        else sources.append(article);
      }
      if(foldCatalog && catalogCount) sources.append(additional);
      result.hidden=false;
    } catch (error) {status.dataset.state='error';status.textContent=error.name==='AbortError'?'응답 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.':error.message || '연결에 실패했습니다.';}
    finally {clearTimeout(timer);busy=false;button.disabled=false;result.setAttribute('aria-busy','false');}
  });
  button.disabled=false;
})();
