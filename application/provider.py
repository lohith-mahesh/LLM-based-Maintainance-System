"""Hugging Face chat completion adapter. Never logs authorization or responses."""
import os,time
import httpx

DEFAULT_MODEL='Qwen/Qwen3-Next-80B-A3B-Instruct'
class ProviderError(Exception): pass

def configuration():
    model=os.getenv('HF_MODEL',DEFAULT_MODEL)
    provider=os.getenv('HF_PROVIDER','fastest')
    return {'configured':bool(os.getenv('HF_TOKEN')), 'model':model,'provider':provider,
            'misnamed_token':not bool(os.getenv('HF_TOKEN')) and bool(os.getenv('HF_Token')),
            'max_output_tokens':int(os.getenv('LLM_MAX_OUTPUT_TOKENS','3000')),
            'context_budget':int(os.getenv('LLM_CONTEXT_BUDGET','36000')),
            'max_tool_iterations':int(os.getenv('LLM_MAX_TOOL_ITERATIONS','3'))}

def chat(messages,max_tokens=None):
    conf=configuration();token=os.getenv('HF_TOKEN')
    if not token: raise ProviderError('HF_TOKEN is not configured; live inference is unavailable.')
    # Only official router endpoints are allowed. A custom endpoint could receive credentials.
    base=os.getenv('HF_BASE_URL','https://router.huggingface.co/v1').rstrip('/')
    if base != 'https://router.huggingface.co/v1': raise ProviderError('HF_BASE_URL must be the official Hugging Face router URL.')
    timeout=float(os.getenv('LLM_TIMEOUT_SECONDS','90')); limit=int(max_tokens or os.getenv('LLM_MAX_OUTPUT_TOKENS','3000'))
    model=conf['model']+(':'+conf['provider'] if conf['provider'] and ':' not in conf['model'] else '')
    payload={'model':model,'messages':messages,'max_tokens':min(max(limit,32),4096),'temperature':0.2}
    start=time.monotonic(); retries=min(max(int(os.getenv('LLM_MAX_RETRIES','1')),0),2)
    for attempt in range(retries+1):
        try:
            response=httpx.post(base+'/chat/completions',headers={'Authorization':'Bearer '+token},json=payload,timeout=timeout)
        except httpx.TimeoutException as exc: raise ProviderError('Inference timed out.') from exc
        except httpx.HTTPError as exc: raise ProviderError('Inference network connection failed.') from exc
        if response.status_code in (429,500,502,503,504) and attempt<retries:
            time.sleep(min(2**attempt,2));continue
        if not response.is_success: raise ProviderError(f'Inference provider returned HTTP {response.status_code}. Check model availability, permissions and billing.')
        try:
            data=response.json(); content=data['choices'][0]['message'].get('content')
            if not isinstance(content,str) or not content.strip(): raise ValueError('empty content')
            return content,{'model':data.get('model',conf['model']),'requested_model':conf['model'],'provider':conf['provider'],
                            'duration_seconds':round(time.monotonic()-start,3),'usage':data.get('usage')}
        except (KeyError,IndexError,ValueError,TypeError) as exc: raise ProviderError('Provider returned a malformed or empty response.') from exc
    raise ProviderError('Provider did not complete the request.')
