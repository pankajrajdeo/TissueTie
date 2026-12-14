class BaseModel:
    pass


def ConfigDict(**k):
    return dict(k)


def model_validator(*a, **k):
    return lambda f: f
