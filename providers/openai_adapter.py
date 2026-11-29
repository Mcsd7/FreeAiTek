"""Small stdlib-only Anthropic Messages to OpenAI Chat Completions bridge."""
import json
import urllib.error
import urllib.request


class AdapterError(RuntimeError):
    def __init__(self,message,http_status=400): super().__init__(message); self.http_status=http_status


def _text(content):
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts = []
    for block in content:
        if block.get("type") == "text":
            parts.append(block.get("text", ""))
        elif block.get("type") == "tool_use":
            continue
        elif block.get("type") == "image":
            raise AdapterError("Imagens não são suportadas por este adaptador.")
        else:
            raise AdapterError(f"Bloco de conteúdo não suportado: {block.get('type', 'desconhecido')}.")
    return "".join(parts)


def anthropic_to_openai(body):
    unknown=set(body)-{'model','max_tokens','messages','system','temperature','top_p','top_k','stop_sequences','stream','tools','tool_choice','metadata','output_config','thinking','container','context_management'}
    if unknown: raise AdapterError(f"Parâmetro Anthropic não suportado: {sorted(unknown)[0]}.")
    for key in ("thinking", "container", "context_management", "output_config"):
        if key in body and key != "output_config":
            raise AdapterError(f"O recurso Anthropic '{key}' ainda não é suportado.")
    output_config=body.get('output_config') or {}
    if set(output_config)-{'effort'}: raise AdapterError("Campos Anthropic de output_config além de effort não são suportados.")
    if body.get('top_k') is not None: raise AdapterError("O parâmetro Anthropic 'top_k' não possui equivalente OpenAI.")
    messages = []
    system = body.get("system")
    if system:
        messages.append({"role": "system", "content": _text(system)})
    for msg in body.get("messages", []):
        role, content = msg.get("role"), msg.get("content", "")
        if isinstance(content, str):
            messages.append({"role": role, "content": content})
            continue
        text_parts, calls, results, ordered = [], [], [], []
        for block in content:
            kind = block.get("type")
            if kind == "text":
                text_parts.append(block.get("text", ""))
                if role == 'user': ordered.append({"role":"user","content":block.get("text", "")})
            elif kind == "image": raise AdapterError("Imagens não são suportadas por este adaptador.")
            elif kind == "tool_use":
                if not block.get('id') or not block.get('name'): raise AdapterError("Tool use Anthropic sem id ou nome.")
                calls.append({"id": block["id"], "type": "function", "function": {"name": block["name"], "arguments": json.dumps(block.get("input", {}), ensure_ascii=False)}})
            elif kind == "tool_result":
                if not block.get('tool_use_id'): raise AdapterError("Tool result Anthropic sem tool_use_id.")
                result = block.get("content", "")
                text=_text(result)
                if block.get('is_error'): text='Tool error: '+text
                tool_message={"role": "tool", "tool_call_id": block["tool_use_id"], "content": text}
                results.append(tool_message); ordered.append(tool_message)
            elif kind in ("thinking", "redacted_thinking"):
                raise AdapterError("Blocos de raciocínio Anthropic não são suportados.")
            else: raise AdapterError(f"Bloco Anthropic não suportado: {kind}.")
        if role == 'assistant' and (text_parts or calls):
            assistant={"role":"assistant","content":"".join(text_parts) or None}
            if calls: assistant['tool_calls']=calls
            messages.append(assistant)
        elif role == 'user':
            messages.extend(ordered)
        elif text_parts:
            messages.append({"role": role, "content": "".join(text_parts)})
        if role != 'user': messages.extend(results)
    out = {"model": body["model"], "messages": messages, "max_tokens": body.get("max_tokens", 1024), "stream": bool(body.get("stream"))}
    for source, target in (("temperature", "temperature"), ("top_p", "top_p"), ("stop_sequences", "stop")):
        if source in body: out[target] = body[source]
    if output_config.get('effort'):
        if body['model'] not in ('openai/gpt-oss-20b','openai/gpt-oss-120b') or output_config['effort'] not in ('low','medium','high'):
            raise AdapterError("Esforço Anthropic só pode ser convertido para low/medium/high no Groq GPT-OSS.")
        out['reasoning_effort']=output_config['effort']
    if body.get("tools"):
        if len(body['tools'])>128: raise AdapterError("Groq aceita no máximo 128 ferramentas por requisição.")
        for tool in body['tools']:
            if tool.get('type') not in (None,'custom') or not tool.get('name'):
                raise AdapterError("Somente ferramentas Anthropic do tipo custom são suportadas.")
            if tool.get('defer_loading') or tool.get('strict'):
                raise AdapterError("Tool search/defer_loading e strict ainda não são convertidos pelo adaptador.")
        out["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""), "parameters": t.get("input_schema", {"type": "object", "properties": {}})}} for t in body["tools"]]
    choice = body.get("tool_choice")
    if choice:
        out["tool_choice"] = "auto" if choice.get("type") == "auto" else "none" if choice.get("type") == "none" else {"type": "function", "function": {"name": choice["name"]}} if choice.get("type") == "tool" else "required"
        if choice.get('disable_parallel_tool_use'): out['parallel_tool_calls']=False
    return out


def openai_to_anthropic(data, model):
    try:
        if not isinstance(data,dict) or not isinstance(data.get('choices'),list) or not data['choices'] or not isinstance(data['choices'][0],dict):
            raise AdapterError("Resposta OpenAI-compatible sem choices[0].",502)
        choice = data["choices"][0]
        if not isinstance(choice.get('message'),dict): raise AdapterError("Resposta OpenAI-compatible sem message válida.",502)
    except (KeyError, IndexError, TypeError): raise AdapterError("Resposta OpenAI-compatible sem choices[0].",502) from None
    msg = choice.get("message") or {}
    content = []
    if msg.get("content") is not None:
        if not isinstance(msg['content'],str): raise AdapterError("Resposta OpenAI-compatible contém conteúdo inválido.",502)
        if msg['content']: content.append({"type": "text", "text": msg["content"]})
    elif msg.get("refusal"): content.append({"type":"text","text":msg["refusal"]})
    for call in msg.get("tool_calls", []):
        fn = call.get("function", {}); raw = fn.get("arguments", "{}")
        if not call.get('id') or not fn.get('name'): raise AdapterError("Resposta OpenAI-compatible contém tool call sem id ou nome.",502)
        try: args = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError: raise AdapterError("Tool call retornou argumentos JSON inválidos.") from None
        if not isinstance(args,dict): raise AdapterError("Argumentos de tool call devem ser um objeto JSON.")
        content.append({"type": "tool_use", "id": call.get("id", "toolu_unknown"), "name": fn.get("name", ""), "input": args})
    finish = choice.get("finish_reason")
    reason = "tool_use" if finish in ("tool_calls","function_call") else "max_tokens" if finish == "length" else "end_turn"
    usage = data.get("usage", {})
    return {"id": data.get("id", "msg_freeaitek"), "type": "message", "role": "assistant", "model": model, "content": content, "stop_reason": reason, "stop_sequence": None, "usage": {"input_tokens": usage.get("prompt_tokens", 0), "output_tokens": usage.get("completion_tokens", 0)}}


def forward(body, base_url, api_key, timeout=600):
    payload = anthropic_to_openai(body)
    req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions", data=json.dumps(payload).encode(), method="POST", headers={"Content-Type": "application/json", "Authorization": "Bearer " + api_key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read()
        return json.loads(raw)
    except urllib.error.HTTPError as e:
        # Provider response bodies sometimes echo request metadata; never relay them verbatim.
        detail = "autenticação rejeitada" if e.code in (401, 403) else "modelo indisponível" if e.code == 404 else "limite do provedor atingido" if e.code == 429 else "provedor retornou erro"
        status=e.code if e.code in (401,404,429) else 502
        raise AdapterError(f"{detail} (HTTP {e.code}).",status) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise AdapterError(f"Falha de rede com o provedor ({type(e).__name__}).",504 if isinstance(e,TimeoutError) else 502) from None
    except json.JSONDecodeError:
        raise AdapterError("Provedor retornou JSON inválido.",502) from None


def open_stream(body, base_url, api_key, timeout=600):
    payload=anthropic_to_openai(body); payload['stream']=True; payload['stream_options']={'include_usage':True}
    req=urllib.request.Request(base_url.rstrip('/')+'/chat/completions',data=json.dumps(payload).encode(),method='POST',headers={'Content-Type':'application/json','Authorization':'Bearer '+api_key})
    try: return urllib.request.urlopen(req,timeout=timeout)
    except urllib.error.HTTPError as e:
        detail='autenticação rejeitada' if e.code in (401,403) else 'modelo indisponível' if e.code==404 else 'limite do provedor atingido' if e.code==429 else 'provedor retornou erro'
        status=e.code if e.code in (401,404,429) else 502
        raise AdapterError(f'{detail} (HTTP {e.code}).',status) from None
    except (urllib.error.URLError,TimeoutError,OSError) as e:
        raise AdapterError(f'Falha de rede com o provedor ({type(e).__name__}).',504 if isinstance(e,TimeoutError) else 502) from None


def openai_stream_to_anthropic(response, model):
    """Translate OpenAI SSE incrementally, preserving text/tool deltas and termination."""
    started=False; text_index=None; next_index=0; tools={}; usage={}; stop_reason='end_turn'; message_id='msg_freeaitek'
    def event(name,data): return name,data
    try:
        for raw_line in response:
            line=raw_line.decode('utf-8','replace').strip()
            if not line.startswith('data:'): continue
            raw=line[5:].strip()
            if raw=='[DONE]': break
            try: chunk=json.loads(raw)
            except json.JSONDecodeError: raise AdapterError('Streaming do provedor contém JSON inválido.') from None
            if chunk.get('error'): raise AdapterError('Provedor reportou erro durante o streaming.')
            message_id=chunk.get('id',message_id)
            if not started:
                started=True
                yield event('message_start',{'type':'message_start','message':{'id':message_id,'type':'message','role':'assistant','model':model,'content':[],'stop_reason':None,'stop_sequence':None,'usage':{'input_tokens':chunk.get('usage',{}).get('prompt_tokens',0),'output_tokens':0}}})
            usage=chunk.get('usage') or usage
            for choice in chunk.get('choices',[]):
                delta=choice.get('delta') or {}; content=delta.get('content')
                if content:
                    if text_index is None:
                        text_index=next_index; next_index+=1
                        yield event('content_block_start',{'type':'content_block_start','index':text_index,'content_block':{'type':'text','text':''}})
                    yield event('content_block_delta',{'type':'content_block_delta','index':text_index,'delta':{'type':'text_delta','text':content}})
                for tool_delta in delta.get('tool_calls',[]):
                    pos=tool_delta.get('index',0); state=tools.setdefault(pos,{'id':'','name':'','index':None,'pending':'','arguments':''})
                    if tool_delta.get('id'): state['id']=tool_delta['id']
                    function=tool_delta.get('function') or {}
                    if function.get('name'): state['name']+=function['name']
                    if function.get('arguments'):
                        state['pending']+=function['arguments']; state['arguments']+=function['arguments']
                    if state['index'] is None and state['id'] and state['name']:
                        state['index']=next_index; next_index+=1
                        yield event('content_block_start',{'type':'content_block_start','index':state['index'],'content_block':{'type':'tool_use','id':state['id'],'name':state['name'],'input':{}}})
                    if state['index'] is not None and state['pending']:
                        yield event('content_block_delta',{'type':'content_block_delta','index':state['index'],'delta':{'type':'input_json_delta','partial_json':state['pending']}}); state['pending']=''
                if choice.get('finish_reason')=='tool_calls': stop_reason='tool_use'
                elif choice.get('finish_reason')=='length': stop_reason='max_tokens'
        if not started:
            yield event('message_start',{'type':'message_start','message':{'id':message_id,'type':'message','role':'assistant','model':model,'content':[],'stop_reason':None,'stop_sequence':None,'usage':{'input_tokens':usage.get('prompt_tokens',0),'output_tokens':0}}})
        for state in tools.values():
            if not state['id'] or not state['name'] or state['pending']:
                raise AdapterError('Tool call incompleta no streaming do provedor.')
            if state['arguments']:
                try: parsed=json.loads(state['arguments'])
                except json.JSONDecodeError: raise AdapterError('Streaming terminou com argumentos JSON inválidos.') from None
                if not isinstance(parsed,dict): raise AdapterError('Argumentos de tool call devem ser um objeto JSON.')
        if text_index is not None: yield event('content_block_stop',{'type':'content_block_stop','index':text_index})
        for state in tools.values():
            if state['index'] is not None: yield event('content_block_stop',{'type':'content_block_stop','index':state['index']})
        if tools and stop_reason=='end_turn': stop_reason='tool_use'
        yield event('message_delta',{'type':'message_delta','delta':{'stop_reason':stop_reason,'stop_sequence':None},'usage':{'output_tokens':usage.get('completion_tokens',0)}})
        yield event('message_stop',{'type':'message_stop'})
    finally:
        response.close()


def list_models(base_url, api_key):
    req = urllib.request.Request(base_url.rstrip("/") + "/models", headers={"Authorization": "Bearer " + api_key})
    try:
        with urllib.request.urlopen(req, timeout=20) as response: data=json.loads(response.read())
        return [item["id"] for item in data.get("data", []) if isinstance(item, dict) and item.get("id")]
    except urllib.error.HTTPError as e:
        raise AdapterError(f"Não foi possível listar modelos (HTTP {e.code}).",e.code) from None
    except Exception as e:
        raise AdapterError(f"Falha ao listar modelos ({type(e).__name__}).") from None
