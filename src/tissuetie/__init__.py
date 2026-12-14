__version__ = "0.1.0"

from .transforms import apply_transform

_LAZY = {
    "align_section": ("workflow", "align_pair"),
    "check_section": ("workflow", "check_pair"),
    "read_project": ("project", "read_project"),
    "read_record": ("project", "read_record"),
    "apply_table": ("apply", "apply_table"),
    "export": ("project", "export"),
}

__all__ = ["__version__", "apply_transform", *_LAZY]


def __getattr__(name):
    if name in _LAZY:
        from importlib import import_module

        module, attr = _LAZY[name]
        return getattr(import_module(f".{module}", __name__), attr)
    raise AttributeError(f"module 'tissuetie' has no attribute {name!r}")
