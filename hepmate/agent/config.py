"""Which language model the assistant uses.

The models are entries of the user's file ``~/.config/hepmate/assistant.yaml`` (``$XDG_CONFIG_HOME`` is honoured;
``HEPMATE_CONFIG_DIR`` overrides the folder)::

    default: local
    models:
      local:  {preset: ollama, model: "qwen3:14b"}
      claude: {preset: anthropic, model: claude-sonnet-5-5,          # key from ANTHROPIC_API_KEY
               model_ids: [claude-opus-5-5, claude-sonnet-5-5]}      # the models of this service to choose from
      lab:    {preset: custom, base_url: "http://gpu-server:8000/v1", model: my-model, api_key_env: LAB_KEY}

Each entry is one service (a server and its key); ``model`` is the model of the server in use and ``model_ids`` the
models of that service to switch between (``--add`` with an existing name of the same service adds to that list).

Choice of the model: ``--model NAME`` > ``assistant: model:`` in workspace.yaml > ``default:`` of the user file.
API keys are never stored in either file: they come from an environment variable (``api_key_env``, or the
preset's standard one) or from the system keyring (optional ``keyring`` package), and are never shown in full.
"""
import os
from pathlib import Path

import yaml

from .providers import PRESETS, TOOL_MODES, Provider, ProviderError, is_local

FILE = "assistant.yaml"
FIELDS = ("preset", "model", "model_ids", "base_url", "api_key_env", "tool_mode", "max_tool_chars", "max_context_chars",
          "max_steps", "temperature", "max_tokens", "timeout", "stream", "reasoning_effort")
LOCAL_TIMEOUT, CLOUD_TIMEOUT = 900, 300      # seconds without receiving anything (local models on a CPU are slow)
# How much of the conversation the assistant keeps (characters), how long a tool result may be, and how many steps
# (model calls) one message may take. Local models have small contexts; models in the cloud have large ones, and
# with the small limits they forgot the user's instructions in long scans (9 Dec 2026). The cloud context is a cost
# choice (each step sends the conversation again; decision of the user, 9 Dec 2026). Each entry can override them.
LOCAL_LIMITS = {"max_context_chars": 60000, "max_tool_chars": 8000, "max_steps": 25}
CLOUD_LIMITS = {"max_context_chars": 400000, "max_tool_chars": 20000, "max_steps": 60}
KEYRING_SERVICE = "hepmate"


class ConfigError(Exception):
    pass


def config_dir():
    if os.environ.get("HEPMATE_CONFIG_DIR"):
        return Path(os.environ["HEPMATE_CONFIG_DIR"])
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "hepmate"


def config_file():
    return config_dir() / FILE


def load():
    f = config_file()
    if not f.is_file():
        return {"default": None, "models": {}}
    try:
        d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ConfigError(f"{f}: {e}") from None
    d.setdefault("models", {})
    d.setdefault("default", None)
    return d


def save(d):
    f = config_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(yaml.safe_dump(d, sort_keys=False, allow_unicode=True), encoding="utf-8")
    os.replace(tmp, f)
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass
    return f


def model_ids(entry):
    """The models of the service of an entry, the one in use included (in the order they were added)."""
    ids = [m for m in (entry.get("model_ids") or []) if isinstance(m, str) and m.strip()]
    m = entry.get("model")
    return ids + [m] if m and m not in ids else ids


def same_service(a, b):
    return a.get("preset") == b.get("preset") and base_url(a) == base_url(b)


def add_model(name, preset, model, base_url=None, api_key_env=None, tool_mode=None, make_default=False,
              timeout=None, reasoning_effort=None, stream=None):
    """Add a service, or a model to it: with an existing name of the same service (same kind and address) the model
    is added to its list and becomes the one in use, and the settings given replace the old ones (those not given
    stay); with another kind or address the entry is replaced."""
    if preset not in PRESETS:
        raise ConfigError(f"unknown preset '{preset}'; presets: {', '.join(PRESETS)}")
    if preset == "custom" and not base_url:
        raise ConfigError("the preset 'custom' needs --base-url")
    if tool_mode and tool_mode not in TOOL_MODES:
        raise ConfigError(f"tool mode must be one of {', '.join(TOOL_MODES)}")
    if timeout and float(timeout) <= 0:
        raise ConfigError("the timeout must be positive")
    d = load()
    new = {"preset": preset, "model": model}
    if base_url:
        new["base_url"] = base_url
    old = d["models"].get(name)
    if isinstance(old, dict) and same_service(old, new):
        entry = dict(old)
        ids = model_ids(old)
        entry["model_ids"] = ids + ([model] if model not in ids else [])
        entry["model"] = model
    else:
        entry = new
        entry["model_ids"] = [model]
    for k, v in (("api_key_env", api_key_env), ("tool_mode", tool_mode),
                 ("timeout", float(timeout) if timeout else None),
                 ("reasoning_effort", str(reasoning_effort) if reasoning_effort else None),
                 ("stream", bool(stream) if stream is not None else None)):
        if v is not None:
            entry[k] = v
    d["models"][name] = entry
    if make_default or not d.get("default"):
        d["default"] = name
    return save(d)


