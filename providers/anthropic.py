import json,urllib.request,urllib.error
class AnthropicProvider:
    name='anthropic'; endpoint='https://api.anthropic.com/v1/messages'
    def environment(self): return {}
    def validate(self,secret):
        body=json.dumps({'model':'claude-haiku-5-5','max_tokens':1,'messages':[{'role':'user','content':'OK'}]}).encode()
        req=urllib.request.Request(self.endpoint,data=body,method='POST',headers={'content-type':'application/json','x-api-key':secret,'anthropic-version':'2023-06-01'})
        try:
            with urllib.request.urlopen(req,timeout=20) as response: return response.status in (200,201)
        except urllib.error.HTTPError as e: raise RuntimeError(f'API retornou HTTP {e.code}; credencial/modelo podem estar inválidos.') from None
        except Exception as e: raise RuntimeError(f'Falha de conexão: {type(e).__name__}') from None
