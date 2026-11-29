import json, urllib.request, urllib.error
class CompatibleProvider:
    """Endpoint implementing Anthropic Messages API; not OpenAI-compatible endpoints."""
    def __init__(self,base_url,model): self.endpoint=base_url.rstrip('/')+'/v1/messages'; self.model=model
    def environment(self): return {'ANTHROPIC_BASE_URL':self.endpoint.rsplit('/v1/messages',1)[0]}
    def validate(self,secret):
        body=json.dumps({'model':self.model,'max_tokens':1,'messages':[{'role':'user','content':'OK'}]}).encode()
        req=urllib.request.Request(self.endpoint,data=body,method='POST',headers={'content-type':'application/json','x-api-key':secret,'anthropic-version':'2023-06-01'})
        try:
            with urllib.request.urlopen(req,timeout=20) as r: return r.status in (200,201)
        except urllib.error.HTTPError as e: raise RuntimeError(f'Endpoint retornou HTTP {e.code}; confirme modelo e compatibilidade Anthropic Messages.') from None
        except Exception as e: raise RuntimeError(f'Falha de conexão: {type(e).__name__}') from None