def set_model_id(name, model):
    """Use another model of the service of an entry (it is kept in the list of the entry)."""
    d = load()
    if name not in d["models"]:
        raise ConfigError(f"no model '{name}'")
    model = (model or "").strip()
    if not model:
        raise ConfigError("give the name of the model on the server")
    e = d["models"][name]
    ids = model_ids(e)
    e["model_ids"] = ids + ([model] if model not in ids else [])
    e["model"] = model
    return save(d)


def forget_model_id(name, model):
    """Take a model out of the list of a service; if it was in use, the last one left is used."""
    d = load()
    if name not in d["models"]:
        raise ConfigError(f"no model '{name}'")
    e = d["models"][name]
    ids = model_ids(e)
    if model not in ids:
        raise ConfigError(f"'{name}' has no model '{model}'; it has: {', '.join(ids)}")
    if len(ids) == 1:
        raise ConfigError(f"'{model}' is the only model of '{name}': remove '{name}' instead")
    ids.remove(model)
    e["model_ids"] = ids
    if e.get("model") == model:
        e["model"] = ids[-1]
    return save(d)


def remove_model(name):
    d = load()
    if name not in d["models"]:
        raise ConfigError(f"no model '{name}'")
    del d["models"][name]
    if d.get("default") == name:
        d["default"] = next(iter(d["models"]), None)
    return save(d)


def remove_with_key(name):
    """Remove a model and its key from the keyring; a key shared with other models of the same service is handed
    to one of them (so that they keep working)."""
    entry = load()["models"].get(name) or {}
    heirs = siblings(name, entry)
    key = stored_key(name)
    remove_model(name)
    delete_key(name)
    if key and heirs and not any(stored_key(h) for h in heirs):
        try:
            store_key(heirs[0], key)
        except ConfigError:
            pass


def rename_model(old, new):
    """Give a model another name, keeping its settings, its place in the list, the default and its key."""
    import re
    d = load()
    if old not in d["models"]:
        raise ConfigError(f"no model '{old}'")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,39}", new or ""):
        raise ConfigError("the name must be one word of letters, digits, '.', '_' or '-'")
    if new in d["models"] and new != old:
        raise ConfigError(f"there is already a model '{new}'")
    key = stored_key(old)
    d["models"] = {(new if k == old else k): v for k, v in d["models"].items()}
    if d.get("default") == old:
        d["default"] = new
    f = save(d)
    if key and new != old:
        try:
            store_key(new, key)
            delete_key(old)
        except ConfigError:
            pass
    return f


def set_default(name):
    d = load()
    if name not in d["models"]:
        raise ConfigError(f"no model '{name}'; models: {', '.join(d['models']) or 'none'}")
    d["default"] = name
    return save(d)


def choose(cli_name=None, workspace_settings=None):
    """(name, entry) of the model to use."""
    d = load()
    ws_name = (workspace_settings or {}).get("model")
    name = cli_name or ws_name or d.get("default")
    if not name:
        raise ConfigError("no language model configured")
    if name not in d["models"]:
        raise ConfigError(f"no model '{name}' in {config_file()}; models: {', '.join(d['models']) or 'none'}")
    entry = dict(d["models"][name])
    unknown = set(entry) - set(FIELDS)
    if unknown:
        raise ConfigError(f"model '{name}': unknown keys {', '.join(sorted(unknown))}")
    return name, entry


def key_env(entry):
    return entry.get("api_key_env") or PRESETS.get(entry.get("preset", "custom"), (None, None, None))[1]


KEYRING_PROBLEMS = {}            # model name -> why the keyring could not be read (shown with a missing key)


