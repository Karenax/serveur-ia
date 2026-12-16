"""Bound oral requests without changing the stored history or the engine's capacity."""
import http.client
import json

CAPACITY=262144
OUTPUT_TOKENS=100000
INPUT_TOKENS=CAPACITY-OUTPUT_TOKENS
# Keep enough room for the instructions and the current question on a small
# engine; the spoken answer never takes the whole window.
MIN_INPUT_TOKENS=8192
# The pinned P2200 encoder caps each image at 1024 tokens. The text counter
# does not count its visual embeddings, so reserve that upper bound explicitly.
IMAGE_TOKENS=1024
# The engine publishes its loaded capacity under one of these names.
CAPACITY_FIELDS=('max_context','context_length','context_size')


def output_reserve(capacity):
    """Reserve the spoken answer dynamically instead of assuming one model size."""
    reserve=min(OUTPUT_TOKENS,capacity//2)
    if capacity>MIN_INPUT_TOKENS:
        reserve=min(reserve,capacity-MIN_INPUT_TOKENS)
    return max(1,reserve)


def context_budget(health):
    """Use the loaded model's real context, with a bounded answer reserve."""
    reported=next(((field,health[field]) for field in CAPACITY_FIELDS if field in health),None)
    if reported is None:
        # This engine hides its capacity: keep the documented floor and re-read
        # the health state on the next spoken turn rather than growing a guess.
        capacity=CAPACITY
    else:
        _,capacity=reported
        if type(capacity) is not int or capacity<2:
            raise ValueError('Capacité du modèle vocal indisponible. Réessayez.')
    return capacity,output_reserve(capacity)


def image_budget(messages):
    return IMAGE_TOKENS*sum(1 for m in messages if isinstance(m.get('content'),list)
                            for p in m['content'] if isinstance(p,dict) and p.get('type')=='image_url')


def compact_sources(sources):
    # The UI keeps the complete references. The prompt needs each passage once,
    # rather than both `text` and `passage` plus duplicate status/version fields.
    fields=('source_id','kind','title','text','role','page','revision')
    return [{k:source[k] for k in fields if source.get(k) is not None} for source in sources]


def token_count(port,model,key,messages):
    connection=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
    try:
        headers={'Content-Type':'application/json'}
        if key:headers['Authorization']='Bearer '+key
        # Strata uses the same chat template and tokenizer for text messages on
        # both APIs, including late system turns. Preserve message order.
        text_messages=[{**m,'content':'\n'.join(p.get('text','') for p in m['content'] if isinstance(p,dict) and p.get('type')=='text')} if isinstance(m.get('content'),list) else m for m in messages]
        body={'model':model,'messages':text_messages,'thinking':{'type':'disabled'},'strata_mcp':False}
        connection.request('POST','/v1/messages/count_tokens',json.dumps(body).encode(),headers)
        response=connection.getresponse();result=json.loads(response.read())
        count=result.get('input_tokens')
        if response.status!=200 or type(count) is not int or count<0:raise ValueError('Comptage du contexte vocal indisponible. Réessayez.')
        return count+image_budget(messages)
    finally:connection.close()


def bounded_messages(messages,count,limit=INPUT_TOKENS):
    tokens=count(messages)
    if tokens<=limit:return messages,tokens,0
    last_user=max((i for i,m in enumerate(messages) if m['role']=='user'),default=len(messages)-1)
    # Remove complete oldest exchanges. System/project/source instructions and
    # the current question remain intact; the encrypted history is untouched.
    groups=[]
    for index,message in enumerate(messages[:last_user]):
        if message['role']=='system':continue
        if message['role']=='user' or not groups:groups.append([])
        groups[-1].append(index)
    def candidate(removed):
        skipped={index for group in groups[:removed] for index in group}
        return [message for i,message in enumerate(messages) if i not in skipped]
    minimum=candidate(len(groups));minimum_tokens=count(minimum)
    if minimum_tokens>limit:raise ValueError('La demande et les consignes dépassent les '+format(limit,',').replace(',',' ')+' tokens disponibles en entrée du modèle. Raccourcissez le contexte de la demande.')
    low=1;high=len(groups);best=minimum;best_tokens=minimum_tokens
    while low<=high:
        middle=(low+high)//2;value=candidate(middle);size=count(value)
        if size<=limit:best=value;best_tokens=size;high=middle-1
        else:low=middle+1
    return best,best_tokens,len(messages)-len(best)
