"""Optional OpenAI-compatible embedding provider. All traffic is backend-only and opt-in."""
import os
import numpy as np
import httpx
from urllib.parse import urlparse


def semantic_scores(query, texts):
    endpoint=os.getenv('IA_EMBEDDING_ENDPOINT','').strip()
    model=os.getenv('IA_EMBEDDING_MODEL','').strip()
    if not endpoint or not model:
        return None
    parsed=urlparse(endpoint)
    if parsed.scheme!='https' and not (parsed.scheme=='http' and parsed.hostname in ('localhost','127.0.0.1')):
        raise ValueError('Embedding endpoint must use HTTPS or local HTTP')
    token=os.getenv('IA_EMBEDDING_API_KEY','')
    headers={'Authorization':'Bearer '+token} if token else {}
    # Bound both requests and input text; this endpoint is configured by the server operator only.
    values=[query]+texts[:64]
    response=httpx.post(endpoint,json={'model':model,'input':[x[:4000] for x in values]},headers=headers,timeout=15,follow_redirects=False)
    response.raise_for_status()
    rows=sorted(response.json()['data'],key=lambda x:x['index'])
    if [x['index'] for x in rows]!=list(range(len(values))):raise ValueError('Embedding response indexes do not match request')
    vectors=np.asarray([x['embedding'] for x in rows],dtype=float)
    if vectors.ndim!=2 or vectors.shape[1]>8192 or not np.isfinite(vectors).all():raise ValueError('Invalid embeddings')
    norm=np.linalg.norm(vectors,axis=1,keepdims=True)
    unit=vectors/np.maximum(norm,1e-12)
    scores=np.zeros(len(texts))
    scores[:len(values)-1]=np.clip(unit[1:]@unit[0],0,1)
    return scores