def api_key(name, entry):
    """The key from the environment or the keyring; None if the model needs none."""
    var = key_env(entry)
    if var and os.environ.get(var):
        return os.environ[var]
    KEYRING_PROBLEMS.pop(name, None)
    try:
        import keyring
    except ImportError:
        return None                  # no keyring package: keys come only from the environment
    try:
        backend = type(keyring.get_keyring()).__module__
        if backend.endswith(".fail"):
            KEYRING_PROBLEMS[name] = "no usable system keyring here (e.g. no desktop session)"
            return None
        k = keyring.get_password(KEYRING_SERVICE, name)
        if k:
            return k
        # a key stored for another entry of the same service (e.g. claude-opus and claude-sonnet) serves this one
        for other in siblings(name, entry):
            k = keyring.get_password(KEYRING_SERVICE, other)
            if k:
                return k
    except Exception as e:           # locked or broken keyring: say so instead of a bare "no key"
        KEYRING_PROBLEMS[name] = f"the keyring could not be read ({type(e).__name__}: {e})"
    return None


def siblings(name, entry):
    """Names of the other configured models that use the same service (same kind and address) as ``entry``."""
    try:
        models = load().get("models", {})
    except ConfigError:
        return []
    return [o for o, e in models.items() if o != name and isinstance(e, dict)
            and e.get("preset") == entry.get("preset") and base_url(e) == base_url(entry)]


def keyring_problem(name):
    return KEYRING_PROBLEMS.get(name)


def store_key(name, key):
    try:
        import keyring
    except ImportError:
        raise ConfigError("the 'keyring' package is not installed (pip install keyring); "
                          "or put the key in an environment variable") from None
    try:
        keyring.set_password(KEYRING_SERVICE, name, key)
    except Exception as e:
        raise ConfigError(f"the keyring could not store the key ({type(e).__name__}: {e}); "
                          "put the key in an environment variable instead") from None


def stored_key(name):
    """The key kept in the keyring for this entry itself (no environment variable, no sibling), or None."""
    try:
        import keyring
        return keyring.get_password(KEYRING_SERVICE, name) or None
    except Exception:
        return None


def delete_key(name):
    """Remove the stored key of a model from the keyring, if there is one (best effort)."""
    try:
        import keyring
        keyring.delete_password(KEYRING_SERVICE, name)
        return True
    except Exception:                 # no keyring package, no stored key, or a locked keyring
        return False


def masked(key):
    return "none" if not key else ("…" + key[-4:] if len(key) > 8 else "set")


def base_url(entry):
    return entry.get("base_url") or PRESETS.get(entry.get("preset", "custom"), (None,))[0]


def make_provider(name, entry):
    url = base_url(entry)
    if not url:
        raise ConfigError(f"model '{name}': no base_url")
    key = api_key(name, entry)
    var = key_env(entry)
    if not key and var and not is_local(url):
        why = keyring_problem(name)
        raise ConfigError(f"model '{name}' needs an API key: set the environment variable {var} "
                          f"(or store it with hepmate chat --store-key {name})" + (f"; {why}" if why else ""))
    try:
        default_timeout = LOCAL_TIMEOUT if is_local(url) else CLOUD_TIMEOUT
        return Provider(url, entry["model"], api_key=key, tool_mode=entry.get("tool_mode", "auto"),
                        timeout=float(entry.get("timeout", default_timeout)), temperature=entry.get("temperature"),
                        max_tokens=entry.get("max_tokens"), name=name, stream=entry.get("stream", True),
                        reasoning_effort=entry.get("reasoning_effort"))
    except ProviderError as e:
        raise ConfigError(f"model '{name}': {e}") from None


def limits(entry):
    """{max_context_chars, max_tool_chars, max_steps} for a model entry: those it sets, else the defaults of a model
    of the large services in the cloud (the presets with a key and a public address), or of a local or a custom one
    (a server of a lab may run a small model)."""
    p = PRESETS.get(entry.get("preset") or "custom")
    cloud = bool(p and p[2] is False and p[0]) and not is_local(base_url(entry) or "")
    base = CLOUD_LIMITS if cloud else LOCAL_LIMITS
    out = {}
    for k, v in base.items():
        try:
            out[k] = int(entry.get(k)) if entry.get(k) not in (None, "") else v
        except (TypeError, ValueError):
            out[k] = v
    return out


def privacy_line(entry):
    """What leaves the computer with this model (English; translated by the caller)."""
    url = base_url(entry) or ""
    if is_local(url):
        return ("local", url)
    from urllib.parse import urlparse
    return ("cloud", urlparse(url).hostname or url)
