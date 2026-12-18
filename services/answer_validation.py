from services.content import normalize

def validate(answer, accepted, punctuation=True):
    candidate=normalize(answer,punctuation)
    options=accepted if isinstance(accepted,list) else [accepted]
    return candidate in {normalize(x,punctuation) for x in options}
